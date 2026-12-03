"""Post-render verification of a TTS-only batch: the stock QA gate plus the checks that matter for this workflow.

Always (0 API):
  per clip and export (tiktok / reels / 1:1) — qa.passed / errors / warnings, LUFS, cue count == phrase count,
  every cue shows the authored Thai + English line, shortest cue, cover placement + product overlap, callouts,
  pacing (voice speed / video tempo), the TTS receipt (slot, seconds, similarity) and — with `--exposure auto` —
  the light: output luma against the exposure target (a clip never comes out darker than it went in).
  --frames DIR   contact sheets to eyeball: key moments (cover, callouts, basket CTA, end card), the subtitle
                 band right before / after cue boundaries, every product FX event (`fx` block) and the censor
                 stickers (`censor` block) of the main output.
With the local Whisper large-v3-turbo (GPU):
  --asr          transcript of the raw TTS take + speaking rate + similarity to the script (spots slurred / rushed
                 takes), and the FINAL mix transcribed -> reference cue times -> offset against the produced SRT
Exit code 1 when a check fails.

usage:
  py -3.11 .agents/skills/sj88-auto-cute/scripts/tts_only_verify.py --content batch.json --out output/<batch> [--frames DIR] [--asr] [STEM ...]
"""
from __future__ import annotations

import argparse
import itertools
import json
import os
import sys
import tempfile
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))
from tts_only_asr import load_large_asr, transcribe, transcribe_chunks, word_anchors  # noqa: E402
from tts_only_common import (  # noqa: E402
    MAX_CUE_CHARS, REPO_ROOT, compact, install_tokenizer, load_content, parse_srt, srt_for, use_utf8_console,
)
from tts_only_speech import cut_sheet, is_speech, noise_report, speech_plan  # noqa: E402

from sj88_autocute.config import detect_thai_font  # noqa: E402
from sj88_autocute.media import find_tool, media_duration, run_subprocess  # noqa: E402
from sj88_autocute.media.exposure import final_target, source_luma  # noqa: E402
from sj88_autocute.qa_verify import text_similarity  # noqa: E402
from sj88_autocute.subtitles import build_cues  # noqa: E402

COVER_OVERLAP_WARN = 0.25  # qa_verify.py warning threshold for `cover_product_overlap`
RUSHED_CHARS_PER_SEC = 12.5  # short-phrase Thai scripts read at 10.2–11.3 chars/s; faster = slurred take
SPEECH_SYNC_TOLERANCE = 1.0  # a speech clip: cue starts vs the recogniser's words on the cut speech track. The reference is
                             # itself one recogniser pass over real speech (round solar: every disagreement over 0.6 s was the
                             # reference's error — the produced cues matched targeted-window transcripts), so 1.0 s is its resolution
LIGHT_TOLERANCE = 14         # luma levels the output may sit under / over its exposure target (overlays, end card)


def resolve(path: str | Path) -> Path:
    candidate = Path(path)
    if candidate.is_absolute() or candidate.is_file():
        return candidate
    return REPO_ROOT / candidate


def load_manifest(out_dir: Path, stem: str) -> dict[str, Any] | None:
    path = out_dir / stem / "manifest.json"
    if not path.is_file():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except ValueError:
        return None


