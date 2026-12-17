"""One-command launcher for the Krimson Reception & Billing web application."""

from __future__ import annotations

import argparse
from pathlib import Path
import socket
import sys
import threading
import time
import webbrowser

import uvicorn

APP_DIR = Path(__file__).resolve().parent
if str(APP_DIR) not in sys.path:
    sys.path.insert(0, str(APP_DIR))


def _find_open_port(host: str, preferred: int = 8000, attempts: int = 10) -> int:
    """Return preferred port if available, otherwise fall back to the next open local port."""
    for port in range(preferred, preferred + attempts):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
            if sock.connect_ex((host, port)) != 0:
                return port
    return preferred


def _open_browser_when_ready(host: str, port: int, timeout_sec: float = 10.0) -> None:
    """Poll until the HTTP server accepts connections, then open the desk UI in the browser."""
    deadline = time.monotonic() + timeout_sec
    url = f"http://{host}:{port}"
    while time.monotonic() < deadline:
        try:
            with socket.create_connection((host, port), timeout=0.25):
                webbrowser.open(url)
                return
        except OSError:
            time.sleep(0.15)


def main() -> None:
    parser = argparse.ArgumentParser(description="Run Krimson Reception & Billing Desk")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument("--no-browser", action="store_true", help="Do not auto-open browser tab")
    args = parser.parse_args()

    port = _find_open_port(args.host, preferred=args.port)
    url = f"http://{args.host}:{port}"

    print(f"Krimson Reception & Billing Desk: {url}")
    print(f"FastAPI Swagger Docs (POST /bill): {url}/docs")
    print("Press Ctrl+C to stop.")

    if not args.no_browser:
        threading.Thread(
            target=_open_browser_when_ready,
            args=(args.host, port),
            daemon=True,
        ).start()

    uvicorn.run("backend.main:app", host=args.host, port=port, reload=False)


if __name__ == "__main__":
    main()
