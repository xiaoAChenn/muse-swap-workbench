from __future__ import annotations

from typing import Any

MAX_SEGMENT_PROMPT_CHARS = 4000
TARGET_SEGMENT_PROMPT_CHARS = 1000

SCOPE_LABELS_ZH = {
    "full": "整人替换（脸部、发型、服装与配饰整体替换为参考角色）",
    "face": "仅换脸（保留原视频发型、服装、体型与配饰）",
    "makeup": "仅换妆（保留原人物五官结构与身份，仅迁移参考妆容）",
}

SCOPE_LABELS_EN = {
    "full": "Full recast (replace face, hair, outfit, and accessories with reference character)",
    "face": "Face swap only (keep original hair, clothes, build, and accessories)",
    "makeup": "Makeup edit only (keep original identity and bone structure, transfer makeup style)",
}


def default_muse_prompt(lang: str = "zh") -> str:
    if lang == "en":
        return (
            "Please extract the attached ZIP and read 00_START.txt, AGENTS.md, and timeline.json first. "
            "For each segment, use only the text inside its matching segments/*.txt file as the prompt, "
            "paired with the corresponding source clip and character reference image. "
            "Render only the designated test segment first for my approval. "
            "After I approve it, reuse the test segment and finish the remaining segments, checks, and final assembly within budget. "
            "Stop and report immediately if you hit any block or budget limit."
        )
    return (
        "请解压附件，先读 00_START.txt、AGENTS.md 和 timeline.json。"
        "每次仅用对应 segments 文件正文作生成提示词，原片段与角色图作为媒体输入。"
        "先只做指定试片给我确认。我通过后复用试片，在预算内完成余段、质检、返修及交付。"
        "遇到拦截或预算不足就停下，报告具体情况。"
    )


def render_start_txt(timeline: dict[str, Any]) -> str:
    lang = timeline.get("language", "zh")
    segs = timeline.get("segments", [])
    test_id = timeline.get("test", "")
    test_reason = timeline.get("reason", "")
    src = timeline.get("source", {})
    cast = timeline.get("cast", [])

    if lang == "en":
        lines = [
            "MUSE SWAP Handoff Package",
            "=========================",
            "",
            f"Source: {src.get('width', '?')}x{src.get('height', '?')} @ {src.get('fps', '?')} fps, {src.get('frames', '?')} frames ({src.get('duration', '?')}s)",
            f"Compressed: {'yes' if timeline.get('compressed') else 'no'}",
            f"Segments: {len(segs)} ({', '.join(s['id'] for s in segs)})",
            f"Test segment: {test_id} — {test_reason}",
            "",
            "Cast Mapping:",
        ]
        for c in cast:
            lines.append(f"- {c['role']}: {c['source_desc']} -> {c['image']} ({c['scope']})")
        lines += [
            "",
            "Execution Order:",
            f"1. Read AGENTS.md and timeline.json.",
            f"2. Render ONLY test segment {test_id} using segments/{test_id}.txt + source/{test_id}.mp4 + cast images.",
            "3. Wait for user confirmation before rendering the remaining segments.",
            "4. Reuse the approved test output, render remaining segments, inspect seams, and deliver the merged video.",
        ]
        return "\n".join(lines) + "\n"

    lines = [
        "MUSE SWAP 视频人物替换交接包",
        "============================",
        "",
        f"原片规格：{src.get('width', '?')}×{src.get('height', '?')} @ {src.get('fps', '?')} fps，共 {src.get('frames', '?')} 帧（{src.get('duration', '?')}s）",
        f"是否已压码率：{'是' if timeline.get('compressed') else '否'}",
        f"分段总数：{len(segs)} 段（{', '.join(s['id'] for s in segs)}）",
        f"建议试片：{test_id} — {test_reason}",
        "",
        "角色映射：",
    ]
    for c in cast:
        lines.append(f"- 角色 {c['role']}：{c['source_desc']} -> {c['image']}（范围：{SCOPE_LABELS_ZH.get(c['scope'], c['scope'])}）")
    lines += [
        "",
        "执行顺序：",
        "1. 先阅读 AGENTS.md 与 timeline.json 了解全片约束与绝对帧区间。",
        f"2. 先仅渲染试片 {test_id}：媒体输入为 source/{test_id}.mp4 与对应 cast/ 角色图，提示词仅粘贴 segments/{test_id}.txt 正文。",
        "3. 将试片交付用户确认，通过前不要批量生成其余分段。",
        "4. 用户通过后复用试片，依次完成剩余分段、边界接缝检查与最终合成交付；遇拦截或额度不足立即停下汇报。",
    ]
    return "\n".join(lines) + "\n"


