from __future__ import annotations

import hashlib
from pathlib import Path

from fastapi import APIRouter, File, Form, HTTPException, UploadFile

from .. import db
from ..config import CHARACTERS_DIR
from ..models import CharacterUpdate

router = APIRouter(prefix="/api/characters", tags=["characters"])


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


@router.get("")
def get_characters():
    return {"items": db.list_characters()}


@router.post("")
async def create_character_api(
    name: str = Form(...),
    description: str = Form(""),
    tags: str = Form(""),
    default_scope: str = Form("full"),
    image: UploadFile = File(...),
):
    if default_scope not in ("full", "face", "makeup"):
        raise HTTPException(400, "default_scope 必须是 full / face / makeup")
    data = await image.read()
    if not data:
        raise HTTPException(400, "上传图片为空")
    digest = _sha256_bytes(data)
    ext = Path(image.filename or "actor.jpg").suffix.lower()
    if ext not in (".jpg", ".jpeg", ".png", ".webp"):
        ext = ".jpg"
    CHARACTERS_DIR.mkdir(parents=True, exist_ok=True)
    dest = CHARACTERS_DIR / f"{digest[:12]}{ext}"
    if not dest.exists():
        dest.write_bytes(data)
    tag_list = [t.strip() for t in tags.replace("，", ",").split(",") if t.strip()]
    item = db.create_character(
        name=name.strip(),
        image_path=str(dest.resolve()),
        image_hash=digest,
        description=description.strip(),
        tags=tag_list,
        default_scope=default_scope,
    )
    return item


@router.patch("/{char_id}")
def patch_character_api(char_id: str, body: CharacterUpdate):
    if not db.get_character(char_id):
        raise HTTPException(404, "角色不存在")
    item = db.update_character(char_id, body.model_dump(exclude_none=True))
    return item


@router.delete("/{char_id}")
def delete_character_api(char_id: str):
    char = db.get_character(char_id)
    if not char:
        raise HTTPException(404, "角色不存在")
    if not db.delete_character(char_id):
        raise HTTPException(404, "角色不存在")
    raw_img = (char.get("image_path") or "").strip()
    if raw_img:
        img_path = Path(raw_img).resolve()
        still_used = any(
            (c.get("image_path") or "").strip()
            and Path(c["image_path"]).resolve() == img_path
            for c in db.list_characters()
        )
        if not still_used and img_path.is_file() and CHARACTERS_DIR.resolve() in img_path.parents:
            img_path.unlink(missing_ok=True)
    return {"deleted": True, "id": char_id}
