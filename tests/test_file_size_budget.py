"""Structural guards: every Python file stays within the 400-line budget and the split packages keep their legacy names."""
from __future__ import annotations

import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "src"))

MAX_LINES = 400
CODE_DIRS = ("src", "scripts", "tests")


def python_files() -> list[Path]:
    return sorted(path for folder in CODE_DIRS for path in (REPO_ROOT / folder).rglob("*.py"))


def test_no_python_file_exceeds_400_lines():
    offenders = [
        f"{path.relative_to(REPO_ROOT).as_posix()} ({len(path.read_text(encoding='utf-8').splitlines())} lines)"
        for path in python_files()
        if len(path.read_text(encoding="utf-8").splitlines()) > MAX_LINES
    ]
    assert not offenders, "Python files over the 400-line budget: " + ", ".join(offenders)


def test_split_packages_keep_their_legacy_import_paths():
    """The former flat modules are packages now; every name that existed before must still resolve."""
    from sj88_autocute import audio_dsp, cli, cover, media, mcp, pipeline, subtitles, vision_script

    assert callable(pipeline.run_autocute) and callable(pipeline.run_draft) and callable(pipeline.run_restyle)
    assert callable(pipeline.run_patch) and callable(pipeline.run_translate) and callable(pipeline.run_batch)
    assert callable(pipeline.run_watch) and callable(pipeline._render_overlays_and_burn)
    assert {"review_pill", "quality_red_ticket", "pastel_rose", "multicolor_macaron"} <= set(cover.ALL_COVER_STYLES)
    assert callable(cover.choose_adaptive_cover_layout) and callable(cover.list_cover_styles)
    assert callable(media.render_cut) and callable(media.plan_beat_synced_cuts) and callable(media.mux_video_and_audio)
    assert callable(subtitles.build_cues) and callable(subtitles.write_ass) and callable(subtitles._load_whisper)
    assert callable(subtitles._tokenize) and hasattr(subtitles, "_TOKENIZER") and not hasattr(subtitles, "_missing")
    assert callable(audio_dsp.process_voice_audio) and callable(audio_dsp.mix_sfx_into_wav)
    assert callable(audio_dsp.prepare_original_media) and callable(audio_dsp.concat_dialogue_wavs)
    assert callable(vision_script.analyze_frames_and_write_script) and callable(vision_script._call_gemini_generate)
    assert callable(vision_script.tighten_script_to_fit) and callable(vision_script.parse_dialogue_turns)
    assert callable(cli.main) and callable(cli.build_config) and callable(cli._build_parser)
    assert callable(mcp.main) and callable(mcp.handle_rpc_request) and len(mcp.TOOLS) == 9
