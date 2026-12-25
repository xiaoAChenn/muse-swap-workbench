from __future__ import annotations

import asyncio
import json
import os
import shlex
import shutil
import subprocess
import sys
from fractions import Fraction
from pathlib import Path
from typing import Any

from ..config import BUNDLED_FFMPEG_DIR


def win_to_wsl(path: str | Path) -> str:
    p = Path(path).resolve()
    s = str(p).replace("\\", "/")
    if len(s) >= 2 and s[1] == ":":
        drive = s[0].lower()
        rest = s[2:]
        return f"/mnt/{drive}{rest}"
    return s


def _resolve_tool(name: str) -> tuple[list[str], str]:
    """Return (command prefix, mode) where mode is 'bundled', 'native', or 'wsl'."""
    exe_names = [f"{name}.exe", name] if sys.platform.startswith("win") else [name]
    if BUNDLED_FFMPEG_DIR.is_dir():
        for ename in exe_names:
            cand = BUNDLED_FFMPEG_DIR / ename
            if cand.is_file():
                return [str(cand.resolve())], "bundled"
    native = shutil.which(name)
    if native:
        return [native], "native"
    if sys.platform.startswith("win"):
        return ["wsl", name], "wsl"
    return [name], "native"


def _map_arg(arg: str, mode: str) -> str:
    if mode != "wsl":
        return arg
    # Translate Windows absolute paths (e.g. D:\... or D:/...)
    if len(arg) >= 3 and arg[1] == ":" and arg[2] in ("\\", "/"):
        return win_to_wsl(arg)
    return arg


def _exec_media_tool(name: str, args: list[str]) -> subprocess.CompletedProcess[str]:
    prefix, mode = _resolve_tool(name)
    mapped = [_map_arg(str(a), mode) for a in args]
    if mode == "wsl":
        # Quote every argument explicitly because wsl.exe concatenates args through the remote shell.
        cmd_line = " ".join(shlex.quote(tok) for tok in [name] + mapped)
        cmd = ["wsl", "--", "sh", "-c", cmd_line]
    else:
        cmd = prefix + mapped
    return subprocess.run(
        cmd,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        encoding="utf-8",
        errors="replace",
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )


def get_ffmpeg_mode() -> str:
    _, mode = _resolve_tool("ffmpeg")
    return mode


def run_ffprobe_sync(args: list[str]) -> str:
    proc = _exec_media_tool("ffprobe", args)
    if proc.returncode != 0:
        raise RuntimeError(f"ffprobe 失败: {proc.stderr.strip() or proc.stdout.strip()}")
    return proc.stdout


def run_ffmpeg_sync(args: list[str]) -> str:
    full_args = ["-nostdin", "-hide_banner", "-loglevel", "error", "-y"] + args
    proc = _exec_media_tool("ffmpeg", full_args)
    if proc.returncode != 0:
        raise RuntimeError(f"ffmpeg 失败: {proc.stderr.strip() or proc.stdout.strip()}")
    return proc.stdout


def probe_video_sync(video_path: str | Path) -> dict[str, Any]:
    p = Path(video_path).resolve()
    if not p.exists():
        raise FileNotFoundError(f"视频文件不存在: {p}")
    raw = run_ffprobe_sync(
        ["-v", "error", "-show_format", "-show_streams", "-of", "json", str(p)]
    )
    data = json.loads(raw)
    streams = data.get("streams", [])
    fmt = data.get("format", {})
    v = next((s for s in streams if s.get("codec_type") == "video"), None)
    if not v:
        raise ValueError("未找到视频轨")
    audio_codecs = [s.get("codec_name", "") for s in streams if s.get("codec_type") == "audio"]
    avg_rate_str = v.get("avg_frame_rate") or v.get("r_frame_rate") or "30/1"
    r_rate_str = v.get("r_frame_rate") or avg_rate_str
    try:
        fps_frac = Fraction(avg_rate_str)
        fps_val = float(fps_frac)
    except Exception:
        fps_frac = Fraction(30, 1)
        fps_val = 30.0
    duration = float(v.get("duration") or fmt.get("duration") or 0.0)
    nb_frames_raw = v.get("nb_frames")
    frames = int(nb_frames_raw) if nb_frames_raw and str(nb_frames_raw).isdigit() else int(round(duration * fps_val))
    cfr = avg_rate_str == r_rate_str
    rotation = [
        x.get("rotation") for x in v.get("side_data_list", []) if x.get("rotation")
    ]
    return {
        "width": int(v["width"]),
        "height": int(v["height"]),
        "fps": round(fps_val, 3),
        "fps_ratio": str(fps_frac),
        "frames": frames,
        "duration": round(duration, 3),
        "video": v.get("codec_name", ""),
        "audio": audio_codecs,
        "cfr": cfr,
        "rotation": rotation,
        "subtitles": sum(1 for s in streams if s.get("codec_type") == "subtitle"),
        "size_bytes": os.path.getsize(p),
    }


async def probe_video(video_path: str | Path) -> dict[str, Any]:
    return await asyncio.to_thread(probe_video_sync, video_path)


