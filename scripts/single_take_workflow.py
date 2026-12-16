#!/usr/bin/env python3
"""Prepare, narrate, verify and export one continuous video per source."""

from __future__ import annotations

import argparse
from datetime import datetime, timedelta, timezone
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import time
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT)]
from scripts.autocute_workflow import EXTENSIONS, atomic_json, canonical_hash, job_lock
from scripts.verify_cta_delivery import check_clip, timed_srt
from sj88_autocute.config import ApiKeyRing
from sj88_autocute.google_tts_38 import (
    INTERACTIONS_ENDPOINT,
    VIP_MAX_TEXT,
    VOICE_TONE_PROFILES,
)
from sj88_autocute.locked_voice import CTA, provider_plan, read, sha_file
from sj88_autocute.locked_voice_media import asr
from sj88_autocute.single_take_media import (
    ENGLISH_CTA,
    audit_audio,
    burn,
    check_cover,
    compare_timeline,
    lock_picture,
    master_and_subtitle,
    still,
    timeline,
)
from sj88_autocute.speech_delivery import prepare_speech_text
from scripts.single_take_report import (
    final_review,
    paired_audio,
    publish_report,
)

SCHEMA = "sj88.autocute.single_take.v1"
STATE = "single_take.json"
MODELS = ("gemini-3.8-flash-tts", "gemini-3.8-flash-lite-tts")
ICT = timezone(timedelta(hours=7))
REQUEST_SPACING = (
    23  # Free-tier Flash allowed three requests per rolling minute in the observed run.
)


def stem(n):
    return f"clip_{int(n):03d}"


def nested(first, second):
    return first.is_relative_to(second) or second.is_relative_to(first)


def inventory(source):
    candidates = (
        sorted(source.iterdir(), key=lambda p: (p.name.casefold(), p.name))
        if source.is_dir()
        else [source]
    )
    files = [p for p in candidates if p.is_file() and p.suffix.lower() in EXTENSIONS]
    if not files:
        raise ValueError(f"No supported source video in {source}")
    rows = [
        {"clip": i, "name": p.name, "path": str(p.resolve()), "sha256": sha_file(p)}
        for i, p in enumerate(files, 1)
    ]
    if len({r["sha256"] for r in rows}) != len(rows):
        raise ValueError(
            "Input contains byte-identical videos. Keep one copy of each source in this batch."
        )
    return rows


def editable(lock):
    return {
        "clip": lock["clip"],
        "picture_sha256": lock["picture_sha256"],
        "product": {"name": "", "evidence": [{"at_s": None, "observed": ""}]},
        "title": "",
        "tone_profile": "tiktok",
        "direction": "",
        "voice": "Kore",
        "google_model": MODELS[0],
        "tagged_text": "",
        "cues": [{"th": "", "en": ""}, {"th": CTA, "en": ENGLISH_CTA}],
    }


