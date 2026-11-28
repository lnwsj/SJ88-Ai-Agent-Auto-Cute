"""v7 motion kit: new kinetic text presets, new SFX kinds, the Teal & Orange look and the content-file SFX plan."""
from __future__ import annotations

import sys
import subprocess
import tempfile
import wave
from pathlib import Path

import numpy as np
from PIL import Image

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "src"))
sys.path.insert(0, str(REPO_ROOT / ".agents" / "skills" / "sj88-auto-cute" / "scripts"))

from sj88_autocute.audio_dsp import SFX_KINDS, synthesize_sfx_track  # noqa: E402
from sj88_autocute.config import find_tool  # noqa: E402
from sj88_autocute.media import COLOR_LOOK_PRESETS  # noqa: E402
from sj88_autocute.text_anim import TEXT_ANIM_PRESETS, build_animated_dialogues  # noqa: E402
import tts_only_render  # noqa: E402


def _phases(preset: str, **overrides) -> tuple[str, str]:
    args = dict(layer=3, start=1.0, end=4.0, x=540, y=960, align=5, width=1080, height=1920,
                base_tags=r"\b1\bord3", enter_text="สวัสดี", preset=preset, role="callout")
    args.update(overrides)
    enter, leave = build_animated_dialogues(**args)
    return enter, leave


def test_new_presets_and_look_are_registered():
    assert {"blur_zoom", "bounce_drop", "flip_in"} <= set(TEXT_ANIM_PRESETS)
    assert "colorbalance" in " ".join(COLOR_LOOK_PRESETS["teal_orange"]["filters"])
    assert {"swish", "boing", "zip", "boom", "ding"} <= set(SFX_KINDS)


def test_blur_zoom_focuses_in_then_blurs_out():
    enter, leave = _phases("blur_zoom")
    assert r"\pos(540,960)" in enter and r"\fscx124\fscy124\blur16\t(0,280,\fscx100\fscy100\blur0)" in enter
    assert r"\pos(540,960)" in leave and r"\blur0\t(0,340,\blur14\fscx64\fscy64)" in leave
    shape_enter, shape_leave = _phases("blur_zoom", is_shape=True)
    assert r"\blur10\t(0,280,\blur0)" in shape_enter and "fscx" not in shape_enter  # shapes keep their \an7 anchor
    assert r"\blur0\t(0,340,\blur10)" in shape_leave


def test_bounce_drop_squashes_on_landing_and_leaps_out():
    enter, leave = _phases("bounce_drop")
    assert r"\move(540,653,540,960,0,280)" in enter  # falls in from 307 px above (vy = 16 % of the height)
    assert r"\t(280,360,\fscx124\fscy76)\t(360,470,\fscx92\fscy112)\t(470,540,\fscx100\fscy100)" in enter
    assert r"\move(540,960,540,653,0,340)" in leave and r"\t(0,120,\fscx86\fscy120)" in leave
    shape_enter, _shape_leave = _phases("bounce_drop", is_shape=True)
    assert r"\move(540,653,540,960,0,280)" in shape_enter and "fscx" not in shape_enter  # pill falls in lockstep


def test_flip_in_rotates_text_but_keeps_shapes_in_place():
    enter, leave = _phases("flip_in")
    assert r"\pos(540,960)" in enter and r"\fry-92\t(0,280,\fry0)" in enter
    assert r"\fry0\t(0,340,\fry92)" in leave
    shape_enter, _shape_leave = _phases("flip_in", is_shape=True)
    assert "fry" not in shape_enter


def test_new_sfx_kinds_are_audible_and_finite():
    for kind in ("swish", "boing", "zip", "boom", "ding"):
        out = synthesize_sfx_track(1.0, [(0.2, kind)], Path(tempfile.gettempdir()) / f"v7_{kind}.wav")
        with wave.open(str(out)) as stream:
            mono = np.frombuffer(stream.readframes(stream.getnframes()), dtype="<i2").astype(np.float32)[::2] / 32768
        assert np.isfinite(mono).all() and 0.15 < float(np.max(np.abs(mono))) < 0.9, kind
        assert float(np.max(np.abs(mono[: int(0.2 * 48000)]))) == 0.0, kind  # silent before the event


def test_sfx_plan_remaps_and_adds_word_synced_hits():
    events = [(0.04, "impact_sub"), (3.3, "pop"), (5.0, "whoosh")]
    plan = {"remap": {"pop": "boing", "impact_sub": "boom"}, "on_phrase": {"X2": "zip", "ไม่มีคำนี้": "ding"},
            "on_phrase_offset": -0.05, "extra": [[0.14, "swish"]]}
    cue_times = [("ซองนี้เลย", 5.1), ("สูตรเผ็ดX2", 7.78)]  # cue text carries no space inside a phrase
    assert tts_only_render.merge_sfx_events(events, plan, cue_times) == [
        (0.04, "boom"), (0.14, "swish"), (3.3, "boing"), (5.0, "whoosh"), (7.73, "zip")]
    assert tts_only_render.merge_sfx_events(events, {}, cue_times) == events


def _mean_luma_after_grade(frame: Path, filters: list[str], out: Path) -> float:
    subprocess.run([find_tool("ffmpeg"), "-y", "-hide_banner", "-loglevel", "error", "-nostdin", "-i", str(frame),
                    "-vf", ",".join([*filters, "format=rgb24"]), "-frames:v", "1", str(out)], check=True)
    rgb = np.asarray(Image.open(out).convert("RGB"), dtype=np.float32)
    return float((0.299 * rgb[..., 0] + 0.587 * rgb[..., 1] + 0.114 * rgb[..., 2]).mean())


def test_teal_orange_look_does_not_dim_the_whole_frame(tmp_path: Path):
    """The first cut (contrast 1.10 + vignette PI/5.5) returned mean luma 92 for a 120-luma source clip."""
    frame = tmp_path / "grey.png"
    Image.new("RGB", (1080, 1920), (128, 128, 128)).save(frame)
    mean = _mean_luma_after_grade(frame, COLOR_LOOK_PRESETS["teal_orange"]["filters"], tmp_path / "graded.png")
    assert 124 <= mean <= 140  # contrast + soft vignette may shift it a little, but the frame must not get darker
