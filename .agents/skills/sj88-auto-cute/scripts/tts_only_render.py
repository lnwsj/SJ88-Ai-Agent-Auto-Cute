"""Render clips through the REAL CLI entry point with the Gemini API used for TTS voice generation ONLY.

What it does (no repository code is modified — everything is an in-process substitute):
  * hand-written content -> `<stem>_draft.json` -> stock `render --from-draft`   (no Gemini Vision call);
  * every Gemini *text* entry point (`_call_gemini_generate` in all 5 modules) is replaced by a blocker and
    httpx refuses any Gemini URL other than the TTS Interactions endpoint, so an accidental Gemini text call
    fails loudly instead of silently spending quota;
  * bilingual subtitles are translated locally from the phrase glossary (no Gemini translation call);
  * `tighten_script_to_fit` keeps the reviewed script (scripts are sized to fit the clip);
  * subtitle timing comes from the local `openai/whisper-large-v3-turbo` (transformers, GPU);
  * TTS 3.8 (`gemini-3.8-flash-tts`) is the only network API — 1 request per clip.

usage:
  py -3.11 .agents/skills/sj88-auto-cute/scripts/tts_only_render.py --content batch.json --out output/<batch> <STEM> [<STEM> ...]
options:
  --force          re-render clips whose manifest already has qa.passed
  --dry-voice WAV  offline rehearsal: use this voice file instead of the TTS API (0 API)
  --reuse-voice    reuse `<out>/<stem>/.cache/<stem>/voice_raw.wav` when script + delivery style are unchanged (0 API)
  --extra TOKEN    extra CLI flag appended for every clip (repeat; e.g. --extra --transition --extra whip)
"""
from __future__ import annotations

import argparse
import copy
import json
import sys
import time
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))  # tts_only_asr sets HF_HUB_OFFLINE=1 (local Whisper cache)
from tts_only_asr import load_large_asr, transcribe, transcribe_chunks, word_anchors  # noqa: E402
from tts_only_common import (  # noqa: E402
    MAX_CUE_CHARS, TTS_MODEL_LABEL, GlossTranslator, clip_args, clip_input, compact, default_common_args, flag_value,
    install_tokenizer, load_content, script_of, use_utf8_console, write_drafts,
)
from tts_only_speech import is_speech, speech_plan  # noqa: E402

from sj88_autocute.audio_dsp import to_output_time, to_source_time  # noqa: E402
from sj88_autocute.config import load_env_files  # noqa: E402
from sj88_autocute.media import media_duration  # noqa: E402
from sj88_autocute.thai_normalizer import normalize_for_tts  # noqa: E402

STATS: dict[str, int] = {"gemini_text_attempts": 0, "tts_calls": 0, "tts_reused": 0, "tts_cache_hits": 0,
                         "cue_translations": 0, "untranslated_cues": 0, "tighten_calls": 0, "sfx_events": 0}
CTX: dict[str, Any] = {"stem": "", "item": None, "translator": None, "cue_times": []}
TTS_TAKE_JSON = "tts_take.json"  # journal of the latest real TTS take, written next to voice_raw.wav


class GeminiTextBlocked(RuntimeError):
    """Raised when any code path tries to use a Gemini text/vision model in this run."""


def block_gemini_text_models() -> None:
    """Replace every Gemini text entry point + guard httpx: only the TTS Interactions endpoint may be called."""
    import httpx

    from sj88_autocute import compliance, highlights, translator
    from sj88_autocute.google_tts_38 import INTERACTIONS_ENDPOINT
    from sj88_autocute.vision_script import gemini_client, script_writer

    def blocked(*_args, **_kwargs):
        STATS["gemini_text_attempts"] += 1
        raise GeminiTextBlocked("Gemini text/vision model call attempted — this workflow allows the Gemini API for TTS only")

    gemini_client._call_gemini_generate = blocked
    for module in (script_writer, compliance, highlights, translator):
        module._call_gemini_generate = blocked

    def guarded(method):
        def send(self, url, *args, **kwargs):
            target = str(url)
            if "generativelanguage.googleapis.com" in target and not target.startswith(INTERACTIONS_ENDPOINT):
                STATS["gemini_text_attempts"] += 1
                raise GeminiTextBlocked(f"blocked Gemini text/vision request: {target.split('?')[0]}")
            return method(self, url, *args, **kwargs)
        return send

    httpx.Client.post = guarded(httpx.Client.post)
    httpx.Client.get = guarded(httpx.Client.get)


