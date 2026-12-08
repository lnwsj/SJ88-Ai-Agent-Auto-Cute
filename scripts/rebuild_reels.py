"""Folder-based picture-first AutoCute workflow. See docs/REBUILD_FROM_FOOTAGE.md."""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import time
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
from urllib.parse import urlsplit
from urllib.request import urlopen

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent


def read(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def run(script, *args):
    subprocess.run(
        [sys.executable, "-X", "utf8", str(HERE / script), *map(str, args)],
        cwd=ROOT,
        check=True,
    )


def omni_ready(work):
    path = work / "provider_state" / "omni.json"
    if not path.is_file():
        return False
    try:
        state = read(path)
        url = state["url"]
        if (
            urlsplit(url).hostname != "127.0.0.1"
            or Path(state["work"]).resolve() != work
        ):
            return False
        with urlopen(url + "/health", timeout=2) as response:
            health = json.load(response)
        return health.get("ready") and Path(health["work"]).resolve() == work
    except (KeyError, ValueError, OSError):
        return False


@contextmanager
def voice_service(provider, work, omni_python):
    if provider != "omnivoice" or omni_ready(work):
        yield
        return
    log = work / "logs" / "local_voice_service.log"
    log.parent.mkdir(exist_ok=True, parents=True)
    with log.open("ab") as stream:
        interpreter = (
            omni_python or os.environ.get("AUTOCUTE_OMNI_PYTHON") or sys.executable
        )
        process = subprocess.Popen(
            [
                str(interpreter),
                "-X",
                "utf8",
                str(HERE / "picture_first_voice.py"),
                "--work",
                str(work),
                "--serve-omni",
            ],
            cwd=ROOT,
            stdout=stream,
            stderr=subprocess.STDOUT,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        try:
            deadline = time.monotonic() + 240
            while not omni_ready(work):
                if process.poll() is not None or time.monotonic() >= deadline:
                    raise RuntimeError(f"Local voice service unavailable; see {log}")
                time.sleep(1)
            yield
        finally:
            if process.poll() is None:
                process.terminate()
                try:
                    process.wait(timeout=20)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait()


def prepare(args, work, report):
    if args.input is None:
        raise ValueError("Use --input with the folder containing original footage")
    source = args.input.resolve(strict=True)
    for dest in (work, report):
        if dest == source or source.is_relative_to(dest) or dest.is_relative_to(source):
            raise ValueError(
                "Source, work and report must be separate from the source tree"
            )
    run("probe_picture_first_inputs.py", source, report)
    extra = ["--seed", args.seed] if args.seed is not None else []
    run(
        "fresh_picture_pool.py",
        "--input",
        source,
        "--work",
        work,
        "--report",
        report / "evidence",
        "--shot-seconds",
        args.shot_seconds,
        "--clip-seconds",
        args.clip_seconds,
        *extra,
    )
    run("picture_first_audio_scan.py", "--input", source, "--work", work)
    from picture_first_briefs import create

    create(work)


def clip_numbers(work, explicit):
    locked = [row["clip"] for row in read(work / "picture_manifest.json")["clips"]]
    wanted = explicit or locked
    if (
        not wanted
        or len(set(wanted)) != len(wanted)
        or any(n not in locked for n in wanted)
    ):
        raise ValueError(
            "Requested clip numbers must occur once in the picture manifest"
        )
    return wanted


def voice(args, work, report, numbers=None):
    if not args.provider or not args.attempt:
        raise ValueError(
            "Specify --provider and a distinct --attempt label, such as L1"
        )
    numbers = clip_numbers(work, args.clips) if numbers is None else numbers
    prefix = args.pair_prefix
    if len(numbers) > 1:
        # A transport success alone cannot certify intelligible speech. Finish a pilot
        # before submitting the rest under this provider and runtime.
        validated = False
        for receipt in (work / "verify").glob("clip_*.json"):
            probe = read(receipt)
            played = report / "logs" / f"{receipt.stem}_playback.json"
            if probe["provider"] == args.provider and played.is_file():
                playback = read(played)
                if (
                    playback["verdict"] == "PASS"
                    and playback["sha256"] == probe["sha256"]
                ):
                    validated = True
                    break
        if not validated:
            voice(args, work, report, [numbers[0]])
            numbers = numbers[1:]
    pending = []
    selected = []
    for n in numbers:
        name = f"clip_{n:03d}"
        pair = f"{prefix}-{n:03d}-{args.attempt}"
        proof = work / "verify" / f"{name}.json"
        if proof.exists():
            existing = read(proof)
            if existing["pair_id"] == pair:
                selected.append(n)
                continue
            raise ValueError(
                f"{name} already has selected take {existing['pair_id']}. Review before replacing it."
            )
        binding = report / "pairs" / f"{pair}__binding.json"
        if binding.is_file():
            if read(binding)["pair_verdict"] != "PASS":
                raise ValueError(
                    f"{pair} failed. Preserve its evidence and choose a new --attempt."
                )
        else:
            pending.append(n)
    if pending:
        with voice_service(args.provider, work, args.omni_python):
            run(
                "qa_picture_first_voice.py",
                "--work",
                work,
                "--report",
                report,
                "--runner",
                HERE / "picture_first_voice.py",
                "--provider",
                args.provider,
                "--pair-prefix",
                prefix,
                "--attempt",
                args.attempt,
                "--speech-only",
                "--clips",
                *pending,
            )
    for n in numbers:
        if n not in selected:
            run(
                "picture_first_voice.py",
                "--work",
                work,
                "--clip",
                n,
                "--provider",
                args.provider,
                "--postprocess",
                "--pair-id",
                f"{prefix}-{n:03d}-{args.attempt}",
            )
    run(
        "report_picture_first_qa.py",
        "--work",
        work,
        "--report",
        report,
        "--play",
        *numbers,
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "stage",
        choices=("prepare", "briefs", "covers", "voice", "report", "export"),
        nargs="?",
        default="prepare",
    )
    parser.add_argument("--input", type=Path)
    parser.add_argument("--work", type=Path)
    parser.add_argument("--report", type=Path)
    parser.add_argument("--shot-seconds", type=int, default=3)
    parser.add_argument("--clip-seconds", type=int, default=15)
    parser.add_argument("--seed", type=int)
    parser.add_argument("--provider", choices=("omnivoice", "google"))
    parser.add_argument(
        "--omni-python",
        type=Path,
        help="Python with the tested OmniVoice runtime; fallback AUTOCUTE_OMNI_PYTHON.",
    )
    parser.add_argument(
        "--title-line",
        action="append",
        default=[],
        help="Exact line of text on generated title art; repeat for each line.",
    )
    parser.add_argument("--attempt")
    parser.add_argument("--pair-prefix", default="REBUILD")
    parser.add_argument("--clips", nargs="+", type=int)
    args = parser.parse_args()
    if not args.work and args.stage != "prepare":
        parser.error("Use --work from the prepare stage")
    work = (
        args.work
        or ROOT / "output" / ("rebuild_" + datetime.now().strftime("%Y%m%d_%H%M%S_%f"))
    ).resolve()
    report = (args.report or ROOT / "docs" / "reports" / work.name).resolve()
    if report == work or report.is_relative_to(work) or work.is_relative_to(report):
        parser.error("Use distinct work and report directories")
    print(f"Work: {work}\nReport: {report}", flush=True)
    if args.stage == "prepare":
        prepare(args, work, report)
    elif args.stage == "briefs":
        from picture_first_briefs import create

        create(work, args.title_line, generate_art_briefs=True)
    elif args.stage == "covers":
        wanted = clip_numbers(work, args.clips)
        run("register_picture_covers.py", "--work", work, "--clips", *wanted)
    elif args.stage == "voice":
        voice(args, work, report)
    elif args.stage == "report":
        run(
            "report_picture_first_qa.py",
            "--work",
            work,
            "--report",
            report,
            "--play",
            *clip_numbers(work, args.clips),
        )
    else:
        if args.clips:
            parser.error("Export operates on the complete checked run")
        run("export_picture_first.py", "--work", work, "--report", report)


if __name__ == "__main__":
    main()