def prepare(args):
    source, work, report = (
        args.input.resolve(strict=True),
        args.work.resolve(),
        args.report.resolve(),
    )
    if nested(work, report) or nested(work, source) or nested(report, source):
        raise ValueError("Keep the source, work, and report paths separate")
    rows = inventory(source)
    if not 0 <= args.zoom <= 0.15 or any(not 0 <= v <= 1 for v in args.focus):
        raise ValueError("Zoom percent must be 0..15 and focus coordinates 0..1")
    settings = {
        "input": str(source),
        "work": str(work),
        "report": str(report),
        "rows": rows,
        "zoom": args.zoom,
        "focus": list(args.focus),
        "schema": SCHEMA,
    }
    # Do not let two different jobs claim one report or one work directory.
    with job_lock(work), job_lock(report):
        marker = work / STATE
        owner = report / "job.json"
        if marker.exists() and read(marker) != settings:
            raise ValueError(
                "Source, zoom, or paths differ from the existing job. Choose a new work/report pair."
            )
        if owner.exists() and read(owner).get("work") != str(work):
            raise ValueError("Report folder is already used by another job")
        if not marker.exists() and any(
            p.name != ".workflow.lock" for p in work.iterdir()
        ):
            raise ValueError("New work path must be empty")
        if not owner.exists() and any(
            p.name != ".workflow.lock" for p in report.iterdir()
        ):
            raise ValueError("New report path must be empty")
        atomic_json(marker, settings)
        atomic_json(owner, {"work": str(work), "schema": SCHEMA})
        try:
            review = []
            for row in rows:
                n = row["clip"]
                name = stem(n)
                original = Path(row["path"])
                picture, lockfile = (
                    work / "picture" / f"{name}.mp4",
                    work / "ledger" / f"{name}.json",
                )
                if lockfile.exists():
                    lock = read(lockfile)
                    if (
                        sha_file(picture) != lock["picture_sha256"]
                        or lock["source_sha256"] != row["sha256"]
                    ):
                        raise ValueError(f"Locked picture bytes changed: {name}")
                else:
                    lock = lock_picture(
                        original,
                        picture,
                        zoom=args.zoom,
                        focus_x=args.focus[0],
                        focus_y=args.focus[1],
                    )
                    if sha_file(original) != row["sha256"]:
                        raise ValueError(
                            f"Source changed during preparation: {row['name']}"
                        )
                    lock.update(
                        clip=n,
                        source_path=str(original),
                        source_sha256=row["sha256"],
                        shots=[
                            {
                                "source": row["name"],
                                "start": 0,
                                "end": lock["source_duration"],
                                "source_frame_start": 0,
                                "source_frame_end_exclusive": lock["source_frames"],
                            }
                        ],
                    )
                    atomic_json(lockfile, lock)
                script = work / "scripts" / f"{name}.json"
                if not script.exists():
                    atomic_json(script, editable(lock))
                frames = []
                for index, fraction in enumerate((0, 0.22, 0.45, 0.68, 0.89), 1):
                    ts = min(lock["duration"] * fraction, lock["duration"] - 0.08)
                    jpg = work / "frames" / name / f"{index:02}.jpg"
                    if not jpg.exists():
                        still(picture, max(0, ts), jpg)
                    frames.append({"seek_s": max(0, ts), "file": str(jpg)})
                review.append(
                    {
                        "clip": n,
                        "source": row["name"],
                        "picture": str(picture),
                        "picture_sha256": lock["picture_sha256"],
                        "duration": lock["duration"],
                        "frames": frames,
                        "script": str(script),
                        "new_title_png": str(work / "generated_art" / f"{name}.png"),
                    }
                )
                print(
                    f"{name}: {lock['frames']} frames / {lock['duration']:.3f} s",
                    flush=True,
                )
            atomic_json(work / "review_queue.json", review)
            (work / "generated_art").mkdir(exist_ok=True)
        except (ValueError, OSError, subprocess.SubprocessError) as exc:
            publish_report(settings, problem=f"prepare: {exc}")
            raise
        publish_report(settings)
    return {
        "state": "PICTURE_READY",
        "work": str(work),
        "report": str(report),
        "review_queue": str(work / "review_queue.json"),
        "clips": len(rows),
    }


def checked_job(work):
    work = work.resolve(strict=True)
    job = read(work / STATE)
    if job["schema"] != SCHEMA or Path(job["work"]) != work:
        raise ValueError("Work path does not match the original single-take job")
    report = Path(job["report"]).resolve(strict=True)
    if read(report / "job.json").get("work") != str(work):
        raise ValueError("Report path is bound to another job")
    return job, work, report


def lint_script(locked, script):
    product = script["product"]
    for key, value in (
        ("product.name", product["name"]),
        ("title", script["title"]),
        ("direction", script["direction"]),
    ):
        if not isinstance(value, str) or not value.strip():
            raise ValueError(f"Fill {key} after reviewing the locked picture")
    if "\n" in script["title"] or "\r" in script["title"]:
        raise ValueError("Title PNG text must be on a single line")
    facts = product["evidence"]
    if (
        not isinstance(facts, list)
        or not facts
        or any(
            not isinstance(x.get("at_s"), (float, int))
            or isinstance(x.get("at_s"), bool)
            or not 0 <= x["at_s"] < locked["duration"]
            or not x["observed"].strip()
            for x in facts
        )
    ):
        raise ValueError(
            "Record product evidence with a visible fact and timestamp from the locked picture"
        )
    cues = script["cues"]
    if len(cues) < 2 or cues[-1] != {"th": CTA, "en": ENGLISH_CTA}:
        raise ValueError(
            "Add a sales cue and finish with the defined Thai and English basket CTA"
        )
    for cue in cues:
        for key in ("th", "en"):
            s = cue[key]
            if not isinstance(s, str) or not s.strip() or re.search(r"[\r\n<>]", s):
                raise ValueError(
                    "Each cue needs one line in each language. Put vocal event tags in tagged_text."
                )
        if not re.search(r"[\u0e00-\u0e7f]", cue["th"]) or not re.search(
            r"[A-Za-z]", cue["en"]
        ):
            raise ValueError(
                "Provide Thai narration and its English translation for every cue"
            )
    if any(CTA in c["th"] for c in cues[:-1]):
        raise ValueError("Use a single basket instruction at the end")
    if (
        script["google_model"] not in MODELS
        or script["tone_profile"] not in VOICE_TONE_PROFILES
    ):
        raise ValueError("Use a Google TTS 3.8 model and a supported tone profile")
    text = " ".join(c["th"] for c in cues)
    _, tagged = prepare_speech_text(
        text, script["tone_profile"], script["tagged_text"] or None
    )
    if len(tagged) > VIP_MAX_TEXT:
        raise ValueError("Narration exceeds the Google TTS text limit")
    return tagged


