"""Offline checks of a TTS-only content file BEFORE spending any TTS quota (0 API, 0 GPU).

Per clip it prints: script length vs the natural-fit window, how every phrase tokenises, the cue list the stock
WordSub chunker will produce (Thai + local English line), the compliance audit, the exact TTS text and any
Latin letters / digits left for TTS to read. `--write-drafts DIR` also writes the `--from-draft` files.
Exit code 1 while a hard problem remains (mixed / untranslated cue, compliance blocker, invalid box, over-long cover line).

usage:
  py -3.11 .agents/skills/sj88-auto-cute/scripts/tts_only_check.py --content batch.json [--write-drafts DIR] [--all] [STEM ...]
"""
from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))
from tts_only_common import (  # noqa: E402
    CHARS_PER_SEC, MAX_CUE_CHARS, clip_args, clip_duration, compact, cue_report, cue_words, default_common_args,
    flag_value, fx_problem, install_tokenizer, load_content, natural_fit_window, phrase_tokens, script_of, use_utf8_console,
    write_drafts,
)
from tts_only_speech import is_speech, speech_plan  # noqa: E402

from sj88_autocute.audio_dsp import resolve_mode  # noqa: E402
from sj88_autocute.compliance import audit_compliance  # noqa: E402
from sj88_autocute.subtitles.lexicon import _DANGLING_TAIL_WORDS  # noqa: E402
from sj88_autocute.thai_normalizer import normalize_for_tts  # noqa: E402


def phrase_problems(phrase: str, max_chars: int) -> list[str]:
    """Rules of thumb that make the WordSub chunker turn a phrase into exactly one cue."""
    tokens = cue_words(phrase)
    chars = len(compact(phrase))
    last = re.sub(r"[!?,.;:…]+$", "", tokens[-1]).strip()  # same cleanup as the chunker's dangling-tail test
    problems: list[str] = []
    if len(tokens) not in (2, 3):
        problems.append(f"{len(tokens)} tokens (need 2–3)")
    if len(tokens) == 2 and chars < 7:
        problems.append(f"{chars} chars < 7 (2-word cue must be >= 7)")
    if len(tokens) >= 3 and chars > max_chars:
        problems.append(f"{chars} chars > {max_chars} (3-word cue must be <= {max_chars})")
    if last in _DANGLING_TAIL_WORDS:
        problems.append(f"ends with dangling connector '{last}'")
    return problems


