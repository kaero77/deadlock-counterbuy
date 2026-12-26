"""Single-command launcher for Deadlock Counterbuy."""

from __future__ import annotations

import os
import sys
import threading
import time
import webbrowser

HOST = os.getenv("DEADLOCK_HOST", "127.0.0.1")
PORT = int(os.getenv("DEADLOCK_PORT", "8000"))
URL = f"http://{HOST}:{PORT}"


def _open_browser_later() -> None:
    time.sleep(1.2)
    try:
        webbrowser.open(URL)
    except Exception:
        pass


def main() -> int:
    try:
        import uvicorn
    except ImportError:
        print("=" * 64)
        print("Deadlock Counterbuy requires `uvicorn` to start the web server.")
        print("Install it once with:")
        print("    python -m pip install -r requirements.txt")
        print("=" * 64)
        return 1

    print(f"Starting Deadlock Counterbuy at {URL}")
    print("Press CTRL+C to stop.")
    if os.getenv("DEADLOCK_NO_BROWSER", "0") != "1":
        threading.Thread(target=_open_browser_later, daemon=True).start()

    uvicorn.run("backend.main:app", host=HOST, port=PORT, reload=False)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
