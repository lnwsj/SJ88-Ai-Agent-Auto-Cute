#!/usr/bin/env python3
"""Export two verified MP4 sets from a folder with an existing basket CTA."""

from __future__ import annotations

import argparse
from datetime import datetime
import os
from pathlib import Path
import shutil
import sys
from tempfile import TemporaryDirectory, gettempdir
import traceback
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT)]

from scripts.autocute_workflow import atomic_json, canonical_hash, job_lock
from scripts.cta_two_sets_media import reference_index, split_clip
from scripts.cta_two_sets_report import ICT, STAGES, report_bundle, verify_pairs
from sj88_autocute.locked_voice import read, sha_file

FOLDERS = ("01_with_cta", "02_without_cta")


def nested(a, b):
    return a.is_relative_to(b) or b.is_relative_to(a)


def discover(source):
    if not source.is_dir():
        raise ValueError("ระบุโฟลเดอร์ MP4 ต้นฉบับด้วย --input")
    clips = sorted(
        (x for x in source.iterdir() if x.is_file() and x.suffix.lower() == ".mp4"),
        key=lambda x: (x.name.casefold(), x.name),
    )
    if not clips:
        raise ValueError("โฟลเดอร์นี้ไม่มีไฟล์ MP4 ที่ระดับแรก")
    if any(x.is_symlink() or x.resolve().parent != source for x in clips):
        raise ValueError("ให้ใช้ไฟล์ MP4 จริงที่อยู่ภายในโฟลเดอร์ต้นฉบับ")
    stems = [x.stem.casefold() for x in clips]
    if len(set(stems)) != len(stems):
        raise ValueError("ชื่อ MP4 ซ้ำเมื่อตัดนามสกุลหรือไม่แยกตัวพิมพ์เล็กใหญ่")
    return clips


def ref_paths(explicit):
    if explicit:
        for p in explicit:
            yield p.resolve(strict=True)
        return
    for directory, leaf in (
        (ROOT / "docs" / "reports", "summary.json"),
        (ROOT / "output", "manifest.json"),
    ):
        yield from sorted(directory.glob(f"*/{leaf}"), reverse=True)


def verify_bindings(rows, pairs, report):
    if len(rows) != len(pairs):
        raise ValueError("ขาดคู่ตรวจ Browser และ API ของบางคลิป")
    for row, pair in zip(rows, pairs):
        pid = row["pair_id"]
        shots = pair["screenshots"]
        if (
            pair["pair_id"] != pid
            or pair["pair_verdict"] != "PASS"
            or not pair["request_id_match"]
            or not pair["mode_text_hash_match"]
            or not pair["checks"]
            or not all(pair["checks"].values())
            or len(shots) != len(STAGES)
        ):
            raise ValueError(f"คู่ตรวจ {pid} ไม่ครบหรือไม่ผ่าน")
        for step, shot in zip(STAGES, shots):
            if (
                step not in Path(shot).stem
                or sha_file(report / shot) != pair["screenshot_sha256"][shot]
            ):
                raise ValueError(f"ภาพหลักฐานของ {pid} เปลี่ยน")
        entries = [
            read(report / pair[k + "_file"]) for k in ("request", "response", "timing")
        ]
        if any(z["pair_id"] != pid or z["request_id"] != pid for z in entries):
            raise ValueError(f"รหัส Browser และ API ของ {pid} ไม่ตรงกัน")
        response = entries[1]
        if (
            response["http_status"] != 200
            or response["body"]["with_cta_sha256"] != row["a_hash"]
            or response["body"]["no_cta_sha256"] != row["b_hash"]
        ):
            raise ValueError(f"SHA-256 ของไฟล์ตรวจ {pid} ไม่ตรงกับผลจาก API")


def verify_contents(root, rows):
    if {x.name for x in root.iterdir()} != set(FOLDERS):
        raise ValueError(f"ปลายทาง {root} ต้องมีสองโฟลเดอร์ของงานนี้")
    for section, letter in zip(FOLDERS, ("a", "b")):
        folder = root / section
        wanted = {Path(r[f"{letter}_path"]).name: r[f"{letter}_hash"] for r in rows}
        if {x.name for x in folder.iterdir()} != set(wanted):
            raise ValueError(f"ไฟล์ MP4 ใน {section} ไม่ตรงกับรายการตรวจ")
        for name, expected in wanted.items():
            file = folder / name
            if file.is_symlink() or not file.is_file() or sha_file(file) != expected:
                raise ValueError(f"SHA-256 ของไฟล์ส่งออก {file} เปลี่ยน")


