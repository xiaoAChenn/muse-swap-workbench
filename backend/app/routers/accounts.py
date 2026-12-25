from __future__ import annotations

import shutil
from pathlib import Path

from fastapi import APIRouter, HTTPException

from .. import db
from ..config import PROFILES_DIR
from ..models import AccountCreate, AccountUpdate
from ..services.muse_automation import muse_manager

router = APIRouter(prefix="/api/accounts", tags=["accounts"])


@router.get("")
def get_accounts():
    return {"items": db.list_accounts()}


@router.post("")
def create_account_api(body: AccountCreate):
    aid = db.new_id("acc")
    prof = PROFILES_DIR / aid
    prof.mkdir(parents=True, exist_ok=True)
    item = db.create_account(
        name=body.name.strip(),
        profile_dir=str(prof.resolve()),
        base_url=body.base_url.strip() or "https://muse.ai",
        notes=body.notes.strip(),
        is_default=body.is_default,
        account_id=aid,
    )
    return item


@router.patch("/{account_id}")
def patch_account_api(account_id: str, body: AccountUpdate):
    if not db.get_account(account_id):
        raise HTTPException(404, "账号不存在")
    return db.update_account(account_id, body.model_dump(exclude_none=True))


@router.post("/{account_id}/set-default")
def set_default_account_api(account_id: str):
    if not db.get_account(account_id):
        raise HTTPException(404, "账号不存在")
    return db.update_account(account_id, {"is_default": True})


@router.post("/{account_id}/open-browser")
async def open_account_browser_api(account_id: str):
    try:
        return await muse_manager.open_account_window(account_id)
    except Exception as e:
        raise HTTPException(500, str(e))


@router.post("/{account_id}/probe")
async def probe_account_dom_api(account_id: str):
    try:
        return await muse_manager.probe_account_dom(account_id)
    except Exception as e:
        raise HTTPException(500, str(e))


@router.delete("/{account_id}")
def delete_account_api(account_id: str, purge_profile: bool = False):
    acc = db.get_account(account_id)
    if not acc:
        raise HTTPException(404, "账号不存在")
    if purge_profile:
        prof = Path(acc["profile_dir"])
        if prof.exists() and PROFILES_DIR.resolve() in prof.resolve().parents:
            shutil.rmtree(prof, ignore_errors=True)
    db.delete_account(account_id)
    return {"deleted": True, "id": account_id}
