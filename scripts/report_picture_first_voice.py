"""Audit selected picture-first voice performances against the delivered AAC and PCM files."""

from __future__ import annotations

import argparse
import csv
from pathlib import Path
import re
import sys

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from sj88_autocute.locked_voice import body_hash, read, save, sha_file
from sj88_autocute.locked_voice_media import RATE, pcm


def quiet_metrics(voice):
    block = round(RATE * 0.020)
    windows = voice[: len(voice) // block * block].reshape(-1, block)
    quiet = np.sqrt(np.mean(windows.astype(float) ** 2, axis=1)) < 10 ** (-45 / 20)
    intervals = np.flatnonzero(np.diff(np.r_[False, quiet, False])).reshape(-1, 2)
    internal = [
        [round(a * 0.02, 3), round(b * 0.02, 3)]
        for a, b in intervals
        if a and b < len(quiet)
    ]
    final = next((b - a for a, b in intervals if b == len(quiet)), 0) * 0.02
    longest = max(internal, key=lambda p: p[1] - p[0], default=[0, 0])
    return longest, round(final, 3)


def row_for(work, proof):
    chosen = read(proof)
    clip = chosen["clip"]
    key = f"clip_{clip:03d}"
    pair = chosen["pair_id"]
    folder = work / "api" / pair
    plan = read(folder / "input.json")
    request, response = (
        read(folder / name) for name in ("request.json", "response.json")
    )
    performance = read(work / "voice_evidence" / f"{key}.json")
    encoded = Path(chosen["final"])
    mix = work / "audio" / f"{key}.wav"
    dry = work / "narration" / f"{key}.wav"
    bound = {
        "body": plan["body"] == request["body"]
        and body_hash(plan["body"]) == response["body_sha256"],
        "response": response["status"] == 200
        and chosen["raw_wav_sha256"]
        == response["wav_sha256"]
        == sha_file(folder / "provider.wav"),
        "picture": chosen["picture_sha256"]
        == request["picture_sha256"]
        == sha_file(work / "picture" / f"{key}.mp4"),
        "enc": chosen["sha256"] == sha_file(encoded),
        "mix": chosen["master_sha256"] == sha_file(mix),
        "dry": chosen["narration_sha256"] == sha_file(dry),
    }
    if not all(bound.values()):
        raise ValueError(f"{pair}: {bound}")
    expected, actual = pcm(mix), pcm(encoded)
    length = min(len(expected), len(actual))
    first, last = [round(chosen[field] * RATE) for field in ("cta_start", "cta_end")]
    if last > length or abs(len(expected) - len(actual)) > RATE * 0.05:
        raise ValueError(f"{pair}: AAC sample duration drift")
    full_corr = float(np.corrcoef(expected[:length], actual[:length])[0, 1])
    cta_corr = float(np.corrcoef(expected[first:last], actual[first:last])[0, 1])
    if not np.isfinite(full_corr + cta_corr) or min(full_corr, cta_corr) < 0.975:
        raise ValueError(f"{pair}: measured AAC does not follow its selected master")
    quiet_endpoints, tail = quiet_metrics(pcm(dry))
    mix_gap, mix_tail = quiet_metrics(actual)
    expect_tags = re.findall(r"<([^<>]+)>", plan["authored_tagged_text"])
    if chosen["provider"] == "omnivoice":
        native_events = re.findall(r"…|\[[^\]]+\]", request["body"]["text"])
    else:
        native_events = expect_tags
    return {
        "clip": clip,
        "pair": pair,
        "provider": chosen["provider"],
        "model": chosen["model"],
        "voice": chosen["voice"],
        "picture_s": chosen["seconds"],
        "raw_s": response["seconds"],
        "picture_shots": chosen["shot_count"],
        "authored_events": " ".join(expect_tags),
        "submitted_events": " ".join(native_events),
        "stock_seed": request["body"].get("seed"),
        "tempo": round(performance["performance"]["tempo"], 3),
        "script_similarity": round(chosen["asr_script_similarity"], 4),
        "cta_similarity": round(chosen["cta_asr_similarity"], 4),
        "cta_start_s": chosen["cta_start"],
        "cta_end_s": chosen["cta_end"],
        "voice_closing_s_at_minus45": tail,
        "voice_max_interior_quiet_s": round(quiet_endpoints[1] - quiet_endpoints[0], 3),
        "voice_gap_from_s": quiet_endpoints[0],
        "voice_gap_until_s": quiet_endpoints[1],
        "aac_closing_s_at_minus45": mix_tail,
        "aac_max_interior_quiet_s": round(mix_gap[1] - mix_gap[0], 3),
        "aac_master_corr": round(full_corr, 6),
        "cta_corr": round(cta_corr, 6),
        "ambience_shots": chosen["original_ambience_shots"],
        "raw_sha256": chosen["raw_wav_sha256"],
        "master_sha256": chosen["master_sha256"],
        "file_sha256": chosen["sha256"],
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--work", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    work = args.work.resolve()
    expected = {x["clip"] for x in read(work / "picture_manifest.json")["clips"]}
    proofs = sorted((work / "verify").glob("clip_[0-9][0-9][0-9].json"))
    rows = [row_for(work, path) for path in proofs]
    missing = sorted(expected - {row["clip"] for row in rows})
    args.output.mkdir(parents=True, exist_ok=True)
    save(
        args.output / "voice_delivery_audit.json",
        {
            "status": "INCOMPLETE" if missing else "VERIFIED",
            "scope": "Hashes, unprompted ASR, actual AAC-to-master correlation, on-location sound and measured silence",
            "silence_measurement": "20 ms mono windows, mean RMS below -45 dBFS; dry and delivered AAC measured independently",
            "missing": missing,
            "clips": rows,
        },
    )
    if rows:
        with (args.output / "voice_delivery_audit.csv").open(
            "w", encoding="utf-8-sig", newline=""
        ) as stream:
            writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
            writer.writeheader()
            writer.writerows(rows)
    print(f"Audited {len(rows)} selected MP4s, missing {missing}")


if __name__ == "__main__":
    main()
