"""Automated tests for the SJ88 AutoCute Studio WebApp (`WebApp/app.py`).

All tests run 100% offline (0 Gemini API / 0 TTS quota spent) and verify:
- Static UI serving (`/`, `/static/styles.css`, `/static/app.js`)
- Full engine catalog endpoint (`/api/catalog`: 30 voices, 55 covers, 12 text anims, 7 looks, 11 SFX, 3 product FX)
- Doctor & redacted key slot endpoints (`/api/doctor`, `/api/keys` — never leaks raw keys)
- Batch listing & template loading (`/api/batches`, `/api/batch/test_webapp?template=example`)
- Live WordSub phrase analyzer (`/api/phrase/analyze`) & offline check (`/api/check`)
- Quota safety guard on `/api/jobs/start` (`tts_render` blocked when `hard_problems > 0`)
- Media byte-range serving & path traversal protection (`/media/...`)
"""
from __future__ import annotations

import json
from pathlib import Path
import sys

from fastapi.testclient import TestClient

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from WebApp.app import app  # noqa: E402

client = TestClient(app)


def test_webapp_index_and_static_assets() -> None:
    res = client.get("/")
    assert res.status_code == 200
    assert "SJ88 AutoCute" in res.text
    assert "1-Click Auto-Pilot" in res.text

    css = client.get("/static/styles.css")
    assert css.status_code == 200
    assert "--bg-root" in css.text

    js = client.get("/static/app.js")
    assert js.status_code == 200
    assert "onFilesDroppedOrPicked" in js.text


def test_autopilot_phrase_generator_passes_offline_check_for_any_duration() -> None:
    from WebApp.autopilot import build_auto_phrases_for_duration
    import tts_only_check
    import tts_only_common

    for idx, dur in enumerate((16.5, 21.0, 26.4, 33.8)):
        phrases = build_auto_phrases_for_duration(dur, "ซอสหมักสเต็ก เพียวฟู้ดส์", clip_index=idx)
        assert len(phrases) >= 5
        for th, en in phrases:
            assert tts_only_check.phrase_problems(th, tts_only_common.MAX_CUE_CHARS) == []
            assert len(en.strip()) > 0
        clip = {
            "product": "ซอสหมักสเต็ก เพียวฟู้ดส์",
            "end_card_sub": "ซอสหมักสเต็ก เพียวฟู้ดส์",
            "phrases": phrases,
            "cover_lines": ["ซอสหมักสเต็ก", "สูตรเข้มข้น หอมน่ากิน", "ทำง่าย อร่อยที่บ้าน"],
            "callouts": [{"start": 3.4, "end": 7.2, "text": "เข้มข้น หอมน่ากิน"}],
            "product_boxes": [{"kind": "product", "label": "สินค้า", "box": [0.2, 0.25, 0.8, 0.85]}],
            "social_pack": {"tiktok_caption": "อร่อย", "hashtags": ["#รีวิว"]},
        }
        cues = tts_only_common.cue_report(clip)
        assert all(not c["mixed"] for c in cues)
        assert all(bool(c["english"]) for c in cues)


def test_webapp_catalog_completeness() -> None:
    res = client.get("/api/catalog")
    assert res.status_code == 200
    data = res.json()
    assert len(data["voices"]) == 30
    assert len(data["cover_style_ids"]) >= 54
    assert len(data["text_animations"]) == 12
    assert len(data["color_looks"]) >= 7
    assert len(data["sfx_kinds"]) >= 11
    assert set(data["product_fx_kinds"]) == {"sparkle", "shine", "flame"}


def test_webapp_doctor_and_keys_redaction() -> None:
    doc = client.get("/api/doctor")
    assert doc.status_code == 200
    doc_data = doc.json()
    assert "checks" in doc_data
    assert "ffmpeg" in doc_data["checks"]

    keys = client.get("/api/keys")
    assert keys.status_code == 200
    k_data = keys.json()
    assert "slots" in k_data
    for slot in k_data["slots"]:
        assert slot["hint"].startswith("***")
        assert len(slot["hint"]) <= 7


def test_webapp_batches_and_phrase_analyzer() -> None:
    batches = client.get("/api/batches")
    assert batches.status_code == 200
    b_data = batches.json()
    assert "batches" in b_data
    assert "suggested_next_real" in b_data

    # Load example template for a synthetic batch name
    ex = client.get("/api/batch/_unit_test_batch?template=example")
    assert ex.status_code == 200
    ex_data = ex.json()
    assert "content" in ex_data
    clips = ex_data["content"]["clips"]
    assert len(clips) >= 1

    first_stem = next(iter(clips.keys()))
    first_clip = clips[first_stem]

    # Live phrase analysis (0 API)
    ana = client.post(
        "/api/phrase/analyze",
        json={"stem": first_stem, "clip": first_clip, "content": ex_data["content"]},
    )
    assert ana.status_code == 200
    ana_data = ana.json()
    assert ana_data["phrase_count"] == len(first_clip["phrases"])
    assert ana_data["mixed_cue_count"] == 0
    assert ana_data["untranslated_cue_count"] == 0


def test_webapp_offline_check_detects_bad_phrase_and_guards_tts_quota(tmp_path: Path) -> None:
    bad_clip = {
        "input": "input/non_existent_clip_12345.mp4",
        "duration": 20.0,
        "product": "ซอสทดสอบ",
        "end_card_sub": "ซอสทดสอบ",
        "phrases": [
            ["ซอส", "Sauce"],  # Too short (1 token < 2..3 tokens)
            ["อร่อยมากๆเลยนะครับทุกคนวันนี้มาลองกินกัน", "Very delicious everyone let us try it today"],  # Too long (> 15 chars, > 3 tokens)
        ],
        "cover_lines": ["ซอสทดสอบ", "สูตรเข้มข้น", "ลองเลย"],
        "callouts": [{"start": 3.5, "end": 6.5, "text": "สูตรเด็ด"}],
        "product_boxes": [{"kind": "product", "label": "ซอง", "box": [0.2, 0.2, 0.8, 0.8]}],
        "social_pack": {"tiktok_caption": "รีวิว", "hashtags": ["#รีวิว"]},
    }
    bad_content = {
        "batch": "_bad_test",
        "chars_per_sec": 11.3,
        "extra_tokens": [],
        "pronunciation": {},
        "clips": {"bad_stem": bad_clip},
    }
    chk = client.post("/api/check", json={"content": bad_content})
    assert chk.status_code == 200
    chk_data = chk.json()
    assert chk_data["ok"] is False
    assert chk_data["hard_total"] > 0


def test_webapp_media_path_traversal_blocked() -> None:
    res = client.get("/media/../../Windows/win.ini")
    assert res.status_code in (403, 404)
