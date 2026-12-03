"""Resume the five unsynthesized clips after the actual Google rate-limit window."""
import argparse
import os
import re
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from filelock import FileLock
from produce import batch, load, prepare, report, root, save, sha, work

stems = ("VID_20261130_204423", "VID_20261130_205952", "VID_20261130_210041",
         "VID_20261201_102842", "VID_20261201_102953")
record = report / "logs" / "quota-window.json"

def current_deadline():
    windows = []
    for stem in stems:
        for log in (report / "logs" / stem).glob("new-*.log"):
            raw = log.read_text(encoding="utf8", errors="replace")
            delays = re.findall(r"Please retry in (?:(\d+)h)?(?:(\d+)m)?(?:(\d+)s)?", raw)
            for h, m, s in delays:
                delay = int(h or 0)*3600 + int(m or 0)*60 + int(s or 0)
                if delay:
                    end = log.stat().st_mtime + delay + 35
                    windows.append((end, log.relative_to(root).as_posix(), delay))
    if not windows:
        raise RuntimeError("No provider retry time is recorded")
    return max(windows)

def receipt_dir(stem):
    job = work(stem)
    inv = load(job / "sources.json")
    return job / "evidence" / "api" / (inv["batch_id"] + "_" + stem)

def preserve_rejections(stem):
    job = work(stem)
    parent = receipt_dir(stem).resolve()
    attempts = (parent / "attempts").resolve()
    inv = load(job / "sources.json")["clips"][stem]
    authored = load(job / "authored.json")
    if not attempts.exists():
        return
    if (parent / "response.json").exists() or (job / stem / ".cache" / stem / "voice_raw.wav").exists():
        raise RuntimeError("A prior successful voice is present")
    children = list(attempts.iterdir())
    if not children or not attempts.is_relative_to(job.resolve()) or attempts.parent != parent:
        raise ValueError("Unexpected receipt location")
    ids = []
    for folder in children:
        req, res, timing = (load(folder / (k + ".json")) for k in ("request", "response", "timing"))
        if (any(q["request_id"] != folder.name or q["mode"] != "tts" or
                q["text_sha256"] != authored["draft_text_sha256"] for q in (req,res,timing))
                or req["source_sha256"] != inv["source_sha256"] or res.get("http") != 429
                or res.get("audio_sha256") or res.get("audio_bytes") or not timing["finished_utc"]):
            raise RuntimeError("A voice attempt was not definitively rejected. Inspect before retry.")
        ids.append(folder.name)
    parent_copy = parent / "rejections-before-reset" / str(time.time_ns())
    parent_copy.mkdir(parents=True, exist_ok=False)
    dest = (parent_copy / "attempts").resolve()
    if not dest.is_relative_to(parent) or dest.exists():
        raise ValueError("Invalid receipt archive path")
    attempts.rename(dest)
    save(parent_copy / "history.json", {"stem": stem, "http": 429, "request_ids": ids,
         "source_sha256": inv["source_sha256"], "spoken_sha256": authored["draft_text_sha256"]})
    print(stem, "preserved", len(ids), "HTTP 429 receipts", flush=True)

def run_api_after_window():
    env = {**os.environ, "OMP_NUM_THREADS": "2", "PYTHONUTF8": "1"}
    results = {}
    for stem in stems:
        prepare(stem)
    for stem in stems:
        job = work(stem)
        if (receipt_dir(stem) / "response.json").is_file():
            results[stem] = "has voice"
            continue
        end, log, delay = current_deadline()
        save(record, {"resume_local": datetime.fromtimestamp(end).astimezone().isoformat(), "provider_delay_seconds": delay,
             "source_log": log, "pending_audio": [s for s in stems if not (receipt_dir(s)/"response.json").exists()],
             "last_results": results})
        remaining = end - time.time()
        if remaining > 0:
            print("waiting until", datetime.fromtimestamp(end).astimezone().isoformat(), flush=True)
        while time.time() < end:
            time.sleep(min(30, max(0.1, end-time.time())))
        if (receipt_dir(stem) / "response.json").exists():
            results[stem] = "voice obtained while waiting"
            continue
        with FileLock(str(report / "logs" / stem / "production.lock"), timeout=25):
            preserve_rejections(stem)
        proc = subprocess.run([sys.executable, str(report/"produce.py"), "render", stem], cwd=root, env=env)
        has_voice = (receipt_dir(stem) / "response.json").exists()
        results[stem] = "verified" if proc.returncode == 0 else ("new voice; review render" if has_voice else "voice rejected again")
        print(stem, results[stem], flush=True)
        if not has_voice and current_deadline()[0] > time.time():
            print("new provider limit; holding remaining calls", flush=True)
            save(report/"logs"/"quota-next-retry.json", results)
            return 2
    save(report / "logs" / "quota-resume-results.json", results)
    return 0

if __name__ == "__main__":
    with FileLock(str(report / "logs" / "quota-resume.lock"), timeout=0):
        raise SystemExit(run_api_after_window())