def check_output(stem: str, clip: dict[str, Any], output: dict[str, Any], primary: bool = True) -> tuple[list[str], list[str], str]:
    """Return (failures, warnings, one-line summary) for one export of one clip (`primary` = the main 9:16 export)."""
    failures: list[str] = []
    warnings: list[str] = []
    mp4 = resolve(output["final_mp4"])
    cues = parse_srt(srt_for(mp4, stem))
    phrases = [(" ".join(str(thai).split()), str(english).strip()) for thai, english in clip["phrases"]]
    exact = sum(1 for cue, (thai, english) in zip(cues, phrases) if cue["text"] == thai and cue["secondary_text"] == english)
    qa = output.get("qa") or {}
    if not qa.get("passed") or qa.get("errors"):
        failures.append(f"QA passed={qa.get('passed')} errors={qa.get('errors')}")
    if len(cues) != len(phrases):
        failures.append(f"{len(cues)} cues for {len(phrases)} phrases")
    if exact != min(len(cues), len(phrases)):
        failures.append(f"{min(len(cues), len(phrases)) - exact} cue(s) differ from the authored phrase / English line")
    if any(not cue["secondary_text"] for cue in cues):
        failures.append("cue without English line")
    shortest = min((cue["end"] - cue["start"] for cue in cues), default=0.0)
    if shortest < 0.4:
        warnings.append(f"shortest cue {shortest:.2f}s")
    stacked = sum(1 for earlier, later in zip(cues, cues[1:]) if earlier["end"] > later["start"] + 0.001)   # two lines on screen at once
    if stacked:
        failures.append(f"{stacked} cue pair(s) overlap")
    cover = output.get("cover") or {}
    placement = cover.get("placement") or {}
    overlap = float(placement.get("selected_product_overlap") or 0.0)
    if overlap > COVER_OVERLAP_WARN:
        warnings.append(f"cover covers {overlap:.0%} of a product box")
    if float(placement.get("selected_face_overlap") or 0.0) > 0.15:
        warnings.append("cover covers a face")
    pacing = output.get("pacing") or {}
    if float(pacing.get("effective_voice_speed") or 1.0) >= 1.11:
        warnings.append(f"voice sped up to x{pacing.get('effective_voice_speed')} (script longer than the clip)")
    tts = output.get("tts") or {}
    if tts.get("pronunciation_similarity") is not None and float(tts["pronunciation_similarity"]) < 0.65:
        warnings.append(f"low TTS/ASR similarity {tts['pronunciation_similarity']}")
    audio = qa.get("audio") or {}
    pace = f" | voice x{pacing.get('effective_voice_speed')} tempo {pacing.get('video_tempo')}" if pacing else ""
    wanted_fx = len(clip.get("fx") or [])
    drawn_fx = len(((output.get("branding") or {}).get("product_fx")) or [])
    if wanted_fx and not drawn_fx:
        # the tracked subject may simply be outside a secondary crop (1:1): only the main export is held to it
        (failures if primary else warnings).append(f"none of the {wanted_fx} product FX events was drawn")
    elif drawn_fx < wanted_fx:
        warnings.append(f"{drawn_fx}/{wanted_fx} product FX events drawn (others outside the clip or phrase not found)")
    fx_note = f" | fx {drawn_fx}/{wanted_fx}" if wanted_fx else ""
    censor = (output.get("branding") or {}).get("censor") or {}
    if censor.get("seeds"):
        if not censor.get("applied"):
            failures.append(f"censor: {censor['seeds']} seed(s) given but no sticker was drawn")
        span = float((output.get("final_probe") or {}).get("duration") or 0)
        fx_note += f" | censor {censor.get('covered_seconds', 0):.1f}s"
        if censor.get("applied") and span and censor.get("covered_seconds", 0) < 0.75 * span:
            warnings.append(f"censor stickers cover only {censor['covered_seconds']:.1f}s of {span:.1f}s (badge hidden / blurred in between?)")
    summary = (f"{output.get('platform')} {output.get('aspect')} {float((output.get('final_probe') or {}).get('duration') or 0):.1f}s"
               f" | cues {len(cues)}/{len(phrases)} exact {exact} min {shortest:.2f}s"
               f" | QA passed={qa.get('passed')} warn={qa.get('warnings')}"
               f" | LUFS {audio.get('integrated_lufs')}"
               f" | cover {cover.get('style')} {placement.get('top_percent')}% x{placement.get('scale_factor')} ov {overlap:.2f}"
               f" | callouts {len(output.get('visual_callouts') or [])}{pace}{fx_note}")
    return failures, warnings, summary


