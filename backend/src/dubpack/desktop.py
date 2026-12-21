"""Desktop application launcher: starts embedded FastAPI server and opens a native window."""

from __future__ import annotations

import argparse
import os
import socket
import sys
import threading
import time
import urllib.request
import webbrowser

import uvicorn

from dubpack.config import get_bundled_bin_dir
from dubpack.main import create_app


def _find_free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def _wait_for_server(url: str, timeout_sec: float = 20.0) -> bool:
    deadline = time.monotonic() + timeout_sec
    health_url = f"{url}/api/health"
    while time.monotonic() < deadline:
        try:
            with urllib.request.urlopen(health_url, timeout=1.0) as res:
                if res.status == 200:
                    return True
        except Exception:
            time.sleep(0.15)
    return False


def main(argv: list[str] | None = None) -> int:
    """Launch embedded Uvicorn server and display the studio in a native window."""
    parser = argparse.ArgumentParser(description="Choicer Voicer Dub-Pack Studio Desktop")
    parser.add_argument(
        "--browser",
        action="store_true",
        help="Open in system default browser instead of native pywebview window",
    )
    parser.add_argument("--port", type=int, default=0, help="Local port (0 = auto-select)")
    args = parser.parse_args(argv)

    bin_dir = get_bundled_bin_dir()
    if bin_dir is not None:
        current_path = os.environ.get("PATH", "")
        if str(bin_dir) not in current_path.split(os.pathsep):
            os.environ["PATH"] = f"{bin_dir}{os.pathsep}{current_path}"

    port = args.port or _find_free_port()
    url = f"http://127.0.0.1:{port}"
    app = create_app()

    config = uvicorn.Config(
        app,
        host="127.0.0.1",
        port=port,
        log_level="warning",
        access_log=False,
    )
    server = uvicorn.Server(config)
    server_thread = threading.Thread(target=server.run, name="dubpack-uvicorn", daemon=True)
    server_thread.start()

    if not _wait_for_server(url):
        print("Failed to start Choicer Voicer Dub-Pack Studio backend.", file=sys.stderr)
        return 1

    if not args.browser:
        try:
            import webview  # type: ignore[import-not-found]

            webview.create_window(
                "Choicer Voicer Dub-Pack Studio",
                url=url,
                width=1380,
                height=880,
                min_size=(1024, 680),
                background_color="#0c0e11",
            )
            webview.start()
            server.should_exit = True
            server_thread.join(timeout=3.0)
            return 0
        except Exception:
            # Fall back to system browser if native webview backend is unavailable
            pass

    webbrowser.open(url)
    print(f"Choicer Voicer Dub-Pack Studio running at {url} (Ctrl+C to quit)")
    try:
        while server_thread.is_alive():
            time.sleep(0.5)
    except KeyboardInterrupt:
        server.should_exit = True
        server_thread.join(timeout=3.0)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
