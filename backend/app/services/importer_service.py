from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from .. import db
from ..config import JOBS_DIR
from .events import bus
from .ffmpeg_service import generate_thumbnail, probe_video


def sanitize_filename(name: str) -> str:
    p = Path(name)
    suffix = re.sub(r"[^A-Za-z0-9.]+", "", p.suffix)[:10]
    stem = re.sub(r'[<>:"/\\|?*\x00-\x1f#]+', "_", p.stem).strip(" ._")
    if not stem:
        stem = "video"
    max_stem = max(1, 100 - len(suffix))
    return f"{stem[:max_stem]}{suffix}" or "video.mp4"


async def finalize_imported_video(job_id: str, video_path: Path) -> dict[str, Any]:
    meta = await probe_video(video_path)
    job_dir = JOBS_DIR / job_id
    thumb_path = job_dir / "thumb.jpg"
    await generate_thumbnail(
        video_path,
        thumb_path,
        at_sec=min(0.8, max(0.0, meta["duration"] * 0.1)),
        duration=meta["duration"],
    )
    updated = db.update_job(
        job_id,
        {
            "source_video_path": str(video_path.resolve()),
            "thumbnail_path": str(thumb_path.resolve()),
            "video_meta": meta,
            "last_error": "",
            "pending_action_reason": "",
            "pending_screenshot_path": "",
        },
    )
    if updated:
        await bus.emit_job_update(updated)
    return meta
