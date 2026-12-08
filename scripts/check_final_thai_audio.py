"""Unprompted Thai speech check on the mixed AAC stream of each selected, saved MP4."""

import argparse
import hashlib
import json
import os
import re
import subprocess
import time
from difflib import SequenceMatcher
from pathlib import Path

import numpy as np


def read(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def compact(text):
    return re.sub(r"[^ก-๙A-Za-z0-9]", "", text).lower()


def similarity(left, right):
    return SequenceMatcher(None, compact(left), compact(right), autojunk=False).ratio()


def stream_audio_hash(path):
    return (
        subprocess.check_output(
            [
                "ffmpeg",
                "-v",
                "error",
                "-i",
                str(path),
                "-map",
                "0:a:0",
                "-c:a",
                "copy",
                "-f",
                "hash",
                "-hash",
                "sha256",
                "-",
            ],
            text=True,
        )
        .strip()
        .split("=")[-1]
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--work", required=True, type=Path)
    parser.add_argument("--report", required=True, type=Path)
    parser.add_argument("--watch", action="store_true")
    parser.add_argument("--device", choices=("cpu", "cuda"), default="cpu")
    args = parser.parse_args()
    os.environ["HF_HUB_OFFLINE"] = "1"
    import torch
    from huggingface_hub import snapshot_download
    from transformers import pipeline

    torch.set_num_threads(5)
    target = args.report / "evidence" / "final_mix_asr"
    target.mkdir(parents=True, exist_ok=True)
    snap = snapshot_download("openai/whisper-large-v3-turbo", local_files_only=True)
    transcribe = None
    clip_count = len(read(args.work / "picture_manifest.json")["clips"])
    while True:
        found = 0
        for n in range(1, clip_count + 1):
            name = f"clip_{n:03d}"
            proof = args.work / "verify" / (name + ".json")
            video = args.work / "final" / (name + ".mp4")
            if not proof.is_file() or not video.is_file():
                continue
            record = read(proof)
            with video.open("rb") as f:
                file_sha = hashlib.file_digest(f, "sha256").hexdigest()
            if record.get("sha256") != file_sha:
                continue
            found += 1
            dest = target / (name + ".json")
            prev = read(dest) if dest.exists() else {}
            if prev.get("mp4_sha256") == file_sha:
                continue
            enc = stream_audio_hash(video)
            if prev.get("aac_sha256") == enc:
                prev["mp4_sha256"] = file_sha
                dest.write_text(
                    json.dumps(prev, ensure_ascii=False, indent=2), encoding="utf-8"
                )
                continue
            if transcribe is None:
                transcribe = pipeline(
                    "automatic-speech-recognition",
                    model=snap,
                    device=args.device,
                    dtype=torch.float16 if args.device == "cuda" else torch.float32,
                    model_kwargs={"attn_implementation": "eager"},
                )
            data = subprocess.check_output(
                [
                    "ffmpeg",
                    "-v",
                    "error",
                    "-i",
                    str(video),
                    "-map",
                    "0:a:0",
                    "-ar",
                    "16000",
                    "-ac",
                    "1",
                    "-f",
                    "f32le",
                    "-",
                ]
            )
            signal = np.frombuffer(data, dtype="<f4").copy()
            res = transcribe(
                {"array": signal, "sampling_rate": 16000},
                return_timestamps="word",
                generate_kwargs={
                    "language": "thai",
                    "task": "transcribe",
                    "num_beams": 1,
                },
            )
            script = read(args.work / "scripts" / (name + ".json"))["cues"]
            speech = " ".join(c["th"] for c in script)
            actual = compact(res["text"])
            cta = compact(script[-1]["th"])
            cta_score = max(
                similarity(cta, actual[-k:])
                for k in range(max(3, len(cta) - 7), len(cta) + 8)
            )
            result = {
                "clip": n,
                "mp4_sha256": file_sha,
                "aac_sha256": enc,
                "provider_pair": record["pair_id"],
                "model": "openai/whisper-large-v3-turbo",
                "method": "final mixed AAC, unprompted Thai transcription",
                "text": res["text"],
                "words": res["chunks"],
                "script_similarity": round(similarity(speech, actual), 4),
                "cta_similarity": round(cta_score, 4),
            }
            tmp = dest.with_suffix(".pending")
            tmp.write_text(
                json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8"
            )
            tmp.replace(dest)
            print(n, result["script_similarity"], result["cta_similarity"], flush=True)
        if not args.watch or found == clip_count:
            break
        time.sleep(4)


if __name__ == "__main__":
    main()
