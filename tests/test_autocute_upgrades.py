"""Unit tests covering all 5 SJ88 AutoCute skill upgrades."""
from __future__ import annotations

import json
from pathlib import Path
import sys

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "src"))

from sj88_autocute.audio_dsp import build_voice_dsp_filter, kept_sections
from sj88_autocute.cover import choose_adaptive_cover_layout, choose_callout_top_percent
from sj88_autocute.media import plan_abroll_segments, plan_beat_synced_cuts
from sj88_autocute.pipeline import AutoCuteConfig, apply_preset_file, save_preset_file
from sj88_autocute.qa_verify import audit_srt_and_copy, text_similarity
from sj88_autocute.subtitles import build_lines
from sj88_autocute.thai_normalizer import normalize_for_tts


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


def test_preset_enum_validation_rejects_unknown_catalog_values(tmp_path: Path):
    from sj88_autocute.pipeline import validate_config_enums

    spicy = REPO_ROOT / "presets" / "spicy_review.json"
    cfg = AutoCuteConfig(input_path=Path("input"), output_dir=tmp_path)
    apply_preset_file(cfg, spicy)
    assert cfg.cover_style == "quality_red_ticket"
    assert cfg.sub_style == "hormozi_pill"
    assert cfg.motion == "dynamic"
    validate_config_enums(cfg, source="spicy_review")

    bad = tmp_path / "bad_preset.json"
    bad.write_text(
        json.dumps({
            "voice": "NotAVoice",
            "cover_style": "totally_fake_cover",
            "look": "neon_slime",
            "voice_speed": 9.9,
        }),
        encoding="utf-8",
    )
    loaded = AutoCuteConfig(input_path=Path("input"), output_dir=tmp_path)
    try:
        apply_preset_file(loaded, bad)
        assert False, "expected ValueError for invalid preset enums"
    except ValueError as exc:
        msg = str(exc)
        assert "preset bad_preset.json" in msg
        assert "voice=" in msg and "cover_style=" in msg and "look=" in msg
        assert "voice_speed=" in msg


# ---------------------------------------------------------------------------
# SJ88 AutoCute v3 Upgrade Tests (All 5 New Upgrades)
# ---------------------------------------------------------------------------

def test_platform_safe_zones_and_aspect_reframe(tmp_path: Path):
    from sj88_autocute.cover import append_watermark_ass
    from sj88_autocute.platform_safe import resolve_aspect_dimensions, resolve_subtitle_position

    assert resolve_subtitle_position(84, "tiktok", explicit=False) == 74
    assert resolve_subtitle_position(92, "tiktok", explicit=True) == 78
    assert resolve_subtitle_position(84, "clean", explicit=False) == 84
    assert resolve_aspect_dimensions(1920, 1080, "9:16") == (1080, 1920)
    assert resolve_aspect_dimensions(1920, 1080, "1:1") == (1080, 1080)
    assert resolve_aspect_dimensions(1920, 1080, "4:5") == (1080, 1350)

    layout = choose_adaptive_cover_layout([], 1080, 1920, platform="tiktok", subtitle_position=74)
    assert layout["top_percent"] >= 7.2
    assert layout["platform"] == "tiktok"

    ass = tmp_path / "wm.ass"
    ass.write_text("[Events]\n", encoding="utf-8")
    append_watermark_ass(ass, width=1080, height=1920, duration=10.0, text="@SJ88", platform="tiktok")
    assert r"\an7\pos(54,73)" in ass.read_text(encoding="utf-8")


def test_custom_cover_duration_modes_and_procedural_sfx(tmp_path: Path):
    import wave
    from sj88_autocute.audio_dsp import synthesize_sfx_track
    from sj88_autocute.cover import append_opening_cover_ass, resolve_cover_duration, sanitize_cover_custom

    assert resolve_cover_duration(15.0, "intro_3s") == 3.0
    assert resolve_cover_duration(15.0, "intro_5s") == 5.0
    assert resolve_cover_duration(15.0, "full") == 15.0

    custom = sanitize_cover_custom([
        {"color": "#FFFFFF", "background": "#D30916", "outline": "#111111", "size": 84, "outline_width": 5},
        {"color": "#FFE84D", "background": "#1B1B1B", "outline": "#000000", "size": 72, "outline_width": 4},
    ])
    assert len(custom) == 2 and custom[0]["background"] == "#D30916"

    ass = tmp_path / "custom.ass"
    ass.write_text("[Events]\n", encoding="utf-8")
    rec = append_opening_cover_ass(
        ass, width=1080, height=1920, duration=15.0,
        lines=["ซอสเคลือบไก่", "เผ็ด X2"],
        duration_mode="full", cover_custom=custom, animate=True, text_anim="pop", enter_anim=True,
    )
    assert rec["style"] == "custom"
    assert rec["duration_seconds"] == 15.0
    ass_txt = ass.read_text(encoding="utf-8")
    assert r"\t(0,170,\fscx100\fscy100)" in ass_txt

    sfx_wav = synthesize_sfx_track(4.0, [(0.1, "pop"), (2.0, "whoosh")], tmp_path / "sfx.wav")
    with wave.open(str(sfx_wav), "rb") as wf:
        assert wf.getnchannels() == 2
        assert wf.getframerate() == 48000
        assert wf.getnframes() == 48000 * 4