def render_agents_md(lang: str = "zh") -> str:
    if lang == "en":
        return (
            "# Rendering Agent Guidelines\n\n"
            "1. Follow `timeline.json` strictly for segment IDs, frame ranges (`keep`), and cast bindings.\n"
            "2. Use ONLY the contents of `segments/<ID>.txt` as the generation prompt for that segment.\n"
            "3. Attach the matching `source/<ID>.mp4` clip and referenced `cast/*` images as media inputs.\n"
            "4. Preserve original motion, camera framing, lighting direction, background, unselected people, and audio unless explicitly instructed otherwise.\n"
            "5. Render the designated test segment FIRST and pause for user confirmation.\n"
            "6. Never invent missing details; if a segment fails, triggers moderation, or budget is insufficient, stop and report the exact segment ID and reason.\n"
            "7. When assembling the final video, keep original frame rate, dimensions, and audio track synchronized without adding borders or text overlays.\n"
        )
    return (
        "# 渲染端执行约定（AGENTS.md）\n\n"
        "1. 严格按 `timeline.json` 中的分段编号、`keep` 绝对帧区间和角色绑定执行。\n"
        "2. 生成每一段时，**仅使用** `segments/<ID>.txt` 的正文作为提示词，不要混入本文件内容或其他分段指令。\n"
        "3. 媒体输入使用对应 `source/<ID>.mp4` 与该段涉及的 `cast/*` 角色参考图。\n"
        "4. 除非分段提示词明确要求（例如去水印），否则保持原片动作、运镜、光影、背景、未选中人物及原声不变。\n"
        "5. **必须先只渲染指定试片**并暂停等待用户确认；确认通过后再复用试片并推进其余分段。\n"
        "6. 如遇内容拦截、生成异常或额度不足，立即停下并汇报具体分段编号与原因。\n"
        "7. 最终拼接须保持与原片一致的帧率、分辨率与音轨同步，不加黑边、边框或多余文字。\n"
    )


def render_segment_prompt(
    seg: dict[str, Any],
    plan: dict[str, Any],
    cast_by_role: dict[str, dict[str, Any]],
) -> str:
    lang = plan.get("language", "zh")
    scope_labels = SCOPE_LABELS_EN if lang == "en" else SCOPE_LABELS_ZH
    roles = seg.get("roles") or []
    preserve = (plan.get("preserve") or "").strip()
    watermark_note = (plan.get("watermark_note") or "").strip()
    direction = (seg.get("direction") or "").strip()
    task = (plan.get("task") or "").strip()
    keep = seg.get("keep") or [0, 0]

    parts: list[str] = []
    if lang == "en":
        if task:
            parts.append(f"Task: {task}")
        parts.append(f"Segment {seg['id']} (source frames {keep[0]}-{keep[1]}).")
        if roles:
            r_lines = []
            for r in roles:
                c = cast_by_role.get(r)
                if not c:
                    continue
                desc = c.get("appearance") or "strictly match the attached reference image"
                r_lines.append(
                    f"- Role {r}: replace [{c['source_desc']}] with the character in {c['image']} "
                    f"({desc}). Scope: {scope_labels.get(c['scope'], c['scope'])}."
                )
            if r_lines:
                parts.append("Character mapping:\n" + "\n".join(r_lines))
        if direction:
            parts.append(f"Shot instructions: {direction}")
        if watermark_note:
            parts.append(f"Watermark removal: {watermark_note}")
        if preserve:
            parts.append(f"Preserve: {preserve}")
        parts.append("Keep original timing, camera motion, background, and unselected subjects consistent.")
    else:
        if task:
            parts.append(f"任务：{task}")
        parts.append(f"当前分段：{seg['id']}（原片帧区间 {keep[0]}–{keep[1]}）。")
        if roles:
            r_lines = []
            for r in roles:
                c = cast_by_role.get(r)
                if not c:
                    continue
                desc = c.get("appearance") or "严格按参考图外貌与特征"
                r_lines.append(
                    f"- 角色 {r}：将原片「{c['source_desc']}」替换为参考图 {c['image']}（{desc}）。"
                    f"替换范围：{scope_labels.get(c['scope'], c['scope'])}。"
                )
            if r_lines:
                parts.append("角色映射：\n" + "\n".join(r_lines))
        if direction:
            parts.append(f"本段画面要求：{direction}")
        if watermark_note:
            parts.append(f"去水印要求：{watermark_note}")
        if preserve:
            parts.append(f"保持不变：{preserve}")
        parts.append("保持与原片一致的动作节奏、镜头运动、光影方向与未选中人物，不新增多余字幕或水印。")

    text = "\n\n".join(p for p in parts if p).strip()
    if len(text) > MAX_SEGMENT_PROMPT_CHARS:
        text = text[: MAX_SEGMENT_PROMPT_CHARS - 20].rstrip() + "…"
    return text
