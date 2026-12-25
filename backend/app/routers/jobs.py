from __future__ import annotations

import json
import shutil
import subprocess
import sys
from pathlib import Path

from fastapi import APIRouter, File, Form, HTTPException, UploadFile

from .. import db
from ..config import JOBS_DIR
from ..models import (
    CastMapping,
    JobOptions,
    JobStartRequest,
    JobUpdateRequest,
)
from ..packager import inspect_zip_contents, verify_handoff_zip
from ..services.events import bus
from ..services.importer_service import finalize_imported_video, sanitize_filename
from ..services.queue_worker import queue_worker

router = APIRouter(prefix="/api/jobs", tags=["jobs"])


@router.get("")
def list_jobs_api(status: str | None = None):
    items = db.list_jobs(status=status)
    return {
        "items": items,
        "active_job_id": queue_worker.active_job_id,
        "queued_count": queue_worker.queued_count,
    }


@router.get("/{job_id}")
def get_job_api(job_id: str):
    job = db.get_job(job_id)
    if not job:
        raise HTTPException(404, "任务不存在")
    return {
        "job": job,
        "events": db.list_job_events(job_id, limit=400),
    }


@router.post("/upload")
async def create_job_upload_api(
    video: UploadFile = File(...),
    title: str = Form(""),
    mode: str = Form("direct"),
    cast_mappings_json: str = Form("[]"),
    options_json: str = Form("{}"),
    muse_account_id: str = Form(""),
    auto_start: bool = Form(False),
):
    if mode not in ("scan", "direct"):
        raise HTTPException(400, "mode 必须是 scan 或 direct")
    try:
        mappings = [CastMapping(**m).model_dump() for m in json.loads(cast_mappings_json or "[]")]
        opts = JobOptions(**json.loads(options_json or "{}")).model_dump()
    except Exception as e:
        raise HTTPException(400, f"参数格式错误：{e}")

    jid = db.new_id("job")
    in_dir = JOBS_DIR / jid / "input"
    in_dir.mkdir(parents=True, exist_ok=True)
    orig_name = Path(video.filename or "source.mp4").name
    safe_display_name = sanitize_filename(orig_name)
    ext = Path(safe_display_name).suffix.lower()
    if ext not in (".mp4", ".mov", ".mkv", ".webm", ".m4v"):
        ext = ".mp4"
    # Store on disk with an ASCII-only filename so Windows <-> WSL CLI calls never hit encoding issues.
    dest = in_dir / f"source{ext}"
    with dest.open("wb") as f:
        while True:
            chunk = await video.read(1024 * 1024)
            if not chunk:
                break
            f.write(chunk)
    if dest.stat().st_size == 0:
        shutil.rmtree(JOBS_DIR / jid, ignore_errors=True)
        raise HTTPException(400, "上传视频为空")

    default_acc = db.get_default_account()
    acc_id = muse_account_id.strip() or (default_acc["id"] if default_acc else None)
    final_title = title.strip() or Path(orig_name).stem

    job = db.create_job(
        {
            "title": final_title,
            "status": "DRAFT",
            "mode": mode,
            "source_type": "local",
            "source_video_path": str(dest.resolve()),
            "cast_mappings": mappings,
            "options": opts,
            "muse_account_id": acc_id,
        },
        job_id=jid,
    )
    meta = await finalize_imported_video(jid, dest)
    await bus.emit(jid, "IMPORT", f"本地视频上传完成：{orig_name}（{meta['width']}×{meta['height']} · {meta['fps']} fps · {meta['duration']}s）")

    if auto_start:
        if mode == "scan":
            updated = db.update_job(jid, {"status": "QUEUED"})
            if await queue_worker.enqueue(jid, "scan_cast") and updated:
                await bus.emit_job_update(updated)
        elif mappings:
            updated = db.update_job(jid, {"status": "QUEUED"})
            if await queue_worker.enqueue(jid, "start_pipeline", {"skip_packaging": False}) and updated:
                await bus.emit_job_update(updated)
    return db.get_job(jid) or job


@router.patch("/{job_id}")
async def update_job_api(job_id: str, body: JobUpdateRequest):
    if not db.get_job(job_id):
        raise HTTPException(404, "任务不存在")
    fields = {}
    if body.title is not None:
        fields["title"] = body.title.strip()
    if body.mode is not None:
        fields["mode"] = body.mode
    if body.cast_mappings is not None:
        fields["cast_mappings"] = [m.model_dump() for m in body.cast_mappings]
    if body.options is not None:
        fields["options"] = body.options.model_dump()
    if body.muse_account_id is not None:
        fields["muse_account_id"] = body.muse_account_id
    if body.muse_thread_url is not None:
        fields["muse_thread_url"] = body.muse_thread_url.strip()
    updated = db.update_job(job_id, fields)
    if updated:
        await bus.emit_job_update(updated)
    return updated


