from __future__ import annotations

import json
from typing import Any

import httpx

from .base import SCOPE_LABEL, extract_json_object, image_to_base64, image_to_data_url

DEFAULT_OPENAI_BASE_URL = "https://api.openai.com/v1"
DEFAULT_GEMINI_BASE_URL = "https://generativelanguage.googleapis.com/v1beta"


def _normalize_openai_endpoint(base_url: str) -> str:
    base = (base_url or DEFAULT_OPENAI_BASE_URL).strip().rstrip("/")
    if base.endswith("/chat/completions"):
        return base
    return f"{base}/chat/completions"


def _normalize_gemini_endpoint(base_url: str, model: str) -> str:
    base = (base_url or DEFAULT_GEMINI_BASE_URL).strip().rstrip("/")
    mdl = (model or "gemini-2.5-flash").strip()
    if mdl.startswith("models/"):
        mdl = mdl[len("models/") :]
    return f"{base}/models/{mdl}:generateContent"


def build_openai_payload(
    prompt: str,
    image_paths: list[str],
    model: str,
    max_tokens: int = 2048,
) -> dict[str, Any]:
    content: list[dict[str, Any]] = [{"type": "text", "text": prompt}]
    for img in image_paths[:4]:
        content.append({"type": "image_url", "image_url": {"url": image_to_data_url(img)}})
    return {
        "model": model or "gpt-4o-mini",
        "messages": [
            {
                "role": "system",
                "content": "You are a precise video analysis assistant. Return ONLY valid UTF-8 JSON without markdown fences.",
            },
            {"role": "user", "content": content},
        ],
        "temperature": 0.2,
        "max_tokens": max_tokens,
    }


def build_gemini_payload(prompt: str, image_paths: list[str]) -> dict[str, Any]:
    parts: list[dict[str, Any]] = [{"text": prompt}]
    for img in image_paths[:4]:
        mime, b64 = image_to_base64(img)
        parts.append({"inline_data": {"mime_type": mime, "data": b64}})
    return {
        "contents": [{"parts": parts}],
        "generationConfig": {
            "temperature": 0.2,
            "responseMimeType": "application/json",
        },
    }


def extract_openai_text(data: dict[str, Any]) -> str:
    choices = data.get("choices") or []
    if not choices:
        raise ValueError(f"API 返回缺少 choices：{json.dumps(data, ensure_ascii=False)[:300]}")
    msg = choices[0].get("message") or {}
    content = msg.get("content")
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return "\n".join(str(p.get("text") or "") for p in content if isinstance(p, dict))
    return str(content or "")


def extract_gemini_text(data: dict[str, Any]) -> str:
    cands = data.get("candidates") or []
    if not cands:
        raise ValueError(f"Gemini 返回缺少 candidates：{json.dumps(data, ensure_ascii=False)[:300]}")
    parts = ((cands[0].get("content") or {}).get("parts")) or []
    return "\n".join(str(p.get("text") or "") for p in parts if isinstance(p, dict))


async def call_multimodal_json(
    provider: str,
    base_url: str,
    api_key: str,
    model: str,
    prompt: str,
    image_paths: list[str],
    timeout_sec: float = 90.0,
) -> dict[str, Any]:
    key = (api_key or "").strip()
    if not key:
        raise RuntimeError("未配置多模态 API Key，请在“账号与设置”中填写后再试")

    prov = (provider or "openai_compat").strip().lower()
    async with httpx.AsyncClient(timeout=timeout_sec) as client:
        if prov == "gemini":
            url = _normalize_gemini_endpoint(base_url, model)
            payload = build_gemini_payload(prompt, image_paths)
            resp = await client.post(url, params={"key": key}, json=payload)
            if resp.status_code >= 400:
                raise RuntimeError(f"Gemini API 请求失败（HTTP {resp.status_code}）：{resp.text[:400]}")
            raw_text = extract_gemini_text(resp.json())
        else:
            url = _normalize_openai_endpoint(base_url)
            payload = build_openai_payload(prompt, image_paths, model)
            resp = await client.post(
                url,
                headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"},
                json=payload,
            )
            if resp.status_code >= 400:
                raise RuntimeError(f"API 请求失败（HTTP {resp.status_code}）：{resp.text[:400]}")
            raw_text = extract_openai_text(resp.json())

    return extract_json_object(raw_text)


async def test_api_connection(provider: str, base_url: str, api_key: str, model: str) -> dict[str, Any]:
    data = await call_multimodal_json(
        provider=provider,
        base_url=base_url,
        api_key=api_key,
        model=model,
        prompt='请只返回 JSON：{"ok": true, "message": "connected"}',
        image_paths=[],
        timeout_sec=30.0,
    )
    return {"ok": True, "provider": provider, "model": model, "reply": data}