def test_dual_track_alignment_zero_drift_and_autofit_pacing():
    from sj88_autocute.media import compute_autofit_pacing
    from sj88_autocute.subtitles import build_cues

    display = "ซอส สูตรเผ็ด X2 ขนาด 500 ml อร่อยมาก"
    tts = normalize_for_tts(display).tts_text
    # Spoken anchors aligned to `tts` ("ซอสสูตรเผ็ดคูณสองขนาดห้าร้อยมิลลิลิตรอร่อยมาก")
    anchors = [
        (0.0, 0.5, "ซอส"),
        (0.5, 1.4, "สูตรเผ็ด"),
        (1.4, 2.3, "คูณสอง"),
        (2.3, 2.8, "ขนาด"),
        (2.8, 4.6, "ห้าร้อยมิลลิลิตร"),
        (4.6, 5.6, "อร่อยมาก"),
    ]
    cues = build_cues(display, anchors, 14, wordsub=True, tts_script=tts)
    # "อร่อย" + "มาก" (tokenized as 2 words) must lock directly onto 4.6..5.6s with ~0.00s drift!
    all_words = [w for c in cues for w in c["words"]]
    aroi = next(w for w in all_words if w["text"] == "อร่อย")
    assert 4.55 <= aroi["start"] <= 4.65
    assert 5.55 <= all_words[-1]["end"] <= 5.65

    # Auto-Fit pacing controller checks (accounts for 0.35s tail pad to guarantee zero loops)
    fit_ok = compute_autofit_pacing(16.0, 15.2, 1.0)
    assert fit_ok["strategy"] == "natural_fit" and fit_ok["video_tempo"] == 1.0
    fit_boost = compute_autofit_pacing(15.0, 15.8, 1.0)
    assert fit_boost["strategy"] == "voice_speed_fit" and 1.05 <= fit_boost["effective_voice_speed"] <= 1.14
    fit_both = compute_autofit_pacing(15.0, 17.5, 1.0)
    assert fit_both["strategy"] == "voice_plus_video_fit" and fit_both["video_tempo"] < 1.0
    fit_tighten = compute_autofit_pacing(15.0, 20.5, 1.0)
    assert fit_tighten["needs_script_tighten"] is True
    fit_short = compute_autofit_pacing(16.0, 13.5, 1.0)
    assert fit_short["strategy"] == "video_tempo_preserve_ending" and fit_short["video_tempo"] > 1.0


def test_autocute_maximum_planner_and_dialogue_parser():
    from sj88_autocute.media import plan_autocute_maximum
    from sj88_autocute.vision_script import parse_dialogue_turns, strip_dialogue_markers

    plans, stats = plan_autocute_maximum([16.04, 16.04], target_sec=10.0, seg_min=3.0, seg_max=5.0, seed=1)
    assert stats["strategy"] == "maximum"
    assert stats["repeats_footage"] is False
    assert len(plans) == stats["maximum_outputs"] >= 2

    short_plans, short_stats = plan_autocute_maximum([12.0], target_sec=30.0)
    assert len(short_plans) == 0
    assert short_stats["suggested_target_seconds"] == 10

    raw_dlg = "A: ทำไมไก่ทอดจานนี้ฉ่ำจัง?\nB: ใช้ซอสเคลือบไก่เพียวฟู้ดส์สูตรเผ็ด X2 แค่คลุกก็หอมแล้ว!"
    turns = parse_dialogue_turns(raw_dlg)
    assert len(turns) == 2 and turns[0][0] == "A" and turns[1][0] == "B"
    assert "A:" not in strip_dialogue_markers(raw_dlg) and "B:" not in strip_dialogue_markers(raw_dlg)


