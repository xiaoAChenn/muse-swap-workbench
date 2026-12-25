from __future__ import annotations

import json
import sqlite3
import threading
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator

from .config import DB_PATH, DEFAULT_MUSE_URL

_LOCK = threading.RLock()
_CONN: sqlite3.Connection | None = None
_CONN_PATH: str | None = None


def now_iso() -> str:
    return datetime.now(timezone.utc).astimezone().isoformat(timespec="milliseconds")


def new_id(prefix: str) -> str:
    return f"{prefix}_{uuid.uuid4().hex[:10]}"


def _open_conn(db_path: str) -> sqlite3.Connection:
    Path(db_path).parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(db_path, timeout=30, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL;")
    conn.execute("PRAGMA foreign_keys=ON;")
    conn.execute("PRAGMA busy_timeout=10000;")
    return conn


def _connect() -> sqlite3.Connection:
    global _CONN, _CONN_PATH
    target = str(Path(DB_PATH).resolve())
    if _CONN is not None and _CONN_PATH == target:
        try:
            _ = _CONN.in_transaction
            return _CONN
        except sqlite3.ProgrammingError:
            _CONN = None
            _CONN_PATH = None
    if _CONN is not None:
        try:
            _CONN.close()
        except Exception:
            pass
        _CONN = None
        _CONN_PATH = None
    _CONN = _open_conn(target)
    _CONN_PATH = target
    return _CONN


def close_db() -> None:
    global _CONN, _CONN_PATH
    with _LOCK:
        if _CONN is not None:
            try:
                _CONN.close()
            except Exception:
                pass
            _CONN = None
            _CONN_PATH = None


@contextmanager
def get_conn() -> Iterator[sqlite3.Connection]:
    with _LOCK:
        conn = _connect()
        try:
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise


SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS characters (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    image_path TEXT NOT NULL,
    image_hash TEXT DEFAULT '',
    description TEXT DEFAULT '',
    tags_json TEXT DEFAULT '[]',
    default_scope TEXT DEFAULT 'full',
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS muse_accounts (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    profile_dir TEXT NOT NULL,
    base_url TEXT NOT NULL,
    is_default INTEGER DEFAULT 0,
    last_login_check TEXT,
    status TEXT DEFAULT 'unknown',
    notes TEXT DEFAULT '',
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS jobs (
    id TEXT PRIMARY KEY,
    title TEXT NOT NULL,
    status TEXT NOT NULL,
    mode TEXT DEFAULT 'direct',
    queue_order INTEGER DEFAULT 0,
    source_type TEXT DEFAULT 'local',
    source_url TEXT DEFAULT '',
    source_video_path TEXT DEFAULT '',
    trimmed_video_path TEXT DEFAULT '',
    thumbnail_path TEXT DEFAULT '',
    video_meta_json TEXT DEFAULT '{}',
    cast_mappings_json TEXT DEFAULT '[]',
    options_json TEXT DEFAULT '{}',
    muse_account_id TEXT,
    agy_conversation_id TEXT,
    muse_thread_url TEXT,
    scan_result_json TEXT,
    work_dir TEXT DEFAULT '',
    plan_json_path TEXT DEFAULT '',
    zip_path TEXT DEFAULT '',
    zip_size_bytes INTEGER DEFAULT 0,
    test_segment TEXT DEFAULT '',
    test_keep_json TEXT DEFAULT '[]',
    test_reason TEXT DEFAULT '',
    muse_prompt TEXT DEFAULT '',
    preview_ref_path TEXT DEFAULT '',
    preview_video_path TEXT DEFAULT '',
    preview_history_json TEXT DEFAULT '[]',
    swapped_video_path TEXT DEFAULT '',
    comparison_video_path TEXT DEFAULT '',
    qc_report_path TEXT DEFAULT '',
    pending_action_reason TEXT DEFAULT '',
    pending_action_stage TEXT DEFAULT '',
    pending_screenshot_path TEXT DEFAULT '',
    last_error TEXT DEFAULT '',
    is_legacy INTEGER DEFAULT 0,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS job_events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    job_id TEXT NOT NULL,
    stage TEXT NOT NULL,
    level TEXT DEFAULT 'info',
    message TEXT NOT NULL,
    payload_json TEXT DEFAULT '{}',
    created_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_job_events_job_id ON job_events(job_id, id DESC);
CREATE INDEX IF NOT EXISTS idx_jobs_status ON jobs(status, queue_order);

CREATE TABLE IF NOT EXISTS settings (
    key TEXT PRIMARY KEY,
    value_json TEXT NOT NULL
);
"""

DEFAULT_SETTINGS: dict[str, Any] = {
    "default_muse_url": DEFAULT_MUSE_URL,
    "ai_engine": "auto",
    "agy_bin": "",
    "default_agy_model": "",
    "default_agy_effort": "high",
    "api_provider": "openai_compat",
    "api_base_url": "https://api.openai.com/v1",
    "api_key": "",
    "api_model": "gpt-4o-mini",
    "default_remove_watermark": True,
    "default_trim_douyin_outro": True,
}


def init_db() -> None:
    with get_conn() as conn:
        conn.executescript(SCHEMA_SQL)
        for k, v in DEFAULT_SETTINGS.items():
            conn.execute(
                "INSERT OR IGNORE INTO settings(key, value_json) VALUES (?, ?)",
                (k, json.dumps(v, ensure_ascii=False)),
            )


def _loads(val: Any, default: Any) -> Any:
    if not val:
        return default
    if isinstance(val, (dict, list)):
        return val
    try:
        return json.loads(val)
    except Exception:
        return default


def row_to_character(row: sqlite3.Row) -> dict[str, Any]:
    d = dict(row)
    d["tags"] = _loads(d.pop("tags_json", "[]"), [])
    return d


def row_to_account(row: sqlite3.Row) -> dict[str, Any]:
    d = dict(row)
    d["is_default"] = bool(d.get("is_default"))
    return d


def row_to_job(row: sqlite3.Row) -> dict[str, Any]:
    d = dict(row)
    d["video_meta"] = _loads(d.pop("video_meta_json", "{}"), {})
    d["cast_mappings"] = _loads(d.pop("cast_mappings_json", "[]"), [])
    d["options"] = _loads(d.pop("options_json", "{}"), {})
    d["scan_result"] = _loads(d.pop("scan_result_json", None), None)
    d["test_keep"] = _loads(d.pop("test_keep_json", "[]"), [])
    d["preview_history"] = _loads(d.pop("preview_history_json", "[]"), [])
    d["is_legacy"] = bool(d.get("is_legacy"))
    return d


def row_to_event(row: sqlite3.Row) -> dict[str, Any]:
    d = dict(row)
    d["payload"] = _loads(d.pop("payload_json", "{}"), {})
    return d


# ── Settings ────────────────────────────────────────────────────────────────

def get_all_settings() -> dict[str, Any]:
    with get_conn() as conn:
        rows = conn.execute("SELECT key, value_json FROM settings").fetchall()
    out = dict(DEFAULT_SETTINGS)
    for r in rows:
        out[r["key"]] = _loads(r["value_json"], DEFAULT_SETTINGS.get(r["key"]))
    return out


def set_settings(values: dict[str, Any]) -> dict[str, Any]:
    with get_conn() as conn:
        for k, v in values.items():
            conn.execute(
                "INSERT INTO settings(key, value_json) VALUES (?, ?) "
                "ON CONFLICT(key) DO UPDATE SET value_json=excluded.value_json",
                (k, json.dumps(v, ensure_ascii=False)),
            )
    return get_all_settings()


# ── Characters ──────────────────────────────────────────────────────────────

def list_characters() -> list[dict[str, Any]]:
    with get_conn() as conn:
        rows = conn.execute("SELECT * FROM characters ORDER BY created_at DESC").fetchall()
    return [row_to_character(r) for r in rows]


def get_character(char_id: str) -> dict[str, Any] | None:
    with get_conn() as conn:
        row = conn.execute("SELECT * FROM characters WHERE id=?", (char_id,)).fetchone()
    return row_to_character(row) if row else None


def find_character_by_hash(image_hash: str) -> dict[str, Any] | None:
    if not image_hash:
        return None
    with get_conn() as conn:
        row = conn.execute("SELECT * FROM characters WHERE image_hash=?", (image_hash,)).fetchone()
    return row_to_character(row) if row else None


def create_character(
    name: str,
    image_path: str,
    image_hash: str = "",
    description: str = "",
    tags: list[str] | None = None,
    default_scope: str = "full",
    char_id: str | None = None,
) -> dict[str, Any]:
    cid = char_id or new_id("char")
    ts = now_iso()
    with get_conn() as conn:
        conn.execute(
            "INSERT INTO characters(id, name, image_path, image_hash, description, tags_json, default_scope, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (cid, name, image_path, image_hash, description, json.dumps(tags or [], ensure_ascii=False), default_scope, ts),
        )
        row = conn.execute("SELECT * FROM characters WHERE id=?", (cid,)).fetchone()
    return row_to_character(row)


def update_character(char_id: str, fields: dict[str, Any]) -> dict[str, Any] | None:
    allowed = {"name", "description", "default_scope", "image_path", "image_hash"}
    sets: list[str] = []
    params: list[Any] = []
    for k, v in fields.items():
        if v is None:
            continue
        if k == "tags":
            sets.append("tags_json=?")
            params.append(json.dumps(v, ensure_ascii=False))
        elif k in allowed:
            sets.append(f"{k}=?")
            params.append(v)
    if not sets:
        return get_character(char_id)
    params.append(char_id)
    with get_conn() as conn:
        conn.execute(f"UPDATE characters SET {', '.join(sets)} WHERE id=?", params)
        row = conn.execute("SELECT * FROM characters WHERE id=?", (char_id,)).fetchone()
    return row_to_character(row) if row else None


def delete_character(char_id: str) -> bool:
    with get_conn() as conn:
        cur = conn.execute("DELETE FROM characters WHERE id=?", (char_id,))
    return cur.rowcount > 0


# ── Muse Accounts ───────────────────────────────────────────────────────────

def list_accounts() -> list[dict[str, Any]]:
    with get_conn() as conn:
        rows = conn.execute("SELECT * FROM muse_accounts ORDER BY is_default DESC, created_at ASC").fetchall()
    return [row_to_account(r) for r in rows]


def get_account(account_id: str) -> dict[str, Any] | None:
    with get_conn() as conn:
        row = conn.execute("SELECT * FROM muse_accounts WHERE id=?", (account_id,)).fetchone()
    return row_to_account(row) if row else None


def get_default_account() -> dict[str, Any] | None:
    with get_conn() as conn:
        row = conn.execute(
            "SELECT * FROM muse_accounts ORDER BY is_default DESC, created_at ASC LIMIT 1"
        ).fetchone()
    return row_to_account(row) if row else None


def create_account(
    name: str,
    profile_dir: str,
    base_url: str = DEFAULT_MUSE_URL,
    notes: str = "",
    is_default: bool = False,
    account_id: str | None = None,
) -> dict[str, Any]:
    aid = account_id or new_id("acc")
    ts = now_iso()
    with get_conn() as conn:
        existing_cnt = conn.execute("SELECT COUNT(*) FROM muse_accounts").fetchone()[0]
        flag = 1 if (is_default or existing_cnt == 0) else 0
        if flag:
            conn.execute("UPDATE muse_accounts SET is_default=0")
        conn.execute(
            "INSERT INTO muse_accounts(id, name, profile_dir, base_url, is_default, status, notes, created_at) "
            "VALUES (?, ?, ?, ?, ?, 'unknown', ?, ?)",
            (aid, name, profile_dir, base_url.rstrip("/"), flag, notes, ts),
        )
        row = conn.execute("SELECT * FROM muse_accounts WHERE id=?", (aid,)).fetchone()
    return row_to_account(row)


def update_account(account_id: str, fields: dict[str, Any]) -> dict[str, Any] | None:
    allowed = {"name", "base_url", "notes", "status", "last_login_check", "profile_dir"}
    sets: list[str] = []
    params: list[Any] = []
    with get_conn() as conn:
        if fields.get("is_default") is True:
            conn.execute("UPDATE muse_accounts SET is_default=0")
            sets.append("is_default=1")
        elif fields.get("is_default") is False:
            sets.append("is_default=0")
        for k, v in fields.items():
            if k in allowed and v is not None:
                sets.append(f"{k}=?")
                params.append(v.rstrip("/") if k == "base_url" else v)
        if sets:
            params.append(account_id)
            conn.execute(f"UPDATE muse_accounts SET {', '.join(sets)} WHERE id=?", params)
        row = conn.execute("SELECT * FROM muse_accounts WHERE id=?", (account_id,)).fetchone()
    return row_to_account(row) if row else None


def delete_account(account_id: str) -> bool:
    with get_conn() as conn:
        cur = conn.execute("DELETE FROM muse_accounts WHERE id=?", (account_id,))
        if cur.rowcount > 0:
            rem = conn.execute("SELECT id FROM muse_accounts ORDER BY is_default DESC, created_at ASC LIMIT 1").fetchone()
            if rem:
                has_def = conn.execute("SELECT COUNT(*) FROM muse_accounts WHERE is_default=1").fetchone()[0]
                if not has_def:
                    conn.execute("UPDATE muse_accounts SET is_default=1 WHERE id=?", (rem["id"],))
    return cur.rowcount > 0


# ── Jobs ────────────────────────────────────────────────────────────────────

_JOB_JSON_FIELDS = {
    "video_meta": "video_meta_json",
    "cast_mappings": "cast_mappings_json",
    "options": "options_json",
    "scan_result": "scan_result_json",
    "test_keep": "test_keep_json",
    "preview_history": "preview_history_json",
}

_JOB_SCALAR_FIELDS = {
    "title", "status", "mode", "queue_order", "source_type", "source_url",
    "source_video_path", "trimmed_video_path", "thumbnail_path", "muse_account_id",
    "agy_conversation_id", "muse_thread_url", "work_dir", "plan_json_path",
    "zip_path", "zip_size_bytes", "test_segment", "test_reason", "muse_prompt",
    "preview_ref_path", "preview_video_path", "swapped_video_path",
    "comparison_video_path", "qc_report_path", "pending_action_reason",
    "pending_action_stage", "pending_screenshot_path", "last_error", "is_legacy",
}


def next_queue_order() -> int:
    with get_conn() as conn:
        row = conn.execute("SELECT COALESCE(MAX(queue_order), 0) FROM jobs").fetchone()
    return int(row[0]) + 1


def create_job(fields: dict[str, Any], job_id: str | None = None) -> dict[str, Any]:
    jid = job_id or new_id("job")
    ts = now_iso()
    cols = ["id", "title", "status", "queue_order", "created_at", "updated_at"]
    vals: list[Any] = [
        jid,
        fields.get("title", "未命名任务"),
        fields.get("status", "DRAFT"),
        fields.get("queue_order", next_queue_order()),
        fields.get("created_at", ts),
        fields.get("updated_at", ts),
    ]
    for k, v in fields.items():
        if k in ("id", "title", "status", "queue_order", "created_at", "updated_at"):
            continue
        if k in _JOB_JSON_FIELDS:
            cols.append(_JOB_JSON_FIELDS[k])
            vals.append(None if v is None else json.dumps(v, ensure_ascii=False))
        elif k in _JOB_SCALAR_FIELDS:
            cols.append(k)
            vals.append(int(v) if k == "is_legacy" else v)
    placeholders = ",".join("?" for _ in cols)
    with get_conn() as conn:
        conn.execute(f"INSERT INTO jobs({','.join(cols)}) VALUES ({placeholders})", vals)
        row = conn.execute("SELECT * FROM jobs WHERE id=?", (jid,)).fetchone()
    return row_to_job(row)


def update_job(job_id: str, fields: dict[str, Any]) -> dict[str, Any] | None:
    sets: list[str] = []
    params: list[Any] = []
    for k, v in fields.items():
        if k in _JOB_JSON_FIELDS:
            sets.append(f"{_JOB_JSON_FIELDS[k]}=?")
            params.append(None if v is None else json.dumps(v, ensure_ascii=False))
        elif k in _JOB_SCALAR_FIELDS:
            sets.append(f"{k}=?")
            params.append(int(v) if k == "is_legacy" else v)
    if not sets:
        return get_job(job_id)
    sets.insert(0, "updated_at=?")
    params.insert(0, now_iso())
    params.append(job_id)
    with get_conn() as conn:
        conn.execute(f"UPDATE jobs SET {', '.join(sets)} WHERE id=?", params)
        row = conn.execute("SELECT * FROM jobs WHERE id=?", (job_id,)).fetchone()
    return row_to_job(row) if row else None


def get_job(job_id: str) -> dict[str, Any] | None:
    with get_conn() as conn:
        row = conn.execute("SELECT * FROM jobs WHERE id=?", (job_id,)).fetchone()
    return row_to_job(row) if row else None


def list_jobs(status: str | None = None) -> list[dict[str, Any]]:
    with get_conn() as conn:
        if status and status != "ALL":
            rows = conn.execute(
                "SELECT * FROM jobs WHERE status=? ORDER BY updated_at DESC",
                (status,),
            ).fetchall()
        else:
            rows = conn.execute(
                "SELECT * FROM jobs ORDER BY "
                "CASE status "
                "  WHEN 'NEEDS_USER_ACTION' THEN 0 "
                "  WHEN 'WAITING_CAST_PICK' THEN 1 "
                "  WHEN 'UPLOADING_MUSE' THEN 2 "
                "  WHEN 'PACKAGING' THEN 3 "
                "  WHEN 'SCANNING_CAST' THEN 4 "
                "  WHEN 'POST_PROCESSING' THEN 5 "
                "  WHEN 'IMPORTING' THEN 6 "
                "  WHEN 'QUEUED' THEN 7 "
                "  WHEN 'PACKAGED' THEN 8 "
                "  WHEN 'SENT_TO_MUSE' THEN 9 "
                "  WHEN 'WAITING_PREVIEW_APPROVAL' THEN 10 "
                "  ELSE 11 END ASC, updated_at DESC"
            ).fetchall()
    return [row_to_job(r) for r in rows]


def delete_job(job_id: str) -> bool:
    with get_conn() as conn:
        conn.execute("DELETE FROM job_events WHERE job_id=?", (job_id,))
        cur = conn.execute("DELETE FROM jobs WHERE id=?", (job_id,))
    return cur.rowcount > 0


# ── Events ──────────────────────────────────────────────────────────────────

def add_job_event(
    job_id: str,
    stage: str,
    message: str,
    level: str = "info",
    payload: dict[str, Any] | None = None,
) -> dict[str, Any]:
    ts = now_iso()
    with get_conn() as conn:
        cur = conn.execute(
            "INSERT INTO job_events(job_id, stage, level, message, payload_json, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            (job_id, stage, level, message, json.dumps(payload or {}, ensure_ascii=False), ts),
        )
        row = conn.execute("SELECT * FROM job_events WHERE id=?", (cur.lastrowid,)).fetchone()
    return row_to_event(row)


def list_job_events(job_id: str, limit: int = 300) -> list[dict[str, Any]]:
    with get_conn() as conn:
        rows = conn.execute(
            "SELECT * FROM job_events WHERE job_id=? ORDER BY id DESC LIMIT ?",
            (job_id, limit),
        ).fetchall()
    return [row_to_event(r) for r in reversed(rows)]