def clip_inputs(work, row, pair):
    name = stem(row["clip"])
    locked = read(work / "ledger" / f"{name}.json")
    source = Path(row["path"])
    if sha_file(source) != row["sha256"] or locked["source_sha256"] != row["sha256"]:
        raise ValueError(f"Source changed: {row['name']}")
    script = read(work / "scripts" / f"{name}.json")
    tagged = lint_script(locked, script)
    # The provider harness reads the same local script. Store generated tags
    # only once, so status or retries do not replace authored wording.
    if not script["tagged_text"]:
        script["tagged_text"] = tagged
        atomic_json(work / "scripts" / f"{name}.json", script)
    plan = provider_plan(work, row["clip"], "google", pair)
    text_part = {
        "type": "text",
        "text": tagged,
        "annotations": [{"type": "speech_metadata", "style": plan["style"]}],
    }
    body = plan["body"]
    if (
        body["input"] != [{"type": "user_input", "content": [text_part]}]
        or body["response_format"]
        != {"type": "audio", "mime_type": "audio/wav", "sample_rate": 24000}
        or body.get("store") is not False
        or set(body)
        != {"model", "input", "generation_config", "response_format", "store"}
    ):
        raise ValueError("Google is authorized here for text-to-audio synthesis only")
    png = work / "generated_art" / f"{name}.png"
    return locked, script, plan, png, check_cover(png)


def clip_numbers(job, numbers):
    allowed = {r["clip"] for r in job["rows"]}
    chosen = numbers or sorted(allowed)
    if len(set(chosen)) != len(chosen) or not set(chosen) <= allowed:
        raise ValueError("Select distinct clip numbers from review_queue.json")
    return chosen


def pair_id(job, n, attempt):
    return f"TAKE_{canonical_hash(job)[:10].upper()}-{n:03d}-{attempt}"


def wait_for_slot(work, model):
    starts, restart = [], 0.0
    for request in (work / "api").glob("*/request.json"):
        if read(request)["body"].get("model") != model:
            continue
        timing, reply = request.with_name("timing.json"), request.with_name(
            "response.json"
        )
        if timing.exists():
            starts.append(
                datetime.fromisoformat(read(timing)["started_at_utc"]).timestamp()
            )
        else:
            starts.append(request.stat().st_mtime)
        if reply.exists() and read(reply).get("http_status") == 429:
            message = read(reply).get("body", {}).get("error", {}).get("message", "")
            # Respect Google's current quota reset; a long wait is reported as BLOCKED.
            if match := re.search(
                r"retry in ((?:\d+h)?(?:\d+m)?(?:\d+(?:\.\d+)?s)?)", message, re.I
            ):
                delay = sum(
                    float(num) * {"h": 3600, "m": 60, "s": 1}[unit.lower()]
                    for num, unit in re.findall(
                        r"(\d+(?:\.\d+)?)([hms])", match[1], re.I
                    )
                )
                restart = max(restart, reply.stat().st_mtime + delay + 2)
    remaining = max(restart, max(starts, default=0) + REQUEST_SPACING) - time.time()
    if remaining > 60:
        ready = datetime.fromtimestamp(time.time() + remaining, ICT).isoformat(
            timespec="seconds"
        )
        raise ValueError(f"Google quota blocks {model} until {ready}")
    if remaining > 0:
        print(f"Waiting {remaining:.1f} seconds for {model}", flush=True)
        time.sleep(remaining)


