from __future__ import annotations

import asyncio
import json
from pathlib import Path
from typing import Any

from ... import db
from ...config import JOBS_DIR, find_agy_bin
from ...packager import (
    build_handoff_zip,
    default_muse_prompt,
    inspect_video,
    normalize_cfr_and_trim,
    verify_handoff_zip,
)
from ..events import bus
from .agy_engine import agy_build_plan, agy_scan_cast
from .api_engine import api_build_plan, api_scan_cast
from .base import parse_first_seen_seconds, pick_candidate_thumb


def resolve_active_engine(
    settings: dict[str, Any],
    job_options: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Resolve which AI backend ('agy' or 'api') will handle scan/plan tasks."""
    opts = job_options or {}
    preferred = str(opts.get("ai_engine") or settings.get("ai_engine") or "auto").strip().lower()
    agy_bin = find_agy_bin(settings.get("agy_bin"))
    has_api_key = bool(str(settings.get("api_key") or "").strip())
    api_provider = str(settings.get("api_provider") or "openai_compat").strip().lower()

    if preferred == "agy":
        return {"engine": "agy", "available": bool(agy_bin), "reason": "已指定 agy CLI", "agy_bin": agy_bin}
    if preferred in ("api", "openai_compat", "gemini"):
        return {
            "engine": "api",
            "provider": preferred if preferred != "api" else api_provider,
            "available": has_api_key,
            "reason": f"已指定多模态 API（{preferred if preferred != 'api' else api_provider}）",
        }
    # auto mode: prefer local agy CLI if installed, otherwise fallback to configured API key.
    if agy_bin:
        return {"engine": "agy", "available": True, "reason": "自动检测到本机 agy CLI", "agy_bin": agy_bin}
    if has_api_key:
        return {
            "engine": "api",
            "provider": api_provider,
            "available": True,
            "reason": f"未检测到 agy CLI，自动使用多模态 API（{api_provider}）",
        }
    return {
        "engine": "none",
        "available": False,
        "reason": "未检测到本机 agy CLI，且尚未配置多模态 API Key",
    }


def _normalize_scan_candidates(
    scan_data: dict[str, Any],
    inspect_info: dict[str, Any],
    work_dir: Path,
) -> dict[str, Any]:
    cands = scan_data.get("candidates") or []
    out_cands: list[dict[str, Any]] = []
    for idx, c in enumerate(cands, 1):
        if not isinstance(c, dict):
            continue
        cid = str(c.get("id") or idx)
        tp = str(c.get("thumb_path") or "").strip()
        if not tp or not Path(tp).is_file():
            first_sec = parse_first_seen_seconds(c.get("first_seen"))
            tp = pick_candidate_thumb(inspect_info, first_sec, work_dir, cid)
        else:
            tp = str(Path(tp).resolve())
        out_cands.append(
            {
                "id": cid,
                "label": str(c.get("label") or f"人物 {cid}"),
                "first_seen": str(c.get("first_seen") or "0.0s"),
                "features": str(c.get("features") or ""),
                "thumb_path": tp,
            }
        )
    return {
        "summary": str(scan_data.get("summary") or f"共识别到 {len(out_cands)} 位候选人物"),
        "duration": float(scan_data.get("duration") or (inspect_info.get("meta") or {}).get("duration") or 0.0),
        "has_douyin_outro": bool(scan_data.get("has_douyin_outro", False)),
        "douyin_outro_start_sec": scan_data.get("douyin_outro_start_sec"),
        "watermarks": [str(w) for w in (scan_data.get("watermarks") or []) if str(w).strip()],
        "candidates": out_cands,
    }


async def run_cast_scan(job_id: str) -> dict[str, Any]:
    job = db.get_job(job_id)
    if not job:
        raise ValueError(f"任务不存在: {job_id}")
    src_raw = (job.get("source_video_path") or "").strip()
    if not src_raw or not Path(src_raw).exists():
        raise ValueError("原片文件不存在，无法扫片")

    settings = db.get_all_settings()
    choice = resolve_active_engine(settings, job.get("options"))
    if not choice["available"]:
        raise RuntimeError(f"{choice['reason']}。请在「账号与设置」中安装/配置 agy CLI 或填入多模态 API Key。")

    work_dir = JOBS_DIR / job_id / "work"
    work_dir.mkdir(parents=True, exist_ok=True)
    scan_out = JOBS_DIR / job_id / "scan_result.json"

    updated = db.update_job(job_id, {"status": "SCANNING_CAST", "work_dir": str(work_dir), "last_error": ""})
    if updated:
        await bus.emit_job_update(updated)

    await bus.emit(job_id, "SCANNING_CAST", "正在使用内置打包器抽帧并检测场景切点…")
    inspect_info = await asyncio.to_thread(inspect_video, src_raw, work_dir)
    await bus.emit(
        job_id,
        "SCANNING_CAST",
        f"抽帧完成（{len(inspect_info['frames'])} 帧 / {len(inspect_info['sheets'])} 张网格图 / {len(inspect_info['cuts'])} 个切点），"
        f"调用引擎：{choice['engine']}（{choice['reason']}）",
    )

    conv_id = job.get("agy_conversation_id")
    if choice["engine"] == "agy":
        raw_scan, conv_id = await agy_scan_cast(job, inspect_info, work_dir, scan_out, settings)
    else:
        api_settings = dict(settings)
        if choice.get("provider"):
            api_settings["api_provider"] = choice["provider"]
        raw_scan = await api_scan_cast(inspect_info, api_settings)

    scan_data = _normalize_scan_candidates(raw_scan, inspect_info, work_dir)
    scan_out.write_text(json.dumps(scan_data, ensure_ascii=False, indent=2), encoding="utf-8")

    updated = db.update_job(
        job_id,
        {
            "status": "WAITING_CAST_PICK",
            "agy_conversation_id": conv_id,
            "scan_result": scan_data,
        },
    )
    await bus.emit(job_id, "SCANNING_CAST", f"扫片完成，识别到 {len(scan_data['candidates'])} 位候选人物")
    if updated:
        await bus.emit_job_update(updated)
    return updated or {}


async def run_package_build(job_id: str) -> dict[str, Any]:
    job = db.get_job(job_id)
    if not job:
        raise ValueError(f"任务不存在: {job_id}")
    mappings = job.get("cast_mappings") or []
    if not mappings:
        raise ValueError("请先至少绑定一位目标角色")

    resolved_mappings: list[dict[str, Any]] = []
    cast_images: dict[str, str] = {}
    cast_plan_entries: list[dict[str, Any]] = []
    for idx, m in enumerate(mappings, 1):
        char = db.get_character(m["character_id"])
        if not char or not Path(char["image_path"]).exists():
            raise ValueError(f"角色定妆照不存在: {m['character_id']}")
        role_id = chr(ord("A") + idx - 1)
        cast_images[role_id] = str(Path(char["image_path"]).resolve())
        resolved_mappings.append(
            {
                "role": role_id,
                "source_desc": m["source_desc"],
                "scope": m.get("scope", "full"),
                "character_name": char["name"],
                "character_desc": char.get("description", ""),
                "image_path": cast_images[role_id],
            }
        )
        cast_plan_entries.append(
            {
                "role": role_id,
                "source_desc": m["source_desc"],
                "appearance": char.get("description", ""),
                "scope": m.get("scope", "full"),
            }
        )

    settings = db.get_all_settings()
    choice = resolve_active_engine(settings, job.get("options"))
    if not choice["available"]:
        raise RuntimeError(f"{choice['reason']}。请在「账号与设置」中安装/配置 agy CLI 或填入多模态 API Key。")

    job_dir = JOBS_DIR / job_id
    work_dir = job_dir / "work"
    out_dir = job_dir / "output"
    work_dir.mkdir(parents=True, exist_ok=True)
    out_dir.mkdir(parents=True, exist_ok=True)
    zip_out = out_dir / "handoff.zip"
    plan_out = work_dir / "plan_raw.json"

    updated = db.update_job(job_id, {"status": "PACKAGING", "work_dir": str(work_dir), "last_error": ""})
    if updated:
        await bus.emit_job_update(updated)

    src_raw = (job.get("source_video_path") or "").strip()
    if not src_raw or not Path(src_raw).exists():
        raise ValueError("原片文件不存在，无法打包")

    inspect_summary_path = work_dir / "inspect" / "summary.json"
    if inspect_summary_path.is_file():
        inspect_info = json.loads(inspect_summary_path.read_text(encoding="utf-8"))
    else:
        await bus.emit(job_id, "PACKAGING", "正在使用内置打包器抽帧并分析场景切点…")
        inspect_info = await asyncio.to_thread(inspect_video, src_raw, work_dir)

    await bus.emit(job_id, "PACKAGING", f"正在调用 {choice['engine']} 引擎生成分镜计划…")
    conv_id = job.get("agy_conversation_id")
    if choice["engine"] == "agy":
        raw_plan, conv_id = await agy_build_plan(job, inspect_info, resolved_mappings, work_dir, plan_out, settings)
    else:
        api_settings = dict(settings)
        if choice.get("provider"):
            api_settings["api_provider"] = choice["provider"]
        raw_plan = await api_build_plan(job, inspect_info, resolved_mappings, api_settings)
        plan_out.write_text(json.dumps(raw_plan, ensure_ascii=False, indent=2), encoding="utf-8")

    # Optional tail trim / CFR normalization without mutating the source file.
    pack_source = Path(src_raw).resolve()
    trimmed_path = ""
    opts = job.get("options") or {}
    trim_end = raw_plan.get("trim_end_sec")
    meta = inspect_info.get("meta") or {}
    need_cfr = not bool(meta.get("cfr", True))
    need_trim = bool(opts.get("trim_douyin_outro", True)) and isinstance(trim_end, (int, float)) and 0.5 < float(trim_end) < float(meta.get("duration") or 0) - 0.1
    if need_trim or need_cfr:
        norm_out = work_dir / "source_normalized.mp4"
        await bus.emit(
            job_id,
            "PACKAGING",
            f"正在规范化副本视频（{'裁切至 ' + str(round(float(trim_end), 2)) + 's / ' if need_trim else ''}CFR 恒定帧率）…",
        )
        await asyncio.to_thread(
            normalize_cfr_and_trim,
            pack_source,
            norm_out,
            float(trim_end) if need_trim else None,
        )
        pack_source = norm_out
        trimmed_path = str(norm_out.resolve())

    # Inject verified cast entries & cuts into raw plan before building ZIP
    raw_plan["cast"] = cast_plan_entries
    raw_plan["cuts"] = inspect_info.get("cuts") or []

    await bus.emit(job_id, "PACKAGING", "正在执行切片、提示词渲染、SHA256 校验与 ZIP 打包…")
    check = await asyncio.to_thread(
        build_handoff_zip,
        raw_plan,
        pack_source,
        cast_images,
        zip_out,
        work_dir,
    )
    # Re-verify defensively
    check = verify_handoff_zip(zip_out)
    lang = str((check.get("timeline") or {}).get("language") or "zh")
    plan_final_path = work_dir / "plan.json"

    updated = db.update_job(
        job_id,
        {
            "status": "PACKAGED",
            "agy_conversation_id": conv_id,
            "trimmed_video_path": trimmed_path,
            "plan_json_path": str(plan_final_path.resolve()) if plan_final_path.exists() else "",
            "zip_path": str(zip_out.resolve()),
            "zip_size_bytes": check["zip_size"],
            "test_segment": check["test_segment"],
            "test_keep": check["test_keep"],
            "test_reason": check["test_reason"],
            "muse_prompt": default_muse_prompt(lang),
        },
    )
    await bus.emit(
        job_id,
        "PACKAGING",
        f"打包验收通过：{zip_out.name}（{check['zip_size'] / 1024 / 1024:.2f} MB，试片 {check['test_segment']}）",
    )
    if updated:
        await bus.emit_job_update(updated)
    return updated or {}
