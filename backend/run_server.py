from __future__ import annotations

import asyncio
import sys
from pathlib import Path

# Ensure Windows uses ProactorEventLoop so Playwright subprocesses work reliably.
if sys.platform.startswith("win"):
    asyncio.set_event_loop_policy(asyncio.WindowsProactorEventLoopPolicy())

BACKEND_DIR = Path(__file__).resolve().parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

import uvicorn  # noqa: E402
from app.config import HOST, PORT  # noqa: E402

if __name__ == "__main__":
    uvicorn.run("app.main:app", host=HOST, port=PORT, reload=False, log_level="info")
