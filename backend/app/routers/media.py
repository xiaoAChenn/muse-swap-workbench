from __future__ import annotations

import hashlib
import os
from pathlib import Path
from uuid import uuid4

from fastapi import APIRouter, HTTPException, Query
from fastapi.responses import FileResponse

from .. import config

router = APIRouter(tags=["media"])

_THUMB_EXTS = {".jpg", ".jpeg", ".png", ".webp"}


def _check_safe_path(raw_path: str) -> Path:
    p = Path(raw_path).resolve()
    allowed = [r.resolve() for r in config.safe_allowed_roots()]
    if not any(p == root or root in p.parents for root in allowed):
        raise HTTPException(403, "拒绝访问工作区以外的路径")
    if not p.exists() or not p.is_file():
        raise HTTPException(404, "文件不存在")
    return p


def _get_or_create_thumb(src: Path, width: int) -> Path | None:
    try:
        from PIL import Image, ImageOps

        st = src.stat()
        key = hashlib.sha1(f"{src}|{st.st_mtime_ns}|{st.st_size}|{width}".encode("utf-8")).hexdigest()
        thumbs_dir = config.THUMBS_DIR
        thumbs_dir.mkdir(parents=True, exist_ok=True)
        out = thumbs_dir / f"{key}.jpg"
        if out.is_file():
            return out

        tmp = thumbs_dir / f".{key}.{uuid4().hex[:8]}.tmp"
        try:
            with Image.open(src) as im:
                im = ImageOps.exif_transpose(im)
                if im.mode in ("RGBA", "LA") or (im.mode == "P" and "transparency" in im.info):
                    rgba = im.convert("RGBA")
                    bg = Image.new("RGB", rgba.size, (255, 255, 255))
                    bg.paste(rgba, mask=rgba.split()[-1])
                    im = bg
                elif im.mode != "RGB":
                    im = im.convert("RGB")
                im.thumbnail((width, width), Image.Resampling.LANCZOS)
                im.save(tmp, format="JPEG", quality=85, optimize=True)
            try:
                os.replace(tmp, out)
            except OSError:
                if not out.is_file():
                    raise
            return out
        finally:
            if tmp.exists():
                tmp.unlink(missing_ok=True)
    except Exception:
        return None


def _cache_control_for(p: Path) -> str:
    chars_dir = config.CHARACTERS_DIR.resolve()
    if p.name.lower() == "thumb.jpg" or chars_dir in p.parents:
        return "public, max-age=86400"
    return "no-cache"


@router.get("/api/media")
def serve_media(
    path: str = Query(..., min_length=1),
    download: bool = False,
    w: int | None = Query(None, ge=64, le=1280),
):
    p = _check_safe_path(path)
    if download:
        return FileResponse(path=str(p), filename=p.name)
    if w is not None and p.suffix.lower() in _THUMB_EXTS:
        thumb = _get_or_create_thumb(p, w)
        if thumb is not None:
            chars_dir = config.CHARACTERS_DIR.resolve()
            cache_ctrl = (
                "public, max-age=604800, immutable"
                if chars_dir in p.parents
                else _cache_control_for(p)
            )
            return FileResponse(
                path=str(thumb),
                media_type="image/jpeg",
                headers={"Cache-Control": cache_ctrl},
            )
    return FileResponse(
        path=str(p),
        headers={"Cache-Control": _cache_control_for(p)},
    )
