#!/usr/bin/env python3
"""Prepare, render and verify a folder of Shopee videos with text overlays only."""

from __future__ import annotations

import argparse
from dataclasses import asdict
import json
import os
from pathlib import Path
import shutil
import sys
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT)]

from scripts.autocute_workflow import EXTENSIONS, atomic_json, canonical_hash, job_lock
from scripts.shopee_text_report import PairVerificationError, make_report, verify_all
from sj88_autocute.config import detect_thai_font
from sj88_autocute.locked_voice import read, sha_file
from sj88_autocute.shopee_text import (
    PLAN_SCHEMA,
    burn,
    extract_frame,
    inspect_video,
    media_gate,
    prepare_text,
    visual_gate,
)


def paths(args):
    source = args.input.resolve(strict=True)
    if not source.is_dir():
        raise ValueError("--input must be a folder")
    tag = "shopee_text_" + canonical_hash(os.path.normcase(str(source)))[:12]
    work = (args.work or ROOT / "output" / tag).resolve()
    report = (args.report or ROOT / "docs" / "reports" / tag).resolve()
    out = (getattr(args, "output", None) or source / "MP4").resolve()
    for peer in (work, report):
        if peer.is_relative_to(source) or source.is_relative_to(peer):
            raise ValueError("Keep work and report folders separate from the source")
    if work.is_relative_to(report) or report.is_relative_to(work):
        raise ValueError("Use different work and report folders")
    if source.is_relative_to(out) or any(
        out.is_relative_to(p) or p.is_relative_to(out) for p in (work, report)
    ):
        raise ValueError("Use an MP4 destination separate from inputs and evidence")
    return source, work, report, out


def discover(source):
    files = sorted(
        (p for p in source.iterdir() if p.is_file() and p.suffix.lower() in EXTENSIONS),
        key=lambda p: (p.name.casefold(), p.name),
    )
    if not files:
        raise ValueError("Input folder has no direct video files")
    names = [f"{p.stem}_text.mp4".casefold() for p in files]
    if len(set(names)) != len(names):
        raise ValueError(
            "Rename sources with the same stem so their MP4 names do not collide"
        )
    if any(p.resolve().parent != source for p in files):
        raise ValueError("Use actual source files inside the input folder")
    return files


def bind_directory(path, source):
    """Prevent two input folders from writing to the same evidence or work tree."""
    marker = path / "source_folder.json"
    current = {"workflow": PLAN_SCHEMA, "input": str(source)}
    if marker.exists() and read(marker) != current:
        raise ValueError(f"{path} belongs to another source folder")
    atomic_json(marker, current)


def inputs(source):
    media = []
    for path in discover(source):
        digest = sha_file(path)
        picture, geo, video, audio = inspect_video(path)
        media.append((path, digest, picture, geo, video, audio))
    return media


def inventory(media):
    return [
        {
            "name": p.name,
            "source_sha256": digest,
            "output": f"{p.stem}_text.mp4",
            "duration_s": float(pic.duration),
            "frames": pic.frames,
            "audio_tracks": len(audio),
            "geometry": asdict(geo),
        }
        for p, digest, pic, geo, _, audio in media
    ]


def prepare(source, work, report, media):
    rows = inventory(media)
    queue = []
    for i, ((file, _, picture, geometry, _, _), row) in enumerate(zip(media, rows), 1):
        stills = []
        for n, fraction in enumerate((0.04, 0.25, 0.5, 0.75, 0.93), 1):
            t = min(float(picture.pts[-1]), float(picture.duration) * fraction)
            path = work / "frames" / f"{i:03d}_{n}.jpg"
            path.parent.mkdir(parents=True, exist_ok=True)
            extract_frame(file, t, path, geometry, cropped=True)
            stills.append({"seconds": round(t, 4), "path": str(path)})
        queue.append({**row, "frames_3x4": stills})
    atomic_json(work / "review_queue.json", queue)
    draft = work / "text_plan.template.json"
    atomic_json(
        draft, {"schema": PLAN_SCHEMA, "clips": {row["name"]: [] for row in queue}}
    )
    make_report(report, source, [], [], state="PENDING")
    print(f"Review images: {work/'review_queue.json'}")
    print(f"Plan template: {draft}")
    return queue


