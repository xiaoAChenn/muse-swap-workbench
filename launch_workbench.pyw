from __future__ import annotations

import ctypes
import subprocess
import sys
import time
import urllib.request
import webbrowser
from pathlib import Path

WB_DIR = Path(__file__).resolve().parent
SERVER_PY = WB_DIR / "backend" / "run_server.py"
DATA_DIR = WB_DIR / "data"
URL = "http://127.0.0.1:18765"
HEALTH_URL = f"{URL}/api/health"


def is_healthy() -> bool:
    try:
        with urllib.request.urlopen(HEALTH_URL, timeout=2) as resp:
            return resp.status == 200
    except Exception:
        return False


def show_error(msg: str) -> None:
    try:
        ctypes.windll.user32.MessageBoxW(0, msg, "MUSE SWAP 工作台", 0x10)
    except Exception:
        pass


def main() -> int:
    no_browser = "--no-browser" in sys.argv
    if not is_healthy():
        DATA_DIR.mkdir(parents=True, exist_ok=True)
        py_exe = Path(sys.executable)
        if py_exe.name.lower() == "pythonw.exe":
            cand = py_exe.with_name("python.exe")
            if cand.exists():
                py_exe = cand
        log_out = (DATA_DIR / "server.log").open("ab")
        log_err = (DATA_DIR / "server_err.log").open("ab")
        base_flags = getattr(subprocess, "CREATE_NO_WINDOW", 0) | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
        breakaway = getattr(subprocess, "CREATE_BREAKAWAY_FROM_JOB", 0x01000000)
        try:
            subprocess.Popen(
                [str(py_exe), str(SERVER_PY)],
                cwd=str(WB_DIR),
                stdout=log_out,
                stderr=log_err,
                creationflags=base_flags | breakaway,
                close_fds=True,
            )
        except OSError:
            subprocess.Popen(
                [str(py_exe), str(SERVER_PY)],
                cwd=str(WB_DIR),
                stdout=log_out,
                stderr=log_err,
                creationflags=base_flags,
                close_fds=True,
            )
        ready = False
        for _ in range(30):
            time.sleep(0.5)
            if is_healthy():
                ready = True
                break
        if not ready:
            show_error(f"MUSE SWAP 工作台启动超时，请查看 {DATA_DIR / 'server_err.log'}")
            return 1
    if not no_browser:
        webbrowser.open(URL)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
