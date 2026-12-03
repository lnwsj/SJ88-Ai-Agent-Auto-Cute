"""Verify the exact final Reel against the new take, then archive the visually reviewed bytes."""
import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import uuid
from pathlib import Path

from filelock import FileLock
from chat_batch import ENGINE, ROOT, checked_input, current, load, parse_srt, save, sha
from voice_take import confirmed_take
from sj88_autocute.media import find_tool, probe_video


def inventory(batch, stem):
    inv, data = current(batch, stem)
    source = inv["clips"][stem]
    take = confirmed_take(batch, stem, inv, data)
    clipdir = batch / stem
    manifest = load(clipdir / "manifest.json")
    if len(manifest["inputs"]) != 1 or Path(manifest["inputs"][0]["path"]).resolve() != Path(source["input"]):
        raise ValueError("Manifest belongs to a different source.")
    outputs = {o["platform"]: o for o in manifest["outputs"]}
    if set(outputs) != {"tiktok", "reels", "clean"}:
        raise ValueError("Missing TikTok, Reels or clean export.")
    assets = {"manifest": sha(clipdir / "manifest.json"), "content": sha(checked_input(batch, data, stem)),
              "source": source["source_sha256"], "wav": take["audio_sha256"]}
    for platform, o in outputs.items():
        vid = Path(o["final_mp4"]).resolve()
        if not vid.is_relative_to(clipdir) or not o["qa"]["passed"] or o["qa"]["errors"] or sha(vid) != o["final_sha256"]:
            raise ValueError(f"{platform}: export path, hash or QA mismatch")
        audio = o["qa"]["audio"]
        if not -16.5 <= audio["integrated_lufs"] <= -13 or audio["clipping_risk"]:
            raise ValueError(f"{platform}: unexpected loudness or clipping.")
        assets[platform] = o["final_sha256"]
    if outputs["tiktok"]["tts"]["audio_sha256"] != assets["wav"]:
        raise ValueError("Main export does not refer to the recorded take.")
    reel = Path(outputs["reels"]["final_mp4"])
    primary = Path(outputs["tiktok"]["final_mp4"])
    probe = probe_video(reel)
    if (probe["width"], probe["height"], probe["codec"], probe["audio_codec"]) != (1080, 1920, "h264", "aac"):
        raise ValueError("Expected a playable 1080x1920 H.264/AAC Reel.")
    if len(outputs["reels"].get("cut_segments", [])) < 2 or not outputs["reels"]["branding"].get("product_fx"):
        raise ValueError("Review the cuts and product effects in the actual Reel.")
    srt = reel.with_suffix(".srt")
    reel_cues = parse_srt(srt)
    if (reel_cues != parse_srt(Path(outputs["tiktok"]["subtitles_srt"])) or not reel_cues or
            [[c["text"], c["secondary_text"]] for c in reel_cues] != data["clips"][stem]["phrases"]):
        raise ValueError("Reels and the verified master do not share the authored bilingual subtitle track.")
    assets["reels_srt"] = sha(srt)
    return data, assets, primary, reel


def ffmpeg(*args):
    return subprocess.check_output([find_tool("ffmpeg"), "-nostdin", "-v", "error", *map(str, args)], stderr=subprocess.PIPE)


def verify(batch, stem):
    data, before, primary, reel = inventory(batch, stem)
    evidence = batch / "evidence" / "verify" / stem
    attempt = evidence / uuid.uuid4().hex
    attempt.mkdir(parents=True)
    save(evidence / "latest.json", {"verified": False, "attempt": str(attempt)})
    input_file = checked_input(batch, data, stem)
    args = [sys.executable, str(ENGINE / "tts_only_verify.py"), "--content", str(input_file), "--out", str(batch),
            "--frames", str(attempt / "frames"), "--asr", stem]
    for name, command in [("verify", args), ("qr", [sys.executable, str(ENGINE / "tts_only_qr_audit.py"),
            "--content", str(input_file), "--out", str(attempt / "qr"), stem])]:
        with (attempt / (name + ".log")).open("wb") as out:
            result = subprocess.run(command, cwd=ROOT, stdout=out, stderr=subprocess.STDOUT)
        report = (attempt / (name + ".log")).read_text(encoding="utf8", errors="replace")
        if result.returncode or "RESULT: PASS" not in report:
            raise ValueError(f"{name.upper()} failed. See {attempt}")
        if name == "verify":
            rate = re.search(r"raw take:.*?([\d.]+) chars/s\s+similarity ([\d.]+)", report)
            sync = re.search(r"final-mix sync: compared (\d+) cues.*?max ([\d.]+)s", report)
            if not rate or float(rate[1]) > 12.5 or float(rate[2]) < .6 or not sync or int(sync[1]) < 1 or float(sync[2]) > .5:
                raise ValueError(f"Review the take or subtitle timing in {attempt / 'verify.log'}")
    ffmpeg("-xerror", "-i", reel, "-map", "0:v:0", "-map", "0:a:0", "-f", "null", "-")
    def audio_hash(path):
        return ffmpeg("-i", path, "-map", "0:a:0", "-c:a", "copy", "-f", "hash", "-hash", "sha256", "-").decode().strip()
    if audio_hash(primary) != audio_hash(reel):
        raise ValueError("Audio packets differ between the ASR-checked master and Reels.")
    if before != inventory(batch, stem)[1]:
        raise ValueError("Files changed during verification. Run verify again.")
    write_result = {"verified": True, "files": before, "path": str(reel), "attempt": str(attempt),
                    "qr_seeded": bool(data["clips"][stem].get("censor")), "sync_max_s": float(sync[2])}
    save(attempt / "result.json", write_result)
    save(evidence / "latest.json", write_result)
    print(f"VERIFIED {stem} SHA256={before['reels']}\nInspect QA, moments, subtitles and effects at {attempt}")