def generate(work, report, n, pid, attempt, plan, browser_channel):
    if not ApiKeyRing().keys:
        raise ValueError(
            "Set GOOGLE_TTS_API_KEYS in the local .env before running Google TTS"
        )
    wait_for_slot(work, plan["model"])
    command = [
        sys.executable,
        str(ROOT / "scripts" / "qa_picture_first_voice.py"),
        "--work",
        str(work),
        "--report",
        str(report),
        "--runner",
        str(ROOT / "scripts" / "picture_first_voice.py"),
        "--provider",
        "google",
        "--speech-only",
        "--concurrency",
        "1",
        "--browser-channel",
        browser_channel,
        "--pair-prefix",
        pid.split("-")[0],
        "--attempt",
        attempt,
        "--clips",
        str(n),
    ]
    result = subprocess.run(command, cwd=ROOT)
    if result.returncode:
        response = report / "api" / pid / "response.json"
        status = read(response).get("http_status") if response.exists() else None
        raise ValueError(
            f"{pid} failed (HTTP {status}). See the paired request/response; use a new attempt after diagnosis."
        )


def recognize(raw, spoken, path, try_turbo):
    # Local cache only; this workflow's only external inference is Google TTS.
    os.environ["HF_HUB_OFFLINE"] = "1"
    try:
        return asr(raw, spoken, path, allow_second_model=False)
    except ValueError:
        if not try_turbo:
            raise
        return asr(raw, spoken, path, allow_second_model=True)


def finish_clip(job, work, report, row, args, prepared, attempt):
    n = row["clip"]
    pid = pair_id(job, n, attempt)
    lock, script, plan, png, cover = prepared
    bundle = work / "api" / pid
    if not (report / "pairs" / f"{pid}__binding.json").exists():
        if (bundle / "dispatch.lock").exists() or (
            report / "api" / pid / "ui_request.json"
        ).exists():
            raise ValueError(
                f"Attempt {pid} already dispatched. Inspect its artifacts and choose a new --attempt."
            )
        generate(work, report, n, pid, attempt, plan, args.browser_channel)
    raw, binding = paired_audio(work, report, pid, plan)
    wav_hash = sha_file(raw)
    alignment = work / "alignment" / f"{stem(n)}.json"
    overrides = read(alignment) if alignment.exists() else {}
    if overrides and (
        overrides["pair_id"] != pid or overrides["raw_wav_sha256"] != wav_hash
    ):
        raise ValueError(f"{alignment.name} belongs to another take")
    recipe = canonical_hash(
        {
            "schema": SCHEMA,
            "picture": lock["picture_sha256"],
            "wav": wav_hash,
            "script": script,
            "cover": cover,
            "alignment": overrides,
            "render_revision": 2,
        }
    )
    assets = work / "takes" / pid / recipe[:20]
    receipt = assets / "receipt.json"
    if receipt.exists():
        result = read(receipt)
        if result["recipe_sha256"] != recipe or not final_review(result, report):
            raise ValueError(
                f"Render receipt or a playback screenshot changed: {receipt}"
            )
    else:
        recog = recognize(raw, plan["spoken_text"], bundle / "asr.json", args.turbo)
        atomic_json(report / "api" / pid / "asr.json", recog)
        cues, performance = master_and_subtitle(
            raw,
            script,
            recog,
            lock["duration"],
            assets,
            alignment=overrides.get("cue_starts_s"),
        )
        final, title_layout = burn(
            Path(lock["picture_path"]), png, cover, lock["duration"], assets
        )
        video = timeline(final)
        comparison = compare_timeline(timeline(Path(row["path"])), video)
        media = audit_audio(final, assets / "voice.wav")
        cta = check_clip(
            {
                "video": final,
                "cta_wav": assets / "cta.wav",
                "subtitle_srt": assets / "subtitles.srt",
                "cta_text": CTA,
                "start_seconds": cues[-1]["start"],
            }
        )
        cta["video"] = str(final)
        cues_on_disk = timed_srt(
            (assets / "subtitles.srt").read_text(encoding="utf-8-sig")
        )
        if len(cues_on_disk) != len(script["cues"]) or any(
            txt.splitlines() != [terms["th"], terms["en"]]
            for (_, _, txt), terms in zip(cues_on_disk, script["cues"])
        ):
            raise ValueError(
                "Written subtitles differ from the authored bilingual script"
            )
        if not cta["passed"]:
            raise ValueError(f"CTA audio and SRT failed verification: {cta['checks']}")
        if (
            sha_file(Path(row["path"])) != row["sha256"]
            or sha_file(png) != cover["sha256"]
        ):
            raise ValueError("Source or cover changed during rendering")
        result = {
            "clip": n,
            "filename": f"{n:03d}_{Path(row['name']).stem}.mp4",
            "title": script["title"],
            "product": script["product"],
            "source": row["name"],
            "source_sha256": row["sha256"],
            "final": str(final),
            "sha256": sha_file(final),
            "picture_sha256": lock["picture_sha256"],
            "cover_sha256": cover["sha256"],
            "pair_id": pid,
            "recipe_sha256": recipe,
            "script_sha256": canonical_hash(script),
            "alignment_sha256": canonical_hash(overrides),
            "picture": lock["picture_path"],
            "master_sha256": sha_file(assets / "voice.wav"),
            "model": binding["model"],
            "voice": binding["voice"],
            "provider": "google",
            "seconds": float(video.duration),
            "source_seconds": lock["source_duration"],
            "timeline": comparison,
            "zoom": lock["zoom"],
            "cta": cta,
            "raw_wav_sha256": wav_hash,
            "cta_wav_sha256": sha_file(assets / "cta.wav"),
            "srt_sha256": sha_file(assets / "subtitles.srt"),
            "ass_sha256": sha_file(assets / "subtitles.ass"),
            "performance": performance,
            "asr_script_similarity": recog["similarity"],
            "cta_asr_similarity": recog["cta_similarity"],
            "bilingual_cues": len(cues),
            "audio": media,
            "title_layout": title_layout,
        }
        final_review(result, report, cues=cues, browser_channel=args.browser_channel)
        atomic_json(receipt, result)
    atomic_json(work / "selected" / f"{stem(n)}.json", result)
    print(
        f"{pid}: {result['seconds']:.3f} s, {result['timeline']['output_frames']} frames ({result['model']})",
        flush=True,
    )
    return result