def generate_thumbnail_sync(
    video_path: str | Path,
    output_jpg: str | Path,
    at_sec: float = 0.5,
    width: int = 480,
    duration: float | None = None,
) -> Path:
    out = Path(output_jpg).resolve()
    out.parent.mkdir(parents=True, exist_ok=True)
    # Clamp seek time inside short clips
    if duration is None:
        try:
            meta = probe_video_sync(video_path)
            duration = meta["duration"]
        except Exception:
            duration = None
    if duration is not None and duration > 0:
        at_sec = min(max(0.0, at_sec), max(0.0, duration - 0.1))
    run_ffmpeg_sync(
        [
            "-ss", f"{at_sec:.3f}",
            "-i", str(video_path),
            "-frames:v", "1",
            "-vf", f"scale={width}:-2",
            "-q:v", "3",
            str(out),
        ]
    )
    return out


async def generate_thumbnail(
    video_path: str | Path,
    output_jpg: str | Path,
    at_sec: float = 0.5,
    width: int = 480,
    duration: float | None = None,
) -> Path:
    return await asyncio.to_thread(generate_thumbnail_sync, video_path, output_jpg, at_sec, width, duration)


def extract_segment_clip_sync(
    video_path: str | Path,
    start_frame: int,
    end_frame: int,
    fps: float,
    output_mp4: str | Path,
) -> Path:
    out = Path(output_mp4).resolve()
    out.parent.mkdir(parents=True, exist_ok=True)
    if fps <= 0:
        fps = 30.0
    start_sec = max(0.0, start_frame / fps)
    dur_sec = max(0.2, (end_frame - start_frame) / fps)
    run_ffmpeg_sync(
        [
            "-ss", f"{start_sec:.6f}",
            "-i", str(video_path),
            "-t", f"{dur_sec:.6f}",
            "-c:v", "libx264",
            "-crf", "20",
            "-preset", "fast",
            "-pix_fmt", "yuv420p",
            "-c:a", "aac",
            "-b:a", "128k",
            "-movflags", "+faststart",
            str(out),
        ]
    )
    return out


def compose_comparison_video_sync(
    original_video: str | Path,
    swapped_video: str | Path,
    output_mp4: str | Path,
) -> dict[str, Any]:
    """Stack original video on top and swapped video on bottom with zero borders/text."""
    orig = Path(original_video).resolve()
    swap = Path(swapped_video).resolve()
    out = Path(output_mp4).resolve()
    out.parent.mkdir(parents=True, exist_ok=True)

    om = probe_video_sync(orig)
    sm = probe_video_sync(swap)

    # Ensure even dimensions for yuv420p H.264
    target_w = om["width"] - (om["width"] % 2)
    target_h = om["height"] - (om["height"] % 2)
    fps_val = om["fps_ratio"] if om.get("cfr") else str(round(om["fps"] or 30.0, 3))

    # Strict cover-scale + center-crop so there are never black bars on either half
    filter_complex = (
        f"[0:v]scale={target_w}:{target_h}:force_original_aspect_ratio=increase,"
        f"crop={target_w}:{target_h},fps={fps_val},setsar=1[top];"
        f"[1:v]scale={target_w}:{target_h}:force_original_aspect_ratio=increase,"
        f"crop={target_w}:{target_h},fps={fps_val},setsar=1[bot];"
        f"[top][bot]vstack=inputs=2[v]"
    )

    args = [
        "-i", str(orig),
        "-i", str(swap),
        "-filter_complex", filter_complex,
        "-map", "[v]",
    ]
    if om.get("audio"):
        args += ["-map", "0:a:0", "-c:a", "copy"]
    elif sm.get("audio"):
        args += ["-map", "1:a:0", "-c:a", "copy"]

    args += [
        "-c:v", "libx264",
        "-crf", "17",
        "-preset", "medium",
        "-pix_fmt", "yuv420p",
        "-shortest",
        "-movflags", "+faststart",
        str(out),
    ]
    run_ffmpeg_sync(args)
    out_meta = probe_video_sync(out)
    return {
        "path": str(out),
        "meta": out_meta,
        "expected_width": target_w,
        "expected_height": target_h * 2,
    }


async def compose_comparison_video(
    original_video: str | Path,
    swapped_video: str | Path,
    output_mp4: str | Path,
) -> dict[str, Any]:
    return await asyncio.to_thread(compose_comparison_video_sync, original_video, swapped_video, output_mp4)


_FFMPEG_STATUS_CACHE: dict[str, Any] | None = None


def check_ffmpeg_available() -> dict[str, Any]:
    global _FFMPEG_STATUS_CACHE
    if _FFMPEG_STATUS_CACHE is not None:
        return _FFMPEG_STATUS_CACHE
    prefix, mode = _resolve_tool("ffmpeg")
    try:
        proc = subprocess.run(
            prefix + ["-version"],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=10,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        first = (proc.stdout or proc.stderr).splitlines()[0] if (proc.stdout or proc.stderr) else ""
        res = {
            "available": proc.returncode == 0,
            "mode": mode,
            "path": prefix[0] if prefix else "",
            "version": first,
        }
        if res["available"]:
            _FFMPEG_STATUS_CACHE = res
        return res
    except Exception as e:
        return {"available": False, "mode": mode, "path": prefix[0] if prefix else "", "error": str(e)}