def copy_checked(src, dest, digest):
    shutil.copyfile(src, dest)
    if sha(dest) != digest:
        raise ValueError(f"Copy hash mismatch at {dest}")


def save_in_input_folder(reel, directory, digest):
    target = directory / reel.name
    if target.exists() and sha(target) != digest:
        prefix = reel.name.removesuffix("_reels.mp4")
        target = directory / f"{prefix}_{digest}_reels.mp4"
    if target.exists():
        if sha(target) != digest:
            raise ValueError(f"Existing version has unexpected contents: {target}")
        return target
    with tempfile.TemporaryDirectory(dir=directory) as tmp:
        staged = Path(tmp) / reel.name
        copy_checked(reel, staged, digest)
        staged.rename(target)
    return target


def publish(batch, stem, reviewed, archive=None):
    _, assets, _, reel = inventory(batch, stem)
    record = load(batch / "evidence" / "verify" / stem / "latest.json")
    if record.get("verified") is not True or record["files"] != assets or reviewed.lower() != assets["reels"]:
        raise ValueError("The inspected SHA or current assets differ from the verified version.")
    numbered = archive is not None
    if not numbered:
        source = Path(load(batch / "sources.json")["source"])
        input_folder = source if source.is_dir() else source.parent
        if not input_folder.name:
            raise ValueError("The input is a drive root. Supply a named source folder or --archive.")
        archive = Path.home() / "Videos" / "For bot" / input_folder.name
    archive.mkdir(parents=True, exist_ok=True)
    grouped = batch / "Reels" / reel.name
    grouped.parent.mkdir(exist_ok=True)
    with FileLock(str(archive / ".chat-reels.lock"), timeout=30):
        if grouped.exists() and sha(grouped) != reviewed.lower():
            raise ValueError("A different grouped delivery exists. Keep that version; use a new batch.")
        if numbered:
            existing = sorted(p for p in archive.glob("*/" + reel.name) if p.parent.name.isdecimal())
            saved = next((p for p in existing if sha(p) == reviewed.lower()), None)
        else:
            saved = save_in_input_folder(reel, archive, reviewed.lower())
        if saved is None:
            folders = [int(p.name) for p in archive.iterdir() if p.is_dir() and p.name.isdecimal()]
            number = max(folders, default=0) + 1
            with tempfile.TemporaryDirectory(dir=archive) as tmp:
                stage = Path(tmp) / "stage"
                stage.mkdir()
                copy_checked(reel, stage / reel.name, reviewed.lower())
                while True:
                    target = archive / f"{number:05d}"
                    if not target.exists():
                        try:
                            stage.rename(target)
                            break
                        except FileExistsError:
                            pass
                    number += 1
                saved = target / reel.name
        if not grouped.exists():
            with tempfile.TemporaryDirectory(dir=grouped.parent) as tmp:
                tmpfile = Path(tmp) / reel.name
                copy_checked(saved, tmpfile, reviewed.lower())
                tmpfile.rename(grouped)
        if sha(saved) != assets["reels"] or sha(grouped) != assets["reels"]:
            raise ValueError("Archive or grouped copy differs after saving.")
        receipt = {"stem": stem, "reels_sha256": assets["reels"], "canonical": str(saved),
                   "grouped": str(grouped), "source_sha256": assets["source"], "wav_sha256": assets["wav"]}
        save(batch / "evidence" / "saved" / (stem + ".json"), receipt)
    print(f"SAVED {saved}\nGROUPED {grouped}\nSHA256 {assets['reels']}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="mode", required=True)
    for mode in ("verify", "save"):
        p = sub.add_parser(mode)
        p.add_argument("--batch", type=Path, required=True)
        p.add_argument("--stem", required=True)
        if mode == "save":
            p.add_argument("--reviewed-sha", required=True)
            p.add_argument("--archive", type=Path, help="Explicit numbered archive, e.g. output/Real. Default: Videos/For bot/<input-folder>.")
    a = parser.parse_args()
    try:
        if a.mode == "verify":
            verify(a.batch.resolve(), a.stem)
        else:
            publish(a.batch.resolve(), a.stem, a.reviewed_sha, a.archive.resolve() if a.archive else None)
    except (OSError, ValueError, KeyError, StopIteration, RuntimeError, subprocess.CalledProcessError) as exc:
        raise SystemExit(f"STOP: {exc}")