def _current_attempt(work, clip):
    current = work / "selected" / f"{stem(clip)}.json"
    return read(current)["pair_id"].split("-")[-1] if current.exists() else "A"


def check_render_environment():
    # Validate the local render/ASR dependencies before a paid synthesis.
    from huggingface_hub import snapshot_download
    from sj88_autocute.single_take_media import ffmpeg

    if not re.search(rb"\bass\b", ffmpeg(["-filters"])):
        raise ValueError("FFmpeg must include its libass subtitle filter")
    try:
        snapshot_download("Systran/faster-whisper-small", local_files_only=True)
    except OSError as exc:
        raise ValueError(
            "Whisper small is missing from the local cache. See the setup section in SINGLE_TAKE_WORKFLOW.md."
        ) from exc


def run(args):
    job, work, report = checked_job(args.work)
    if args.attempt is not None and not re.fullmatch(r"[A-Z0-9_]{1,20}", args.attempt):
        raise ValueError(
            "--attempt must contain 1–20 uppercase letters, digits or underscores"
        )
    clips = clip_numbers(job, args.clips)
    with job_lock(work), job_lock(report):
        prepared = {}
        attempts = {n: args.attempt or _current_attempt(work, n) for n in clips}
        problem = None
        try:
            # Validate all assets for this invocation before making any paid requests.
            for n in clips:
                prepared[n] = clip_inputs(
                    work, job["rows"][n - 1], pair_id(job, n, attempts[n])
                )
            all_hashes = {n: x[4]["sha256"] for n, x in prepared.items()}
            for f in (work / "selected").glob("clip_*.json"):
                previous = read(f)
                all_hashes.setdefault(previous["clip"], previous["cover_sha256"])
            if len(set(all_hashes.values())) != len(all_hashes):
                raise ValueError("Generate a different title PNG for each clip")
            if any(
                not (
                    report / "pairs" / f"{pair_id(job,n,attempts[n])}__binding.json"
                ).exists()
                for n in clips
            ):
                check_render_environment()
            for n in clips:
                finish_clip(
                    job,
                    work,
                    report,
                    job["rows"][n - 1],
                    args,
                    prepared[n],
                    attempts[n],
                )
        except Exception as exc:
            problem = f"run: {type(exc).__name__}: {exc}"
            raise
        finally:
            publish_report(job, problem=problem)
    return read(report / "summary.json")