def load_plan(args, work, media):
    if args.text is not None:
        if args.seconds <= 0:
            raise ValueError("--seconds must be positive")
        lines = [args.text] + ([args.detail] if args.detail is not None else [])
        return {
            p.name: [
                {
                    "start": 0,
                    "end": min(args.seconds, float(pic.duration)),
                    "lines": lines,
                }
            ]
            for p, _, pic, _, _, _ in media
        }
    if args.detail is not None:
        raise ValueError("--detail requires --text")
    plan = args.plan or work / "text_plan.json"
    if not plan.is_file():
        raise ValueError(
            f"Supply --text, or write a plan using the template and pass --plan: {plan}"
        )
    data = read(plan)
    if (
        not isinstance(data, dict)
        or data.get("schema") != PLAN_SCHEMA
        or not isinstance(data.get("clips"), dict)
    ):
        raise ValueError(f"Text plan needs schema {PLAN_SCHEMA} and a clips object")
    expected = {p.name for p, *_ in media}
    present = set(data["clips"])
    if missing := expected - present:
        raise ValueError(f"Plan missing source filenames: {', '.join(sorted(missing))}")
    if extra := present - expected:
        raise ValueError(f"Plan includes unknown filenames: {', '.join(sorted(extra))}")
    return data["clips"]


def check_destination(output, ready):
    if output.exists() and not output.is_dir():
        raise ValueError("MP4 destination is not a directory")
    for p in output.iterdir() if output.exists() else ():
        if p.is_symlink() or not p.is_file() or p.name not in ready:
            raise ValueError(f"MP4 destination contains an unrelated entry: {p.name}")
        if not ready[p.name] or sha_file(p) != ready[p.name]:
            raise ValueError(
                f"MP4 destination contains a different file: {p.name}. Choose another folder."
            )


def deliver(output, receipts):
    ready = {r["filename"]: r["sha256"] for r in receipts}
    check_destination(output, ready)
    output.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=output.parent, prefix=".shopee_text_") as scratch:
        temporary = Path(scratch)
        for r in receipts:
            staged = temporary / r["filename"]
            shutil.copyfile(r["file"], staged)
            if sha_file(staged) != r["sha256"]:
                raise ValueError(f"Staged copy differs for {staged.name}")
        for leaf, digest in ready.items():
            staged, target = temporary / leaf, output / leaf
            try:
                if os.name == "nt":
                    staged.rename(
                        target
                    )  # Windows rename refuses an existing destination.
                else:
                    os.link(staged, target)
            except FileExistsError:
                pass
            if sha_file(target) != digest:
                raise ValueError(f"Delivered file differs for {leaf}")
    check_destination(output, ready)
    if {p.name for p in output.iterdir()} != set(ready):
        raise ValueError("MP4 destination is incomplete")
    return [
        {"clip": r["clip"], "path": str(output / r["filename"]), "sha256": r["sha256"]}
        for r in receipts
    ]


def render(row, report):
    path, expected, picture, geo, stream, audio = row["input"]
    assets, result = row["assets"], row["result"]
    output = assets / result["filename"]
    if sha_file(path) != expected:
        raise ValueError(f"Source changed before render: {path.name}")
    log = report / "logs" / f"{result['key']}_render.log"
    try:
        with TemporaryDirectory(dir=assets) as scratch:
            candidate = Path(scratch) / output.name
            burn(path, picture, stream, audio, assets, candidate)
            measured = media_gate(path, candidate, geo, picture, stream)
            view = visual_gate(
                path,
                candidate,
                geo,
                picture,
                result["cues"],
                report / "media",
                result["key"],
            )
            if sha_file(path) != expected:
                raise ValueError(f"Source changed during render: {path.name}")
            candidate.replace(output)
        result.update(measured, **view, file=str(output), sha256=sha_file(output))
        atomic_json(assets / "receipt.json", result)
        log.write_text(
            f"PASS {path.name}\n{json.dumps(measured,ensure_ascii=False)}\n",
            encoding="utf8",
        )
    except Exception as exc:
        log.write_text(f"FAIL {path.name}\n{exc}\n", encoding="utf8")
        raise
    return result


def cached_result(prepared, report):
    path = prepared["assets"] / "receipt.json"
    if not path.is_file():
        return None
    r = read(path)
    final = prepared["assets"] / r["filename"]
    refs = [r["poster"], *(x["crop"] for x in r["previews"])]
    if (
        r["recipe_sha256"] != prepared["result"]["recipe_sha256"]
        or str(final) != r["file"]
        or not final.is_file()
        or sha_file(final) != r["sha256"]
        or not all((report / f).is_file() for f in refs)
    ):
        return None
    return r


