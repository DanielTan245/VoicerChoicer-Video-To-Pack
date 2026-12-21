"""In-memory background job manager with SSE event pub/sub per project."""

from __future__ import annotations

import asyncio
from collections import defaultdict
from collections.abc import AsyncIterator, Callable
from concurrent.futures import ThreadPoolExecutor

from dubpack.models import JobProgressEvent


class JobManager:
    """Runs blocking media/ML pipelines in a worker pool and broadcasts SSE progress events."""

    def __init__(self, max_workers: int = 2) -> None:
        self._executor = ThreadPoolExecutor(max_workers=max_workers, thread_name_prefix="dubpack")
        self._history: dict[str, list[JobProgressEvent]] = defaultdict(list)
        self._subscribers: dict[str, set[asyncio.Queue[JobProgressEvent]]] = defaultdict(set)
        self._running: set[str] = set()
        self._loop: asyncio.AbstractEventLoop | None = None

    def is_running(self, project_id: str) -> bool:
        return project_id in self._running

    def get_history(self, project_id: str) -> list[JobProgressEvent]:
        return list(self._history.get(project_id, []))

    def publish(self, event: JobProgressEvent) -> None:
        """Thread-safe publish of a progress event to all SSE subscribers."""
        self._history[event.project_id].append(event)
        queues = list(self._subscribers.get(event.project_id, set()))
        if not queues:
            return
        if self._loop is not None and self._loop.is_running():
            for queue in queues:
                self._loop.call_soon_threadsafe(queue.put_nowait, event)
        else:
            for queue in queues:
                queue.put_nowait(event)

    def submit(
        self,
        project_id: str,
        fn: Callable[[Callable[[JobProgressEvent], None]], None],
    ) -> None:
        """Submit a background pipeline job for project_id."""
        try:
            self._loop = asyncio.get_running_loop()
        except RuntimeError:
            self._loop = None

        self._history[project_id] = []
        self._running.add(project_id)
        self.publish(
            JobProgressEvent(
                project_id=project_id,
                stage="queued",
                progress=0.02,
                message="Pipeline job queued...",
            )
        )

        def _wrapped() -> None:
            try:
                fn(self.publish)
            except Exception as exc:
                self.publish(
                    JobProgressEvent(
                        project_id=project_id,
                        stage="error",
                        progress=1.0,
                        message="Pipeline failed",
                        detail=str(exc),
                    )
                )
            finally:
                self._running.discard(project_id)

        self._executor.submit(_wrapped)

    async def subscribe(self, project_id: str) -> AsyncIterator[JobProgressEvent]:
        """Yield buffered history followed by live SSE events until completion/error."""
        self._loop = asyncio.get_running_loop()
        queue: asyncio.Queue[JobProgressEvent] = asyncio.Queue()
        self._subscribers[project_id].add(queue)
        try:
            history = list(self._history.get(project_id, []))
            for past_event in history:
                yield past_event
                if past_event.stage in ("completed", "error"):
                    return

            while True:
                event = await queue.get()
                yield event
                if event.stage in ("completed", "error"):
                    return
        finally:
            self._subscribers[project_id].discard(queue)
