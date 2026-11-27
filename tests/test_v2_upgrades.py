"""Unit tests covering all 5 SJ88 AutoCute skill upgrades."""
from __future__ import annotations

import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "src"))

from sj88_autocute.pipeline import AutoCuteConfig, apply_preset_file, save_preset_file
from sj88_autocute.qa_verify import audit_srt_and_copy, text_similarity
from sj88_autocute.subtitles import build_lines
from sj88_autocute.audio_dsp import build_voice_dsp_filter, kept_sections
from sj88_autocute.cover import choose_adaptive_cover_layout, choose_callout_top_percent
from sj88_autocute.thai_normalizer import normalize_for_tts
from sj88_autocute.media import plan_abroll_segments, plan_beat_synced_cuts


def test_dual_track_thai_normalizer():
    src = "ซอส PURE FOODS สูตรเผ็ด x2 ขนาด 500 ml ลด 20% กันน้ำ IP68 วันที่ 26/11/2569 ราคา ฿199"
    res = normalize_for_tts(src)
    assert res.display_text == src
    assert res.changed is True
    assert "เพียวฟู้ดส์" in res.tts_text
    assert "คูณสอง" in res.tts_text
    assert "ห้าร้อย มิลลิลิตร" in res.tts_text
    assert "ยี่สิบ เปอร์เซ็นต์" in res.tts_text
    assert "ไอพีหกแปด" in res.tts_text
    assert "พฤศจิกายน" in res.tts_text
    assert "หนึ่งร้อยเก้าสิบเก้า บาท" in res.tts_text


def test_voice_dsp_filter_and_silence_trim():
    flt = build_voice_dsp_filter(24000, speed=1.08, pitch=1.5, gain_db=2.0, tail_pad_sec=0.3)
    assert "asetrate=24000*" in flt
    assert "atempo=1.080000000000" in flt
    assert "volume=2.0000dB" in flt
    assert "alimiter=" in flt
    assert "apad=pad_dur=0.30" in flt

    events = "silence_start: 1.0\nsilence_end: 2.5\nsilence_start: 5.0\nsilence_end: 6.2\n"
    secs = kept_sections(events, 8.0)
    assert len(secs) == 3
    assert secs[0][0] == 0.0 and secs[-1][1] == 8.0


def test_adaptive_cover_and_callout_avoid_product_roi():
    # Case 1: Product occupies top-middle (y=0.05..0.42), empty lower area, subtitles at 84% -> shifts cleanly below product
    prods = [{"kind": "product", "label": "pouch", "box": [0.20, 0.05, 0.80, 0.42]}]
    layout = choose_adaptive_cover_layout(
        [], 1080, 1920, requested_position="auto", subtitle_position=84, product_boxes=prods
    )
    assert layout["stage"] in {"standard", "shifted", "scaled"}
    assert layout["selected_sub_overlap"] <= 0.02
    assert layout["selected_product_overlap"] <= 0.05

    callout_top = choose_callout_top_percent(prods, subtitle_position=84)
    assert callout_top >= 15.0 or callout_top <= 5.5

    # Case 2: Full-bleed food+pouch frame (no faces, products cover both top & bottom y=0.0..0.98)
    # Must NOT drop cover or callouts down onto the food plate in the middle/bottom; keep compact in top safe zone!
    full_bleed = [
        {"kind": "product", "label": "pouch", "box": [0.30, 0.00, 0.80, 0.51]},
        {"kind": "product", "label": "plate", "box": [0.00, 0.47, 1.00, 0.98]},
    ]
    fb_layout = choose_adaptive_cover_layout(
        [], 1080, 1920, requested_position="auto", subtitle_position=84, product_boxes=full_bleed
    )
    assert fb_layout["position"] == "top"
    assert fb_layout["top_percent"] <= 8.0
    assert fb_layout["scale_factor"] >= 0.85

    fb_callout = choose_callout_top_percent(full_bleed, subtitle_position=84)
    assert fb_callout <= 12.5

    # Case 3: Confirmed face blocking the top band -> callout must relocate away from face
    face_top = [
        {"kind": "face", "label": "face", "box": [0.25, 0.02, 0.75, 0.30]},
        {"kind": "product", "label": "plate", "box": [0.05, 0.55, 0.95, 0.95]},
    ]
    assert choose_callout_top_percent(face_top, subtitle_position=84) >= 16.0


