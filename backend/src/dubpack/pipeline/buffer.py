"""Non-destructive symmetric clip edge buffering with midpoint collision clamping."""

from __future__ import annotations

from dubpack.models import ClipSegment


def apply_clip_buffer(
    clips: list[ClipSegment],
    buffer_ms: int,
    scene_duration: float | None = None,
) -> list[ClipSegment]:
    """Expand each clip outward by ±buffer_ms from its raw bounds, clamped to avoid overlaps.

    Each clip stores its original unbuffered bounds in ``raw_start_sec`` / ``raw_end_sec`` so
    subsequent buffer changes (e.g., 150ms -> 250ms -> 0ms) re-apply cleanly without compounding.
    """
    if not clips:
        return []

    pad_sec = max(0, buffer_ms) / 1000.0
    ordered = sorted(
        clips,
        key=lambda c: (
            c.raw_start_sec if c.raw_start_sec is not None else c.start_sec,
            c.raw_end_sec if c.raw_end_sec is not None else c.end_sec,
        ),
    )

    bases: list[tuple[float, float]] = []
    padded: list[list[float]] = []

    for clip in ordered:
        base_start = clip.raw_start_sec if clip.raw_start_sec is not None else clip.start_sec
        base_end = clip.raw_end_sec if clip.raw_end_sec is not None else clip.end_sec
        bases.append((base_start, base_end))

        new_start = max(0.0, base_start - pad_sec)
        new_end = base_end + pad_sec
        if scene_duration is not None and scene_duration > 0.0:
            new_end = min(scene_duration, new_end)
        padded.append([new_start, new_end])

    # Clamp adjacent clips at the midpoint of their base gap so padding never causes overlaps
    for idx in range(len(padded) - 1):
        base_start_a, base_end_a = bases[idx]
        base_start_b, base_end_b = bases[idx + 1]
        if padded[idx][1] > padded[idx + 1][0]:
            if base_end_a <= base_start_b:
                mid = (base_end_a + base_start_b) / 2.0
                padded[idx][1] = max(padded[idx][0] + 0.05, mid)
                padded[idx + 1][0] = min(padded[idx + 1][1] - 0.05, mid)
            else:
                # Base clips already overlapped: avoid expanding either edge further into the other
                padded[idx][1] = min(padded[idx][1], base_end_a)
                padded[idx + 1][0] = max(padded[idx + 1][0], base_start_b)
                if padded[idx][1] <= padded[idx][0] + 0.02:
                    padded[idx][1] = max(base_end_a, base_start_a + 0.05)
                if padded[idx + 1][1] <= padded[idx + 1][0] + 0.02:
                    padded[idx + 1][1] = max(base_end_b, base_start_b + 0.05)

    result: list[ClipSegment] = []
    for clip, (base_start, base_end), (start_val, end_val) in zip(
        ordered, bases, padded, strict=True
    ):
        final_start = round(max(0.0, start_val), 3)
        final_end = round(max(final_start + 0.05, end_val), 3)
        if scene_duration is not None and scene_duration > 0.0:
            final_end = round(min(scene_duration, final_end), 3)
            if final_end <= final_start:
                final_start = round(max(0.0, final_end - 0.05), 3)

        result.append(
            clip.model_copy(
                update={
                    "raw_start_sec": round(base_start, 3),
                    "raw_end_sec": round(base_end, 3),
                    "start_sec": final_start,
                    "end_sec": final_end,
                }
            )
        )

    return result