@router.delete("/{job_id}")
def delete_job_api(job_id: str):
    if not db.delete_job(job_id):
        raise HTTPException(404, "任务不存在")
    job_dir = JOBS_DIR / job_id
    if job_dir.exists() and JOBS_DIR.resolve() in job_dir.resolve().parents:
        shutil.rmtree(job_dir, ignore_errors=True)
    return {"deleted": True, "id": job_id}


@router.post("/{job_id}/scan")
async def trigger_scan_api(job_id: str):
    job = db.get_job(job_id)
    if not job:
        raise HTTPException(404, "任务不存在")
    if queue_worker.is_busy(job_id):
        raise HTTPException(409, "该任务已在队列或执行中")
    if not job.get("source_video_path") or not Path(job["source_video_path"]).exists():
        raise HTTPException(400, "原片尚未就绪，请先导入视频")
    updated = db.update_job(job_id, {"status": "QUEUED", "last_error": ""})
    if not await queue_worker.enqueue(job_id, "scan_cast"):
        raise HTTPException(409, "该任务已在队列或执行中")
    if updated:
        await bus.emit_job_update(updated)
    await bus.emit(job_id, "QUEUE", "已加入队列：自动扫片识别人物")
    return updated


@router.post("/{job_id}/start")
async def start_job_api(job_id: str, body: JobStartRequest = JobStartRequest()):
    job = db.get_job(job_id)
    if not job:
        raise HTTPException(404, "任务不存在")
    if queue_worker.is_busy(job_id):
        raise HTTPException(409, "该任务已在队列或执行中")
    updates: dict = {"last_error": "", "pending_action_reason": ""}
    if body.mode is not None:
        updates["mode"] = body.mode
    if body.cast_mappings is not None:
        updates["cast_mappings"] = [m.model_dump() for m in body.cast_mappings]
    if body.options is not None:
        updates["options"] = body.options.model_dump()
    if body.muse_account_id is not None:
        updates["muse_account_id"] = body.muse_account_id

    has_new_cast = body.cast_mappings is not None
    effective_cast = updates.get("cast_mappings") if has_new_cast else (job.get("cast_mappings") or [])
    raw_zip = (job.get("zip_path") or "").strip()
    skip_pkg = body.skip_packaging or (
        not has_new_cast
        and job["status"] == "PACKAGED"
        and bool(raw_zip)
        and Path(raw_zip).is_file()
    )
    if not skip_pkg and not effective_cast:
        raise HTTPException(400, "请先绑定至少一位目标角色")

    updates["status"] = "QUEUED"
    updated = db.update_job(job_id, updates)
    if not await queue_worker.enqueue(job_id, "start_pipeline", {"skip_packaging": skip_pkg}):
        raise HTTPException(409, "该任务已在队列或执行中")
    if updated:
        await bus.emit_job_update(updated)
    msg = "已加入队列：发送现有 ZIP 与提示词至 Muse" if skip_pkg else "已加入队列：打包交接 ZIP → 自动发送至 Muse"
    await bus.emit(job_id, "QUEUE", msg)
    return updated


@router.post("/{job_id}/resume")
async def resume_job_api(job_id: str):
    job = db.get_job(job_id)
    if not job:
        raise HTTPException(404, "任务不存在")
    if queue_worker.is_busy(job_id):
        raise HTTPException(409, "该任务已在队列或执行中")
    stage = job.get("pending_action_stage") or ""
    raw_zip = (job.get("zip_path") or "").strip()
    if stage == "SCANNING_CAST":
        action = "scan_cast"
        payload = {}
    elif stage == "PACKAGING":
        action = "start_pipeline"
        payload = {"skip_packaging": False}
    elif stage == "POST_PROCESSING":
        action = "compose_comparison"
        payload = {}
    elif raw_zip and Path(raw_zip).is_file():
        action = "upload_muse"
        payload = {}
    elif job.get("mode") == "scan" and not job.get("cast_mappings"):
        action = "scan_cast"
        payload = {}
    else:
        action = "start_pipeline"
        payload = {"skip_packaging": False}

    updated = db.update_job(job_id, {"status": "QUEUED", "pending_action_reason": "", "last_error": ""})
    if not await queue_worker.enqueue(job_id, action, payload):
        raise HTTPException(409, "该任务已在队列或执行中")
    if updated:
        await bus.emit_job_update(updated)
    await bus.emit(job_id, "RESUME", f"从断点继续执行：{action}")
    return updated