def check_clip(stem: str, clip: dict[str, Any], content: dict[str, Any], *, max_chars: int, show_all: bool) -> tuple[list[str], list[str]]:
    """Return (hard problems, warnings) and print the report for one clip."""
    hard: list[str] = []
    warn: list[str] = []
    source_duration = clip_duration(stem, clip)
    duration = source_duration
    script = script_of(clip)
    common = [str(a) for a in (content.get("common_args") or default_common_args())]
    speech = is_speech(clip)
    plan = speech_plan(stem, clip, common) if speech else None
    if plan:  # the transcript is given by the clip: everything timed below lives on the trimmed output timeline
        duration = float(plan["kept_seconds"])
    chars = len(compact(script))
    low, high = natural_fit_window(duration, float(content.get("chars_per_sec", CHARS_PER_SEC)))
    print(f"\n===== {stem}  |  {clip['product']}  |  clip {duration:.2f}s{' (speech clip, own voice)' if speech else ''}  |  "
          f"{len(clip['phrases'])} phrases, {chars} chars" + ("" if speech else f" (natural-fit window {low}–{high})"))
    if plan:
        cuts = ", ".join(f"{cut['out']:.1f}s (-{cut['removed']:.2f}s)" for cut in plan["cuts"]) or "none"
        print(f"   source {plan['source_duration']:.2f}s -> output {duration:.2f}s  ({plan['detector']}; head -{plan['head']:.2f}s, "
              f"tail -{plan['tail']:.2f}s)  dead-air cuts: {cuts}  shots: {len(plan['segments'])}")
    elif not low <= chars <= high:
        side = "long -> pipeline speeds the voice up (>= 1.12x)" if chars > high else "short -> pipeline speeds the video up"
        warn.append(f"script {chars} chars outside natural-fit window {low}–{high} ({side})")

    for thai, english in clip["phrases"]:
        problems = phrase_problems(thai, max_chars)
        if problems or show_all:
            print(f"   tokens {len(phrase_tokens(thai))}: {' | '.join(phrase_tokens(thai))}  {'   <-- ' + '; '.join(problems) if problems else ''}")

    cues = cue_report(clip, max_chars=max_chars)
    mixed = [cue for cue in cues if cue["mixed"]]
    untranslated = [cue for cue in cues if not cue["english"]]
    for cue in cues:
        if show_all or cue["mixed"]:
            print(f"   {'MIXED ' if cue['mixed'] else '      '}{cue['start']:6.2f}  {cue['text']:<24} -> {cue['english'] or '-- NO ENGLISH --'}")
    print(f"   cues: {len(cues)} (phrases {len(clip['phrases'])})  mixed={len(mixed)}  untranslated={len(untranslated)}")
    if mixed:
        hard.append(f"{len(mixed)} cue(s) split a phrase — reword the flagged phrases (2–3 words, see rules above)")
    if untranslated:
        hard.append(f"{len(untranslated)} cue(s) could not be translated locally")
    if len(cues) != len(clip["phrases"]):
        warn.append(f"{len(cues)} cues for {len(clip['phrases'])} phrases (two short phrases were merged into one cue)")

    end_card = flag_value(common + clip_args(clip), "--end-card", "กดตะกร้าเลย!")
    profile = flag_value(common + clip_args(clip), "--compliance", "tiktok_shop")
    audit = audit_compliance({"script": script, "cover_lines": clip["cover_lines"], "callouts": clip["callouts"],
                              "end_card": end_card}, profile=profile)
    print(f"   compliance[{profile}]: passed={audit['passed']} blockers={audit['blocker_count']} warnings={audit['warning_count']}")
    for item in audit["violations"]:
        # a transcript is what the presenter says: it cannot be rewritten, only cut — so a blocker is reported, not enforced
        (hard if item["severity"] == "block" and not speech else warn).append(f"compliance {item['rule_id']} on {item['field']}: '{item['match']}'")
        print(f"      - {item['severity']}: {item['rule_id']} on {item['field']}: '{item['match']}' -> {item['advice']}")

    if speech:
        print(f"   transcript ({chars} chars): the presenter's own words; timing comes from Whisper large at render time")
        tool = resolve_mode(flag_value(common + clip_args(clip), "--speech-denoise", "auto"))
        print(f"   denoise {tool}" + ("" if tool != "afftdn" or flag_value(common + clip_args(clip), "--speech-denoise") == "fftdn"
                                     else "  <- DeepFilterNet3 is not installed: pip install --no-deps deepfilternet==0.5.6 deepfilterlib==0.5.6"))
    else:
        normal = normalize_for_tts(script, pronunciation_map=content.get("pronunciation") or None)
        foreign = re.findall(r"[A-Za-z0-9]+", normal.tts_text)
        print(f"   TTS text ({len(normal.tts_text)} chars): {normal.tts_text}")
        if foreign:
            warn.append(f"TTS will read Latin/digits itself: {foreign} (add them to 'pronunciation' with Thai spelling)")

    for index, line in enumerate(clip["cover_lines"]):
        if len(line) > 22:
            (hard if len(line) > 44 else warn).append(f"cover_lines[{index}] has {len(line)} chars (> 22 gets cramped)")
    previous_end = 0.0
    for index, callout in enumerate(clip["callouts"]):
        text = str(callout["text"])
        if len(text) > 24:
            warn.append(f"callouts[{index}] '{text}' has {len(text)} chars (> 24 may wrap)")
        if float(callout["start"]) < 3.15 or float(callout["end"]) > duration - 0.25:
            warn.append(f"callouts[{index}] {callout['start']}–{callout['end']}s is clipped by the pipeline (needs 3.15..{duration - 0.25:.2f}s)")
        if float(callout["start"]) < previous_end + 0.15:
            warn.append(f"callouts[{index}] overlaps the previous callout")
        previous_end = float(callout["end"])
    if len(clip["product_boxes"]) > 4:
        warn.append("more than 4 product boxes (the pipeline keeps 4)")
    plan = clip.get("sfx") or {}
    if plan:
        from sj88_autocute.audio_dsp import SFX_KINDS

        used = list((plan.get("remap") or {}).values()) + list((plan.get("on_phrase") or {}).values()) + [
            kind for _ts, kind in (plan.get("extra") or [])]
        unknown = sorted({str(k) for k in used if str(k) not in SFX_KINDS})
        if unknown:
            hard.append(f"sfx kinds not in the engine: {unknown} (available: {', '.join(SFX_KINDS)})")
        script_text = compact(script_of(clip))
        for needle in (plan.get("on_phrase") or {}):
            if compact(str(needle)) not in script_text:
                hard.append(f"sfx.on_phrase '{needle}' is not in the voice-over script")
        print(f"   sfx plan: remap={plan.get('remap') or {}} on_phrase={list((plan.get('on_phrase') or {}))} "
              f"extra={len(plan.get('extra') or [])}")
    fx_items = clip.get("fx") or []
    if fx_items:
        spoken = compact(script)
        for index, item in enumerate(fx_items):
            span = float(item.get("dur") or 1.2)
            problem = fx_problem(item)
            if not problem and item.get("at") and compact(str(item["at"])) not in spoken:
                problem = f"'at' phrase '{item['at']}' is not in the voice-over script"
            if not problem and item.get("start") is not None and float(item["start"]) + span > duration + 0.2:
                problem = f"runs past the end of the clip ({float(item['start']) + span:.2f}s > {duration:.2f}s)"
            if problem:
                hard.append(f"fx[{index}]: {problem}")
                continue
            when = f"at '{item['at']}'" if item.get("at") else f"from {float(item['start']):.2f}s"
            print(f"   fx[{index}] {item['kind']:<7} {when:<26} dur {span:.1f}s  box {[round(float(v), 2) for v in item['box']]}")
    censor = clip.get("censor") or []
    for index, item in enumerate(censor):
        if float(item.get("at", -1)) > source_duration:
            hard.append(f"censor[{index}]: seed at {item['at']}s is past the end of the clip ({source_duration:.2f}s)")
        span = "".join(f" {edge} {float(item[edge]):.2f}s" for edge in ("since", "until") if edge in item)
        print(f"   censor[{index}] seed at {float(item['at']):.2f}s{span}  box {[round(float(v), 3) for v in item.get('box', [])]}"
              "  (tracked through the source; a sticker follows it in every export)")
    print(f"   zoom-max {flag_value(common + clip_args(clip), '--zoom-max', '1.26')}  |  "
          f"exposure {flag_value(common + clip_args(clip), '--exposure', 'off')}")
    print(f"   cover lines: {clip['cover_lines']}  |  callouts: {[c['text'] for c in clip['callouts']]}  |  boxes: {len(clip['product_boxes'])}")
    for problem in hard:
        print(f"   HARD: {problem}")
    for problem in warn:
        print(f"   warn: {problem}")
    return hard, warn


