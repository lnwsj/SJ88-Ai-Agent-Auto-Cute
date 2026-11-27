"""SJ88 AutoCute v4 upgrade tests: photo discovery, shot scorer, delivery style, bilingual subs, doctor, SKU."""
from __future__ import annotations

import json
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "src"))

from sj88_autocute.pipeline import AutoCuteConfig, apply_preset_file, save_preset_file
from sj88_autocute.media import plan_beat_synced_cuts


# ---------------------------------------------------------------------------
# SJ88 AutoCute v4 Upgrade Tests (All 5 New v4 Upgrades)
# ---------------------------------------------------------------------------

def test_photo_media_discovery_and_shot_scorer_hero_hook(tmp_path: Path):
    from sj88_autocute.photo_reel import discover_input_media
    from sj88_autocute.shot_scorer import score_video_timeline

    (tmp_path / "01.jpg").write_bytes(b"jpg")
    (tmp_path / "02.png").write_bytes(b"png")
    vids, imgs = discover_input_media(tmp_path)
    assert vids == [] and len(imgs) == 2

    # Score real repo sample video if present
    sample = REPO_ROOT / "input" / "VID_20261126_213148.mp4"
    if sample.is_file():
        q = score_video_timeline(sample, sample_fps=1.5)
        assert q["available"] is True
        assert q["sample_count"] >= 5
        assert q["best_hook"] is not None
        plan = plan_beat_synced_cuts(
            q["duration"], 12.0, [],
            usable_start=q["usable_start"], usable_end=q["usable_end"], best_hook_window=q["best_hook"],
        )
        assert plan["hero_hook_applied"] is True
        assert plan["segments"][0]["shot"] == "hero_best_shot_hook"


def test_thai_delivery_style_translator_and_mood_bgm(tmp_path: Path):
    import wave
    from sj88_autocute.google_tts_38 import resolve_style
    from sj88_autocute.voice_lab import synthesize_mood_bgm, translate_thai_delivery_style

    en, meta = translate_thai_delivery_style("ผู้หญิงวัยรุ่น สดใส กระฉับกระเฉง ตื่นเต้นตอนท้าย")
    assert meta["applied"] is True
    assert "youthful" in en and "bright cheerful" in en and "excitement" in en

    # Pure English passes through unchanged
    same, meta2 = translate_thai_delivery_style("Warm calm documentary narrator")
    assert meta2["applied"] is False and same == "Warm calm documentary narrator"

    # Multi-language style resolution
    en_style = resolve_style("friendly", "", target_lang="en")
    assert "American English" in en_style
    th_custom = resolve_style("tiktok", "เสียงนุ่ม อบอุ่น เน้นคำสุดท้าย", target_lang="th")
    assert "warm reassuring" in th_custom

    # Procedural Mood BGM WAV verification
    bgm_wav = synthesize_mood_bgm("cooking", 4.0, tmp_path / "cooking.wav")
    with wave.open(str(bgm_wav), "rb") as wf:
        assert wf.getnchannels() == 2
        assert wf.getframerate() == 48000
        assert wf.getnframes() >= 48000 * 4


def test_bilingual_subtitles_ass_and_srt(tmp_path: Path):
    from sj88_autocute.subtitles import write_ass, write_srt

    cues = [{
        "text": "ซอสเคลือบไก่เผ็ด X2",
        "secondary_text": "Spicy X2 Chicken Glaze",
        "start": 0.5,
        "end": 2.4,
        "words": [{"text": "ซอสเคลือบไก่เผ็ด X2", "start": 0.5, "end": 2.4, "phrase": True}],
    }]
    ass_p = tmp_path / "bi.ass"
    srt_p = tmp_path / "bi.srt"
    meta = write_ass(cues, ass_p, width=1080, height=1920, style_id="karaoke", position_percent=74, platform="tiktok")
    write_srt(cues, srt_p)
    assert meta["bilingual"] is True
    assert "Spicy X2 Chicken Glaze" in ass_p.read_text(encoding="utf-8")
    assert "Spicy X2 Chicken Glaze" in srt_p.read_text(encoding="utf-8")


def test_doctor_atomic_sku_versions_and_usage_ledger(tmp_path: Path):
    from sj88_autocute.agent_ops import allocate_sku_stem, append_usage_log, run_doctor

    doc = run_doctor(tmp_path, ping_api=False)
    assert "checks" in doc and "ffmpeg" in doc["checks"] and "api_keys" in doc["checks"]

    s1 = allocate_sku_stem(tmp_path, "1130417", created_at=1795600000.0)
    s2 = allocate_sku_stem(tmp_path, "1130417", created_at=1795600000.0)
    assert s1.endswith("_v1") and s2.endswith("_v2")
    assert s1.startswith("1130417_")

    log_p = append_usage_log(tmp_path, {"cmd": "test", "qa_passed": True})
    lines = log_p.read_text(encoding="utf-8").strip().splitlines()
    assert len(lines) == 1 and json.loads(lines[0])["cmd"] == "test"


def test_language_profiles_and_preset_v4_fields(tmp_path: Path):
    from sj88_autocute.translator import get_language_profile

    assert get_language_profile("ja")["whisper_code"] == "ja"
    assert get_language_profile("en")["name"] == "English"

    cfg = AutoCuteConfig(
        input_path=Path("input"), output_dir=tmp_path,
        bgm_mood="cooking", bilingual_sub="en", end_card="กดตะกร้าเลย!", hook_best_shot=True,
    )
    pfile = save_preset_file(cfg, tmp_path / "v4.json")
    loaded = AutoCuteConfig(input_path=Path("input"), output_dir=tmp_path)
    apply_preset_file(loaded, pfile)
    assert loaded.bgm_mood == "cooking"
    assert loaded.bilingual_sub == "en"
    assert loaded.end_card == "กดตะกร้าเลย!"
    assert loaded.hook_best_shot is True