@router.post("/{job_id}/compose-comparison")
async def compose_comparison_api(job_id: str):
    job = db.get_job(job_id)
    if not job:
        raise HTTPException(404, "任务不存在")
    if queue_worker.is_busy(job_id):
        raise HTTPException(409, "该任务已在队列或执行中")
    if not job.get("swapped_video_path") or not Path(job["swapped_video_path"]).exists():
        raise HTTPException(400, "尚未拉回或绑定纯净替换版 MP4")
    if not await queue_worker.enqueue(job_id, "compose_comparison"):
        raise HTTPException(409, "该任务已在队列或执行中")
    await bus.emit(job_id, "QUEUE", "已加入队列：本地组装纯净上下对比版")
    return {"queued": True, "job_id": job_id}


@router.post("/{job_id}/attach-output")
async def attach_output_api(
    job_id: str,
    kind: str = Form(...),
    file: UploadFile = File(...),
):
    """Manual fallback to attach a preview or final swapped MP4 downloaded from Muse."""
    job = db.get_job(job_id)
    if not job:
        raise HTTPException(404, "任务不存在")
    if kind not in ("preview", "swapped", "source"):
        raise HTTPException(400, "kind 必须是 preview / swapped / source")
    out_dir = JOBS_DIR / job_id / ("input" if kind == "source" else "outputs")
    out_dir.mkdir(parents=True, exist_ok=True)
    dest = out_dir / f"{kind}_manual.mp4"
    with dest.open("wb") as f:
        while True:
            chunk = await file.read(1024 * 1024)
            if not chunk:
                break
            f.write(chunk)
    if kind == "source":
        await finalize_imported_video(job_id, dest)
        updated = db.update_job(job_id, {"status": "DRAFT"})
    elif kind == "preview":
        hist = list(job.get("preview_history") or [])
        hist.append({"path": str(dest.resolve()), "created_at": db.now_iso(), "note": "手动挂载试片"})
        updated = db.update_job(
            job_id,
            {
                "status": "WAITING_PREVIEW_APPROVAL",
                "preview_video_path": str(dest.resolve()),
                "preview_history": hist,
                "pending_action_reason": "",
                "pending_screenshot_path": "",
            },
        )
    else:
        updated = db.update_job(
            job_id,
            {
                "status": "COMPLETED",
                "swapped_video_path": str(dest.resolve()),
                "pending_action_reason": "",
                "pending_screenshot_path": "",
            },
        )
    await bus.emit(job_id, "MANUAL_ATTACH", f"已手动挂载 {kind} 视频：{dest.name}")
    if updated:
        await bus.emit_job_update(updated)
    return updated


@router.get("/{job_id}/zip-inspect")
def inspect_job_zip_api(job_id: str):
    job = db.get_job(job_id)
    if not job:
        raise HTTPException(404, "任务不存在")
    raw_zip = (job.get("zip_path") or "").strip()
    zp = Path(raw_zip) if raw_zip else None
    if not zp or not zp.is_file():
        raise HTTPException(404, "该任务尚无交接 ZIP")
    info = inspect_zip_contents(zp)
    try:
        info["verify"] = {k: v for k, v in verify_handoff_zip(zp).items() if k != "timeline"}
    except Exception as e:
        info["verify_error"] = str(e)
    return info


@router.post("/{job_id}/open-folder")
def open_job_folder_api(job_id: str):
    job = db.get_job(job_id)
    if not job:
        raise HTTPException(404, "任务不存在")
    target = None
    for k in ("comparison_video_path", "swapped_video_path", "zip_path", "work_dir", "source_video_path"):
        val = job.get(k)
        if val and Path(val).exists():
            p = Path(val)
            target = p if p.is_dir() else p.parent
            break
    if not target:
        target = JOBS_DIR / job_id
        target.mkdir(parents=True, exist_ok=True)
    resolved = str(target.resolve())
    if sys.platform.startswith("win"):
        subprocess.Popen(["explorer.exe", resolved])
    elif sys.platform == "darwin":
        subprocess.Popen(["open", resolved])
    else:
        subprocess.Popen(["xdg-open", resolved])
    return {"opened": True, "path": resolved}
