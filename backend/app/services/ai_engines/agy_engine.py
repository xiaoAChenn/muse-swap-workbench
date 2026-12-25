from __future__ import annotations

import asyncio
import json
import re
import subprocess
import threading
import time
from pathlib import Path
from typing import Any

from ... import db
from ...config import WORKBENCH_ROOT, find_agy_bin
from ..events import bus
from ..ffmpeg_service import get_ffmpeg_mode
from .base import SCOPE_LABEL, extract_json_object

_EFFORT_ORDER = ("none", "low", "medium", "high", "xhigh", "max")
_EFFORT_LABELS = {
    "none": "关闭 (none)",
    "low": "低 (low)",
    "medium": "中 (medium)",
    "high": "高 (high)",
    "xhigh": "超高 (xhigh)",
    "max": "极限 (max)",
}
_EFFORT_SUFFIX_RE = re.compile(r"^(?P<family>.+)-(?P<effort>none|low|medium|high|xhigh|max)$", re.IGNORECASE)
_LABEL_EFFORT_RE = re.compile(r"^(?P<base>.+?)\s*\((?P<effort>None|Low|Medium|High|XHigh|Max)\)\s*$", re.IGNORECASE)

_AGY_MODELS_CACHE: dict[str, Any] | None = None
_AGY_MODELS_CACHE_KEY: str = ""
_AGY_MODELS_CACHE_TS: float = 0.0
_AGY_MODELS_CACHE_TTL_SEC = 120.0
_AGY_MODELS_LOCK = threading.Lock()


def _parse_agy_models_output(stdout_text: str) -> dict[str, Any]:
    raw_models: list[dict[str, Any]] = []
    families_by_id: dict[str, dict[str, Any]] = {}
    family_order: list[str] = []

    for raw_line in stdout_text.splitlines():
        line = raw_line.strip()
        if not line or line.lower().startswith("fetching"):
            continue
        if "\t" in line:
            model_id, label = [p.strip() for p in line.split("\t", 1)]
        else:
            parts = re.split(r"\s{2,}", line, maxsplit=1)
            model_id = parts[0].strip()
            label = parts[1].strip() if len(parts) > 1 else model_id
        if not model_id or " " in model_id:
            continue

        m_id = _EFFORT_SUFFIX_RE.match(model_id)
        m_lbl = _LABEL_EFFORT_RE.match(label)
        if m_id:
            family_id = m_id.group("family")
            effort = m_id.group("effort").lower()
            family_label = m_lbl.group("base").strip() if m_lbl else family_id
        else:
            family_id = model_id
            effort = None
            family_label = label

        raw_models.append(
            {
                "id": model_id,
                "label": label,
                "family_id": family_id,
                "family_label": family_label,
                "effort": effort,
            }
        )

        if family_id not in families_by_id:
            families_by_id[family_id] = {
                "id": family_id,
                "label": family_label,
                "efforts": [],
                "variants": {},
                "supports_effort": False,
            }
            family_order.append(family_id)

        fam = families_by_id[family_id]
        if effort:
            fam["supports_effort"] = True
            if effort not in fam["efforts"]:
                fam["efforts"].append(effort)
            fam["variants"][effort] = {"id": model_id, "label": label}
        else:
            fam["variants"]["default"] = {"id": model_id, "label": label}

    families: list[dict[str, Any]] = []
    for fid in family_order:
        fam = families_by_id[fid]
        fam["efforts"].sort(key=lambda x: _EFFORT_ORDER.index(x) if x in _EFFORT_ORDER else 99)
        families.append(fam)

    return {
        "models": raw_models,
        "families": families,
        "effort_labels": _EFFORT_LABELS,
    }