def run(args):
    source = args.input.resolve()
    output = (args.output or source.with_name(source.name + "_2sets")).resolve()
    stamp = datetime.now(ICT).strftime("%Y%m%d_%H%M%S")
    report = (
        args.report
        or ROOT / "docs" / "reports" / f"cta_two_sets_{stamp}_{uuid4().hex[:6]}"
    ).resolve()
    if any(
        nested(a, b) for a, b in ((source, output), (source, report), (output, report))
    ):
        raise ValueError("ใช้โฟลเดอร์ต้นฉบับ โฟลเดอร์ส่งออก และโฟลเดอร์รายงานแยกกัน")
    report.mkdir(parents=True, exist_ok=False)
    for subdir in ("api", "pairs", "screenshots", "logs", "media"):
        (report / subdir).mkdir()
    print(f"Report: {report}", flush=True)
    paths, rows, pairs, errors = [], [], [], []
    published = False
    try:
        paths = discover(source)
        inventory = {x.name: sha_file(x) for x in paths}
        atomic_json(report / "source_inventory.json", inventory)
        lock_name = canonical_hash(os.path.normcase(str(output)))[:24]
        lock = Path(gettempdir()) / "sj88-cta-two-sets" / lock_name
        # The target lock is shared across checkouts on this machine.
        with job_lock(lock):
            if output.exists():
                raise ValueError(f"ปลายทางมีอยู่แล้ว {output} ให้เลือก --output ใหม่")
            output.parent.mkdir(parents=True, exist_ok=True)
            for binary in ("ffmpeg", "ffprobe"):
                if not shutil.which(binary):
                    raise ValueError(f"ไม่พบ {binary} ใน PATH")
            refs = (
                {}
                if args.mp4_only
                else reference_index(ref_paths(args.reference), inventory.values())
            )
            with TemporaryDirectory(dir=output.parent, prefix=".cta-two-sets-") as tmp:
                temp = Path(tmp)
                ready = temp / "ready"
                for name in FOLDERS:
                    (ready / name).mkdir(parents=True)
                for i, file in enumerate(paths, 1):
                    scratch = temp / f"clip_{i:03d}"
                    scratch.mkdir()
                    try:
                        row = split_clip(
                            file,
                            ready / FOLDERS[0] / file.name,
                            ready / FOLDERS[1] / f"{file.stem}_no_cta.mp4",
                            scratch,
                            report,
                            refs.get(inventory[file.name]),
                            args.ocr_language,
                            args.encoder,
                        )
                        if row["a_hash"] != inventory[file.name]:
                            raise ValueError("ไฟล์ต้นฉบับเปลี่ยนหลังทำรายการ")
                        rows.append(row)
                        atomic_json(
                            report / "media" / f"{scratch.name}_checks.json", row
                        )
                        print(
                            f"{i}/{len(paths)} {file.name} {row['a_seconds']:.3f} -> {row['b_seconds']:.3f} s",
                            flush=True,
                        )
                    except Exception as error:
                        errors.append(f"{file.name} · {error}")
                        (report / "logs" / f"{scratch.name}_blocked.log").write_text(
                            traceback.format_exc(), encoding="utf-8"
                        )
                        print(f"BLOCKED {file.name} · {error}", flush=True)
                if rows:
                    pairs = verify_pairs(rows, report, args.browser_channel)
                    verify_bindings(rows, pairs, report)
                if not errors:
                    verify_contents(ready, rows)
                    if inventory != {x.name: sha_file(x) for x in discover(source)}:
                        raise ValueError("โฟลเดอร์ต้นฉบับเปลี่ยนระหว่างตรวจงาน")
                    if output.exists():
                        raise ValueError("ปลายทางถูกสร้างระหว่างตรวจงาน")
                    ready.rename(output)
                    verify_contents(output, rows)
                    for row in rows:
                        for section, suffix in zip(FOLDERS, ("a", "b")):
                            row[f"{suffix}_path"] = str(
                                output / section / Path(row[f"{suffix}_path"]).name
                            )
                    published = True
    except Exception as error:
        errors.append(str(error))
        (report / "logs" / "workflow_blocked.log").write_text(
            traceback.format_exc(), encoding="utf-8"
        )
    summary = report_bundle(
        report, source, output, len(paths), rows, pairs, errors, published
    )
    print(
        f"{summary['status']} · {summary['verified_pairs']}/{len(paths)} pairs · "
        f"{summary['released_mp4s']} MP4\n{report / 'report.html'}",
        flush=True,
    )
    for error in errors:
        print(error, file=sys.stderr, flush=True)
    return 0 if summary["status"] == "PASS" else 2


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--input",
        required=True,
        type=Path,
        help="Folder of finished MP4s with a final basket CTA",
    )
    parser.add_argument(
        "--output", type=Path, help="New output folder. Default: sibling <input>_2sets"
    )
    parser.add_argument(
        "--report",
        type=Path,
        help="New report folder. Default: docs/reports/cta_two_sets_<timestamp>",
    )
    choice = parser.add_mutually_exclusive_group()
    choice.add_argument(
        "--mp4-only",
        action="store_true",
        help="Read the actual rendered captions with Windows OCR",
    )
    choice.add_argument(
        "--reference",
        type=Path,
        action="append",
        help="Verified AutoCute summary.json or manifest.json",
    )
    parser.add_argument(
        "--ocr-language",
        default="en-US",
        help="Installed Windows OCR language, e.g. en-US or th-TH",
    )
    parser.add_argument(
        "--browser-channel",
        default="chrome",
        help="Playwright Chrome channel. Use empty for bundled Chromium",
    )
    parser.add_argument("--encoder", choices=("libx264", "nvenc"), default="libx264")
    args = parser.parse_args()

    # This workflow uses locally cached models and performs no Google request.
    os.environ.setdefault("HF_HUB_OFFLINE", "1")
    os.environ.setdefault("TRANSFORMERS_VERBOSITY", "error")
    try:
        return run(args)
    except (ValueError, OSError) as error:
        print(f"BLOCKED · {error}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