def test_social_pack_html_gallery_batch_and_zip(tmp_path: Path):
    import zipfile
    from sj88_autocute.batch_report import (
        discover_batch_jobs,
        export_deliverable_zip,
        generate_html_qa_gallery,
        write_social_pack,
    )

    sp = {
        "tiktok_caption": "ซอสเคลือบไก่เผ็ด X2 แค่คลุกก็ฉ่ำ! #ซอสเคลือบไก่",
        "reels_caption": "สายแซ่บต้องลอง",
        "youtube_title": "รีวิวซอสเคลือบไก่สูตรเผ็ด X2",
        "hashtags": ["#ซอสเคลือบไก่", "#รีวิวของกิน"],
        "pinned_comment_cta": "ใครชอบเผ็ดระดับไหนเม้นต์เลย!",
    }
    sp_files = write_social_pack(tmp_path, "clip1", sp, product_name="ซอสเคลือบไก่")
    sp_txt = Path(sp_files["txt"]).read_text(encoding="utf-8")
    assert sp_txt.splitlines()[3].count("#ซอสเคลือบไก่") == 1  # deduplicates hashtag already in caption
    assert "#รีวิวของกิน" in sp_txt.splitlines()[3]

    dummy_mp4 = tmp_path / "clip1_edited.mp4"
    dummy_mp4.write_bytes(b"fake-mp4-data")
    manifest = {
        "manifest_path": str(tmp_path / "manifest.json"),
        "total_elapsed_seconds": 12.3,
        "outputs": [{
            "final_mp4": str(dummy_mp4),
            "product_name": "ซอสเคลือบไก่",
            "display_script": "อร่อยมาก",
            "tts_script": "อร่อยมาก",
            "platform": "tiktok",
            "cut_mode": "beat",
            "cut_segments": [],
            "social_pack": sp,
            "social_files": sp_files,
            "qa": {"passed": True, "warnings": [], "errors": [], "audio": {"integrated_lufs": -15.5, "true_peak_dbfs": -2.1}},
        }],
    }
    Path(manifest["manifest_path"]).write_text(json.dumps(manifest), encoding="utf-8")
    html_out = generate_html_qa_gallery(manifest, tmp_path / "report.html")
    manifest["html_report"] = html_out
    assert Path(html_out).is_file() and "SJ88 AutoCute v3" in Path(html_out).read_text(encoding="utf-8")

    zinfo = export_deliverable_zip(manifest, tmp_path / "out.zip")
    with zipfile.ZipFile(zinfo["zip_path"], "r") as zf:
        names = set(zf.namelist())
        assert "clip1_edited.mp4" in names
        assert "report.html" in names
        assert "SHA256SUMS.txt" in names

    # Test CSV batch job discovery
    csv_file = tmp_path / "jobs.csv"
    csv_file.write_text("input,voice,platform\nclip1.mp4,Zephyr,tiktok\nclip2.mp4,Puck,reels\n", encoding="utf-8")
    jobs = discover_batch_jobs(csv_file)
    assert len(jobs) == 2 and jobs[0]["platform"] == "tiktok" and jobs[1]["voice"] == "Puck"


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
    from sj88_autocute.agent_ops import (
        allocate_sku_stem,
        append_usage_log,
        estimate_usage_cost_usd,
        run_doctor,
        summarize_usage_log,
    )
    from sj88_autocute.logging_util import get_logger

    doc = run_doctor(tmp_path, ping_api=False)
    assert "checks" in doc and "ffmpeg" in doc["checks"] and "api_keys" in doc["checks"]
    assert "usage_log" in doc["checks"]["storage"]

    s1 = allocate_sku_stem(tmp_path, "1130417", created_at=1795600000.0)
    s2 = allocate_sku_stem(tmp_path, "1130417", created_at=1795600000.0)
    assert s1.endswith("_v1") and s2.endswith("_v2")
    assert s1.startswith("1130417_")

    log_p = append_usage_log(tmp_path, {
        "cmd": "test",
        "qa_passed": True,
        "vision_calls": 2,
        "tts_chars": 1000,
        "elapsed": 3.5,
    })
    lines = log_p.read_text(encoding="utf-8").strip().splitlines()
    row = json.loads(lines[0])
    assert row["cmd"] == "test"
    assert row["schema"] == "sj88.autocute.usage.v1"
    assert row["elapsed_seconds"] == 3.5
    assert row["estimated_usd"] == estimate_usage_cost_usd(vision_calls=2, tts_chars=1000)
    summary = summarize_usage_log(tmp_path)
    assert summary["entries"] == 1 and summary["by_cmd"]["test"] == 1
    assert get_logger("pipeline").name == "sj88_autocute.pipeline"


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


# ---------------------------------------------------------------------------
# SJ88 AutoCute v5 Upgrade Tests (All 5 New v5 Upgrades)
# ---------------------------------------------------------------------------

