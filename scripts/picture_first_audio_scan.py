"""Inspect the actual original audio. Keep only shot ranges without detected speech as ambience."""

from __future__ import annotations
import argparse
from pathlib import Path
import sys, subprocess, json
from concurrent.futures import ThreadPoolExecutor
import numpy as np

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "src"))
from sj88_autocute.locked_voice import sha_file, save
from fresh_picture_pool import video_files


def examine(path):
    from faster_whisper.vad import get_speech_timestamps, VadOptions

    meta = json.loads(
        subprocess.check_output(
            [
                "ffprobe",
                "-v",
                "error",
                "-select_streams",
                "a:0",
                "-show_entries",
                "stream=codec_name,sample_rate,channels",
                "-of",
                "json",
                str(path),
            ]
        )
    )
    rec = {
        "path": str(path),
        "source_sha256": sha_file(path),
        "audio_stream": (meta.get("streams") or [None])[0],
    }
    if not rec["audio_stream"]:
        return {**rec, "speech_windows_s": [], "silent": True}
    pcm = np.frombuffer(
        subprocess.check_output(
            [
                "ffmpeg",
                "-v",
                "error",
                "-threads",
                "1",
                "-i",
                str(path),
                "-map",
                "0:a:0",
                "-ar",
                "16000",
                "-ac",
                "1",
                "-f",
                "f32le",
                "pipe:1",
            ]
        ),
        dtype="<f4",
    ).copy()
    vad = get_speech_timestamps(
        pcm, VadOptions(threshold=0.35, min_speech_duration_ms=130, speech_pad_ms=220)
    )
    peak = float(np.max(np.abs(pcm))) if len(pcm) else 0.0
    rms = float(np.sqrt(np.mean(pcm.astype(float) ** 2))) if len(pcm) else 0.0
    return {
        **rec,
        "decoded_s": len(pcm) / 16000,
        "peak_dbfs": round(20 * np.log10(max(peak, 1e-9)), 2),
        "rms_dbfs": round(20 * np.log10(max(rms, 1e-9)), 2),
        "silent": peak < 1e-4,
        "speech_windows_s": [
            [round(v["start"] / 16000, 3), round(v["end"] / 16000, 3)] for v in vad
        ],
    }


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--input", required=True, type=Path)
    p.add_argument("--work", required=True, type=Path)
    a = p.parse_args()
    files = video_files(a.input.resolve())
    with ThreadPoolExecutor(max_workers=2) as pool:
        records = list(pool.map(examine, files))
    out = {
        "method": "Full original first audio stream decoded to 16 kHz mono; Silero VAD threshold .35 with 220ms padding, 130ms minimum. Source ranges overlapping possible speech are excluded from the mix. VAD is a screening signal, not word transcription.",
        "sources": records,
    }
    save(a.work.resolve() / "audio_plan/source_audio.json", out)
    print(
        json.dumps(
            {
                "files": len(records),
                "contain_audio": sum(bool(x["audio_stream"]) for x in records),
                "silent": sum(x["silent"] for x in records),
                "with_voice": sum(bool(x["speech_windows_s"]) for x in records),
            }
        )
    )
