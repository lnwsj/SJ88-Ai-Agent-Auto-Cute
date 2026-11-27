"""SJ88 AutoCute v3 upgrade tests: platform safe zones, custom covers, alignment, AutoCute Max, social pack."""
from __future__ import annotations

import json
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "src"))

from sj88_autocute.cover import choose_adaptive_cover_layout
from sj88_autocute.thai_normalizer import normalize_for_tts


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