def list_agy_models(
    force_refresh: bool = False,
    allow_fetch: bool = True,
    agy_bin_override: str | None = None,
) -> dict[str, Any]:
    """Query `agy models` from local CLI with thread-safe in-memory caching."""
    global _AGY_MODELS_CACHE, _AGY_MODELS_CACHE_KEY, _AGY_MODELS_CACHE_TS
    agy_bin = find_agy_bin(agy_bin_override)
    now = time.monotonic()
    cache_key = agy_bin or ""
    if (
        not force_refresh
        and _AGY_MODELS_CACHE is not None
        and _AGY_MODELS_CACHE_KEY == cache_key
        and (now - _AGY_MODELS_CACHE_TS) < _AGY_MODELS_CACHE_TTL_SEC
    ):
        return _AGY_MODELS_CACHE
    if not allow_fetch:
        if _AGY_MODELS_CACHE is not None and _AGY_MODELS_CACHE_KEY == cache_key:
            return _AGY_MODELS_CACHE
        return {
            "ok": False,
            "error": "" if agy_bin else "未检测到本机 agy CLI",
            "agy_bin": agy_bin,
            "models": [],
            "families": [],
            "effort_labels": _EFFORT_LABELS,
        }

    with _AGY_MODELS_LOCK:
        now = time.monotonic()
        if (
            not force_refresh
            and _AGY_MODELS_CACHE is not None
            and _AGY_MODELS_CACHE_KEY == cache_key
            and (now - _AGY_MODELS_CACHE_TS) < _AGY_MODELS_CACHE_TTL_SEC
        ):
            return _AGY_MODELS_CACHE

        if not agy_bin:
            return {
                "ok": False,
                "error": "未检测到本机 agy CLI，可在设置中填入可执行路径或改用多模态 API 引擎",
                "agy_bin": None,
                "models": [],
                "families": [],
                "effort_labels": _EFFORT_LABELS,
            }

        try:
            proc = subprocess.run(
                [agy_bin, "models"],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=20,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
            if proc.returncode != 0:
                err = (proc.stderr or proc.stdout or f"exit {proc.returncode}").strip()
                return {
                    "ok": False,
                    "error": f"agy models 执行失败：{err[:300]}",
                    "agy_bin": agy_bin,
                    "models": [],
                    "families": [],
                    "effort_labels": _EFFORT_LABELS,
                }
            parsed = _parse_agy_models_output(proc.stdout or "")
            result = {"ok": True, "error": "", "agy_bin": agy_bin, **parsed}
            if parsed["models"]:
                _AGY_MODELS_CACHE = result
                _AGY_MODELS_CACHE_KEY = cache_key
                _AGY_MODELS_CACHE_TS = time.monotonic()
            return result
        except Exception as e:
            return {
                "ok": False,
                "error": f"拉取 agy 模型列表失败：{e}",
                "agy_bin": agy_bin,
                "models": [],
                "families": [],
                "effort_labels": _EFFORT_LABELS,
            }


def resolve_agy_model_and_effort(
    model: str | None,
    effort: str | None,
    catalog: dict[str, Any] | None = None,
) -> dict[str, Any]:
    req_model = (model or "").strip()
    req_effort = (effort or "").strip().lower()
    if req_effort not in _EFFORT_ORDER:
        req_effort = ""

    cat = catalog if catalog is not None else list_agy_models(force_refresh=False, allow_fetch=False)
    raw_models: list[dict[str, Any]] = cat.get("models") or []
    families: list[dict[str, Any]] = cat.get("families") or []
    by_id = {m["id"]: m for m in raw_models}
    by_family = {f["id"]: f for f in families}

    resolved_model: str | None = None
    resolved_effort: str | None = None
    display_label = "跟随 agy CLI 默认"
    family_id = ""
    warning = ""

    if not req_model:
        resolved_model = None
        resolved_effort = req_effort or None
        display_label = (
            f"跟随 agy CLI 默认（思考强度：{resolved_effort}）"
            if resolved_effort
            else "跟随 agy CLI 默认"
        )
    elif req_model in by_id:
        item = by_id[req_model]
        family_id = item["family_id"]
        fam = by_family.get(family_id)
        item_effort = item.get("effort")
        if fam and fam.get("supports_effort"):
            if req_effort and req_effort in fam["variants"]:
                chosen = fam["variants"][req_effort]
                resolved_model = chosen["id"]
                resolved_effort = req_effort
                display_label = chosen["label"]
            else:
                resolved_model = item["id"]
                resolved_effort = item_effort
                display_label = item["label"]
                if req_effort and item_effort and req_effort != item_effort:
                    warning = f"{fam['label']} 不支持 {req_effort}，已沿用 {item_effort}"
        else:
            resolved_model = item["id"]
            resolved_effort = None
            display_label = item["label"]
    elif req_model in by_family:
        fam = by_family[req_model]
        family_id = fam["id"]
        if fam.get("supports_effort"):
            if req_effort and req_effort in fam["variants"]:
                chosen_eff = req_effort
            elif "high" in fam["variants"]:
                chosen_eff = "high"
                if req_effort:
                    warning = f"{fam['label']} 不支持 {req_effort}，已自动回退到 high"
            else:
                chosen_eff = fam["efforts"][-1]
                if req_effort:
                    warning = f"{fam['label']} 不支持 {req_effort}，已自动回退到 {chosen_eff}"
            chosen = fam["variants"][chosen_eff]
            resolved_model = chosen["id"]
            resolved_effort = chosen_eff
            display_label = chosen["label"]
        else:
            chosen = fam["variants"].get("default") or {"id": fam["id"], "label": fam["label"]}
            resolved_model = chosen["id"]
            resolved_effort = None
            display_label = chosen["label"]
    else:
        resolved_model = req_model
        m_id = _EFFORT_SUFFIX_RE.match(req_model)
        if m_id:
            family_id = m_id.group("family")
            resolved_effort = req_effort or m_id.group("effort").lower()
        else:
            family_id = req_model
            resolved_effort = req_effort or None
        display_label = f"{req_model}（自定义）"
        if cat.get("ok") and raw_models:
            warning = f"「{req_model}」不在本机 agy models 返回列表中，请核对拼写"

    cli_args: list[str] = []
    if resolved_model:
        cli_args += ["--model", resolved_model]
    if resolved_effort:
        cli_args += ["--effort", resolved_effort]

    return {
        "requested_model": req_model,
        "requested_effort": req_effort,
        "family_id": family_id,
        "resolved_model": resolved_model,
        "resolved_effort": resolved_effort,
        "display_label": display_label,
        "cli_args": cli_args,
        "cli_preview": " ".join(["agy", *cli_args]) if cli_args else "agy（跟随 CLI 默认）",
        "warning": warning,
    }


def _extract_stream_summary(line: str) -> tuple[str | None, str | None, str]:
    raw = line.strip()
    if not raw:
        return None, None, "info"
    if not raw.startswith("{"):
        return None, raw[:400], "info"
    try:
        obj = json.loads(raw)
    except Exception:
        return None, raw[:400], "info"

    conv_id = (
        obj.get("conversation_id")
        or obj.get("conversationId")
        or (obj.get("metadata") or {}).get("conversation_id")
        or (obj.get("step_update") or {}).get("conversation_id")
        or (obj.get("result") or {}).get("conversation_id")
    )
    msg_type = str(obj.get("type") or obj.get("event") or "").lower()
    if msg_type == "init":
        actual_model = (obj.get("init") or {}).get("model")
        if actual_model:
            return conv_id, f"agy 会话已就绪，实际生效模型：{actual_model}", "info"
        return conv_id, None, "info"
    if msg_type == "step_update":
        su = obj.get("step_update") or {}
        if str(su.get("step_type") or "").lower() == "tool" and str(su.get("state") or "").upper() == "ACTIVE":
            tname = su.get("tool_name") or (su.get("tool_info") or {}).get("name") or "tool"
            params = (su.get("tool_info") or {}).get("parameters") or {}
            hint = ""
            if isinstance(params, dict):
                for pk in ("toolSummary", "CommandLine", "Path", "AbsolutePath", "TargetFile", "Query"):
                    pv = params.get(pk)
                    if isinstance(pv, str) and pv.strip():
                        hint = pv.strip().replace("\n", " ")[:120]
                        break
            return conv_id, f"调用工具 {tname}{' · ' + hint if hint else ''}", "info"
        return conv_id, None, "info"
    if msg_type in ("error", "failure"):
        err = obj.get("error") or obj.get("message") or raw
        return conv_id, f"[错误] {str(err)[:500]}", "error"
    if "tool" in msg_type:
        name = obj.get("tool_name") or obj.get("name") or (obj.get("tool") or {}).get("name") or "tool"
        summary = obj.get("summary") or obj.get("toolSummary") or ""
        return conv_id, f"调用工具 {name}{' · ' + summary if summary else ''}", "info"
    for key in ("text", "delta", "message", "content"):
        val = obj.get(key)
        if isinstance(val, str) and val.strip():
            return conv_id, val.strip()[:400], "info"
        if isinstance(val, dict) and isinstance(val.get("text"), str) and val["text"].strip():
            return conv_id, val["text"].strip()[:400], "info"
    res = obj.get("result")
    if isinstance(res, str) and res.strip():
        return conv_id, res.strip()[:400], "info"
    if isinstance(res, dict):
        for k in ("text", "response", "output", "summary"):
            if isinstance(res.get(k), str) and res[k].strip():
                return conv_id, res[k].strip()[:400], "info"
    return conv_id, None, "info"


async def _run_agy_prompt(
    job_id: str,
    stage: str,
    prompt_file: Path,
    add_dir: Path,
    conversation_id: str | None = None,
    model: str | None = None,
    effort: str | None = None,
    agy_bin_override: str | None = None,
) -> tuple[str | None, str]:
    agy_bin = find_agy_bin(agy_bin_override)
    if not agy_bin:
        raise RuntimeError("未检测到本机 agy CLI，请在“账号与设置”中指定路径或切换为多模态 API 引擎")

    cat = list_agy_models(force_refresh=False, agy_bin_override=agy_bin_override)
    resolved = resolve_agy_model_and_effort(model, effort, catalog=cat)
    eff_model = resolved["resolved_model"]
    eff_effort = resolved["resolved_effort"]

    short_prompt = f"严格读取并执行本地文件 {prompt_file.resolve()} 中的全部指令要求，完成后用简短中文回复结果路径。"
    cmd = [
        agy_bin,
        "-p",
        short_prompt,
        "--output-format",
        "stream-json",
        "--mode",
        "auto",
        "--dangerously-skip-permissions",
        "--add-dir",
        str(add_dir.resolve()),
    ]
    if conversation_id:
        cmd += ["--conversation", conversation_id]
    if eff_model:
        cmd += ["--model", eff_model]
    if eff_effort:
        cmd += ["--effort", eff_effort]

    await bus.emit(job_id, stage, f"启动 agy CLI（{resolved['display_label']} · {resolved['cli_preview']}）…")
    if resolved.get("warning"):
        await bus.emit(job_id, stage, f"模型参数提醒：{resolved['warning']}", level="warning")

    proc = await asyncio.create_subprocess_exec(
        *cmd,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
        cwd=str(WORKBENCH_ROOT),
    )

    found_conv_id = conversation_id
    tail_lines: list[str] = []

    assert proc.stdout is not None
    while True:
        raw_bytes = await proc.stdout.readline()
        if not raw_bytes:
            break
        line = raw_bytes.decode("utf-8", errors="replace").strip()
        if not line:
            continue
        cid, readable, level = _extract_stream_summary(line)
        if cid and not found_conv_id:
            found_conv_id = cid
            db.update_job(job_id, {"agy_conversation_id": cid})
        if readable:
            tail_lines.append(readable)
            if len(tail_lines) > 20:
                tail_lines.pop(0)
            await bus.emit(job_id, stage, readable, level=level)

    stderr_bytes = await proc.stderr.read() if proc.stderr else b""
    rc = await proc.wait()
    if rc != 0:
        err_text = stderr_bytes.decode("utf-8", errors="replace").strip() or "\n".join(tail_lines[-5:])
        raise RuntimeError(f"agy 执行失败（退出码 {rc}）：{err_text[:600]}")

    return found_conv_id, "\n".join(tail_lines[-6:])


async def agy_scan_cast(
    job: dict[str, Any],
    inspect_info: dict[str, Any],
    work_dir: Path,
    scan_out: Path,
    settings: dict[str, Any],
) -> tuple[dict[str, Any], str | None]:
    opts = job.get("options") or {}
    model = opts.get("agy_model") or settings.get("default_agy_model") or None
    effort = opts.get("agy_effort") or settings.get("default_agy_effort") or None
    agy_override = settings.get("agy_bin") or None
    sheets = inspect_info.get("sheets") or []
    meta = inspect_info.get("meta") or {}
    cuts = inspect_info.get("cuts") or []

    prompt = f"""# 视频人物识别任务（自动扫片）

工作台已用内置打包器完成视频抽帧与切点检测，请你直接查看以下文件并输出候选人物清单 JSON。不要打包 ZIP、不要修改原片、不要向用户提问。

## 已准备好的输入
- 原片元数据：`{json.dumps(meta, ensure_ascii=False)}`
- 切点列表：`{json.dumps(cuts, ensure_ascii=False)}`
- 预览网格图：{json.dumps(sheets, ensure_ascii=False)}
- 单帧目录：`{work_dir / 'inspect' / 'frames'}`（编号与 `frame_times` 对应）
- FFmpeg 当前模式：`{get_ffmpeg_mode()}`（仅在你额外需要补抽帧时使用）
- 必须写入的 UTF-8 JSON 结果路径：`{scan_out}`

## 输出格式（纯 JSON，不要包裹 Markdown 代码块）
{{
  "summary": "一句话概述视频内容与人物数量",
  "duration": {meta.get('duration', 0)},
  "has_douyin_outro": false,
  "douyin_outro_start_sec": null,
  "watermarks": ["发现的水印位置与内容；若无则留空数组"],
  "candidates": [
    {{
      "id": "1",
      "label": "简短人物标签（如红衣男子/长发女生）",
      "first_seen": "0.0s",
      "features": "衣着、发型、显著动作特征",
      "thumb_path": "可选，从 frames/ 复制一张最清晰 JPG 到 {(work_dir / 'candidates').as_posix()}/p_1.jpg 并填绝对路径"
    }}
  ]
}}
"""
    prompt_file = work_dir / "agy_scan_prompt.md"
    prompt_file.write_text(prompt, encoding="utf-8")
    if scan_out.exists():
        scan_out.unlink()

    conv_id, _ = await _run_agy_prompt(
        job["id"],
        "SCANNING_CAST",
        prompt_file,
        add_dir=work_dir.parent,
        conversation_id=None,
        model=model,
        effort=effort,
        agy_bin_override=agy_override,
    )
    if not scan_out.exists():
        raise RuntimeError(f"扫片完成但未找到结果文件：{scan_out}")
    data = extract_json_object(scan_out.read_text(encoding="utf-8"))
    return data, conv_id


async def agy_build_plan(
    job: dict[str, Any],
    inspect_info: dict[str, Any],
    resolved_mappings: list[dict[str, Any]],
    work_dir: Path,
    plan_out: Path,
    settings: dict[str, Any],
) -> tuple[dict[str, Any], str | None]:
    opts = job.get("options") or {}
    model = opts.get("agy_model") or settings.get("default_agy_model") or None
    effort = opts.get("agy_effort") or settings.get("default_agy_effort") or None
    agy_override = settings.get("agy_bin") or None
    remove_wm = bool(opts.get("remove_watermark", True))
    trim_outro = bool(opts.get("trim_douyin_outro", True))
    extra_notes = str(opts.get("extra_notes") or "").strip()
    meta = inspect_info.get("meta") or {}
    cuts = inspect_info.get("cuts") or []
    sheets = inspect_info.get("sheets") or []

    mapping_lines = []
    for idx, m in enumerate(resolved_mappings, 1):
        role_id = chr(ord("A") + idx - 1)
        mapping_lines.append(
            f"- 角色 `{role_id}`：原片对象「{m['source_desc']}」 → 角色名称：{m['character_name']}；"
            f"外貌特征：{m['character_desc'] or '严格按参考图'}；范围：{SCOPE_LABEL.get(m['scope'], m['scope'])}"
        )

    prompt = f"""# 视频分镜规划任务（生成 plan.json）

工作台会在你输出 `plan.json` 后，自动调用内置 Python 打包器完成切片、提示词渲染、SHA256 校验与 ZIP 打包。你**只需要查看预览图并写入合法的 `plan.json`**，不要自行打包 ZIP 或修改原片。

## 输入信息
- 原片元数据：`{json.dumps(meta, ensure_ascii=False)}`（总帧数 `{meta.get('frames', 0)}`，帧率 `{meta.get('fps', 30)}`）
- 检测到的场景切点：`{json.dumps(cuts, ensure_ascii=False)}`
- 预览网格图：`{json.dumps(sheets, ensure_ascii=False)}`
- 用户要求去水印：`{remove_wm}`
- 用户要求检测并裁去抖音片尾黑幕：`{trim_outro}`
- 用户补充要求：{extra_notes or '无'}

## 角色映射
{chr(10).join(mapping_lines)}

## 写入目标
- 请将纯 UTF-8 JSON 写入：`{plan_out}`

## JSON 结构要求
{{
  "language": "zh",
  "task": "一句话概括换角任务",
  "preserve": "必须保持不变的元素（运镜、动作、光影、未选中人物、原声等）",
  "watermark_note": "若开启去水印且画面存在水印，说明位置与擦除要求；否则留空",
  "trim_end_sec": null,
  "test": "G01",
  "reason": "选取该分段作为试片的理由",
  "segments": [
    {{
      "id": "G01",
      "keep": [0, {meta.get('frames', 100)}],
      "roles": ["A"],
      "direction": "该分段的具体动作、机位与替换指令（不含本机路径，控制精炼）"
    }}
  ]
}}

约束：
1. `segments` 的 `keep` 为 `[start_frame, end_frame]`，首段从 `0` 开始，末段止于总帧数 `{meta.get('frames', 100)}`，段与段连续不重叠。
2. 如单段超过 10 秒，尽量按切点拆成多段（每段 3–10 秒）。
3. 若发现片尾黑幕且开启裁切，`trim_end_sec` 填正片结束秒数（数值），否则填 `null`。
4. 严禁在文本中写入任何本机绝对路径。
"""
    prompt_file = work_dir / "agy_plan_prompt.md"
    prompt_file.write_text(prompt, encoding="utf-8")
    if plan_out.exists():
        plan_out.unlink()

    conv_id, _ = await _run_agy_prompt(
        job["id"],
        "PACKAGING",
        prompt_file,
        add_dir=work_dir.parent,
        conversation_id=job.get("agy_conversation_id"),
        model=model,
        effort=effort,
        agy_bin_override=agy_override,
    )
    if not plan_out.exists():
        raise RuntimeError(f"规划完成但未找到 plan.json：{plan_out}")
    data = extract_json_object(plan_out.read_text(encoding="utf-8"))
    return data, conv_id
