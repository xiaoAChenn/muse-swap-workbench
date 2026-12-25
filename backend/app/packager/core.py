from __future__ import annotations

import hashlib
import json
import math
import re
import shutil
import zipfile
from pathlib import Path
from typing import Any

from PIL import Image, ImageDraw

from ..config import MAX_ZIP_BYTES
from ..services.ffmpeg_service import probe_video_sync, run_ffmpeg_sync
from .templates import render_agents_md, render_segment_prompt, render_start_txt


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _detect_scene_cuts_sync(video_path: Path, threshold: float = 0.35, duration: float = 0.0, fps: float = 30.0) -> list[dict[str, Any]]:
    """Detect approximate scene cuts using ffmpeg showinfo filter without relying on external tools."""
    from ..services.ffmpeg_service import _exec_media_tool

    proc = _exec_media_tool(
        "ffmpeg",
        [
            "-nostdin",
            "-hide_banner",
            "-i",
            str(video_path),
            "-vf",
            f"select='gt(scene,{threshold})',showinfo",
            "-an",
            "-f",
            "null",
            "-",
        ],
    )
    cuts: list[dict[str, Any]] = []
    if proc.returncode != 0 and not proc.stderr:
        return cuts
    pts_re = re.compile(r"pts_time:\s*([0-9]+(?:\.[0-9]+)?)")
    for line in (proc.stderr or "").splitlines():
        if "showinfo" not in line or "pts_time:" not in line:
            continue
        m = pts_re.search(line)
        if not m:
            continue
        t = float(m.group(1))
        if duration > 0 and t >= duration - 0.1:
            continue
        if cuts and abs(t - cuts[-1]["time_sec"]) < 0.25:
            continue
        cuts.append({"time_sec": round(t, 3), "frame": int(round(t * fps))})
    return cuts


def _make_contact_sheets(
    frames_dir: Path,
    out_dir: Path,
    frame_times: list[float],
    cols: int = 3,
    rows: int = 2,
    tile_w: int = 420,
    tile_h: int = 236,
) -> list[str]:
    """Assemble extracted JPG frames into timestamp-labeled contact sheets for VLM inspection."""
    frame_files = sorted(frames_dir.glob("frame_*.jpg"))
    if not frame_files:
        return []
    per_sheet = cols * rows
    sheets: list[str] = []
    for s_idx in range(0, len(frame_files), per_sheet):
        chunk = frame_files[s_idx : s_idx + per_sheet]
        canvas = Image.new("RGB", (cols * tile_w, rows * tile_h), (18, 18, 22))
        draw = ImageDraw.Draw(canvas)
        for i, fp in enumerate(chunk):
            r = i // cols
            c = i % cols
            x0, y0 = c * tile_w, r * tile_h
            with Image.open(fp) as im:
                im = im.convert("RGB")
                im.thumbnail((tile_w - 8, tile_h - 8), Image.Resampling.LANCZOS)
                px = x0 + (tile_w - im.width) // 2
                py = y0 + (tile_h - im.height) // 2
                canvas.paste(im, (px, py))
            t_idx = s_idx + i
            ts = frame_times[t_idx] if t_idx < len(frame_times) else 0.0
            label = f"#{t_idx + 1}  {ts:.2f}s"
            draw.rectangle([x0 + 6, y0 + 6, x0 + 118, y0 + 28], fill=(0, 0, 0))
            draw.text((x0 + 12, y0 + 11), label, fill=(255, 255, 255))
        sheet_path = out_dir / f"sheet_{len(sheets) + 1:02d}.jpg"
        canvas.save(sheet_path, format="JPEG", quality=84, optimize=True)
        sheets.append(str(sheet_path.resolve()))
    return sheets