def export(args):
    job, work, report = checked_job(args.work)
    target = args.output.resolve()
    source = Path(job["input"])
    if nested(target, work) or nested(target, report) or source.is_relative_to(target):
        raise ValueError("Use a separate MP4 folder such as <input>/MP4")
    with job_lock(work), job_lock(report):
        summary = publish_report(job)
        if summary["verdict"] != "PASS":
            raise ValueError(
                f"Export requires all output and paired evidence checks: {report/'summary.json'}"
            )
        rows = [
            read(work / "selected" / f"{stem(r['clip'])}.json") for r in job["rows"]
        ]
        if inventory(source) != job["rows"]:
            raise ValueError("Source inventory changed since preparation")
        save_to = {r["filename"]: r for r in rows}
        target.mkdir(parents=True, exist_ok=True)
        for p in target.iterdir():
            if (
                p.name not in save_to
                or p.is_symlink()
                or not p.is_file()
                or sha_file(p) != save_to[p.name]["sha256"]
            ):
                raise ValueError(f"Export folder contains a different file: {p.name}")
        with TemporaryDirectory(dir=target.parent) as temporary:
            for r in rows:
                staged = Path(temporary) / r["filename"]
                shutil.copyfile(r["final"], staged)
                if sha_file(staged) != r["sha256"]:
                    raise ValueError(f"Incorrect staged copy: {staged.name}")
            for r in rows:
                final = target / r["filename"]
                candidate = Path(temporary) / r["filename"]
                try:
                    if os.name == "nt":
                        candidate.rename(
                            final
                        )  # Windows rename refuses an existing destination.
                    else:
                        os.link(candidate, final)
                except FileExistsError:
                    pass  # Identical bytes are checked below for a rerun.
                if sha_file(final) != r["sha256"]:
                    raise ValueError(f"Incorrect destination copy: {final.name}")
        if set(p.name for p in target.iterdir()) != set(save_to):
            raise ValueError("Published folder differs from the verified MP4 set")
        receipt = {
            "directory": str(target),
            "mp4_only": True,
            "files": [
                {
                    "path": str(target / r["filename"]),
                    "sha256": r["sha256"],
                    "pair_id": r["pair_id"],
                }
                for r in rows
            ],
        }
        atomic_json(report / "delivery.json", receipt)
        return receipt


def main():
    p = argparse.ArgumentParser(description=__doc__)
    commands = p.add_subparsers(dest="command", required=True)
    prep = commands.add_parser(
        "prepare",
        help="Lock full-length picture, apply zoom, and create editable review files",
    )
    prep.add_argument("--input", required=True, type=Path)
    prep.add_argument("--work", required=True, type=Path)
    prep.add_argument("--report", required=True, type=Path)
    prep.add_argument("--zoom-percent", type=float, default=7.0)
    prep.add_argument(
        "--focus", nargs=2, type=float, default=(0.5, 0.5), metavar=("X", "Y")
    )
    render = commands.add_parser(
        "run",
        help="Generate or reuse assistant-authored Google voice takes, render and verify",
    )
    render.add_argument("--work", required=True, type=Path)
    render.add_argument("--clips", type=int, nargs="+")
    render.add_argument(
        "--attempt",
        help="Use A for new clips, the selected take for completed clips, or supply a new ID",
    )
    render.add_argument(
        "--turbo",
        action="store_true",
        help="Use a locally cached Whisper large-v3-turbo for a second ASR pass when needed",
    )
    render.add_argument(
        "--browser-channel", default="chrome", choices=["chrome", "msedge"]
    )
    status = commands.add_parser(
        "status",
        help="Show selected media/attempt status and refresh the report without Google requests",
    )
    status.add_argument("--work", required=True, type=Path)
    push = commands.add_parser(
        "export",
        help="Copy the verified MP4-only batch to a new or matching destination",
    )
    push.add_argument("--work", required=True, type=Path)
    push.add_argument("--output", required=True, type=Path)
    args = p.parse_args()
    try:
        if args.command == "prepare":
            args.zoom = args.zoom_percent / 100
            result = prepare(args)
        elif args.command == "run":
            result = run(args)
        elif args.command == "status":
            job, work, report = checked_job(args.work)
            with job_lock(work), job_lock(report):
                result = publish_report(job)
        else:
            result = export(args)
        print(json.dumps(result, ensure_ascii=False))
        return 0
    except Exception as exc:
        print(
            re.sub(r"AIza[A-Za-z0-9_-]{24,}", "[REDACTED]", str(exc)), file=sys.stderr
        )
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