def test_audio_master_presets_and_amix_no_normalize_bug(tmp_path: Path):
    import math
    import struct
    import wave
    from sj88_autocute.audio_dsp import AUDIO_MASTER_PRESETS, process_voice_audio
    from sj88_autocute.qa_verify import audit_audio_levels
    from sj88_autocute.voice_lab import synthesize_mood_bgm

    assert set(AUDIO_MASTER_PRESETS.keys()) >= {"tiktok_punch", "broadcast", "podcast_warm", "asmr_soft"}
    f_punch = build_voice_dsp_filter(24000, master_preset="tiktok_punch")
    f_asmr = build_voice_dsp_filter(24000, master_preset="asmr_soft")
    assert "I=-14.5" in f_punch and "I=-16.5" in f_asmr

    # Synthesize a 3s speech-like tone + cooking BGM and verify BGM mixing NEVER causes a -6 dB drop!
    voice_in = tmp_path / "voice_in.wav"
    sr = 24000
    n = sr * 3
    with wave.open(str(voice_in), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        frames = bytearray()
        for i in range(n):
            t = i / sr
            env = 0.55 + 0.35 * math.sin(2 * math.pi * 3.0 * t)
            s = env * (0.6 * math.sin(2 * math.pi * 220 * t) + 0.25 * math.sin(2 * math.pi * 660 * t))
            frames.extend(struct.pack("<h", max(-32767, min(32767, int(s * 22000)))))
        wf.writeframes(bytes(frames))

    bgm_wav = synthesize_mood_bgm("cooking", 3.5, tmp_path / "bgm.wav")
    voice_out = tmp_path / "voice_mastered.wav"
    meta = process_voice_audio(
        voice_in, voice_out, bgm_path=bgm_wav, bgm_volume=0.16, bgm_ducking=True, master_preset="tiktok_punch"
    )
    assert meta["master_preset"] == "tiktok_punch"
    assert meta["bgm_used"] is True
    loud = audit_audio_levels(voice_out)
    assert loud["integrated_lufs"] is not None
    # With v5 normalize=0 + post-mix loudnorm, loudness must stay commercial (~-14.5 LUFS), never -21 LUFS!
    assert -17.0 <= loud["integrated_lufs"] <= -12.5


def test_clause_aware_thai_wordsub_and_keyword_highlight(tmp_path: Path):
    from sj88_autocute.subtitles import build_cues, write_ass

    sample = "สูตรเผ็ดจี๊ดจัดเต็ม ทำง่าย แค่คลุกไก่ทอดหรือมาม่าก็หอมฉ่ำ 100% ต้องลอง!"
    groups = build_lines(sample, max_chars=18, wordsub=True)
    rendered = ["".join(tok[0] for tok in g).strip() for g in groups]
    # Must NEVER split key compounds or strand dangling connectors like "แค่" / "หรือ" at cue ends
    for line in rendered:
        assert not line.endswith(" แค่") and line != "แค่"
        assert not line.endswith(" หรือ") and line != "หรือ"
    assert any("จัดเต็ม" in line for line in rendered)

    anchors = [(0.0, 1.5, "สูตรเผ็ดจี๊ดจัดเต็ม"), (1.5, 3.0, "ทำง่ายแค่คลุก"), (3.0, 4.5, "100%ต้องลอง")]
    cues = build_cues(sample, anchors, max_chars=18, wordsub=True)
    ass_auto = tmp_path / "hi_auto.ass"
    ass_off = tmp_path / "hi_off.ass"
    m_auto = write_ass(cues, ass_auto, width=1080, height=1920, highlight_keywords="auto")
    m_off = write_ass(cues, ass_off, width=1080, height=1920, highlight_keywords="off")
    assert m_auto["highlighted_keywords"] >= 2
    assert m_off["highlighted_keywords"] == 0
    assert r"\1c&H" in ass_auto.read_text(encoding="utf-8")


def test_ecommerce_compliance_guard_tiktok_shopee_fda():
    from sj88_autocute.compliance import audit_compliance

    bad = audit_compliance(
        {
            "script": "เซรั่มนี้ขาวถาวรใน 3 วัน หายขาด 100% สั่งได้เลย แอดไลน์หรือไปซื้อในช้อปปี้",
            "cover_lines": ["ขาวถาวร 3 วัน", "เห็นผล 100%"],
            "end_card": "ทักแชทแอดไลน์เลย",
        },
        profile="tiktok_shop",
    )
    assert bad["passed"] is False
    assert bad["blocker_count"] >= 4
    rule_ids = {v["rule_id"] for v in bad["violations"]}
    assert "fda_medical_cure" in rule_ids
    assert "fda_instant_result" in rule_ids
    assert "tt_offplatform_redirect" in rule_ids
    assert "tt_competitor_platform" in rule_ids

    shopee_bad = audit_compliance({"script": "กดตามไปดูในติ๊กต๊อกได้เลย"}, profile="shopee")
    assert shopee_bad["passed"] is False

    clean = audit_compliance(
        {
            "script": "ซอสเคลือบไก่เพียวฟู้ดส์ สูตรเผ็ด x2 แค่คลุกกับไก่ทอดก็หอมฉ่ำ อร่อยเข้มข้น กดตะกร้าได้เลย!",
            "cover_lines": ["ซอสเคลือบไก่", "สูตรเผ็ด X2", "หอมฉ่ำต้องลอง"],
            "end_card": "กดตะกร้าเลย!",
        },
        profile="all",
    )
    assert clean["passed"] is True
    assert clean["blocker_count"] == 0


def test_timeline_json_roundtrip_and_export_matrix_parser(tmp_path: Path):
    from sj88_autocute.timeline import export_timeline_json, load_timeline_json, parse_export_matrix

    targets = parse_export_matrix("tiktok,reels,clean:1:1,shorts:9:16")
    assert len(targets) == 4
    assert targets[0] == {"platform": "tiktok", "aspect": "9:16", "suffix": "tiktok"}
    assert targets[2] == {"platform": "clean", "aspect": "1:1", "suffix": "clean_1x1"}

    tl_path = export_timeline_json(
        tmp_path / "demo_timeline.json",
        stem="demo", source_video="input/a.mp4", width=1080, height=1920, duration=15.0,
        platform="tiktok", aspect="9:16",
        display_script="ซอสเผ็ด x2", tts_script="ซอสเผ็ด คูณสอง",
        cut_segments=[{"src": 0, "start": 0.0, "len": 5.0, "shot": "wide"}],
        cover={"style": "red_tape_header", "lines": ["ซอสเผ็ด X2"]},
        visual_callouts=[{"start": 3.0, "end": 5.5, "text": "หอมฉ่ำ"}],
        cues=[{"start": 0.0, "end": 1.2, "text": "ซอสเผ็ด x2", "words": []}],
        sfx_events=[(0.08, "pop")],
        audio={"voice": "Zephyr", "master_preset": "tiktok_punch"},
        branding={"end_card": {"cta_text": "กดตะกร้าเลย!"}},
    )
    loaded = load_timeline_json(Path(tl_path))
    assert loaded["schema"] == "sj88.autocute.timeline.v1"
    assert loaded["script"]["display"] == "ซอสเผ็ด x2"
    assert len(loaded["video_track"]) == 1 and len(loaded["sfx_track"]) == 1


def test_contracts_vision_cache_state_and_manifest(tmp_path: Path):
    from sj88_autocute.contracts import (
        CACHE_STATE_SCHEMA,
        MANIFEST_SCHEMA,
        coerce_subtitle_cue,
        coerce_vision_result,
        dump_cache_state,
        empty_vision_result,
        load_cache_state,
        stamp_manifest,
        validate_cache_state,
        validate_timeline,
    )

    vision = coerce_vision_result({
        "product_name": "ซอสเผ็ด",
        "script": "ลองซอสนี้สิ",
        "cover_lines": ["ซอสเผ็ด X2"],
        "visual_callouts": [{"start": 3.0, "end": 5.0, "text": "หอม"}],
        "product_boxes": [{"kind": "product", "label": "bottle", "box": [0.1, 0.2, 0.5, 0.8]}],
        "social_pack": {"tiktok_caption": "ลองเลย", "hashtags": ["รีวิว"]},
        "variants": [{"label": "A", "angle": "Hook", "script": "ลองซอสนี้สิ", "cover_lines": ["ซอสเผ็ด X2"]}],
    })
    assert vision["product_name"] == "ซอสเผ็ด"
    assert vision["social_pack"]["hashtags"] == ["รีวิว"]
    assert vision["variants"][0]["label"] == "A"
    assert empty_vision_result(script="hello")["chars"] == 5

    cue = coerce_subtitle_cue({"text": "hi", "start": 0.0, "end": 1.0, "words": [{"text": "hi", "start": 0.0, "end": 1.0}]})
    assert cue["words"][0]["text"] == "hi"

    legacy = {
        "stem": "demo",
        "width": 1080,
        "height": 1920,
        "final_duration": 12.5,
        "muxed_mp4": str(tmp_path / "mux.mp4"),
        "display_script": "สวัสดี",
    }
    migrated = validate_cache_state(legacy, source="legacy.json")
    assert migrated["schema"] == CACHE_STATE_SCHEMA
    assert migrated["tts_script"] == "สวัสดี"
    assert migrated["opening_frames"] == []

    state_path = tmp_path / "state.json"
    dump_cache_state(legacy, state_path)
    loaded = load_cache_state(state_path)
    assert loaded["schema"] == CACHE_STATE_SCHEMA
    assert loaded["stem"] == "demo"

    try:
        validate_cache_state({"stem": "x"}, source="bad.json")
        assert False, "expected missing fields error"
    except ValueError as exc:
        assert "missing required fields" in str(exc)

    try:
        validate_timeline({"schema": "not.a.timeline", "canvas": []}, source="bad_tl.json")
        assert False, "expected timeline schema error"
    except ValueError as exc:
        assert "unsupported schema" in str(exc) or "canvas must be an object" in str(exc)

    stamped = stamp_manifest({"ok": True, "outputs": []})
    assert stamped["schema"] == MANIFEST_SCHEMA
    assert stamped["errors"] == []


def test_mcp_server_jsonrpc_and_highlight_fallback(monkeypatch):
    import importlib.util
    from sj88_autocute.config import ApiKeyRing
    from sj88_autocute.highlights import select_viral_highlights

    monkeypatch.setenv("AUTOCUTE_SKIP_WHISPER_WARM", "1")

    spec = importlib.util.spec_from_file_location("mcp_server", REPO_ROOT / "scripts" / "mcp_server.py")
    assert spec and spec.loader
    mcp_mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mcp_mod)

    init_resp = mcp_mod.handle_rpc_request({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}})
    assert init_resp["result"]["serverInfo"]["name"] == "sj88-auto-cute-mcp"

    list_resp = mcp_mod.handle_rpc_request({"jsonrpc": "2.0", "id": 2, "method": "tools/list", "params": {}})
    tool_names = {t["name"] for t in list_resp["result"]["tools"]}
    assert len(tool_names) == 9
    assert {"autocute_doctor", "autocute_render", "autocute_compliance_check", "autocute_clip_highlights"} <= tool_names

    cat_resp = mcp_mod.handle_rpc_request({
        "jsonrpc": "2.0", "id": 3, "method": "tools/call",
        "params": {"name": "autocute_list_catalog", "arguments": {}},
    })
    assert cat_resp["result"]["isError"] is False
    cat_data = json.loads(cat_resp["result"]["content"][0]["text"])
    assert "tiktok_punch" in cat_data["audio_master_presets"]
    assert "tiktok_shop" in cat_data["compliance_profiles"]

    comp_resp = mcp_mod.handle_rpc_request({
        "jsonrpc": "2.0", "id": 4, "method": "tools/call",
        "params": {"name": "autocute_compliance_check", "arguments": {"script": "ขาวถาวรใน 3 วัน แอดไลน์", "profile": "tiktok_shop"}},
    })
    comp_data = json.loads(comp_resp["result"]["content"][0]["text"])
    assert comp_data["passed"] is False and comp_data["blocker_count"] >= 2

    # Deterministic fallback: empty key ring forces the no-API highlight windows path
    segs = [
        {"start": 0.0, "end": 8.0, "text": "ทักทายทุกคน"},
        {"start": 8.0, "end": 18.0, "text": "ซอสเคลือบไก่เผ็ด x2 แค่คลุกก็หอมฉ่ำ"},
        {"start": 18.0, "end": 30.0, "text": "อร่อยเข้มข้นเหมือนที่ร้าน"},
        {"start": 30.0, "end": 42.0, "text": "สรุปวิธีทำง่ายๆ ภายใน 1 นาที"},
    ]
    hls = select_viral_highlights(segs, 42.0, count=2, min_sec=10.0, max_sec=20.0, key_ring=ApiKeyRing([]))
    assert len(hls) == 2
    assert all(h["end"] > h["start"] for h in hls)