def inspect_video(
    video_path: str | Path,
    work_dir: str | Path,
    max_frames: int = 12,
    scene_threshold: float = 0.35,
) -> dict[str, Any]:
    """Probe metadata, detect scene cuts, sample preview frames, and render contact sheets."""
    src = Path(video_path).resolve()
    wdir = Path(work_dir).resolve()
    insp_dir = wdir / "inspect"
    frames_dir = insp_dir / "frames"
    if frames_dir.exists():
        shutil.rmtree(frames_dir, ignore_errors=True)
    frames_dir.mkdir(parents=True, exist_ok=True)

    meta = probe_video_sync(src)
    duration = float(meta.get("duration") or 0.0)
    fps = float(meta.get("fps") or 30.0)

    cuts = _detect_scene_cuts_sync(src, threshold=scene_threshold, duration=duration, fps=fps)

    # Sample evenly across the clip (always including start and near-end)
    count = max(1, min(max_frames, max(4, int(math.ceil(duration / 2.5)))))
    if duration <= 0.5:
        frame_times = [0.0]
    elif count == 1:
        frame_times = [round(duration * 0.5, 3)]
    else:
        step = max(0.05, (duration - 0.15) / (count - 1))
        frame_times = [round(min(duration - 0.05, i * step), 3) for i in range(count)]

    frame_paths: list[str] = []
    for idx, ts in enumerate(frame_times, 1):
        out_jpg = frames_dir / f"frame_{idx:03d}.jpg"
        run_ffmpeg_sync(
            [
                "-ss",
                f"{max(0.0, ts):.3f}",
                "-i",
                str(src),
                "-frames:v",
                "1",
                "-vf",
                "scale='min(960,iw)':-2",
                "-q:v",
                "4",
                str(out_jpg),
            ]
        )
        if out_jpg.exists():
            frame_paths.append(str(out_jpg.resolve()))

    sheets = _make_contact_sheets(frames_dir, insp_dir, frame_times)

    (insp_dir / "meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
    cuts_lines = [f"{c['frame']}  {c['time_sec']:.3f}s" for c in cuts]
    (insp_dir / "cuts.txt").write_text("\n".join(cuts_lines) + ("\n" if cuts_lines else ""), encoding="utf-8")

    result = {
        "source_path": str(src),
        "inspect_dir": str(insp_dir),
        "meta": meta,
        "cuts": cuts,
        "frame_times": frame_times,
        "frames": frame_paths,
        "sheets": sheets,
    }
    (insp_dir / "summary.json").write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    return result


def normalize_cfr_and_trim(
    video_path: str | Path,
    out_mp4: str | Path,
    trim_end_sec: float | None = None,
) -> Path:
    """Create a CFR copy (optionally trimmed at tail) without modifying the source file."""
    src = Path(video_path).resolve()
    out = Path(out_mp4).resolve()
    out.parent.mkdir(parents=True, exist_ok=True)
    meta = probe_video_sync(src)
    fps_val = meta.get("fps_ratio") if meta.get("cfr") else str(round(float(meta.get("fps") or 30.0), 3))

    args = ["-i", str(src)]
    if trim_end_sec is not None and trim_end_sec > 0.2:
        args += ["-t", f"{trim_end_sec:.3f}"]
    args += [
        "-vf",
        f"fps={fps_val}",
        "-c:v",
        "libx264",
        "-crf",
        "18",
        "-preset",
        "fast",
        "-pix_fmt",
        "yuv420p",
    ]
    if meta.get("audio"):
        args += ["-c:a", "aac", "-b:a", "128k"]
    else:
        args += ["-an"]
    args += ["-movflags", "+faststart", str(out)]
    run_ffmpeg_sync(args)
    return out


def _auto_build_default_segments(meta: dict[str, Any], cuts: list[dict[str, Any]] | None, roles: list[str]) -> list[dict[str, Any]]:
    total_frames = max(1, int(meta.get("frames") or 1))
    fps = float(meta.get("fps") or 30.0)
    max_seg_frames = max(int(round(fps * 10)), 120)

    boundaries = [0]
    for c in cuts or []:
        f = int(c.get("frame", 0))
        if f - boundaries[-1] >= max(int(fps * 2), 30) and total_frames - f >= max(int(fps * 1.5), 24):
            boundaries.append(f)
    boundaries.append(total_frames)

    # Split overly long segments
    final_ranges: list[tuple[int, int]] = []
    for start, end in zip(boundaries[:-1], boundaries[1:]):
        cur = start
        while end - cur > max_seg_frames:
            final_ranges.append((cur, cur + max_seg_frames))
            cur += max_seg_frames
        if end > cur:
            final_ranges.append((cur, end))

    segments: list[dict[str, Any]] = []
    for i, (s, e) in enumerate(final_ranges, 1):
        sid = f"G{i:02d}"
        segments.append(
            {
                "id": sid,
                "keep": [s, e],
                "roles": list(roles),
                "direction": "保持原镜头动作与运镜，按角色映射自然替换目标人物，边缘与光影贴合原画面。",
            }
        )
    return segments


def validate_plan(plan: dict[str, Any], meta: dict[str, Any]) -> dict[str, Any]:
    """Validate and normalize a segment plan against source video metadata."""
    total_frames = max(1, int(meta.get("frames") or 1))
    cast = plan.get("cast") or []
    if not cast:
        raise ValueError("plan.json 缺少 cast 角色映射")
    valid_roles = {c["role"] for c in cast if c.get("role")}
    if not valid_roles:
        raise ValueError("plan.json cast 项缺少 role 字段")

    raw_segs = plan.get("segments") or []
    if not raw_segs:
        raw_segs = _auto_build_default_segments(meta, plan.get("cuts"), sorted(valid_roles))

    norm_segs: list[dict[str, Any]] = []
    prev_end = 0
    for idx, seg in enumerate(raw_segs, 1):
        sid = str(seg.get("id") or f"G{idx:02d}").strip()
        if not re.match(r"^[A-Za-z0-9_-]{1,24}$", sid):
            sid = f"G{idx:02d}"
        keep = seg.get("keep") or [prev_end, total_frames]
        if not isinstance(keep, list) or len(keep) != 2:
            raise ValueError(f"分段 {sid} 的 keep 必须是 [start_frame, end_frame]")
        s = max(0, min(total_frames - 1, int(keep[0])))
        e = max(s + 1, min(total_frames, int(keep[1])))
        if idx == 1 and s > 0:
            s = 0
        if idx == len(raw_segs) and e < total_frames:
            e = total_frames
        if s > prev_end:
            s = prev_end
        if s < prev_end:
            s = prev_end
        if e <= s:
            continue
        prev_end = e
        roles = [r for r in (seg.get("roles") or sorted(valid_roles)) if r in valid_roles]
        if not roles:
            roles = sorted(valid_roles)
        norm_segs.append(
            {
                "id": sid,
                "keep": [s, e],
                "roles": roles,
                "direction": str(seg.get("direction") or "").strip(),
            }
        )

    if not norm_segs:
        raise ValueError("plan.json 未产生有效分段")

    # Guarantee tail coverage
    if norm_segs[-1]["keep"][1] < total_frames:
        norm_segs[-1]["keep"][1] = total_frames

    seg_ids = [s["id"] for s in norm_segs]
    test_id = str(plan.get("test") or "").strip()
    if test_id not in seg_ids:
        test_id = seg_ids[0]
    test_reason = str(plan.get("reason") or "默认选取首个代表性分段验证替换效果与边缘融合。").strip()

    normalized = {
        "schema_version": 1,
        "language": "en" if str(plan.get("language") or "zh").lower().startswith("en") else "zh",
        "task": str(plan.get("task") or "将原视频中的目标人物替换为指定参考角色。").strip(),
        "preserve": str(plan.get("preserve") or "保留原片运镜、动作节奏、未选中人物、光影方向与原声。").strip(),
        "watermark_note": str(plan.get("watermark_note") or "").strip(),
        "test": test_id,
        "reason": test_reason,
        "cast": cast,
        "segments": norm_segs,
    }
    return normalized


def _extract_clip_with_bitrate(
    video_path: Path,
    start_frame: int,
    end_frame: int,
    fps: float,
    out_mp4: Path,
    crf: int,
    max_width: int | None = None,
    has_audio: bool = True,
) -> None:
    if fps <= 0:
        fps = 30.0
    start_sec = max(0.0, start_frame / fps)
    dur_sec = max(0.2, (end_frame - start_frame) / fps)
    args = [
        "-ss",
        f"{start_sec:.6f}",
        "-i",
        str(video_path),
        "-t",
        f"{dur_sec:.6f}",
    ]
    if max_width:
        args += ["-vf", f"scale='min({max_width},iw)':-2"]
    args += [
        "-c:v",
        "libx264",
        "-crf",
        str(crf),
        "-preset",
        "fast",
        "-pix_fmt",
        "yuv420p",
    ]
    if has_audio:
        args += ["-c:a", "aac", "-b:a", "96k" if crf >= 26 else "128k"]
    else:
        args += ["-an"]
    args += ["-movflags", "+faststart", str(out_mp4)]
    run_ffmpeg_sync(args)


def build_handoff_zip(
    plan: dict[str, Any],
    source_video: str | Path,
    cast_images: dict[str, str | Path],
    output_zip: str | Path,
    work_dir: str | Path,
) -> dict[str, Any]:
    """Validate plan, slice clips, render prompts, verify checksums & 25MB limit, and write ZIP."""
    src = Path(source_video).resolve()
    out_zip = Path(output_zip).resolve()
    wdir = Path(work_dir).resolve()
    out_zip.parent.mkdir(parents=True, exist_ok=True)
    wdir.mkdir(parents=True, exist_ok=True)

    meta = probe_video_sync(src)
    norm_plan = validate_plan(plan, meta)
    fps = float(meta.get("fps") or 30.0)
    has_audio = bool(meta.get("audio"))
    lang = norm_plan["language"]

    # Normalize cast paths inside ZIP (no local absolute paths leaked!)
    cast_entries: list[dict[str, Any]] = []
    cast_files: dict[str, Path] = {}
    for c in norm_plan["cast"]:
        role = c["role"]
        img_src = Path(cast_images[role]).resolve()
        if not img_src.is_file():
            raise FileNotFoundError(f"角色 {role} 参考图不存在：{img_src}")
        ext = img_src.suffix.lower() if img_src.suffix.lower() in (".jpg", ".jpeg", ".png", ".webp") else ".jpg"
        rel_img = f"cast/{role}{ext}"
        cast_files[rel_img] = img_src
        cast_entries.append(
            {
                "role": role,
                "source_desc": c.get("source_desc", ""),
                "appearance": c.get("appearance", ""),
                "scope": c.get("scope", "full"),
                "image": rel_img,
            }
        )
    norm_plan["cast"] = cast_entries
    cast_by_role = {c["role"]: c for c in cast_entries}

    # Try normal quality first, then progressively compress if ZIP exceeds 25 MB.
    attempts = [
        {"crf": 21, "max_width": None, "compressed": False},
        {"crf": 26, "max_width": 960, "compressed": True},
        {"crf": 30, "max_width": 720, "compressed": True},
    ]

    last_size = 0
    for att in attempts:
        stage_dir = wdir / "zip_stage"
        if stage_dir.exists():
            shutil.rmtree(stage_dir, ignore_errors=True)
        (stage_dir / "source").mkdir(parents=True, exist_ok=True)
        (stage_dir / "segments").mkdir(parents=True, exist_ok=True)
        (stage_dir / "cast").mkdir(parents=True, exist_ok=True)

        # Copy cast images
        for rel_img, img_src in cast_files.items():
            shutil.copyfile(img_src, stage_dir / rel_img)

        # Slice segment clips
        for seg in norm_plan["segments"]:
            sid = seg["id"]
            s, e = seg["keep"]
            clip_out = stage_dir / "source" / f"{sid}.mp4"
            _extract_clip_with_bitrate(
                src,
                s,
                e,
                fps,
                clip_out,
                crf=int(att["crf"]),
                max_width=att["max_width"],
                has_audio=has_audio,
            )
            prompt_txt = render_segment_prompt(seg, norm_plan, cast_by_role)
            (stage_dir / "segments" / f"{sid}.txt").write_text(prompt_txt, encoding="utf-8")

        timeline = {
            "schema_version": 1,
            "language": lang,
            "compressed": bool(att["compressed"]),
            "source": {
                "width": meta["width"],
                "height": meta["height"],
                "fps": meta["fps"],
                "fps_ratio": meta["fps_ratio"],
                "frames": meta["frames"],
                "duration": meta["duration"],
                "has_audio": has_audio,
                "cfr": meta["cfr"],
            },
            "test": norm_plan["test"],
            "reason": norm_plan["reason"],
            "task": norm_plan["task"],
            "preserve": norm_plan["preserve"],
            "watermark_note": norm_plan["watermark_note"],
            "cast": cast_entries,
            "segments": norm_plan["segments"],
        }

        (stage_dir / "timeline.json").write_text(
            json.dumps(timeline, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        (stage_dir / "AGENTS.md").write_text(render_agents_md(lang), encoding="utf-8")
        (stage_dir / "00_START.txt").write_text(render_start_txt(timeline), encoding="utf-8")

        # Write SHA256SUMS for every file inside the ZIP
        rel_files = sorted(
            p.relative_to(stage_dir).as_posix()
            for p in stage_dir.rglob("*")
            if p.is_file()
        )
        sum_lines: list[str] = []
        for rel in rel_files:
            digest = _sha256_bytes((stage_dir / rel).read_bytes())
            sum_lines.append(f"{digest}  {rel}")
        (stage_dir / "SHA256SUMS").write_text("\n".join(sum_lines) + "\n", encoding="utf-8")

        # Pack ZIP deterministically
        if out_zip.exists():
            out_zip.unlink()
        all_files = rel_files + ["SHA256SUMS"]
        with zipfile.ZipFile(out_zip, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zf:
            for rel in all_files:
                zf.write(stage_dir / rel, arcname=rel)

        last_size = out_zip.stat().st_size
        if last_size < MAX_ZIP_BYTES:
            (wdir / "plan.json").write_text(
                json.dumps(norm_plan, ensure_ascii=False, indent=2),
                encoding="utf-8",
            )
            shutil.rmtree(stage_dir, ignore_errors=True)
            return verify_handoff_zip(out_zip)

    raise ValueError(
        f"压缩后交接包仍超过 25 MB 限制（当前 {last_size / 1024 / 1024:.2f} MB），请先裁剪原片时长后再打包。"
    )


def verify_handoff_zip(zip_path: str | Path) -> dict[str, Any]:
    zp = Path(zip_path).resolve()
    if not zp.exists():
        raise FileNotFoundError(f"ZIP 文件不存在: {zp}")
    size = zp.stat().st_size
    if size >= MAX_ZIP_BYTES:
        raise ValueError(f"ZIP 超过 25 MB 限制：{size} 字节")
    with zipfile.ZipFile(zp, "r") as z:
        bad = z.testzip()
        if bad is not None:
            raise ValueError(f"ZIP CRC 损坏：{bad}")
        names = set(z.namelist())
        for req in ("00_START.txt", "AGENTS.md", "timeline.json", "SHA256SUMS"):
            if req not in names:
                raise ValueError(f"ZIP 缺少核心文件：{req}")
        sums_text = z.read("SHA256SUMS").decode("utf-8")
        mismatches: list[str] = []
        for line in sums_text.strip().splitlines():
            if not line.strip():
                continue
            expected, rel = line.split("  ", 1)
            actual = _sha256_bytes(z.read(rel))
            if actual != expected:
                mismatches.append(rel)
        if mismatches:
            raise ValueError(f"SHA256SUMS 校验失败：{mismatches}")
        timeline = json.loads(z.read("timeline.json").decode("utf-8"))
        test_id = timeline.get("test", "")
        test_seg = next((g for g in timeline.get("segments", []) if g.get("id") == test_id), None)
        return {
            "zip_size": size,
            "file_count": len(names),
            "timeline": timeline,
            "test_segment": test_id,
            "test_keep": test_seg.get("keep", []) if test_seg else [],
            "test_reason": timeline.get("reason", ""),
            "compressed": timeline.get("compressed", False),
            "source_meta": timeline.get("source", {}),
            "segments": [g.get("id") for g in timeline.get("segments", [])],
        }


def inspect_zip_contents(zip_path: str | Path) -> dict[str, Any]:
    zp = Path(zip_path).resolve()
    with zipfile.ZipFile(zp, "r") as z:
        names = sorted(z.namelist())
        start_txt = z.read("00_START.txt").decode("utf-8", errors="replace") if "00_START.txt" in names else ""
        timeline = json.loads(z.read("timeline.json").decode("utf-8")) if "timeline.json" in names else {}
        segments: list[dict[str, Any]] = []
        for n in names:
            if n.startswith("segments/") and n.endswith(".txt"):
                txt = z.read(n).decode("utf-8", errors="replace")
                segments.append(
                    {
                        "name": n,
                        "content": txt,
                        "utf16_len": len(txt.encode("utf-16-le")) // 2,
                    }
                )
        return {
            "size_bytes": zp.stat().st_size,
            "files": names,
            "start_txt": start_txt,
            "timeline": timeline,
            "segments": segments,
        }