def main() -> int:
    use_utf8_console()
    parser = argparse.ArgumentParser(description="Offline checks for a TTS-only content file (0 API).")
    parser.add_argument("--content", required=True, help="batch content JSON")
    parser.add_argument("--write-drafts", default="", help="also write <stem>_draft.json + pronunciation.json here")
    parser.add_argument("--max-chars", type=int, default=MAX_CUE_CHARS, help="subtitle cue width in characters (default 15)")
    parser.add_argument("--all", action="store_true", help="print every cue, not only the problematic ones")
    parser.add_argument("stems", nargs="*", help="clip stems to check (default: all)")
    args = parser.parse_args()

    content = load_content(Path(args.content))
    install_tokenizer(content.get("extra_tokens"))
    stems = args.stems or list(content["clips"])
    hard_total = warn_total = 0
    for stem in stems:
        if stem not in content["clips"]:
            print(f"unknown stem {stem}")
            return 2
        hard, warn = check_clip(stem, content["clips"][stem], content, max_chars=args.max_chars, show_all=args.all)
        hard_total += len(hard)
        warn_total += len(warn)
    if args.write_drafts:
        written = write_drafts(content, Path(args.write_drafts), stems)
        print(f"\ndrafts written: {[str(path) for path in written.values()]} + {Path(args.write_drafts) / 'pronunciation.json'}")
    print(f"\nSUMMARY: {len(stems)} clip(s)  hard problems={hard_total}  warnings={warn_total}")
    return 1 if hard_total else 0


if __name__ == "__main__":
    raise SystemExit(main())
