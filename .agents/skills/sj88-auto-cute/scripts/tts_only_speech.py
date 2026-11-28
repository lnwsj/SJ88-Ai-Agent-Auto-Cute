"""Talking clips of the TTS-only workflow (`"audio": "speech"` in the content file): plan, survey and checks. 0 API.

The presenter's own voice stays in the clip. Dead air is cut by the engine (`audio_dsp.speech.plan_speech`: Silero
voice activity, every pause longer than 0.6 s shortened to 0.35 s, shots of `--seg-min`..`--seg-max` seconds cut at
their quietest points) and the subtitles are the agent's transcript (`phrases`, fillers removed) timed by the local
Whisper large. Callouts, `fx` starts and `sfx.extra` are timed on the OUTPUT timeline, so this tool prints the
source <-> output table and — with `--asr` — the transcript with output timestamps to write them from.

usage:
  py -3.11 tts_only_speech.py --input input/<STEM>.mp4 [--seg-min 2.4 --seg-max 4.2]            # plan of one clip (0 GPU)
  py -3.11 tts_only_speech.py --input input/<STEM>.mp4 --asr [--json output/_frames/<STEM>_asr.json]
  py -3.11 tts_only_speech.py --content output/<batch>/content.json [STEM ...]                  # plan of the batch's speech clips
"""
from __future__ import annotations

import argparse
import json
import sys
import tempfile
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))
from tts_only_common import clip_args, clip_input, flag_value, load_content, use_utf8_console  # noqa: E402

from sj88_autocute.audio_dsp import noise_floor, plan_speech, trim_speech_audio  # noqa: E402
from sj88_autocute.media import find_tool  # noqa: E402

SPEECH_SEG = (2.4, 4.2)  # shot length (seconds) of a talking clip unless --seg-min / --seg-max say otherwise


def is_speech(clip: dict[str, Any]) -> bool:
    """A clip that keeps its own voice (`"audio": "speech"`); every other clip gets a TTS voice-over."""
    return str(clip.get("audio") or "").strip().lower() in {"speech", "original"}


def speech_plan(stem: str, clip: dict[str, Any], common: list[str] | None = None) -> dict[str, Any]:
    """The engine's plan for a talking clip: kept sections, dead-air cuts and the shot plan (source time)."""
    args = [str(a) for a in (common or [])] + clip_args(clip)
    return plan_speech(
        clip_input(stem, clip),
        seg_min=float(flag_value(args, "--seg-min", str(SPEECH_SEG[0]))),
        seg_max=max(float(flag_value(args, "--seg-min", str(SPEECH_SEG[0]))), float(flag_value(args, "--seg-max", str(SPEECH_SEG[1])))),
        trim="--no-trim-silence" not in args,
    )


def print_plan(stem: str, plan: dict[str, Any]) -> None:
    print(f"===== {stem}  source {plan['source_duration']:.2f}s -> output {plan['kept_seconds']:.2f}s  "
          f"({plan['detector']}; speech {plan['speech_seconds']:.1f}s; head -{plan['head']:.2f}s, tail -{plan['tail']:.2f}s)")
    for cut in plan["cuts"]:
        print(f"   dead air cut at output {cut['out']:6.2f}s : source {cut['from']:6.2f} -> {cut['to']:6.2f}  (-{cut['removed']:.2f}s)")
    out = 0.0
    for segment in plan["segments"]:
        print(f"   shot output {out:6.2f}-{out + segment['len']:6.2f}  source {segment['start']:6.2f}-{segment['start'] + segment['len']:6.2f}")
        out += segment["len"]


def survey_words(video: Path, plan: dict[str, Any], device: str = "cuda:0") -> list[list[Any]]:
    """Whisper large word anchors of the trimmed speech (output timeline), transcribed window by window."""
    from tts_only_asr import load_large_asr, transcribe_chunks, word_anchors

    with tempfile.TemporaryDirectory(prefix="sj88_speech_") as tmp:
        wav = Path(tmp) / "speech.wav"
        trim_speech_audio(video, plan["sections"], wav)
        words = word_anchors(transcribe_chunks(load_large_asr(device), wav))
    return [[round(s, 2), round(e, 2), w] for s, e, w in words]


def print_words(words: list[list[Any]]) -> None:
    row: list[str] = []
    for start, end, word in words:
        row.append(f"{start:6.2f}-{end:6.2f} {word}")
        if len(row) == 5:
            print("   " + " | ".join(row))
            row = []
    if row:
        print("   " + " | ".join(row))
    print("   transcript: " + "".join(str(word) for _s, _e, word in words))


