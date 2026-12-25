from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Any

from .. import db
from ..config import JOBS_DIR
from .ai_engines import run_cast_scan, run_package_build
from .events import bus
from .ffmpeg_service import compose_comparison_video
from .muse_automation import muse_manager


class QueueWorker:
    """Single-concurrency FIFO orchestrator stopping once ZIP + prompt are sent to Muse."""

    def __init__(self) -> None:
        self._queue: asyncio.Queue[tuple[str, str, dict[str, Any]]] = asyncio.Queue()
        self._pending_jobs: set[str] = set()
        self._task: asyncio.Task[None] | None = None
        self._active_job_id: str | None = None

    def start(self) -> None:
        if self._task is None or self._task.done():
            self._task = asyncio.create_task(self._loop(), name="muse_swap_queue_worker")

    async def stop(self) -> None:
        if self._task and not self._task.done():
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass
        self._task = None
        self._active_job_id = None
        self._pending_jobs.clear()
        while not self._queue.empty():
            try:
                self._queue.get_nowait()
                self._queue.task_done()
            except asyncio.QueueEmpty:
                break

    @property
    def active_job_id(self) -> str | None:
        return self._active_job_id

    @property
    def queued_count(self) -> int:
        return self._queue.qsize()

    def is_busy(self, job_id: str) -> bool:
        return self._active_job_id == job_id or job_id in self._pending_jobs

    async def enqueue(self, job_id: str, action: str, payload: dict[str, Any] | None = None) -> bool:
        if self.is_busy(job_id):
            return False
        self.start()
        self._pending_jobs.add(job_id)
        self._queue.put_nowait((job_id, action, payload or {}))
        await bus.emit_queue_status(self._active_job_id, self._queue.qsize())
        return True

    def recover_interrupted_jobs(self) -> None:
        interrupted = {
            "QUEUED": "服务重启导致排队任务中断，可点击继续执行",
            "IMPORTING": "服务重启导致导入中断，可重试链接导入或改用本地 MP4",
            "SCANNING_CAST": "服务重启导致扫片中断，可点击重新扫片",
            "PACKAGING": "服务重启导致打包中断，可点击重试打包",
            "UPLOADING_MUSE": "服务重启导致发送 Muse 中断，可点击重新发送",
            "POST_PROCESSING": "服务重启导致对比版组装中断，可点击重新组装",
        }
        for job in db.list_jobs():
            st = job["status"]
            if st in interrupted:
                db.update_job(
                    job["id"],
                    {
                        "status": "NEEDS_USER_ACTION",
                        "pending_action_stage": st,
                        "pending_action_reason": interrupted[st],
                    },
                )

    async def _loop(self) -> None:
        while True:
            job_id, action, payload = await self._queue.get()
            self._pending_jobs.discard(job_id)
            self._active_job_id = job_id
            try:
                await bus.emit_queue_status(job_id, self._queue.qsize())
                await self._dispatch(job_id, action, payload)
            except Exception as e:
                msg = str(e)
                await bus.emit(job_id, action.upper(), f"执行失败：{msg}", level="error")
                updated = db.update_job(
                    job_id,
                    {"status": "FAILED", "last_error": msg},
                )
                if updated:
                    await bus.emit_job_update(updated)
            finally:
                self._active_job_id = None
                self._queue.task_done()
                await bus.emit_queue_status(None, self._queue.qsize())

    async def _dispatch(self, job_id: str, action: str, payload: dict[str, Any]) -> None:
        job = db.get_job(job_id)
        if not job:
            return

        if action == "scan_cast":
            await run_cast_scan(job_id)
            return

        if action == "start_pipeline":
            await self._run_and_send(job_id, skip_packaging=bool(payload.get("skip_packaging")))
            return

        if action == "upload_muse":
            await muse_manager.send_zip_to_muse(job_id)
            return

        if action == "compose_comparison":
            await self._compose_comparison_only(job_id)
            return

    async def _run_and_send(self, job_id: str, skip_packaging: bool = False) -> None:
        job = db.get_job(job_id)
        if not job:
            return
        if not skip_packaging:
            await run_package_build(job_id)
        job = db.get_job(job_id)
        if not job or job["status"] != "PACKAGED":
            return
        await muse_manager.send_zip_to_muse(job_id)

    async def _compose_comparison_only(self, job_id: str) -> None:
        job = db.get_job(job_id)
        if not job:
            return
        orig = job.get("trimmed_video_path") or job.get("source_video_path")
        swap = job.get("swapped_video_path")
        if not orig or not Path(orig).exists():
            raise ValueError("未找到原片文件，无法组装对比版")
        if not swap or not Path(swap).exists():
            raise ValueError("未找到替换版 MP4，请先手动上传成片")

        updated = db.update_job(job_id, {"status": "POST_PROCESSING", "last_error": ""})
        if updated:
            await bus.emit_job_update(updated)
        await bus.emit(job_id, "POST_PROCESSING", "正在本地合成纯净上下对比版（原片在上、替换版在下、无黑边无文字、复用原声）…")

        out_path = JOBS_DIR / job_id / "outputs" / "comparison_vertical.mp4"
        res = await compose_comparison_video(orig, swap, out_path)
        updated = db.update_job(
            job_id,
            {
                "status": "COMPLETED",
                "comparison_video_path": str(out_path.resolve()),
            },
        )
        m = res["meta"]
        await bus.emit(
            job_id,
            "POST_PROCESSING",
            f"纯净上下对比版已生成：{m['width']}×{m['height']} · {m['duration']}s（{m['size_bytes']/1024/1024:.2f} MB）",
        )
        if updated:
            await bus.emit_job_update(updated)


queue_worker = QueueWorker()
