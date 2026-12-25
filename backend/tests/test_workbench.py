from __future__ import annotations

import json
import os
import sys
import tempfile
from pathlib import Path
from unittest.mock import patch

from PIL import Image

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

# Isolate database & runtime files inside a temp directory before importing app modules.
_TMP_ROOT = Path(tempfile.mkdtemp(prefix="muse_swap_test_"))
os.environ["WORKBENCH_DATA_DIR"] = str(_TMP_ROOT / "data")
os.environ["WORKBENCH_ALLOWED_ROOTS"] = str(_TMP_ROOT)

from fastapi.testclient import TestClient  # noqa: E402

from app.main import app  # noqa: E402
from app.packager import (  # noqa: E402
    build_handoff_zip,
    inspect_video,
    inspect_zip_contents,
    validate_plan,
    verify_handoff_zip,
)
from app.services.ai_engines import (  # noqa: E402
    is_masked_secret,
    mask_secret,
    resolve_active_engine,
    resolve_agy_model_and_effort,
)
from app.services.ai_engines.agy_engine import (  # noqa: E402
    _extract_stream_summary,
    _parse_agy_models_output,
)
from app.services.ai_engines.api_engine import (  # noqa: E402
    build_gemini_payload,
    build_openai_payload,
    extract_gemini_text,
    extract_openai_text,
)
from app.services.ai_engines.base import extract_json_object  # noqa: E402
from app.services.ffmpeg_service import (  # noqa: E402
    check_ffmpeg_available,
    compose_comparison_video_sync,
    probe_video_sync,
    run_ffmpeg_sync,
)


def _create_synthetic_video(out_mp4: Path, duration_sec: float = 3.0) -> Path:
    run_ffmpeg_sync(
        [
            "-f", "lavfi", "-i", f"testsrc=size=320x240:rate=24:duration={duration_sec}",
            "-f", "lavfi", "-i", f"sine=frequency=440:duration={duration_sec}",
            "-c:v", "libx264", "-pix_fmt", "yuv420p", "-preset", "ultrafast",
            "-c:a", "aac", "-shortest",
            str(out_mp4),
        ]
    )
    return out_mp4


def _create_dummy_character_png(out_png: Path) -> Path:
    img = Image.new("RGB", (256, 256), (90, 140, 210))
    img.save(out_png, format="PNG")
    return out_png