def test_chat_mcp_exposes_and_dispatches_tts_style_and_inline_tags(monkeypatch, tmp_path):
    import importlib.util

    monkeypatch.setenv("AUTOCUTE_SKIP_WHISPER_WARM", "1")
    spec = importlib.util.spec_from_file_location("mcp_delivery_test", REPO_ROOT / "scripts" / "mcp_server.py")
    assert spec and spec.loader
    mcp_mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mcp_mod)
    tools = {item["name"]: item["inputSchema"]["properties"] for item in mcp_mod.TOOLS}
    for name in ("autocute_audition", "autocute_render", "autocute_patch"):
        assert "tts_tagged_text" in tools[name]
    assert "tone_profile" in tools["autocute_render"]
    assert "delivery_style" in tools["autocute_render"]

    script = "ไฟติดครบทุกดวง ใครสนใจ กดตะกร้าด้านล่างได้เลยนะ"
    tagged = "ไฟติดครบทุกดวง <short pause> ใครสนใจ กดตะกร้าด้านล่างได้เลยนะ"
    monkeypatch.setattr(mcp_mod, "run_autocute", lambda config: config)
    config = mcp_mod._dispatch_tool("autocute_render", {
        "input_path": str(tmp_path / "input"),
        "output_dir": str(tmp_path / "output"),
        "script": script,
        "tts_tagged_text": tagged,
        "tone_profile": "high_energy",
        "delivery_style": "Accent the reveal, then soften the CTA.",
    })
    assert config.script_override == script
    assert config.tts_tagged_text == tagged
    assert config.tone_profile == "high_energy"
    assert config.delivery_style == "Accent the reveal, then soften the CTA."


