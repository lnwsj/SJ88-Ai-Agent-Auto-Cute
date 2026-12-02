"""Prepare a fresh local batch, check its sources and writing, or retime callouts from the actual Reel."""
import argparse
import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
import uuid
from pathlib import Path

HERE = Path(__file__).resolve().parent
ENGINE = HERE.parents[1] / "sj88-auto-cute" / "scripts"
ROOT = HERE.parents[3]
sys.path.insert(0, str(ENGINE))
from tts_only_common import clip_args, compact, flag_value, parse_srt, script_of, validate_content
from sj88_autocute.config import VIDEO_SUFFIXES
from sj88_autocute.media import probe_video


def load(path):
    return json.loads(Path(path).read_text(encoding="utf-8-sig"))


def save(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile("w", encoding="utf-8", dir=path.parent, delete=False) as file:
        json.dump(data, file, indent=2, ensure_ascii=False)
        file.write("\n")
        tmp = Path(file.name)
    try:
        os.replace(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)


def sha(path):
    with Path(path).open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def discover(source, recursive):
    if source.is_file():
        candidates = [source]
    elif source.is_dir():
        candidates = source.rglob("*") if recursive else source.iterdir()
    else:
        raise ValueError(f"Source does not exist: {source}")
    files = sorted(p.resolve() for p in candidates if p.is_file() and p.suffix.lower() in VIDEO_SUFFIXES)
    if not files:
        raise ValueError(f"No supported video in {source}")
    if len({p.stem.casefold() for p in files}) != len(files):
        raise ValueError("Duplicate stems: use a separate batch for each conflicting source.")
    return files


def start(batch, source, recursive=False):
    if batch.exists():
        raise ValueError(f"Batch already exists. Resume it or choose a new path: {batch}")
    if source.is_dir() and (batch == source or batch.is_relative_to(source)):
        raise ValueError("Keep the batch outside the source directory.")
    files = discover(source, recursive)
    inventory = {"batch_id": uuid.uuid4().hex, "source": str(source), "recursive": recursive, "clips": {}}
    content = {"batch": batch.name, "extra_tokens": [], "pronunciation": {}, "clips": {}}
    for path in files:
        probe = probe_video(path)
        if min(probe["width"], probe["height"], probe["duration"]) <= 0:
            raise ValueError(f"No usable video stream in {path}")
        rec = {"input": str(path), "source_sha256": sha(path), "duration": float(probe["duration"])}
        inventory["clips"][path.stem] = {**rec, "display_size": [probe["width"], probe["height"]]}
        content["clips"][path.stem] = {
            **rec, "product": "", "end_card_sub": "", "shot_notes": "",
            "phrases": [], "cover_lines": [], "callouts": [], "product_boxes": [],
            "social_pack": {"reels_caption": "", "tiktok_caption": "", "youtube_title": "", "hashtags": []},
            "fx": [], "tts_style": "", "args": ["--audio-mode", "ai", "--mix", "replace", "--voice", "Zephyr",
                "--motion", "dynamic", "--punch-zoom", "--zoom-max", "1.9", "--exposure", "auto"],
        }
    batch.mkdir(parents=True, exist_ok=False)
    save(batch / "sources.json", inventory)
    save(batch / "content.json", content)
    print(f"PREPARED {len(files)} sources in {batch}. Review the frames and fill content.json.")


def current(batch, stem=None):
    inventory, content = load(batch / "sources.json"), load(batch / "content.json")
    if set(content["clips"]) != set(inventory["clips"]):
        raise ValueError("content.json stems differ from sources.json")
    stems = [stem] if stem is not None else list(inventory["clips"])
    for name in stems:
        if name not in inventory["clips"]:
            raise ValueError(f"Unknown stem: {name}")
        row, clip = inventory["clips"][name], content["clips"][name]
        source = Path(row["input"])
        if (Path(clip["input"]).resolve() != source or sha(source) != row["source_sha256"]
                or clip["source_sha256"] != row["source_sha256"] or clip["duration"] != row["duration"]):
            raise ValueError(f"{name}: source path, SHA-256 or duration changed. Start a fresh batch.")
    return inventory, content


def matching_cue(times, call):
    anchor = call.get("anchor", "")
    hits = times.get(anchor, [])
    index = call.get("occurrence", 1)
    if len(hits) > 1 and "occurrence" not in call:
        raise ValueError(f"Repeated anchor {anchor!r}: supply occurrence starting at 1.")
    if type(index) is not int or not 1 <= index <= len(hits):
        raise ValueError(f"No exact occurrence {index} for callout anchor {anchor!r}")
    return hits[index - 1]


def checked_input(batch, data, stem):
    if stem is None:
        return batch / "content.json"
    single = {**data, "clips": {stem: data["clips"][stem]}}
    identity = hashlib.sha256(json.dumps(single, sort_keys=True, ensure_ascii=False).encode()).hexdigest()
    path = batch / "evidence" / "inputs" / stem / (identity + ".json")
    if not path.exists():
        save(path, single)
    return path


def editorial_checks(clip, pronunciation):
    from sj88_autocute.thai_normalizer import normalize_for_tts
    phrases = [compact(pair[0]).casefold() for pair in clip["phrases"]]
    sequences = set()
    for i in range(len(phrases) - 2):
        phrase_group = tuple(phrases[i:i+3])
        if phrase_group in sequences:
            raise ValueError(f"Repeated passage at cue {i+1}: {' / '.join(phrase_group)}. Write a distinct next idea.")
        sequences.add(phrase_group)
    spoken = normalize_for_tts(script_of(clip), pronunciation_map=pronunciation or None).tts_text
    unresolved = re.findall(r"[A-Za-z]+", spoken)
    if unresolved:
        raise ValueError(f"Unresolved spelling in Thai narration: {', '.join(dict.fromkeys(unresolved))}. Use confirmed pronunciation or keep the printed name on screen.")


def suggest_cues(batch, stem, text_file):
    from tts_only_common import cue_report, install_tokenizer
    _, data = current(batch, stem)
    clip = data["clips"][stem]
    paragraph = text_file.read_text(encoding="utf-8-sig").strip() if text_file else script_of(clip)
    if not paragraph.strip():
        raise ValueError("Supply --text-file containing a fresh Thai paragraph for this clip.")
    install_tokenizer(data.get("extra_tokens"))
    phrases = [[paragraph, ""]]
    for _ in range(3):
        regrouped = [[cue["text"], ""] for cue in cue_report({"phrases": phrases})]
        if compact(script_of({"phrases": regrouped})) != compact(paragraph):
            raise ValueError("Chunking changed the Thai text. Inspect punctuation and revise the paragraph.")
        if regrouped == phrases:
            break
        phrases = regrouped
    else:
        raise ValueError("Cue boundaries are unstable. Revise the wording or product vocabulary.")
    dest = batch / "evidence" / "scripts" / (stem + ".suggested.json")
    save(dest, {"phrases": phrases})
    print(f"SUGGESTED {len(phrases)} Thai cues. Translate each English slot and copy the pairs into content.json: {dest}")


def script_preview(batch, stem, short=False):
    from tts_only_common import MAX_CUE_CHARS, cue_report, cue_words, install_tokenizer, natural_fit_window
    from tts_only_check import phrase_problems
    from sj88_autocute.compliance import audit_compliance
    _, data = current(batch, stem)
    clip = data["clips"][stem]
    pairs = clip.get("phrases") or []
    if not clip.get("product") or not clip.get("shot_notes") or not pairs:
        raise ValueError("Fill product, shot_notes and bilingual phrases before previewing.")
    if any(not isinstance(p, list) or len(p) != 2 or not all(isinstance(t, str) and t.strip() for t in p) for p in pairs):
        raise ValueError("Each phrase needs Thai and English.")
    editorial_checks(clip, data.get("pronunciation"))
    install_tokenizer(data.get("extra_tokens"))
    cues = cue_report(clip, max_chars=MAX_CUE_CHARS)
    if [c["text"] for c in cues] != [p[0].strip() for p in pairs] or any(c["mixed"] or not c["english"] for c in cues):
        print("Written: " + " | ".join(p[0] for p in pairs))
        print("Chunked: " + " | ".join(c["text"] for c in cues))
        for phrase, _ in pairs:
            issues = phrase_problems(phrase, MAX_CUE_CHARS)
            if issues:
                print(f"  {phrase}: {' | '.join(cue_words(phrase))} -- {', '.join(issues)}")
        whole = [th for th,_ in pairs if th in data.get("extra_tokens", []) and len(cue_words(th)) == 1]
        if whole:
            raise ValueError("Remove whole subtitle lines from extra_tokens; keep only product vocabulary: " + " / ".join(whole))
        raise ValueError("Revise the adjacent Thai phrases where the two lists differ.")
    caption = script_of(clip)
    audit = audit_compliance({"script": caption}, profile="tiktok_shop")
    if not audit["passed"]:
        raise ValueError("Review script compliance: " + str(audit["violations"]))
    lower, upper = natural_fit_window(clip["duration"])
    length = len(compact(caption))
    fits = lower <= length <= upper
    preview = {"stage": "short_preview" if short else "full_script_preview", "product": clip["product"], "source_sha256": clip["source_sha256"],
               "shot_notes": clip["shot_notes"], "thai": caption, "phrases": pairs, "chars": length,
               "natural_fit_window": [lower, upper], "fits_window": fits}
    dest = batch / "evidence" / "scripts" / (stem + ".json")
    save(dest, preview)
    if not fits and not short:
        raise ValueError(f"Full script is {length} characters; target {lower}–{upper}. Revise the draft at {dest}.")
    label = "SHORT PREVIEW" if short else "SCRIPT READY"
    print(f"{label} {len(cues)} bilingual cues; {length} characters; target {lower}–{upper}; 0 TTS. {dest}")


def check(batch, stem=None):
    _, data = current(batch, stem)
    stems = [stem] if stem else list(data["clips"])
    for name in stems:
        clip = data["clips"][name]
        try:
            invalid = validate_content({"clips": {name: clip}})
        except (TypeError, ValueError, AttributeError) as exc:
            raise ValueError(f"{name}: invalid field structure: {exc}") from exc
        if invalid:
            raise ValueError("\n".join(invalid))
        if not all(str(clip.get(k) or "").strip() for k in ("product", "end_card_sub", "shot_notes")):
            raise ValueError(f"{name}: read frames, then fill product, end_card_sub and shot_notes.")
        if (not clip.get("phrases") or not clip.get("product_boxes") or not clip.get("fx")
                or len(clip["cover_lines"]) != 3 or not 3 <= len(clip["callouts"]) <= 4
                or not clip["social_pack"].get("reels_caption")):
            raise ValueError(f"{name}: incomplete review, cover, 3–4 callouts, product location, FX or caption.")
        editorial_checks(clip, data.get("pronunciation"))
        flags = list(data.get("common_args") or []) + clip_args(clip)
        if any(str(v).split("=",1)[0] in {"--input","--output","--from-draft","--api-key","--api-keys"} for v in flags):
            raise ValueError("Keep source, output, reviewed draft and keys under workflow control.")
        if (clip.get("audio") == "speech" or flag_value(flags, "--audio-mode") != "ai"
                or flag_value(flags, "--mix") != "replace"):
            raise ValueError(f"{name}: this recipe delivers new AI narration. For source speech use sj88-auto-cute.")
        times = {}
        for idx, (thai, _) in enumerate(clip["phrases"]):
            times.setdefault(thai, []).append(idx)
        for call in clip["callouts"]:
            matching_cue(times, call)
    path = checked_input(batch, data, stem)
    command = [sys.executable, str(ENGINE / "tts_only_check.py"), "--content", str(path), "--all", *stems]
    result = subprocess.run(command, cwd=ROOT, capture_output=True)
    report = result.stdout + result.stderr
    target = batch / "evidence" / ("check-" + (stem or "all") + ".log")
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(report)
    print(report.decode("utf-8", errors="replace").strip().split("\n")[-1])
    if result.returncode or b"hard problems=0 " not in report:
        raise ValueError(f"Content check failed. Read {target}")
    print(f"CHECKED {len(stems)} source(s). Full check: {target}")
    return path


def retime(batch, stem):
    _, data = current(batch, stem)
    clip = data["clips"][stem]
    manifest = load(batch / stem / "manifest.json")
    main = manifest["outputs"][0]
    if (Path(manifest["inputs"][0]["path"]).resolve() != Path(clip["input"]).resolve()
            or compact(main["display_script"]) != compact(script_of(clip))):
        raise ValueError("Rendered source or script differs from the requested clip.")
    reel = next(o for o in manifest["outputs"] if o["platform"] == "reels")
    video = Path(reel["final_mp4"])
    if sha(video) != reel["final_sha256"]:
        raise ValueError("Reel file differs from manifest.")
    cues = parse_srt(video.with_suffix(".srt"))
    if [c["text"] for c in cues] != [pair[0] for pair in clip["phrases"]]:
        raise ValueError("Reel SRT does not exactly match the authored phrases.")
    times = {}
    for cue in cues:
        times.setdefault(cue["text"], []).append(cue["start"])
    starts = [round(max(3.30, matching_cue(times, call) - .15), 2) for call in clip["callouts"]]
    changed = []
    for i, (call, at) in enumerate(zip(clip["callouts"], starts)):
        end = min(at + 1.6, cues[-1]["end"] - .20, clip["duration"] - .26)
        if i + 1 < len(starts):
            end = min(end, starts[i + 1] - .31)
        if end - at < .50:
            raise ValueError(f"{stem}: choose a better spaced phrase for {call['text']!r}.")
        changed.append({**call, "start": at, "end": round(end, 2)})
    if changed == clip["callouts"]:
        print("CURRENT: callouts already match this take.")
        return
    backup = batch / "evidence" / f"content-before-retime-{uuid.uuid4().hex}.json"
    save(backup, data)
    clip["callouts"] = changed
    save(batch / "content.json", data)
    print(f"RETIMED {stem}; previous content: {backup}. Re-render in reuse mode.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="action", required=True)
    for name in ("start", "cues", "script", "check", "retime"):
        p = sub.add_parser(name)
        p.add_argument("--batch", type=Path, required=True)
        if name == "start":
            p.add_argument("--input", type=Path, required=True)
            p.add_argument("--recursive", action="store_true")
        else:
            p.add_argument("--stem", required=(name in {"cues", "script", "retime"}))
            if name == "cues":
                p.add_argument("--text-file", type=Path, help="UTF-8 Thai paragraph, or reuse the written phrases")
            if name == "script":
                p.add_argument("--short-preview", action="store_true", help="The user requested a short hook or excerpt")
    a = parser.parse_args()
    batch = a.batch.resolve()
    if a.action == "start":
        start(batch, a.input.resolve(), a.recursive)
    elif a.action == "check":
        check(batch, a.stem)
    elif a.action == "script":
        script_preview(batch, a.stem, a.short_preview)
    elif a.action == "cues":
        suggest_cues(batch, a.stem, a.text_file)
    else:
        from filelock import FileLock
        with FileLock(str(batch / ".retime.lock"), timeout=5):
            retime(batch, a.stem)


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, KeyError, StopIteration) as exc:
        raise SystemExit(f"STOP: {exc}")
