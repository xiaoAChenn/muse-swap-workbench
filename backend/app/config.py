from __future__ import annotations

import os
import shutil
import sys
from pathlib import Path

WORKBENCH_ROOT = Path(os.environ.get("WORKBENCH_ROOT") or Path(__file__).resolve().parents[2]).resolve()
BACKEND_ROOT = WORKBENCH_ROOT / "backend"
FRONTEND_DIST = WORKBENCH_ROOT / "frontend" / "dist"
ASSETS_DIR = BACKEND_ROOT / "app" / "assets"
DEFAULT_SELECTORS_PATH = ASSETS_DIR / "default_muse_selectors.json"

BUNDLED_FFMPEG_DIR = WORKBENCH_ROOT / "runtime" / "ffmpeg"

DATA_DIR = Path(os.environ.get("WORKBENCH_DATA_DIR") or (WORKBENCH_ROOT / "data")).resolve()
DB_PATH = DATA_DIR / "workbench.db"
CHARACTERS_DIR = DATA_DIR / "characters"
JOBS_DIR = DATA_DIR / "jobs"
PROFILES_DIR = DATA_DIR / "profiles"
THUMBS_DIR = DATA_DIR / "_thumbs"
SELECTORS_PATH = DATA_DIR / "muse_selectors.json"

DEFAULT_MUSE_URL = os.environ.get("DEFAULT_MUSE_URL", "https://muse.ai")
DEFAULT_FIRST_PROMPT = (
    "请解压附件，先读 00_START.txt、AGENTS.md 和 timeline.json。"
    "每次仅用对应 segments 文件正文作生成提示词，原片段与角色图作为媒体输入。"
    "先只做指定试片给我确认。我通过后复用试片，在预算内完成余段、质检、返修及交付。"
    "遇到拦截或预算不足就停下，报告具体情况。"
)

HOST = os.environ.get("WORKBENCH_HOST", "127.0.0.1")
PORT = int(os.environ.get("WORKBENCH_PORT", "18765"))

MAX_ZIP_BYTES = 25_000_000


def ensure_dirs() -> None:
    for p in (DATA_DIR, CHARACTERS_DIR, JOBS_DIR, PROFILES_DIR, THUMBS_DIR):
        p.mkdir(parents=True, exist_ok=True)
    if not SELECTORS_PATH.exists() and DEFAULT_SELECTORS_PATH.exists():
        shutil.copyfile(DEFAULT_SELECTORS_PATH, SELECTORS_PATH)


def find_agy_bin(override: str | None = None) -> str | None:
    candidates = [
        (override or "").strip(),
        (os.environ.get("AGY_BIN") or "").strip(),
    ]
    for cand in candidates:
        if cand:
            p = Path(cand).expanduser()
            if p.is_file():
                return str(p.resolve())
            found = shutil.which(cand)
            if found:
                return found
    return shutil.which("agy") or shutil.which("agy.exe")


def find_chrome_bin(override: str | None = None) -> Path | None:
    """Locate Chrome / Chromium / Edge executable across Windows, macOS, and Linux."""
    env_cand = (override or os.environ.get("CHROME_PATH") or "").strip()
    if env_cand:
        p = Path(env_cand).expanduser()
        if p.is_file():
            return p.resolve()

    if sys.platform.startswith("win"):
        prog_files = [
            os.environ.get("PROGRAMFILES", r"C:\Program Files"),
            os.environ.get("PROGRAMFILES(X86)", r"C:\Program Files (x86)"),
            os.environ.get("LOCALAPPDATA", ""),
        ]
        win_rel = [
            r"Google\Chrome\Application\chrome.exe",
            r"Chromium\Application\chrome.exe",
            r"Microsoft\Edge\Application\msedge.exe",
        ]
        for base in prog_files:
            if not base:
                continue
            for rel in win_rel:
                p = Path(base) / rel
                if p.is_file():
                    return p
    elif sys.platform == "darwin":
        mac_cands = [
            "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
            "/Applications/Chromium.app/Contents/MacOS/Chromium",
            "/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge",
        ]
        for c in mac_cands:
            p = Path(c)
            if p.is_file():
                return p

    for name in ("google-chrome", "chromium", "chromium-browser", "chrome", "msedge"):
        found = shutil.which(name)
        if found:
            return Path(found)
    return None


def safe_allowed_roots() -> tuple[Path, ...]:
    roots = [DATA_DIR.resolve(), WORKBENCH_ROOT.resolve()]
    extra = (os.environ.get("WORKBENCH_ALLOWED_ROOTS") or "").strip()
    if extra:
        for part in extra.split(os.pathsep):
            part = part.strip()
            if part:
                roots.append(Path(part).expanduser().resolve())
    return tuple(dict.fromkeys(roots))
