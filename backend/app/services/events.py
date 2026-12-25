from __future__ import annotations

import asyncio
import json
from typing import Any

from fastapi import WebSocket

from .. import db


class EventBus:
    def __init__(self) -> None:
        self._clients: set[WebSocket] = set()
        self._lock = asyncio.Lock()

    async def connect(self, ws: WebSocket) -> None:
        await ws.accept()
        async with self._lock:
            self._clients.add(ws)

    async def disconnect(self, ws: WebSocket) -> None:
        async with self._lock:
            self._clients.discard(ws)

    async def broadcast(self, message: dict[str, Any]) -> None:
        data = json.dumps(message, ensure_ascii=False)
        async with self._lock:
            clients = list(self._clients)
        stale: list[WebSocket] = []
        for ws in clients:
            try:
                await ws.send_text(data)
            except Exception:
                stale.append(ws)
        if stale:
            async with self._lock:
                for ws in stale:
                    self._clients.discard(ws)

    async def emit(
        self,
        job_id: str,
        stage: str,
        message: str,
        level: str = "info",
        payload: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        ev = await asyncio.to_thread(db.add_job_event, job_id, stage, message, level, payload)
        await self.broadcast({"type": "job_event", "event": ev})
        return ev

    async def emit_job_update(self, job: dict[str, Any]) -> None:
        await self.broadcast({"type": "job_update", "job": job})

    async def emit_queue_status(self, active_job_id: str | None, queued_count: int) -> None:
        await self.broadcast(
            {
                "type": "queue_status",
                "active_job_id": active_job_id,
                "queued_count": queued_count,
            }
        )


bus = EventBus()