def test_kinetic_text_enter_exit_animations(tmp_path: Path):
    from sj88_autocute.cover import append_opening_cover_ass, append_visual_callouts_ass
    from sj88_autocute.subtitles import write_ass
    from sj88_autocute.text_anim import TEXT_ANIM_PRESETS, build_animated_dialogues

    assert {"slide_alt", "slide_lr", "slide_rl", "whip_pan", "slide_up", "drop_in", "zoom_pop", "pop", "none"} <= set(TEXT_ANIM_PRESETS)

    # 1. Exact enter + exit centisecond abutment (zero gap, zero double-draw)
    pair = build_animated_dialogues(
        layer=3, start=0.0, end=3.0, x=540, y=300, align=5,
        width=1080, height=1920, base_tags=r"\fs60", enter_text="ซอสเผ็ด X2",
        preset="slide_lr", role="cover",
    )
    assert len(pair) == 2
    p1_end = pair[0].split(",")[2]
    p2_start = pair[1].split(",")[1]
    assert p1_end == p2_start  # seamless handoff!
    assert r"\move(" in pair[0] and r"\move(" in pair[1]

    # 2. Whip-pan uses kinetic \fax shear on text, NEVER on \p1 vector shapes
    whip_txt = build_animated_dialogues(
        layer=3, start=0.0, end=3.0, x=540, y=300, align=5,
        width=1080, height=1920, base_tags=r"\fs60", enter_text="ต้องลอง!",
        preset="whip_pan", role="cover", is_shape=False,
    )
    whip_shp = build_animated_dialogues(
        layer=1, start=0.0, end=3.0, x=100, y=200, align=7,
        width=1080, height=1920, base_tags=r"\p1", enter_text="m 0 0 l 100 0 100 50 0 50",
        preset="whip_pan", role="cover", is_shape=True,
    )
    assert r"\fax" in whip_txt[0] and r"\fax" in whip_txt[1]
    assert r"\fax" not in whip_shp[0] and r"\move(" in whip_shp[0]

    # 3. Full cover + callouts + karaoke bilingual subtitles emit synchronized enter/exit moves
    ass = tmp_path / "anim_all.ass"
    cues = [{
        "text": "เผ็ดจัดเต็ม ต้องลอง!",
        "secondary_text": "Full spice! Must try!",
        "start": 0.0,
        "end": 1.4,
        "words": [
            {"text": "เผ็ดจัดเต็ม", "start": 0.0, "end": 0.7, "phrase": True},
            {"text": "ต้องลอง!", "start": 0.7, "end": 1.4, "phrase": True},
        ],
    }]
    sub_meta = write_ass(cues, ass, width=1080, height=1920, text_anim="slide_alt", anim_speed="fast")
    assert sub_meta["text_anim"] == "slide_alt"
    cov = append_opening_cover_ass(
        ass, width=1080, height=1920, duration=10.0,
        lines=["ซอสเคลือบไก่", "เผ็ด X2", "ลองยัง!"],
        style="quality_red_ticket", animate=True, text_anim="slide_alt",
    )
    assert cov["text_anim"] == "slide_alt"
    cals = append_visual_callouts_ass(
        ass, width=1080, height=1920,
        callouts=[{"start": 3.5, "end": 6.0, "text": "ทำง่ายมากกก"}],
        animate=True, text_anim="whip_pan",
    )
    assert len(cals) == 1
    content = ass.read_text(encoding="utf-8")
    # Every moving element splits into enter/hold & exit; opening cover starts solid at Frame 0 (\pos) and flies OUT (\move)!
    assert content.count(r"\move(") >= 16
    cover_l1 = [ln for ln in content.splitlines() if ln.startswith("Dialogue: 3,") and "ซอสเคลือบไก่" in ln]
    assert len(cover_l1) == 2
    assert cover_l1[0].startswith("Dialogue: 3,0:00:00.00,") and r"\pos(" in cover_l1[0] and r"\move(" not in cover_l1[0]
    assert r"\move(" in cover_l1[1]
    # Exit phase of karaoke subtitle must NOT reset \kf tags
    sub_lines = [ln for ln in content.splitlines() if ln.startswith("Dialogue: 0,") and "ต้องลอง!" in ln]
    assert len(sub_lines) == 2
    assert r"\kf" in sub_lines[0] and r"\kf" not in sub_lines[1]


# ---------------------------------------------------------------------------
# SJ88 AutoCute v6 Viral Edition Tests (All 5 New Viral Retention Upgrades)
# ---------------------------------------------------------------------------

