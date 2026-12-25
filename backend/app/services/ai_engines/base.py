from __future__ import annotations

import base64
import json
import re
from pathlib import Path
from typing import Any

SCOPE_LABEL = {
    "full": "整人换角（连同脸、发型、服装与鞋配一并替换）",
    "face": "仅换脸（保留原发型、服装、体态与配饰）",
    "makeup": "仅换妆（保留原身份与五官结构，只迁移妆效）",
}

_JSON_BLOCK_RE = re.compile(r"```(?:json)?\s*([\s\S]*?)```", re.IGNORECASE)


def mask_secret(value: str | None) -> str:
    s = (value or "").strip()
    if not s:
        return ""
    if len(s) <= 8:
        return "****"
    return f"{s[:4]}****{s[-4:]}"


def is_masked_secret(value: str | None) -> bool:
    s = (value or "").strip()
    return s == "****" or bool(re.match(r"^.{1,6}\*{4}.{1,6}$", s))


def extract_json_object(text: str) -> dict[str, Any]:
    """Extract the first valid JSON object from raw LLM text or fenced code blocks."""
    raw = (text or "").strip()
    if not raw:
        raise ValueError("模型返回内容为空，无法解析 JSON")
    try:
        obj = json.loads(raw)
        if isinstance(obj, dict):
            return obj
    except Exception:
        pass

    for m in _JSON_BLOCK_RE.finditer(raw):
        block = m.group(1).strip()
        try:
            obj = json.loads(block)
            if isinstance(obj, dict):
                return obj
        except Exception:
            continue

    start = raw.find("{")
    end = raw.rfind("}")
    if start != -1 and end > start:
        snippet = raw[start : end + 1]
        try:
            obj = json.loads(snippet)
            if isinstance(obj, dict):
                return obj
        except Exception as e:
            raise ValueError(f"JSON 解析失败：{e}") from e

    raise ValueError("未在模型返回中找到合法 JSON 对象")


def image_to_base64(path: str | Path) -> tuple[str, str]:
    p = Path(path).resolve()
    ext = p.suffix.lower()
    mime = {
        ".jpg": "image/jpeg",
        ".jpeg": "image/jpeg",
        ".png": "image/png",
        ".webp": "image/webp",
    }.get(ext, "image/jpeg")
    b64 = base64.b64encode(p.read_bytes()).decode("ascii")
    return mime, b64


def image_to_data_url(path: str | Path) -> str:
    mime, b64 = image_to_base64(path)
    return f"data:{mime};base64,{b64}"


def pick_candidate_thumb(inspect_info: dict[str, Any], first_seen_sec: float | None, work_dir: Path, cand_id: str) -> str:
    """Copy the closest extracted frame as candidate thumbnail so scan results always have real previews."""
    frames = inspect_info.get("frames") or []
    times = inspect_info.get("frame_times") or []
    if not frames:
        return ""
    idx = 0
    if first_seen_sec is not None and times:
        idx = min(range(len(times)), key=lambda i: abs(float(times[i]) - first_seen_sec))
    src = Path(frames[min(idx, len(frames) - 1)])
    if not src.is_file():
        return ""
    out_dir = work_dir / "candidates"
    out_dir.mkdir(parents=True, exist_ok=True)
    safe_id = re.sub(r"[^A-Za-z0-9_-]", "_", str(cand_id)) or "1"
    dest = out_dir / f"p_{safe_id}.jpg"
    dest.write_bytes(src.read_bytes())
    return str(dest.resolve())


def parse_first_seen_seconds(val: Any) -> float:
    if isinstance(val, (int, float)):
        return max(0.0, float(val))
    s = str(val or "").strip()
    m = re.search(r"([0-9]+(?:\.[0-9]+)?)", s)
    return float(m.group(1)) if m else 0.0