def test_beat_synced_cuts_and_abroll_planner():
    anchors = [
        (0.0, 1.2, "ทุกคน"),
        (1.25, 2.7, "ชอบกินไก่ทอด"),
        (3.15, 5.4, "ซอสเคลือบไก่เพียวฟู้ดส์"),  # 0.45s pause at ~2.925s
        (5.45, 6.4, "สูตรเผ็ดคูณสอง"),
        (6.85, 9.2, "ทำง่ายๆแค่คลุก"),         # 0.45s pause at ~6.625s
        (9.3, 12.0, "อร่อยเหมือนที่ร้าน"),
    ]
    prods = [
        {"kind": "product", "label": "pouch", "box": [0.30, 0.15, 0.78, 0.50]},
        {"kind": "product", "label": "plate", "box": [0.10, 0.55, 0.90, 0.88]},
    ]
    plan = plan_beat_synced_cuts(16.0, 12.2, anchors, product_boxes=prods)
    assert plan["beat_synced"] is True
    assert len(plan["segments"]) >= 3
    # First transition should snap right onto the real pause around 2.925s
    assert 2.6 <= plan["segments"][1]["start"] <= 3.2
    assert any(s["shot"].startswith("vision_") for s in plan["segments"])

    ab = plan_abroll_segments(12.0, [{"index": 1, "seconds": 5.0}, {"index": 2, "seconds": 4.0}], a_sec=3.0, b_sec=2.5)
    shots = [s["shot"] for s in ab["segments"]]
    assert "a_roll" in shots and "b_roll" in shots


def test_wordsub_punctuation_attachment_and_qa_copy_guard(tmp_path: Path):
    lines = build_lines("ทุกคน! ฉ่ำ ๆ เผ็ด ๆ ต้องลองนี่เลย! อร่อยสุด ๆ", 18, wordsub=True)
    rendered = ["".join(tok[0] for tok in group) for group in lines]
    assert all(not text.startswith(("!", "ๆ")) for text in rendered)

    srt = tmp_path / "test.srt"
    srt.write_text("1\n00:00:00,000 --> 00:00:01,000\nทุกคน!\n\n2\n00:00:01,000 --> 00:00:02,000\nซอสเคลือบไก่\n", encoding="utf-8")
    audit = audit_srt_and_copy(srt, "ซอสเคลือบไก่ ลด 50% ราคา 99 บาท", allowed_context="ซอสเคลือบไก่ เพียวฟู้ดส์")
    assert audit["dangling_punctuation_cues"] == []
    assert audit["ungrounded_price_promo_tokens"]  # flags ungrounded 50% / 99 บาท
    assert text_similarity("ซอสเคลือบไก่ สูตรเผ็ดคูณสอง", "ซอสเคลือบไก่สูตรเผ็ดคูณสอง") == 1.0


def test_brand_preset_roundtrip(tmp_path: Path):
    preset_file = tmp_path / "shop.json"
    cfg = AutoCuteConfig(
        input_path=Path("input"), output_dir=Path("output"),
        voice="Fenrir", voice_speed=1.08, cover_style="yellow_flash", watermark="@MyShop",
    )
    save_preset_file(cfg, preset_file, name="myshop")
    loaded = AutoCuteConfig(input_path=Path("input"), output_dir=Path("output"))
    apply_preset_file(loaded, preset_file, explicit_cli_keys={"voice"})
    # Explicit CLI flag `voice` must stay default "Zephyr", while preset fills the rest
    assert loaded.voice == "Zephyr"
    assert loaded.voice_speed == 1.08
    assert loaded.cover_style == "yellow_flash"
    assert loaded.watermark == "@MyShop"