def test_v6_viral_hormozi_pill_icons_basket_cta_progress_bar_sfx_and_looks(tmp_path: Path):
    import wave
    from sj88_autocute.audio_dsp import SFX_KINDS, synthesize_sfx_track
    from sj88_autocute.cover import append_basket_cta_ass, append_progress_bar_ass
    from sj88_autocute.media import COLOR_LOOK_PRESETS
    from sj88_autocute.subtitles import SUBTITLE_STYLES, write_ass
    from sj88_autocute.vision_script import HOOK_FRAMEWORKS

    # 1. Hook frameworks & cinematic color look catalogs
    assert {"auto", "pain_to_payoff", "curiosity_gap", "challenge", "secret_hack", "pov_story"} <= set(HOOK_FRAMEWORKS)
    assert {"standard", "appetizing_warm", "viral_vivid", "clean_beauty", "tech_punch", "film_moody"} <= set(COLOR_LOOK_PRESETS)
    assert {"hormozi_pill", "word_bounce"} <= set(SUBTITLE_STYLES)
    assert {"pop", "whoosh", "whoosh_out", "impact_sub", "riser", "ding_cta"} <= set(SFX_KINDS)

    # 2. Hormozi active-word pill + vector reaction icons + bilingual line
    ass = tmp_path / "viral.ass"
    cues = [{
        "text": "เผ็ดจัดเต็ม ต้องลอง!",
        "secondary_text": "Super spicy! Must try!",
        "start": 0.0,
        "end": 1.6,
        "words": [
            {"text": "เผ็ดจัดเต็ม", "start": 0.0, "end": 0.8, "phrase": True},
            {"text": "ต้องลอง!", "start": 0.8, "end": 1.6, "phrase": True},
        ],
    }]
    meta = write_ass(
        cues, ass, width=1080, height=1920, style_id="hormozi_pill",
        platform="tiktok", highlight_keywords="auto", reaction_icons=True,
    )
    assert meta["style"] == "hormozi_pill"
    assert meta["reaction_icons"] == 1
    assert meta["highlighted_keywords"] >= 2

    # 3. Retention Progress Bar + Floating Yellow-Basket CTA Pointer
    pb = append_progress_bar_ass(ass, width=1080, height=1920, duration=12.0)
    bc = append_basket_cta_ass(ass, width=1080, height=1920, duration=12.0, text="กดตะกร้าเหลือง!", platform="tiktok")
    assert pb["applied"] is True and bc["applied"] is True
    ass_txt = ass.read_text(encoding="utf-8")
    assert r"\fscx116\fscy116" in ass_txt  # active-word spring bounce!
    assert r"\t(0,12000,\clip(0,0,1080,10))" in ass_txt  # smooth linear progress bar!
    assert "กดตะกร้าเหลือง!" in ass_txt

    # 4. Rich 6-kind motion-synced SFX synthesis
    sfx_wav = synthesize_sfx_track(
        5.0,
        [(0.04, "impact_sub"), (1.2, "whoosh_out"), (2.0, "pop"), (3.5, "riser"), (4.0, "ding_cta")],
        tmp_path / "rich_sfx.wav",
    )
    with wave.open(str(sfx_wav), "rb") as wf:
        assert wf.getnchannels() == 2 and wf.getframerate() == 48000 and wf.getnframes() == 48000 * 5


def test_batch_job_dirname_sanitizes_path_traversal(tmp_path: Path):
    from sj88_autocute.agent_ops import resolve_under_directory, sanitize_job_dirname

    assert sanitize_job_dirname("../../etc/passwd") == "passwd"
    assert sanitize_job_dirname("..\\..\\Windows\\System32") == "System32"
    assert sanitize_job_dirname("ซอสเผ็ด/X2") == "X2"
    assert sanitize_job_dirname("spicy_review") == "spicy_review"
    assert sanitize_job_dirname("CON") == "_CON"
    assert sanitize_job_dirname("...") == "job"
    assert sanitize_job_dirname("", fallback="job07") == "job07"

    out_root = tmp_path / "outbox"
    out_root.mkdir()
    safe = resolve_under_directory(out_root, sanitize_job_dirname("../escape_me"))
    assert safe == (out_root.resolve() / "escape_me")
    assert str(safe).startswith(str(out_root.resolve()))

    # Nested sanitized segments still cannot climb above root via crafted parts
    nested = resolve_under_directory(out_root, sanitize_job_dirname("sku_a"), sanitize_job_dirname("v1"))
    assert nested == (out_root.resolve() / "sku_a" / "v1")


def test_api_key_ring_cooldown_retry_after_and_sticky_success():
    import time
    from types import SimpleNamespace

    from sj88_autocute.config import ApiKeyRing, parse_retry_after

    assert parse_retry_after("12") == 12.0
    assert parse_retry_after(None) is None
    assert parse_retry_after("not-a-date") is None

    ring = ApiKeyRing(["key-aaa", "key-bbb", "key-ccc"])
    ring.mark_success(1)
    first = [slot for slot, _ in ring.ordered_attempts(max_wait=0)]
    assert first[0] == 1  # sticky preferred slot

    ring.mark_rate_limited(1, retry_after=0.35)
    assert ring.is_available(1) is False
    ready = [slot for slot, _ in ring.ordered_attempts(max_wait=0)]
    assert 1 not in ready and ready  # other keys still usable

    ring.mark_invalid(2)
    assert ring.is_available(2) is False
    remaining = [slot for slot, _ in ring.ordered_attempts(max_wait=0)]
    assert 2 not in remaining and 0 in remaining

    fake_429 = SimpleNamespace(headers={"Retry-After": "2"})
    waited = ring.mark_rate_limited(0, response=fake_429)
    assert waited == 2.0
    assert ring.is_available(0) is False

    # After short cooldown expires, preferred key returns while slot 0 is still cooling
    time.sleep(0.45)
    assert ring.is_available(1) is True
    ring.mark_success(1)
    assert [slot for slot, _ in ring.ordered_attempts(max_wait=0)][0] == 1