def light_check(clip: dict[str, Any], output: dict[str, Any], *, auto_light: bool) -> tuple[list[str], list[str], str]:
    """Output luma against the exposure target; with `--exposure auto` the decision itself must be in the manifest."""
    report = (output.get("branding") or {}).get("exposure") or {}
    ffmpeg = find_tool("ffmpeg")
    source = resolve(clip["input"])
    src_mean = float(report.get("mean_before") or source_luma(ffmpeg, source).mean())
    end_card = float((((output.get("branding") or {}).get("end_card")) or {}).get("duration_seconds") or 0.0)
    footage = max(1.0, media_duration(resolve(output["final_mp4"])) - end_card)   # the end card is a dark blurred still, not the clip
    out_mean = float(source_luma(ffmpeg, resolve(output["final_mp4"]), until=footage).mean())
    note = f" | light out {out_mean:.0f} src {src_mean:.0f}"
    failures: list[str] = []
    warnings: list[str] = []
    if auto_light and not report:
        failures.append("--exposure auto is in the content but the render carries no exposure report (re-render)")
    if report.get("mode") not in (None, "", "off"):
        note += f" {report['mode']} {report.get('filter', '')}"
    target = final_target(src_mean)
    if out_mean < target - LIGHT_TOLERANCE:
        failures.append(f"darker than its exposure target: output luma {out_mean:.0f} vs target {target:.0f} (source {src_mean:.0f})")
    elif out_mean > target + LIGHT_TOLERANCE + 8:
        warnings.append(f"brighter than its exposure target: output luma {out_mean:.0f} vs target {target:.0f}")
    return failures, warnings, note


_GRABS = itertools.count()


def grab(ffmpeg: str, src: Path, ts: float):
    """One frame of `src` at `ts` (a fresh temp file per grab, closed before it is removed; a failed grab is an error)."""
    from PIL import Image

    temp = Path(tempfile.gettempdir()) / f"sj88_verify_{os.getpid()}_{next(_GRABS)}.png"
    res = run_subprocess([ffmpeg, "-y", "-hide_banner", "-loglevel", "error", "-ss", f"{max(0.0, ts):.3f}", "-i", str(src),
                          "-frames:v", "1", "-update", "1", str(temp)], timeout=120)
    if not temp.is_file():
        raise RuntimeError(f"frame grab failed at {ts:.2f}s of {src.name}: {(res.stderr or b'').decode('utf-8', 'replace')[-300:]}")
    with Image.open(temp) as image:
        frame = image.convert("RGB")
    temp.unlink(missing_ok=True)
    return frame