def cut_sheet(mp4: Path, plan: dict[str, Any], frames_dir: Path, grab, tile_sheet) -> Path | None:
    """The main output right before / after every dead-air cut (each jump must look deliberate), or None without cuts."""
    if not plan["cuts"]:
        return None
    ffmpeg = find_tool("ffmpeg")
    tiles = []
    for index, cut in enumerate(plan["cuts"], 1):
        for label, when in (("before", cut["out"] - 0.30), ("after", cut["out"] + 0.30)):
            tiles.append((f"cut {index} @{cut['out']:.2f}s (-{cut['removed']:.2f}s) {label}", grab(ffmpeg, mp4, when)))
    return tile_sheet(tiles, frames_dir / f"{mp4.stem.replace('_edited', '')}_cuts.jpg", cols=6, tile_width=240)


def noise_report(stem: str, manifest: dict[str, Any], out_dir: Path) -> tuple[str, list[str]]:
    """The denoiser a talking clip went through and what it did to the noise between phrases: the noise floor of the
    source against the floor of the cut speech track (10th percentile of the pause frames; see `audio_dsp.denoise`)."""
    warnings: list[str] = []
    denoise = (((manifest["outputs"][0].get("tts") or {}).get("audio_cleanup") or {}).get("denoise")) or {}
    tool = {"deepfilternet3": "DeepFilterNet3", "afftdn": "afftdn (FFmpeg)", "off": "off"}.get(denoise.get("tool"), "not recorded")
    note = f"denoise {tool}"
    source = Path(((manifest.get("inputs") or [{}])[0]).get("path") or "")
    track = out_dir / stem / ".cache" / stem / "voice_raw.wav"
    if source.is_file() and track.is_file():
        before, after = noise_floor(source), noise_floor(track)
        if before == before and after == after:  # NaN = no pause to measure in
            note += f" | noise floor {before:.0f} -> {after:.0f} dBFS ({after - before:+.0f} dB)"
            if after > before + 1:
                warnings.append(f"speech track noisier than the source ({before:.0f} -> {after:.0f} dBFS)")
    if denoise.get("fallback_from"):
        warnings.append(f"DeepFilterNet3 failed, afftdn was used: {denoise.get('error')}")
    return note, warnings


def main() -> int:
    use_utf8_console()
    parser = argparse.ArgumentParser(description="Plan / survey a talking clip (its own voice is kept; 0 API).")
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--input", help="one video file")
    source.add_argument("--content", help="batch content JSON (its speech clips)")
    parser.add_argument("--asr", action="store_true", help="also transcribe the trimmed speech (local Whisper large, GPU)")
    parser.add_argument("--json", default="", help="write plan + words to this file (with --input)")
    parser.add_argument("--device", default="cuda:0")
    parser.add_argument("--seg-min", type=float, default=SPEECH_SEG[0], help="shortest shot of a talking clip (default 2.4)")
    parser.add_argument("--seg-max", type=float, default=SPEECH_SEG[1], help="longest shot of a talking clip (default 4.2)")
    parser.add_argument("stems", nargs="*", help="clip stems of the content file (default: every speech clip)")
    args = parser.parse_args()

    if args.input:
        path = Path(args.input)
        plan = speech_plan(path.stem, {"input": str(path), "args": ["--seg-min", str(args.seg_min), "--seg-max", str(args.seg_max)]})
        print_plan(path.stem, plan)
        words = survey_words(path, plan, args.device) if args.asr else []
        if args.asr:
            print_words(words)
        if args.json:
            target = Path(args.json)
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(json.dumps({"plan": plan, "words": words}, ensure_ascii=False, indent=1), encoding="utf-8")
            print(f"   written: {target}")
        return 0

    content = load_content(Path(args.content))
    common = [str(a) for a in (content.get("common_args") or [])]
    stems = args.stems or [stem for stem, clip in content["clips"].items() if is_speech(clip)]
    for stem in stems:
        clip = content["clips"][stem]
        if not is_speech(clip):
            print(f"===== {stem}: not a speech clip (no '\"audio\": \"speech\"') — skipped")
            continue
        plan = speech_plan(stem, clip, common)
        print_plan(stem, plan)
        if args.asr:
            print_words(survey_words(clip_input(stem, clip), plan, args.device))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
