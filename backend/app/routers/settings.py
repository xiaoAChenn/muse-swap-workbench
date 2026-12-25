from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException

from .. import db
from ..config import find_agy_bin, find_chrome_bin
from ..models import SettingsUpdate, TestApiRequest
from ..services.ai_engines import (
    is_masked_secret,
    list_agy_models,
    mask_secret,
    resolve_active_engine,
    resolve_agy_model_and_effort,
    test_api_connection,
)
from ..services.ffmpeg_service import check_ffmpeg_available
from ..services.muse_automation import load_selectors, save_selectors

router = APIRouter(prefix="/api/settings", tags=["settings"])


def _sanitize_settings_for_client(raw: dict[str, Any]) -> dict[str, Any]:
    out = dict(raw)
    secret = str(out.get("api_key") or "").strip()
    out["api_key_set"] = bool(secret)
    out["api_key"] = mask_secret(secret) if secret else ""
    return out


def _build_env_summary(values: dict[str, Any]) -> dict[str, Any]:
    chrome_bin = find_chrome_bin()
    agy_bin = find_agy_bin(values.get("agy_bin"))
    active_engine = resolve_active_engine(values)
    return {
        "agy_bin": agy_bin,
        "chrome_exists": bool(chrome_bin and chrome_bin.exists()),
        "chrome_path": str(chrome_bin) if chrome_bin else "",
        "packager_ready": True,
        "ffmpeg": check_ffmpeg_available(),
        "ai_engine_resolved": active_engine,
    }


@router.get("")
def get_settings_api():
    values = db.get_all_settings()
    catalog = list_agy_models(
        force_refresh=False,
        allow_fetch=False,
        agy_bin_override=values.get("agy_bin"),
    )
    resolved_agy = resolve_agy_model_and_effort(
        values.get("default_agy_model"),
        values.get("default_agy_effort"),
        catalog=catalog,
    )
    return {
        "values": _sanitize_settings_for_client(values),
        "resolved_agy": resolved_agy,
        "env": _build_env_summary(values),
    }


@router.get("/agy-models")
def get_agy_models_api(refresh: bool = False):
    values = db.get_all_settings()
    catalog = list_agy_models(force_refresh=refresh, agy_bin_override=values.get("agy_bin"))
    resolved_agy = resolve_agy_model_and_effort(
        values.get("default_agy_model"),
        values.get("default_agy_effort"),
        catalog=catalog,
    )
    return {
        **catalog,
        "resolved_agy": resolved_agy,
    }


@router.put("")
def put_settings_api(body: SettingsUpdate):
    incoming = dict(body.values or {})
    # Never let client-side masked fields overwrite the real API key.
    incoming.pop("api_key_set", None)
    if body.clear_api_key:
        incoming["api_key"] = ""
    elif "api_key" in incoming:
        val = str(incoming.get("api_key") or "").strip()
        if not val or is_masked_secret(val):
            incoming.pop("api_key", None)
        else:
            incoming["api_key"] = val

    values = db.set_settings(incoming)
    catalog = list_agy_models(
        force_refresh=False,
        allow_fetch=False,
        agy_bin_override=values.get("agy_bin"),
    )
    resolved_agy = resolve_agy_model_and_effort(
        values.get("default_agy_model"),
        values.get("default_agy_effort"),
        catalog=catalog,
    )
    return {
        "values": _sanitize_settings_for_client(values),
        "resolved_agy": resolved_agy,
        "env": _build_env_summary(values),
    }


@router.post("/test-api")
async def test_api_endpoint(body: TestApiRequest):
    values = db.get_all_settings()
    raw_key = (body.api_key or "").strip()
    if not raw_key or is_masked_secret(raw_key):
        raw_key = str(values.get("api_key") or "").strip()
    if not raw_key:
        raise HTTPException(400, "请先填写 API Key")
    base_url = (body.base_url or "").strip() or str(values.get("api_base_url") or "")
    model = (body.model or "").strip() or str(values.get("api_model") or "")
    try:
        return await test_api_connection(body.provider, base_url, raw_key, model)
    except Exception as e:
        raise HTTPException(400, str(e))


@router.get("/selectors")
def get_selectors_api():
    return load_selectors()


@router.put("/selectors")
def put_selectors_api(body: dict[str, Any]):
    return save_selectors(body)
