"""Check that requested CTA speech and subtitle text occur in each delivered clip.

Usage: py -3.11 scripts/verify_cta_delivery.py manifest.json --output checks.json
Manifest: {"clips": [{"video": "...", "cta_wav": "...", "subtitle_srt": "...",
                     "cta_text": "...", "start_seconds": 9.0}]}.
This automated check does not prove that subtitles were burned into the video,
that pronunciation is natural, or that text is visually readable; inspect the
actual frames and listen to the exports as separate delivery checks.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import subprocess
import wave
from pathlib import Path

import numpy as np
from scipy import signal


def normalize(text: str) -> str:
    return re.sub(r"\s+", "", text)


def timed_srt(text: str) -> list[tuple[float, float, str]]:
    pattern = re.compile(r"(?m)^\d+\s*\n(\d\d):(\d\d):(\d\d),(\d+)\s*-->\s*"
                         r"(\d\d):(\d\d):(\d\d),(\d+)[^\n]*\n(.*?)(?=\n\s*\n|\Z)", re.S)
    def seconds(values):
        h, m, s, ms = map(int, values)
        return h * 3600 + m * 60 + s + ms / 1000
    return [(seconds(match.groups()[:4]), seconds(match.groups()[4:8]), match.group(9))
            for match in pattern.finditer(text.replace("\r\n", "\n"))]


def check_clip(item: dict) -> dict:
    video, wav, srt = (Path(item[k]) for k in ("video", "cta_wav", "subtitle_srt"))
    text, start = item["cta_text"], float(item["start_seconds"])
    with wave.open(str(wav), "rb") as stream:
        if (stream.getframerate(), stream.getnchannels(), stream.getsampwidth()) != (24000, 1, 2):
            raise ValueError("CTA WAV must be 24 kHz, mono, 16-bit PCM")
        duration = stream.getnframes() / stream.getframerate()
        ref = np.frombuffer(stream.readframes(stream.getnframes()), dtype="<i2").astype(np.float32)[::3]
    audio = subprocess.check_output(["ffmpeg", "-v", "error", "-i", str(video), "-map", "0:a:0",
                                     "-ac", "1", "-ar", "24000", "-f", "s16le", "-"])
    got = np.frombuffer(audio, dtype="<i2").astype(np.float32)[::3]
    corr = signal.correlate(got, ref, mode="full", method="fft")
    lags = signal.correlation_lags(len(got), len(ref), mode="full")
    possible = np.flatnonzero((lags >= max(0, int((start - 0.5) * 8000))) &
                              (lags <= int((start + 0.5) * 8000)) & (lags + len(ref) <= len(got)))
    if not len(possible):
        raise ValueError("CTA audio does not fit in video")
    offset = int(lags[possible[int(np.argmax(corr[possible]))]])
    similarity = float(np.corrcoef(ref, got[offset:offset + len(ref)])[0, 1])
    # The first SRT text line is the primary/spoken language; an optional
    # second line is a translation and must not split a multi-cue CTA match.
    cues = [(a, b, caption.splitlines()[0] if caption.splitlines() else "")
            for a, b, caption in timed_srt(srt.read_text(encoding="utf-8-sig"))]
    relevant = [(a, b, caption) for a, b, caption in cues if b >= start - .15 and a <= start + duration + .15]
    checks = {"cta_text_in_srt": normalize(text) in normalize("".join(c[2] for c in cues)),
              "cta_subtitle_timing_matches": bool(relevant and normalize(text) in normalize("".join(c[2] for c in relevant))
                                                  and abs(relevant[0][0] - start) <= .25
                                                  and relevant[-1][1] <= start + duration + .2),
              "cta_audio_present": bool(np.isfinite(similarity) and similarity >= .90),
              "cta_audio_offset_matches": abs(offset / 8000 - start) <= .15}
    return {"video": str(video), "cta_text": text, "audio_correlation": round(similarity, 5),
            "audio_offset_seconds": round(offset / 8000, 4), "checks": checks, "passed": all(checks.values())}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("manifest", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    items = json.loads(args.manifest.read_text(encoding="utf-8"))["clips"]
    results = []
    for item in items:
        try:
            results.append(check_clip(item))
        except Exception as exc:
            results.append({"video": item.get("video"), "passed": False, "error": str(exc)})
    hashes = []
    for item in items:
        try:
            hashes.append(hashlib.sha256(Path(item["cta_wav"]).read_bytes()).hexdigest())
        except (KeyError, OSError):
            hashes.append(None)
    distinct_takes = bool(hashes) and None not in hashes and len(set(hashes)) == len(hashes)
    report = {"clips": results, "distinct_cta_takes": distinct_takes,
              "passed": bool(results) and distinct_takes and all(x["passed"] for x in results),
              "manual_checks_required": ["inspect burned subtitles", "listen for voice and timing"]}
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"CTA automated checks: {sum(x['passed'] for x in results)}/{len(results)}")
    return 0 if report["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