def install_local_pipelines(asr, voice_bank: dict[str, tuple[bytes, dict[str, Any]]]) -> None:
    """Install the local substitutes ONCE; the current clip is read from CTX."""
    from sj88_autocute.pipeline import branch_dub, branches, burn, helpers

    def large_anchors(wav_path, _script, *, whisper_model="", whisper_device="", language="th"):
        from sj88_autocute.subtitles import build_cues

        speech = bool(CTX.get("speech"))
        # real speech is transcribed window by window, four windowings pooled: a passage one of them loses is
        # still heard by the others (subtitles.word_align picks the words it can trust)
        result = (transcribe_chunks(asr, Path(wav_path), language=language or "th", passes=4) if speech
                  else transcribe(asr, Path(wav_path), language=language or "th"))
        anchors = word_anchors(result)
        if speech:
            sections = speech_plan(CTX["stem"], CTX["item"], CTX.get("common"))["sections"]
            raw = CTX.get("raw_wav")  # the cut speech track (no music): a second, differently windowed opinion
            if raw and Path(raw).is_file():
                second = word_anchors(transcribe_chunks(asr, Path(raw), language=language or "th", passes=4))
                print(f"[align] {CTX['stem']}: +{len(second)} word anchors from the cut speech track", file=sys.stderr, flush=True)
                # the engine maps what comes back here from source time to the final timeline, so these go back first
                anchors = sorted(anchors + [(to_source_time(sections, a), to_source_time(sections, b), text) for a, b, text in second],
                                 key=lambda anchor: anchor[0])
        final = anchors
        if speech:  # source time -> the final timeline (the engine maps what is returned the same way)
            final = [(a, b, text) for a, b, text in
                     ((to_output_time(sections, start), to_output_time(sections, end), text) for start, end, text in anchors) if b - a >= 0.02]
        print(f"[align] {CTX['stem']}: whisper-large {len(anchors)} word anchors ({Path(wav_path).name})", file=sys.stderr, flush=True)
        # cue start times on the final timeline -> word-synced SFX from the content file (see merge_sfx_events)
        CTX["cue_times"] = [(str(cue["text"]), float(cue["start"]))
                            for cue in build_cues(str(_script or ""), final, MAX_CUE_CHARS, wordsub=True)]
        return anchors, "whisper_words", {
            "model": "openai/whisper-large-v3-turbo", "device": "cuda", "compute_type": "fp16",
            "asr_text": compact(str(result.get("text", ""))) if speech else "".join(anchor[2] for anchor in anchors),
        }

    real_mix_sfx = branch_dub.mix_sfx_into_wav

    def mixed_sfx(voice_wav, events, out_wav, *, sfx_volume=0.20):
        plan = (CTX["item"] or {}).get("sfx") or {}
        events = merge_sfx_events(events, plan, CTX.get("cue_times") or [])
        STATS["sfx_events"] = len(events)
        return real_mix_sfx(voice_wav, events, out_wav, sfx_volume=sfx_volume)

    def keep_script(script, max_chars, **_kwargs):
        # Only reached when the voice overflows the clip; the pipeline then fits by voice speed / video tempo.
        STATS["tighten_calls"] += 1
        print(f"[tighten] {CTX['stem']}: voice overflows (target {max_chars} chars) — keeping the reviewed script",
              file=sys.stderr, flush=True)
        return script

    real_tts = helpers.synthesize_tts_38
    cache: dict[tuple, tuple[bytes, dict[str, Any]]] = {}

    def cached_tts(text, **kwargs):
        key = (compact(str(text)), kwargs.get("voice"), kwargs.get("tone_profile"),
               kwargs.get("delivery_style"), kwargs.get("target_lang"))
        stem = CTX["stem"]
        fresh_take = False
        if key in cache:  # same text requested again (retry / second pass) -> never pay twice
            STATS["tts_cache_hits"] += 1
        elif stem in voice_bank:
            cache[key] = voice_bank[stem]
            STATS["tts_reused"] += 1
            print(f"[tts] {stem}: reusing {voice_bank[stem][1].get('provider')} audio "
                  f"({voice_bank[stem][1].get('duration_seconds')}s, 0 API)", file=sys.stderr, flush=True)
        else:
            audio, receipt = real_tts(text, **kwargs)
            STATS["tts_calls"] += 1
            cache[key] = (audio, copy.deepcopy(receipt))
            fresh_take = True
            print(f"[tts] {stem}: TTS 3.8 call #{STATS['tts_calls']} slot#{receipt.get('api_key_slot')} "
                  f"http={receipt.get('http')} audio={receipt.get('duration_seconds')}s", file=sys.stderr, flush=True)
        audio, receipt = cache[key]
        out = kwargs.get("output_wav")
        if out is not None:
            Path(out).parent.mkdir(parents=True, exist_ok=True)
            Path(out).write_bytes(audio)
            if fresh_take:
                # Journal the take right after the API call: a later crash (e.g. in the burn step) must not
                # cost a second TTS request — `--reuse-voice` reads this file even when no state.json exists.
                Path(out).with_name(TTS_TAKE_JSON).write_text(json.dumps({
                    "tts_text": key[0], "delivery_style": key[3] or "", "voice": key[1], "receipt": receipt,
                    "saved_at": time.strftime("%Y-%m-%d %H:%M:%S")}, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        return audio, copy.deepcopy(receipt)

    def local_translate(cues, target_lang="en", *, key_ring=None):
        translator = CTX["translator"]
        before = (translator.translated, translator.untranslated)
        out = translator(cues, target_lang, key_ring=key_ring)
        STATS["cue_translations"] += translator.translated - before[0]
        STATS["untranslated_cues"] += translator.untranslated - before[1]
        return out

    branch_dub.anchors_from_audio = large_anchors
    branch_dub.mix_sfx_into_wav = mixed_sfx
    branch_dub.tighten_script_to_fit = keep_script
    branches.anchors_from_audio = large_anchors  # original-speech clips (`"audio": "speech"`) align the same way
    branches.mix_sfx_into_wav = mixed_sfx
    burn.translate_cues_bilingual = local_translate
    helpers.synthesize_tts_38 = cached_tts


def reuse_voice(out_dir: Path, stem: str, clip: dict[str, Any], pronunciation: dict[str, str]) -> tuple[bytes, dict[str, Any]] | None:
    """Cached TTS take of a previous render in `out_dir/<stem>`, only when script + delivery style are unchanged."""
    cache = out_dir / stem / ".cache" / stem
    wav = cache / "voice_raw.wav"
    journal = cache / TTS_TAKE_JSON
    if not wav.is_file() or not (journal.is_file() or (cache / "state.json").is_file()):
        return None
    if journal.is_file():
        take = json.loads(journal.read_text(encoding="utf-8"))
        spoken, style, voice = str(take.get("tts_text", "")), str(take.get("delivery_style") or ""), str(take.get("voice") or "Zephyr")
        receipt: dict[str, Any] = dict(take.get("receipt") or {})
    else:  # renders made before the take journal existed
        state = json.loads((cache / "state.json").read_text(encoding="utf-8"))
        spoken, style, voice = str(state.get("tts_script", "")), str(state.get("delivery_style") or ""), state.get("voice") or "Zephyr"
        receipt = {}
    expected = normalize_for_tts(script_of(clip), pronunciation_map=pronunciation or None).tts_text
    if compact(spoken) != compact(expected):
        print(f"[tts] {stem}: cached voice was spoken from a different script -> new TTS take", file=sys.stderr)
        return None
    if style != str(clip.get("tts_style") or ""):
        print(f"[tts] {stem}: delivery style changed -> new TTS take", file=sys.stderr)
        return None
    receipt = {"provider": "gemini_38_reused", "model": TTS_MODEL_LABEL, "voice": voice,
               "duration_seconds": media_duration(wav), "http": 200, "api_key_slot": None, **receipt}
    manifest = out_dir / stem / "manifest.json"
    if manifest.is_file():
        previous = (json.loads(manifest.read_text(encoding="utf-8")).get("outputs") or [{}])[0].get("tts") or {}
        receipt.update({key: previous[key] for key in (
            "model", "voice", "api_key_slot", "audio_sha256", "script_sha256", "tone_profile", "style", "target_lang") if key in previous})
    return wav.read_bytes(), receipt


def merge_sfx_events(events: list[tuple[float, str]], plan: dict[str, Any], cue_times: list[tuple[str, float]]) -> list[tuple[float, str]]:
    """Apply the content file's optional `sfx` plan to the pipeline's stock SFX events.

    plan = {"remap": {"pop": "boing", ...},   # swap a stock kind for another wherever the pipeline uses it
            "on_phrase": {"สูตรเผ็ด X2": "zip", ...},  # fire a kind when the cue containing that text starts (word-synced)
            "on_phrase_offset": -0.05,        # seconds added to every phrase hit
            "extra": [[1.2, "swish"], ...]}   # absolute seconds on the final timeline
    """
    remap = plan.get("remap") or {}
    merged = [(float(ts), str(remap.get(kind, kind))) for ts, kind in events]
    offset = float(plan.get("on_phrase_offset") or 0.0)
    for needle, kind in (plan.get("on_phrase") or {}).items():
        wanted = compact(needle)  # cue texts drop the spaces between the words of a phrase
        hit = next((start for text, start in cue_times if wanted and wanted in compact(text)), None)
        if hit is not None:
            merged.append((max(0.0, hit + offset), str(kind)))
    merged.extend((max(0.0, float(ts)), str(kind)) for ts, kind in (plan.get("extra") or []))
    return sorted(merged)


def render_done(out_dir: Path, stem: str) -> bool:
    manifest = out_dir / stem / "manifest.json"
    if not manifest.is_file():
        return False
    try:
        outputs = json.loads(manifest.read_text(encoding="utf-8")).get("outputs") or []
    except ValueError:
        return False
    return bool(outputs) and all(item.get("qa", {}).get("passed") and not item["qa"].get("errors") for item in outputs)


def main() -> int:
    use_utf8_console()
    parser = argparse.ArgumentParser(description="Render with the Gemini API for TTS only (in-process driver).")
    parser.add_argument("--content", required=True, help="batch content JSON")
    parser.add_argument("--out", required=True, help="batch output folder, e.g. output/epic (one sub-folder per clip)")
    parser.add_argument("--force", action="store_true", help="re-render even when qa.passed")
    parser.add_argument("--dry-voice", default="", help="offline rehearsal with this voice WAV instead of TTS (0 API)")
    parser.add_argument("--reuse-voice", action="store_true", help="reuse the cached voice take when the script is unchanged (0 API)")
    parser.add_argument("--extra", action="append", default=[], help="extra CLI flag appended for every clip (repeatable)")
    parser.add_argument("--device", default="cuda:0", help="device for the local Whisper large model")
    parser.add_argument("stems", nargs="+", help="clip stems (keys of 'clips' in the content file)")
    args = parser.parse_args()

    content = load_content(Path(args.content))
    if args.dry_voice and args.reuse_voice:
        parser.error("--dry-voice and --reuse-voice are alternatives")
    install_tokenizer(content.get("extra_tokens"))
    load_env_files()
    out_dir = Path(args.out)
    stems = [stem for stem in args.stems if args.force or not render_done(out_dir, stem)]
    for stem in args.stems:
        if stem not in stems:
            print(f"=========== {stem}: already rendered with qa.passed — skip (use --force to redo)")
    unknown = [stem for stem in stems if stem not in content["clips"]]
    if unknown:
        parser.error(f"unknown stem(s) {unknown} — the content file has {list(content['clips'])}")
    if not stems:
        return 0

    from sj88_autocute.cli.main import main as cli_main_entry

    block_gemini_text_models()
    voice_bank: dict[str, tuple[bytes, dict[str, Any]]] = {}
    if args.dry_voice:
        wav = Path(args.dry_voice)
        for stem in stems:
            voice_bank[stem] = (wav.read_bytes(), {"provider": "dry_run", "model": "dry-run (no API)", "voice": "Zephyr",
                                                   "duration_seconds": media_duration(wav), "http": 200, "api_key_slot": None})
    install_local_pipelines(load_large_asr(args.device), voice_bank)

    failures = 0
    for stem in stems:
        clip = content["clips"][stem]
        speech = is_speech(clip)  # the presenter's own voice: dead air cut, no TTS at all
        CTX.update(stem=stem, item=clip, cue_times=[], translator=GlossTranslator(clip["phrases"]), speech=speech)
        if args.reuse_voice and not speech:
            cached = reuse_voice(out_dir, stem, clip, content.get("pronunciation") or {})
            if cached:
                voice_bank[stem] = cached
        draft = write_drafts(content, out_dir / stem, [stem])[stem]
        pronunciation = out_dir / stem / "pronunciation.json"
        common = [str(a) for a in (content.get("common_args") or default_common_args())]
        CTX["common"] = common  # the speech plan (dead-air sections) is read again while aligning
        CTX["raw_wav"] = out_dir / stem / ".cache" / stem / "voice_raw.wav"
        style = ["--delivery-style", str(clip["tts_style"])] if clip.get("tts_style") and not speech else []
        audio = ["--audio-mode", "original", "--mix", "replace"] if speech else []
        sys.argv = ["autocute.py", "render", "--input", str(clip_input(stem, clip)), "--output", str(out_dir / stem),
                    "--from-draft", str(draft), "--pronunciation-file", str(pronunciation), *common, *style, *audio,
                    "--end-card-sub", str(clip["end_card_sub"]), *clip_args(clip), *args.extra]
        effective = clip_args(clip) + list(args.extra)  # later flags win, exactly like the CLI
        print(f"=========== {stem}  {time.strftime('%H:%M:%S')}  {'SPEECH (own voice, 0 TTS)  ' if speech else ''}"
              f"{flag_value(effective, '--cover-style')} / "
              f"{flag_value(effective, '--text-anim')} / {flag_value(effective, '--sub-style')} / "
              f"{flag_value(effective, '--transition', 'cut')}", flush=True)
        try:
            failures += 1 if cli_main_entry() != 0 else 0
        except Exception as exc:
            failures += 1
            print(f"[tts-only] FAILED {stem}: {type(exc).__name__}: {str(exc)[:400]}", file=sys.stderr, flush=True)
        print(f"[tts-only] done {stem}; stats so far: {json.dumps(STATS, ensure_ascii=False)}", flush=True)

    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "_tts_only_stats.json").write_text(json.dumps(STATS, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"ALL DONE {time.strftime('%H:%M:%S')} failures={failures} stats={json.dumps(STATS, ensure_ascii=False)}", flush=True)
    return 1 if failures or STATS["gemini_text_attempts"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