def run_all() -> None:
    ff = check_ffmpeg_available()
    assert ff["available"] is True, f"FFmpeg unavailable: {ff}"
    print(f"0. FFmpeg ready: mode={ff['mode']} path={ff.get('path')}")

    src_video = _create_synthetic_video(_TMP_ROOT / "sample.mp4", duration_sec=3.0)
    char_png = _create_dummy_character_png(_TMP_ROOT / "actor_a.png")

    print("1. Testing FastAPI lifespan, health, CRUD & API key masking...")
    with TestClient(app) as client:
        h = client.get("/api/health").json()
        assert h["ok"] is True, h

        # Default account bootstrapped cleanly without legacy imports
        accs = client.get("/api/accounts").json()["items"]
        assert len(accs) == 1 and accs[0]["id"] == "acc_default", accs

        # No legacy personal jobs preloaded
        jobs = client.get("/api/jobs").json()["items"]
        assert len(jobs) == 0, f"Expected clean initial jobs list, got {jobs}"

        # Character upload & delete
        with char_png.open("rb") as f:
            cres = client.post(
                "/api/characters",
                data={"name": "测试角色A", "description": "蓝衣测试人物", "tags": "测试,合成", "default_scope": "full"},
                files={"image": ("actor_a.png", f, "image/png")},
            )
        assert cres.status_code == 200, cres.text
        char_id = cres.json()["id"]

        # Settings API key masking & preservation
        res_set = client.put(
            "/api/settings",
            json={"values": {"ai_engine": "openai_compat", "api_key": "fake-example-token-9876", "api_model": "gpt-4o-mini"}},
        )
        assert res_set.status_code == 200, res_set.text
        s_vals = res_set.json()["values"]
        assert s_vals["api_key_set"] is True
        assert s_vals["api_key"] == mask_secret("fake-example-token-9876")
        assert is_masked_secret(s_vals["api_key"]) is True
        assert "fake-example-token-9876" not in json.dumps(s_vals)

        # Updating other fields with masked key must NOT overwrite real secret
        res_keep = client.put("/api/settings", json={"values": {"api_key": s_vals["api_key"], "api_model": "gpt-4.1-mini"}})
        assert res_keep.status_code == 200
        assert res_keep.json()["values"]["api_key_set"] is True

        # Clear key explicitly
        res_clr = client.put("/api/settings", json={"values": {}, "clear_api_key": True})
        assert res_clr.status_code == 200
        assert res_clr.json()["values"]["api_key_set"] is False

        # Env summary exposes packager_ready instead of legacy skill_exists
        env = client.get("/api/settings").json()["env"]
        assert env["packager_ready"] is True and "skill_exists" not in env, env

        # Account CRUD
        acc_b = client.post("/api/accounts", json={"name": "备用号", "base_url": "https://muse.ai", "notes": "", "is_default": False})
        assert acc_b.status_code == 200
        tmp_acc = acc_b.json()["id"]
        assert client.delete(f"/api/accounts/{tmp_acc}?purge_profile=true").status_code == 200

        # Upload job + media thumbnail route
        with src_video.open("rb") as f:
            jres = client.post(
                "/api/jobs/upload",
                data={
                    "title": "合成视频测试",
                    "mode": "direct",
                    "cast_mappings_json": json.dumps([{"source_desc": "测试主体", "character_id": char_id, "scope": "full"}]),
                    "options_json": json.dumps({"remove_watermark": False, "trim_douyin_outro": False, "extra_notes": ""}),
                },
                files={"video": ("sample.mp4", f, "video/mp4")},
            )
        assert jres.status_code == 200, jres.text
        job = jres.json()
        mres = client.get("/api/media", params={"path": job["thumbnail_path"], "w": 160})
        assert mres.status_code == 200, mres.status_code
        assert client.delete(f"/api/jobs/{job['id']}").status_code == 200
        assert client.delete(f"/api/characters/{char_id}").status_code == 200
        print("   CRUD, settings masking, clean boot, media thumbnail: OK")

    print("2. Testing built-in packager (inspect -> validate -> build -> verify)...")
    work_dir = _TMP_ROOT / "pkg_work"
    insp = inspect_video(src_video, work_dir)
    assert len(insp["frames"]) >= 1 and len(insp["sheets"]) >= 1, insp
    meta = insp["meta"]
    plan = validate_plan(
        {
            "language": "zh",
            "task": "将测试画面主体替换为参考角色",
            "cast": [{"role": "A", "source_desc": "测试主体", "appearance": "蓝色方块", "scope": "full"}],
            "segments": [
                {"id": "G01", "keep": [0, meta["frames"]], "roles": ["A"], "direction": "保持动作与画面稳定。"}
            ],
            "test": "G01",
            "reason": "单段全片测试",
        },
        meta,
    )
    zip_out = _TMP_ROOT / "handoff_test.zip"
    check = build_handoff_zip(plan, src_video, {"A": char_png}, zip_out, work_dir)
    assert check["test_segment"] == "G01" and check["segments"] == ["G01"]
    zinfo = inspect_zip_contents(zip_out)
    assert "00_START.txt" in zinfo["files"] and "AGENTS.md" in zinfo["files"] and "SHA256SUMS" in zinfo["files"]
    assert str(_TMP_ROOT) not in zinfo["segments"][0]["content"], "Local path leaked into segment prompt!"
    recheck = verify_handoff_zip(zip_out)
    assert recheck["zip_size"] == check["zip_size"]
    print(f"   packager verified: {recheck['file_count']} files, {recheck['zip_size']} bytes OK")

    print("3. Testing comparison composer...")
    cmp_out = _TMP_ROOT / "cmp.mp4"
    cmp_res = compose_comparison_video_sync(src_video, src_video, cmp_out)
    cm = probe_video_sync(cmp_out)
    assert cm["width"] == cmp_res["expected_width"] and cm["height"] == cmp_res["expected_height"]
    print(f"   comparison video: {cm['width']}x{cm['height']} OK")

    print("4. Testing AI engines helpers & factory resolution...")
    assert extract_json_object('```json\n{"ok": true, "n": 2}\n```') == {"ok": True, "n": 2}
    assert extract_json_object('Prefix text {"hello": "world"} suffix') == {"hello": "world"}

    oa_payload = build_openai_payload("hi", [str(char_png)], "gpt-4o-mini")
    assert oa_payload["messages"][1]["content"][1]["type"] == "image_url"
    assert extract_openai_text({"choices": [{"message": {"content": '{"ok":true}'}}]}) == '{"ok":true}'

    gm_payload = build_gemini_payload("hi", [str(char_png)])
    assert gm_payload["contents"][0]["parts"][1]["inline_data"]["mime_type"] == "image/png"
    assert extract_gemini_text({"candidates": [{"content": {"parts": [{"text": '{"ok":true}'}]}}]}) == '{"ok":true}'

    with patch("app.services.ai_engines.factory.find_agy_bin", return_value=None):
        e_none = resolve_active_engine({"ai_engine": "auto", "api_key": ""})
        assert e_none["engine"] == "none" and not e_none["available"]
        e_api = resolve_active_engine({"ai_engine": "auto", "api_provider": "gemini", "api_key": "k-123"})
        assert e_api["engine"] == "api" and e_api["provider"] == "gemini" and e_api["available"]

    sample_models = "gemini-4-neon-high\tGemini Neon (High)\ngemini-4-neon-low\tGemini Neon (Low)\n"
    parsed_m = _parse_agy_models_output(sample_models)
    resolved_m = resolve_agy_model_and_effort("gemini-4-neon", "low", catalog=parsed_m)
    assert resolved_m["resolved_model"] == "gemini-4-neon-low"
    cid, msg, lvl = _extract_stream_summary(json.dumps({"conversation_id": "c1", "type": "assistant", "text": "ok"}))
    assert cid == "c1" and msg == "ok" and lvl == "info"
    print("   AI engines helpers & factory: OK")

    print("\nALL TESTS PASSED!")


if __name__ == "__main__":
    run_all()