def test_dialogue_tts_synthesizes_turns_in_parallel(tmp_path: Path, monkeypatch):
    import threading
    import time
    import wave

    from sj88_autocute.config import ApiKeyRing
    from sj88_autocute.pipeline import _synthesize_single_or_dialogue

    active = 0
    max_active = 0
    lock = threading.Lock()
    call_order: list[str] = []

    def _fake_tts(text, *, voice, tone_profile, delivery_style, tagged_text, target_lang, key_ring, output_wav):
        nonlocal active, max_active
        if text == "หอมฉ่ำมากเลย":
            assert tagged_text == "<gasp> หอมฉ่ำมากเลย"
        else:
            assert tagged_text is None
        with lock:
            active += 1
            max_active = max(max_active, active)
            call_order.append(f"{voice}:{text[:8]}")
        time.sleep(0.08)
        output_wav.parent.mkdir(parents=True, exist_ok=True)
        with wave.open(str(output_wav), "wb") as wf:
            wf.setnchannels(1)
            wf.setsampwidth(2)
            wf.setframerate(24000)
            wf.writeframes(b"\x00\x00" * 2400)
        with lock:
            active -= 1
        return b"", {
            "duration_seconds": 0.1,
            "api_key_slot": 1,
            "voice": voice,
            "style": "test",
        }

    monkeypatch.setattr("sj88_autocute.pipeline_ops.synthesize_tts_38", _fake_tts)

    script = "A: สวัสดีค่ะ ซอสเผ็ดสูตรใหม่\nB: หอมฉ่ำมากเลย\nA: ต้องลองสักครั้ง!"
    receipt = _synthesize_single_or_dialogue(
        script,
        tagged_text=script.replace("หอมฉ่ำมากเลย", "<gasp> หอมฉ่ำมากเลย"),
        voice_a="Zephyr",
        voice_b="Puck",
        dialogue=True,
        tone_profile="tiktok",
        delivery_style="",
        target_lang="th",
        key_ring=ApiKeyRing(["dummy-key"]),
        raw_wav=tmp_path / "dialogue.wav",
        cache_dir=tmp_path / "cache",
    )
    assert receipt["provider"] == "gemini_38_dialogue"
    assert receipt["dialogue_parallel_workers"] == 3
    assert len(receipt["dialogue_turns"]) == 3
    assert [t["speaker"] for t in receipt["dialogue_turns"]] == ["A", "B", "A"]
    assert [t["voice"] for t in receipt["dialogue_turns"]] == ["Zephyr", "Puck", "Zephyr"]
    assert (tmp_path / "dialogue.wav").is_file()
    # Three overlapping sleeps of 0.08s prove concurrency (serial would keep max_active == 1)
    assert max_active >= 2


def test_whisper_warmup_reuses_process_cache(monkeypatch):
    import sys
    import types

    from sj88_autocute import subtitles as sub

    loads: list[tuple[str, str, str]] = []

    class FakeWhisperModel:
        def __init__(self, model_name, device="cpu", compute_type="int8"):
            loads.append((str(model_name), str(device), str(compute_type)))

    fake_fw = types.ModuleType("faster_whisper")
    fake_fw.WhisperModel = FakeWhisperModel
    monkeypatch.setitem(sys.modules, "faster_whisper", fake_fw)
    monkeypatch.setattr(sub, "_WHISPER_CACHE", {})
    monkeypatch.setattr(sub, "_WHISPER_LAST_META", {})

    first = sub.warmup_whisper("tiny", "cpu")
    second = sub.warmup_whisper("tiny", "cpu")
    assert first["ok"] is True and first["cached"] is False
    assert second["cached"] is True
    assert len(loads) == 1
    assert sub.whisper_cache_stats()["count"] == 1

    # CUDA failure should log fallback and still cache a CPU model
    loads.clear()
    monkeypatch.setattr(sub, "_WHISPER_CACHE", {})
    monkeypatch.setattr(sub, "_WHISPER_LAST_META", {})

    class FlakyWhisperModel:
        def __init__(self, model_name, device="cpu", compute_type="int8"):
            if device == "cuda":
                raise RuntimeError("cuda boom")
            loads.append((str(model_name), str(device), str(compute_type)))

    fake_fw.WhisperModel = FlakyWhisperModel
    fell = sub.warmup_whisper("tiny", "cuda")
    assert fell["device"] == "cpu"
    assert fell["cuda_fallback"] is True
    assert loads == [("tiny", "cpu", "int8")]


def test_extract_frames_single_pass_or_parallel(tmp_path: Path):
    from sj88_autocute.config import find_tool
    from sj88_autocute.media import (
        _frame_midpoint_timestamps,
        extract_frames,
        run_subprocess,
    )

    assert _frame_midpoint_timestamps(10.0, 4) == [1.25, 3.75, 6.25, 8.75]

    ffmpeg = find_tool("ffmpeg")
    sample = tmp_path / "sample.mp4"
    gen = run_subprocess([
        ffmpeg, "-y", "-hide_banner", "-loglevel", "error", "-nostdin",
        "-f", "lavfi", "-i", "color=c=red:s=320x240:d=2.0:r=25",
        "-c:v", "libx264", "-pix_fmt", "yuv420p", str(sample),
    ], timeout=60)
    assert gen.returncode == 0 and sample.is_file()

    out_dir = tmp_path / "frames"
    frames = extract_frames(sample, out_dir, count=4, scale_width=160)
    assert len(frames) == 4
    assert [p.name for p in frames] == ["f00.jpg", "f01.jpg", "f02.jpg", "f03.jpg"]
    assert all(p.is_file() and p.stat().st_size > 0 for p in frames)

    opening = extract_frames(sample, tmp_path / "opening", count=3, opening_seconds=1.0, scale_width=160)
    assert len(opening) == 3