def stage_rows(work, report, media, plan):
    font, _, location = detect_thai_font()
    font_hash = sha_file(location) if location and location.is_file() else None
    report.mkdir(parents=True, exist_ok=True)
    for child in ("logs", "screenshots", "api", "pairs", "media"):
        (report / child).mkdir(exist_ok=True)
    rows = []
    for i, info in enumerate(media, 1):
        path, digest, pic, geometry, _, _ = info
        cues = plan[path.name]
        recipe = canonical_hash(
            {
                "workflow": PLAN_SCHEMA,
                "source": digest,
                "name": path.name,
                "cues": cues,
                "font": font,
                "font_sha256": font_hash,
                "geometry": asdict(geometry),
            }
        )
        key = f"clip_{i:03d}_{recipe[:12]}"
        assets = work / "renders" / key
        try:
            measured_cues = prepare_text(
                assets, geometry, cues, float(pic.duration), font, location
            )
        except ValueError as exc:
            raise ValueError(f"{path.name}: {exc}") from exc
        result = {
            "clip": i,
            "key": key,
            "recipe_sha256": recipe,
            "source": str(path),
            "source_name": path.name,
            "source_sha256": digest,
            "filename": f"{path.stem}_text.mp4",
            "font": font,
            "font_sha256": font_hash,
            "geometry": asdict(geometry),
            "cues": measured_cues,
            "text_sha256": canonical_hash(cues),
        }
        rows.append({"input": info, "assets": assets, "result": result})
    return rows


def run(args, source, work, report, output, media):
    prepared = stage_rows(work, report, media, load_plan(args, work, media))
    cached = [cached_result(row, report) for row in prepared]
    check_destination(
        output,
        {
            row["result"]["filename"]: old["sha256"] if old else None
            for row, old in zip(prepared, cached)
        },
    )
    rendered = []
    for p, old in zip(prepared, cached):
        r = old if old else render(p, report)
        rendered.append(r)
        print(
            f'{r["source_name"]}: {r["output_frames"]} frames / {r["audio_tracks"]} audio track(s)',
            flush=True,
        )
    verified = verify_all(report, rendered, args.browser_channel)
    make_report(report, source, rendered, verified, state="VERIFYING")
    if not all(sha_file(Path(r["source"])) == r["source_sha256"] for r in rendered):
        raise ValueError("An original file changed during the run")
    exported = deliver(output, rendered)
    result = make_report(
        report, source, rendered, verified, delivered=exported, state="PASS"
    )
    print(json.dumps(result, ensure_ascii=False))
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    draft = sub.add_parser(
        "prepare", help="Inventory a folder and extract 3:4 stills for writing a plan"
    )
    execute = sub.add_parser(
        "run", help="Burn text, verify browser/API evidence and export MP4"
    )
    for command in (draft, execute):
        command.add_argument(
            "--input",
            type=Path,
            required=True,
            help="Folder containing the original videos",
        )
        command.add_argument("--work", type=Path)
        command.add_argument("--report", type=Path)
    execute.add_argument(
        "--output", type=Path, help="MP4 destination, defaults to <input>/MP4"
    )
    mode = execute.add_mutually_exclusive_group()
    mode.add_argument("--plan", type=Path, help="Per-file JSON text plan")
    mode.add_argument("--text", help="Opening text shared by all clips")
    execute.add_argument("--detail", help="Optional second opening line with --text")
    execute.add_argument(
        "--seconds", type=float, default=4.2, help="Display time with --text"
    )
    execute.add_argument(
        "--browser-channel", choices=("chrome", "msedge"), default="chrome"
    )
    args = parser.parse_args()
    try:
        source, work, report, output = paths(args)
        with job_lock(work), job_lock(report):
            bind_directory(work, source)
            bind_directory(report, source)
            try:
                media = inputs(source)
                atomic_json(report / "source_inventory.json", inventory(media))
                if args.command == "prepare":
                    prepare(source, work, report, media)
                else:
                    run(args, source, work, report, output, media)
            except Exception as exc:
                state = "FAIL" if isinstance(exc, PairVerificationError) else "BLOCKED"
                make_report(report, source, [], [], state=state, error=str(exc))
                raise
        return 0
    except Exception as exc:
        print(exc, file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