async def api_scan_cast(
    inspect_info: dict[str, Any],
    settings: dict[str, Any],
) -> dict[str, Any]:
    meta = inspect_info.get("meta") or {}
    frame_times = inspect_info.get("frame_times") or []
    images = list(inspect_info.get("sheets") or []) or list(inspect_info.get("frames") or [])[:4]
    prompt = f"""请根据提供的视频网格预览图（每格左上角标有帧序号与时间秒数）识别所有主要出镜人物、水印及片尾黑幕。

原片元数据：{json.dumps(meta, ensure_ascii=False)}
采样时间点：{json.dumps(frame_times, ensure_ascii=False)}

请严格返回以下 JSON（不要附加 Markdown 代码块）：
{{
  "summary": "一句话概述视频内容与人物数量",
  "duration": {meta.get('duration', 0)},
  "has_douyin_outro": false,
  "douyin_outro_start_sec": null,
  "watermarks": ["描述水印位置与内容；若无则为空数组"],
  "candidates": [
    {{
      "id": "1",
      "label": "人物简短标签",
      "first_seen": "0.0s",
      "features": "衣着、发型、显著动作特征"
    }}
  ]
}}
"""
    return await call_multimodal_json(
        provider=str(settings.get("api_provider") or "openai_compat"),
        base_url=str(settings.get("api_base_url") or ""),
        api_key=str(settings.get("api_key") or ""),
        model=str(settings.get("api_model") or "gpt-4o-mini"),
        prompt=prompt,
        image_paths=images[:4],
    )


async def api_build_plan(
    job: dict[str, Any],
    inspect_info: dict[str, Any],
    resolved_mappings: list[dict[str, Any]],
    settings: dict[str, Any],
) -> dict[str, Any]:
    meta = inspect_info.get("meta") or {}
    cuts = inspect_info.get("cuts") or []
    opts = job.get("options") or {}
    remove_wm = bool(opts.get("remove_watermark", True))
    trim_outro = bool(opts.get("trim_douyin_outro", True))
    extra_notes = str(opts.get("extra_notes") or "").strip()
    total_frames = int(meta.get("frames") or 1)
    images = list(inspect_info.get("sheets") or []) or list(inspect_info.get("frames") or [])[:4]

    mapping_lines = []
    for idx, m in enumerate(resolved_mappings, 1):
        role_id = chr(ord("A") + idx - 1)
        mapping_lines.append(
            f"- 角色 {role_id}：原片对象「{m['source_desc']}」 → {m['character_name']}；"
            f"特征：{m['character_desc'] or '严格按参考图'}；范围：{SCOPE_LABEL.get(m['scope'], m['scope'])}"
        )

    prompt = f"""请根据视频网格预览图、元数据和切点信息，生成用于 AI 视频人物替换的分镜规划 JSON。

原片元数据：{json.dumps(meta, ensure_ascii=False)}（总帧数 {total_frames}）
检测到的切点：{json.dumps(cuts, ensure_ascii=False)}
去水印要求：{"开启（如画面有水印必须在 watermark_note 中写明擦除位置与周围背景补全要求）" if remove_wm else "未开启"}
检测片尾黑幕裁切：{"开启（如结尾有黑幕片尾请在 trim_end_sec 填写正片结束秒数）" if trim_outro else "未开启"}
用户补充要求：{extra_notes or "无"}

已确认角色映射：
{chr(10).join(mapping_lines)}

请严格返回如下 JSON（不要附加 Markdown 代码块）：
{{
  "language": "zh",
  "task": "一句话概括任务",
  "preserve": "保持不变的元素（运镜、动作、光影、未选中人物、原声等）",
  "watermark_note": "",
  "trim_end_sec": null,
  "test": "G01",
  "reason": "推荐试片的理由",
  "segments": [
    {{
      "id": "G01",
      "keep": [0, {total_frames}],
      "roles": ["A"],
      "direction": "该分段的动作、机位与人物替换要点（不要包含任何本机路径）"
    }}
  ]
}}
要求：segments 的 keep 区间连续覆盖 0 到 {total_frames}；长视频尽量按切点拆成 3–10 秒一段。
"""
    return await call_multimodal_json(
        provider=str(settings.get("api_provider") or "openai_compat"),
        base_url=str(settings.get("api_base_url") or ""),
        api_key=str(settings.get("api_key") or ""),
        model=str(settings.get("api_model") or "gpt-4o-mini"),
        prompt=prompt,
        image_paths=images[:4],
    )
