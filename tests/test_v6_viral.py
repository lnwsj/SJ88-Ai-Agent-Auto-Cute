"""SJ88 AutoCute v6 Viral Edition tests: Hormozi pill, icons, basket CTA, progress bar, SFX and looks."""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "src"))




# ---------------------------------------------------------------------------
# SJ88 AutoCute v6 Viral Edition Tests (All 5 New Viral Retention Upgrades)
# ---------------------------------------------------------------------------

def test_cli_help_displays_progress_bar_percentage() -> None:
    result = subprocess.run(
        [sys.executable, str(REPO_ROOT / "scripts" / "autocute.py"), "--help"],
        capture_output=True,
        encoding="utf-8",
        check=True,
    )
    assert "--progress-bar" in result.stdout
    assert "0->100%" in result.stdout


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
