from __future__ import annotations

import asyncio
from contextlib import asynccontextmanager

from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles

from . import db
from .config import DEFAULT_MUSE_URL, FRONTEND_DIST, PROFILES_DIR, ensure_dirs
from .routers import accounts, characters, jobs, media, settings
from .services.ai_engines import list_agy_models
from .services.events import bus
from .services.queue_worker import queue_worker


def _ensure_default_account() -> None:
    if db.get_default_account():
        return
    prof = PROFILES_DIR / "default"
    prof.mkdir(parents=True, exist_ok=True)
    db.create_account(
        name="默认 Muse 账号",
        profile_dir=str(prof.resolve()),
        base_url=DEFAULT_MUSE_URL,
        notes="首次启动自动创建的独立浏览器 Profile，请在“账号与设置”中打开窗口完成登录。",
        is_default=True,
        account_id="acc_default",
    )


@asynccontextmanager
async def lifespan(_app: FastAPI):
    ensure_dirs()
    db.init_db()
    _ensure_default_account()
    queue_worker.recover_interrupted_jobs()
    queue_worker.start()
    cfg = db.get_all_settings()
    # Warm up local agy model catalog in the background so Settings/NewJob open instantly.
    asyncio.create_task(asyncio.to_thread(list_agy_models, False, True, cfg.get("agy_bin")))
    try:
        yield
    finally:
        await queue_worker.stop()
        db.close_db()


app = FastAPI(title="MUSE SWAP Workbench", version="1.0.0", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://127.0.0.1:18765",
        "http://localhost:18765",
        "http://127.0.0.1:5173",
        "http://localhost:5173",
    ],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(characters.router)
app.include_router(accounts.router)
app.include_router(jobs.router)
app.include_router(settings.router)
app.include_router(media.router)


@app.get("/api/health")
def health():
    return {
        "ok": True,
        "service": "muse-swap-workbench",
        "active_job_id": queue_worker.active_job_id,
        "queued_count": queue_worker.queued_count,
    }


@app.websocket("/ws/events")
async def ws_events(websocket: WebSocket):
    await bus.connect(websocket)
    try:
        await websocket.send_json(
            {
                "type": "queue_status",
                "active_job_id": queue_worker.active_job_id,
                "queued_count": queue_worker.queued_count,
            }
        )
        while True:
            await websocket.receive_text()
    except WebSocketDisconnect:
        await bus.disconnect(websocket)
    except Exception:
        await bus.disconnect(websocket)


# Serve built React frontend if available
if (FRONTEND_DIST / "assets").exists():
    app.mount("/assets", StaticFiles(directory=str(FRONTEND_DIST / "assets")), name="assets")


@app.get("/favicon.ico", include_in_schema=False)
def favicon():
    return Response(status_code=204)


@app.get("/{full_path:path}")
def spa_fallback(full_path: str):
    if full_path.startswith("api/") or full_path.startswith("ws/"):
        return JSONResponse({"detail": "Not Found"}, status_code=404)
    index = FRONTEND_DIST / "index.html"
    if not index.exists():
        return JSONResponse(
            {"detail": "前端尚未构建，请先运行 cd frontend && pnpm build"},
            status_code=503,
        )
    candidate = (FRONTEND_DIST / full_path).resolve()
    if full_path and FRONTEND_DIST.resolve() in candidate.parents and candidate.is_file():
        return FileResponse(str(candidate))
    return FileResponse(
        str(index),
        headers={"Cache-Control": "no-cache, no-store, must-revalidate"},
    )