def tile_sheet(tiles: list[tuple[str, Any]], out: Path, *, cols: int, tile_width: int) -> Path:
    from PIL import Image, ImageDraw, ImageFont

    height = round(tile_width * tiles[0][1].height / tiles[0][1].width)
    rows = -(-len(tiles) // cols)
    canvas = Image.new("RGB", (cols * tile_width + (cols - 1) * 6, rows * height + (rows - 1) * 6), "white")
    draw = ImageDraw.Draw(canvas)
    _family, _fonts_dir, thai_ttf = detect_thai_font()  # labels carry Thai cue text
    try:
        font = ImageFont.truetype(str(thai_ttf), max(15, tile_width // 26)) if thai_ttf else ImageFont.load_default()
    except OSError:
        font = ImageFont.load_default()
    for index, (label, image) in enumerate(tiles):
        x, y = (index % cols) * (tile_width + 6), (index // cols) * (height + 6)
        canvas.paste(image.resize((tile_width, height), Image.LANCZOS), (x, y))
        draw.rectangle([x, y, x + tile_width, y + tile_width // 11], fill="black")
        draw.text((x + 6, y + 3), label[:70], fill="yellow", font=font)
    out.parent.mkdir(parents=True, exist_ok=True)
    canvas.save(out, quality=88)
    return out


def _sample_times(duration: float, count: int) -> list[float]:
    """Up to `count` timestamps spread over the clip (about one per second, never past the end)."""
    step = max(1.0, duration / max(1, count))
    times, current = [], 0.5
    while current <= duration - 0.6 and len(times) < count:
        times.append(round(current, 2))
        current += step
    return times


def frame_sheets(stem: str, clip: dict[str, Any], output: dict[str, Any], frames_dir: Path) -> list[Path]:
    """Key-moment sheet + subtitle-band sheet around cue boundaries of the main output."""
    ffmpeg = find_tool("ffmpeg")
    mp4 = resolve(output["final_mp4"])
    duration = float((output.get("final_probe") or {}).get("duration") or media_duration(mp4))
    voice_end = float(((output.get("tts") or {}).get("dsp") or {}).get("duration_seconds") or duration)
    moments = [0.3, 1.2, 2.7, 3.2] + [float(item["start"]) + 0.4 for item in clip["callouts"]]
    moments += [max(1.6, voice_end - 3.2) + 0.3, max(0.0, duration - 1.0), max(0.0, duration - 0.3)]
    moments = [min(ts, max(0.0, duration - 0.25)) for ts in moments]  # a callout may start right before the end
    written = [tile_sheet([(f"t={ts:.1f}s", grab(ffmpeg, mp4, ts)) for ts in moments], frames_dir / f"{stem}_moments.jpg",
                          cols=6, tile_width=330)]

    censor = (output.get("branding") or {}).get("censor") or {}
    if censor.get("applied"):
        tiles = [(f"censor t={ts:.1f}s", grab(ffmpeg, mp4, ts)) for ts in _sample_times(duration, 24)]
        written.append(tile_sheet(tiles, frames_dir / f"{stem}_censor.jpg", cols=8, tile_width=200))
    fx_events = (output.get("branding") or {}).get("product_fx") or []
    if fx_events:
        tiles = [(f"FX {event['kind']} +{offset:.2f}s", grab(ffmpeg, mp4, event["start"] + offset))
                 for event in fx_events for offset in (0.18, min(0.5, (event["end"] - event["start"]) / 2))]
        written.append(tile_sheet(tiles, frames_dir / f"{stem}_fx.jpg", cols=6, tile_width=300))

    cues = parse_srt(srt_for(mp4, stem))
    picks = sorted({round(i * (len(cues) - 1) / 6) for i in range(1, 6)}) if len(cues) > 8 else list(range(1, len(cues)))
    tiles: list[tuple[str, Any]] = []
    for index in picks:
        for offset in (-0.12, 0.12):
            image = grab(ffmpeg, mp4, cues[index]["start"] + offset)
            band = image.crop((0, round(image.height * 0.58), image.width, round(image.height * 0.93)))
            expect = cues[index - 1 if offset < 0 else index]["text"]
            tiles.append((f"{cues[index]['start'] + offset:.2f}s expect: {expect}", band))
    if tiles:
        written.append(tile_sheet(tiles, frames_dir / f"{stem}_sub_sync.jpg", cols=4, tile_width=480))
    return written


def asr_report(stem: str, out_dir: Path, manifest: dict[str, Any], asr, *, speech: bool = False) -> tuple[list[str], list[str]]:
    """Raw take: transcript, speaking rate, similarity; final mix: cue timing offset vs the produced SRT.

    A speech clip (`speech`) keeps the presenter's own voice: it is transcribed window by window, its rate is what it
    is, and a lower transcript similarity is expected (fillers are left out of the subtitles, homophones happen).
    """
    output = manifest["outputs"][0]
    wav = out_dir / stem / ".cache" / stem / "voice_raw.wav"
    if not wav.is_file():
        return [f"raw voice track missing: {wav}"], []
    recognise = transcribe_chunks if speech else transcribe
    extra = {"passes": 4} if speech else {}
    tts_text = str(output.get("tts_script") or output.get("display_script") or "")
    text = compact(str(recognise(asr, wav, **extra).get("text", "")))
    seconds = media_duration(wav)
    rate = len(compact(tts_text)) / max(seconds, 0.1)
    similarity = text_similarity(tts_text, text)
    print(f"  - raw {'speech' if speech else 'take'}: {seconds:.1f}s  {rate:.1f} chars/s  similarity {similarity}")
    print(f"    transcript: {text}")
    failures: list[str] = []
    warnings: list[str] = []
    if rate > RUSHED_CHARS_PER_SEC and not speech:
        warnings.append(f"rushed take ({rate:.1f} chars/s > {RUSHED_CHARS_PER_SEC}) — new take with an unhurried tts_style")
    if similarity < (0.5 if speech else 0.6):
        warnings.append(f"transcript far from the subtitle text (similarity {similarity}) — "
                        + ("check the wording of the cues against the clip" if speech else "check the product names by ear"))

    mp4 = resolve(output["final_mp4"])
    # after the voice-over the recogniser hears the end-card music ("ที่สุดที่สุด…"): it would stretch the last cue and
    # fake a 3 s offset, so only the voice-over is compared. A speech clip is compared on its cut speech track (no
    # music): the final mix is too hard to recognise — and where a cue ends between two phrases is a judgement anyway,
    # so a speech clip is judged on its cue STARTS; repeated cue texts are compared in order
    voice_end = float(((output.get("tts") or {}).get("dsp") or {}).get("duration_seconds") or media_duration(mp4))
    anchors = [a for a in word_anchors(recognise(asr, wav if speech else mp4, **extra)) if a[0] <= voice_end + 0.6]
    reference = build_cues(str(output.get("display_script") or ""), anchors, MAX_CUE_CHARS, wordsub=True, tts_script=tts_text)
    trusted = [cue for cue in reference if not speech or all(word.get("heard") for word in cue["words"])]
    produced = parse_srt(srt_for(mp4, stem))
    pending: dict[str, list[dict[str, Any]]] = {}
    for cue in trusted:
        pending.setdefault(compact(cue["text"]), []).append(cue)
    offsets = []
    for cue in produced:
        queue = pending.get(compact(cue["text"]))
        if queue:
            expected = queue.pop(0)
            lead = abs(expected["start"] - cue["start"])
            offsets.append((lead if speech else max(lead, abs(expected["end"] - cue["end"])), cue["text"]))
    offsets.sort(reverse=True)
    limit = SPEECH_SYNC_TOLERANCE if speech else 0.5
    if offsets:
        mean = sum(item[0] for item in offsets) / len(offsets)
        print(f"  - {'speech-track' if speech else 'final-mix'} sync: compared {len(offsets)} cues"
              f"{' of ' + str(len(produced)) if speech else ''}  mean off {mean:.3f}s  max {offsets[0][0]:.3f}s  "
              f">{limit:.1f}s: {sum(1 for item in offsets if item[0] > limit)}  worst {offsets[:3]}")
        if offsets[0][0] > limit:
            failures.append(f"subtitle off by {offsets[0][0]:.2f}s ('{offsets[0][1]}')")
    elif speech:
        warnings.append("subtitle timing could not be checked: no cue fully recognised in the speech track — read the `_sub_sync` sheet")
    return failures, warnings


def main() -> int:
    use_utf8_console()
    parser = argparse.ArgumentParser(description="Verify a TTS-only batch (stock QA + cue/English/pacing checks).")
    parser.add_argument("--content", required=True, help="batch content JSON")
    parser.add_argument("--out", required=True, help="batch output folder used for the render")
    parser.add_argument("--frames", default="", help="also write key-moment + subtitle-boundary contact sheets here")
    parser.add_argument("--asr", action="store_true", help="raw-take transcript + final-mix sync check (local Whisper large, GPU)")
    parser.add_argument("--device", default="cuda:0", help="device for the local Whisper large model")
    parser.add_argument("stems", nargs="*", help="clip stems (default: all)")
    args = parser.parse_args()

    content = load_content(Path(args.content))
    # Compare the final mix using the same Thai word boundaries as the recorded edit.
    install_tokenizer(content.get("extra_tokens"))
    out_dir = Path(args.out)
    asr = None
    failed = False
    for stem in args.stems or list(content["clips"]):
        if stem not in content["clips"]:
            print(f"unknown stem {stem}")
            return 2
        clip = content["clips"][stem]
        speech = is_speech(clip)
        common = [str(a) for a in (content.get("common_args") or [])]
        flags = common + list(clip.get("args") or [])
        auto_light = any(flag == "--exposure" and flags[index + 1:index + 2] == ["auto"] for index, flag in enumerate(flags))
        manifest = load_manifest(out_dir, stem)
        if not manifest or not manifest.get("outputs"):
            print(f"\n===== {stem}: NO RENDER (missing {out_dir / stem / 'manifest.json'})")
            failed = True
            continue
        failures: list[str] = []
        warnings: list[str] = []
        print(f"\n===== {stem}  |  {clip['product']}  |  {len(clip['phrases'])} phrases")
        for output in manifest["outputs"]:
            output_failures, output_warnings, summary = check_output(stem, clip, output, primary=output is manifest["outputs"][0])
            failures += [f"{output.get('platform')}: {problem}" for problem in output_failures]
            warnings += [f"{output.get('platform')}: {problem}" for problem in output_warnings]
            # the light target is the main export's: a secondary crop (1:1) shows a different part of the picture
            light_failures, light_warnings, light_note = light_check(clip, output, auto_light=auto_light) if output is manifest["outputs"][0] else ([], [], "")
            failures += [f"{output.get('platform')}: {problem}" for problem in light_failures]
            warnings += [f"{output.get('platform')}: {problem}" for problem in light_warnings]
            print(f"  - {summary}{light_note}")
        tts = (manifest["outputs"][0].get("tts") or {})
        print(f"  - TTS: {tts.get('provider')} {tts.get('model')} voice {tts.get('voice')} slot#{tts.get('api_key_slot')} "
              f"{tts.get('duration_seconds')}s  similarity {tts.get('pronunciation_similarity')}")
        if speech:
            cleanup = tts.get("audio_cleanup") or {}
            print(f"  - speech clip (own voice): source {float(cleanup.get('source_duration') or 0):.2f}s -> output "
                  f"{float(cleanup.get('kept_seconds') or 0):.2f}s, {len(cleanup.get('cuts') or [])} dead-air cut(s), "
                  f"transcript similarity {tts.get('pronunciation_similarity')}")
            noise_note, noise_warnings = noise_report(stem, manifest, out_dir)
            print(f"  - {noise_note}")
            warnings += noise_warnings
        elif not str(tts.get("provider") or "").startswith("gemini_38"):
            warnings.append(f"voice provider is {tts.get('provider')} (not a TTS 3.8 take)")
        if args.frames:
            for sheet in frame_sheets(stem, clip, manifest["outputs"][0], Path(args.frames)):
                print(f"  - sheet: {sheet}")
            if speech:
                sheet = cut_sheet(resolve(manifest["outputs"][0]["final_mp4"]), speech_plan(stem, clip, common),
                                  Path(args.frames), grab, tile_sheet)
                if sheet:
                    print(f"  - sheet: {sheet}")
        if args.asr:
            asr = asr or load_large_asr(args.device)
            asr_failures, asr_warnings = asr_report(stem, out_dir, manifest, asr, speech=speech)
            failures += asr_failures
            warnings += asr_warnings
        for problem in failures:
            print(f"  FAIL: {problem}")
        for problem in warnings:
            print(f"  warn: {problem}")
        failed = failed or bool(failures)
    print("\nRESULT:", "FAIL" if failed else "PASS")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
