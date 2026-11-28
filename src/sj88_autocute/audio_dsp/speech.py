"""Original-speech planning: where the presenter talks, which pauses are dead air, the shot plan and the speech track.

`plan_speech()` is the single source of truth for a talking clip — the render (pipeline.branches), the content check
and the verification all read it, so they work on one output timeline:
  * voice activity (Silero VAD, bundled with faster-whisper; energy fallback) marks the real speech: a passing
    motorbike or a rustling string is loud but not speech and does not keep a passage alive;
  * a pause longer than `MIN_GAP` is dead air and is shortened to `KEEP_GAP` (a natural breath, not a hard butt);
  * long passages are split into shots of `seg_min`..`seg_max` seconds at their quietest points, so the clip gets
    the same Ken Burns moves and transitions as a voice-over clip while picture and sound stay in sync — the cut
    runs on the source, and the speech track is trimmed by exactly the same sections.
"""
from __future__ import annotations

import json
import os
import uuid
from pathlib import Path
from typing import Any

import numpy as np

from ..media import filter_complex_args, find_tool, media_duration, probe_video, run_subprocess
from .original_audio import DENOISE_FILTER

MIN_GAP = 0.60    # a pause longer than this is dead air ...
KEEP_GAP = 0.35   # ... and is shortened to this pause (KEEP_AFTER after the last word, the rest before the next)
KEEP_AFTER = 0.15
MIN_SHOT = 1.40   # a passage this short gets some of its pauses back instead of flashing by between two cuts
LEAD_IN = 0.20    # picture kept before the first word
TAIL = 0.45       # footage + sound kept after the last word (the breathing room before the end card)
HOP = 0.01        # envelope resolution
RATE = 16000


def decode_mono(path: Path, rate: int = RATE) -> np.ndarray:
    """The file's audio as float32 mono samples (no API, one FFmpeg pass)."""
    res = run_subprocess([find_tool("ffmpeg"), "-v", "error", "-nostdin", "-i", str(path), "-vn", "-ac", "1",
                          "-ar", str(rate), "-f", "f32le", "-"], timeout=300)
    return np.frombuffer(res.stdout or b"", dtype=np.float32)


def _energy_segments(samples: np.ndarray, rate: int) -> list[tuple[float, float]]:
    """Loud stretches by energy alone (the fallback when the VAD model cannot run): 12 dB above the quiet floor."""
    size = int(rate * 0.02)
    frames = samples[: len(samples) // size * size].reshape(-1, size).astype(np.float64)
    if not len(frames):
        return []
    db = 20.0 * np.log10(np.sqrt((frames ** 2).mean(axis=1)) + 1e-9)
    level = max(-45.0, float(np.percentile(db, 10)) + 12.0)
    segments: list[list[float]] = []
    start: int | None = None
    for index, loud in enumerate(list(db > level) + [False]):
        if loud and start is None:
            start = index
        elif not loud and start is not None:
            if segments and (index - segments[-1][1]) * 0.02 < 0.25:
                segments[-1][1] = index
            elif (index - start) * 0.02 >= 0.18:
                segments.append([float(start), float(index)])
            start = None
    return [(a * 0.02, b * 0.02) for a, b in segments]


def _silero(samples: np.ndarray, rate: int = RATE) -> list[tuple[float, float]]:
    """Speech stretches from Silero VAD (bundled with faster-whisper), in this process."""
    from faster_whisper.vad import VadOptions, get_speech_timestamps

    options = VadOptions(threshold=0.5, min_speech_duration_ms=150, min_silence_duration_ms=250,
                         speech_pad_ms=0, max_speech_duration_s=30)
    stamps = get_speech_timestamps(samples, options)
    return [(s["start"] / rate, s["end"] / rate) for s in stamps if s["end"] > s["start"]]


def vad_segments(source: Path) -> tuple[list[tuple[float, float]], str]:
    """Speech stretches from Silero VAD; (energy segments, "energy") only when the model cannot run at all.

    The model runs in a short-lived helper process (`python -m sj88_autocute.audio_dsp.speech --vad FILE`):
    onnxruntime must not live in a render process next to PyTorch / Whisper — loaded there it crashed the burn
    step with a segmentation fault once in two runs.
    """
    import subprocess
    import sys

    root = Path(__file__).resolve().parents[2]
    env = {**os.environ, "PYTHONPATH": os.pathsep.join(filter(None, [str(root), os.environ.get("PYTHONPATH", "")]))}
    try:
        res = subprocess.run([sys.executable, "-m", "sj88_autocute.audio_dsp.speech", "--vad", str(source)],
                             capture_output=True, timeout=600, env=env, check=False)
        stamps = json.loads((res.stdout or b"").decode("utf-8", "replace") or "null")
        segments = [(float(start), float(end)) for start, end in stamps["segments"]]
    except Exception:  # onnxruntime / model missing on this machine
        return _energy_segments(decode_mono(source), RATE), "energy"
    return segments, "silero"


def speech_sections(segments: list[tuple[float, float]], duration: float, *, min_gap: float = MIN_GAP,
                    keep_gap: float = KEEP_GAP) -> dict[str, Any]:
    """Kept sections `[start, end]` of the source and the dead-air cuts between them.

    Speech stretches closer than `min_gap` belong to one passage; between two passages only `keep_gap` seconds
    of the pause survive. Without any speech the whole clip is kept (nothing was said, nothing may be lost).
    """
    regions: list[list[float]] = []
    for start, end in sorted(segments):
        start, end = max(0.0, float(start)), min(duration, float(end))
        if end <= start:
            continue
        if regions and round(start - regions[-1][1], 6) <= min_gap:  # rounded: a pause of exactly `min_gap` is a short one
            regions[-1][1] = max(regions[-1][1], end)
        else:
            regions.append([start, end])
    whole = round(duration, 3)
    if not regions:
        return {"sections": [[0.0, whole]], "cuts": [], "head": 0.0, "tail": 0.0, "speech_seconds": 0.0,
                "kept_seconds": whole, "source_duration": whole}

    sections: list[list[float]] = []
    cursor = 0.0
    for index, (start, end) in enumerate(regions):
        first, last = index == 0, index == len(regions) - 1
        low = max(cursor, round(start - (LEAD_IN if first else keep_gap - KEEP_AFTER), 3))
        high = min(duration, round(end + (TAIL if last else KEEP_AFTER), 3))
        if high - low >= 0.2:
            sections.append([low, high])
            cursor = high
    # a passage shorter than MIN_SHOT between two dead-air cuts would flash by between its transitions: give it
    # back some of the neighbouring pauses (never speech) so the shot lasts — when the footage allows
    for index, section in enumerate(sections):
        missing = MIN_SHOT - (section[1] - section[0])
        if missing <= 0:
            continue
        room = (sections[index + 1][0] if index + 1 < len(sections) else duration) - section[1]
        take = min(missing, max(0.0, room - 0.02))
        section[1] = round(section[1] + take, 3)
        if missing - take > 0 and index:
            section[0] = round(section[0] - min(missing - take, max(0.0, section[0] - sections[index - 1][1] - 0.02)), 3)
    merged: list[list[float]] = []
    for section in sections:  # neighbours whose pause was eaten entirely are one passage again
        if merged and section[0] - merged[-1][1] < 0.05:
            merged[-1][1] = section[1]
        else:
            merged.append(section)
    sections = [[round(a, 3), round(b, 3)] for a, b in merged]
    cuts: list[dict[str, float]] = []
    out_time = 0.0
    for (_a, end), (start, _b) in zip(sections, sections[1:]):
        out_time += end - _a
        cuts.append({"out": round(out_time, 3), "from": end, "to": start, "removed": round(start - end, 3)})
    kept = round(sum(end - start for start, end in sections), 3)
    return {"sections": sections, "cuts": cuts, "head": sections[0][0], "tail": round(duration - sections[-1][1], 3),
            "speech_seconds": round(sum(end - start for start, end in regions), 3), "kept_seconds": kept,
            "source_duration": whole}


def to_output_time(sections: list[list[float]], when: float) -> float:
    """Source time -> time on the trimmed timeline (a moment inside a cut pause lands on the junction)."""
    cursor = 0.0
    for start, end in sections:
        if when < start:
            return cursor
        if when <= end:
            return cursor + when - start
        cursor += end - start
    return cursor


def to_source_time(sections: list[list[float]], when: float) -> float:
    """Time on the trimmed timeline -> source time."""
    cursor = 0.0
    for start, end in sections:
        if when < cursor + end - start:
            return start + when - cursor
        cursor += end - start
    return sections[-1][1] if sections else when


def _envelope(samples: np.ndarray, rate: int = RATE) -> np.ndarray:
    """Smoothed level in dB per `HOP` seconds (50 ms window)."""
    size = int(rate * HOP)
    frames = samples[: len(samples) // size * size].reshape(-1, size).astype(np.float64)
    if not len(frames):
        return np.zeros(1)
    db = 20.0 * np.log10(np.sqrt((frames ** 2).mean(axis=1)) + 1e-9)
    return np.convolve(db, np.ones(5) / 5.0, mode="same")


def _quietest(envelope: np.ndarray, low: float, high: float) -> float:
    first, last = int(low / HOP), max(int(low / HOP) + 1, int(high / HOP))
    window = envelope[min(first, len(envelope) - 1):min(last, len(envelope))]
    return (min(first, len(envelope) - 1) + int(np.argmin(window))) * HOP


def shot_plan(sections: list[list[float]], *, seg_min: float = 2.4, seg_max: float = 4.2,
              envelope: np.ndarray | None = None) -> list[dict[str, Any]]:
    """Cut plan (`render_cut` segments, source time) that tiles the sections with shots of `seg_min`..`seg_max`
    seconds, each inner boundary at the quietest moment near its ideal place — never inside a loud word."""
    segments: list[dict[str, Any]] = []
    for start, end in sections:
        length = end - start
        pieces = max(1, min(int(-(-length // seg_max)), max(1, int(length // seg_min))))
        bounds = [start]
        for piece in range(1, pieces):
            ideal = start + length * piece / pieces
            reach = max(0.0, (length / pieces - seg_min) / 2)
            floor = max(bounds[-1] + seg_min, start + length - seg_max * (pieces - piece))   # every piece stays ...
            ceiling = min(bounds[-1] + seg_max, start + length - seg_min * (pieces - piece))  # ... seg_min..seg_max long
            low, high = max(floor, ideal - reach), min(ceiling, ideal + reach)
            if high < low:
                low = high = min(max(ideal, floor), ceiling)
            bounds.append(round(_quietest(envelope, low, high) if envelope is not None else ideal, 3))
        bounds.append(end)
        segments.extend({"src": 0, "start": round(low, 3), "len": round(high - low, 3)}
                        for low, high in zip(bounds, bounds[1:]) if high - low > 0.05)
    return segments


def plan_speech(source: Path, *, seg_min: float = 2.4, seg_max: float = 4.2, trim: bool = True,
                min_gap: float = MIN_GAP, keep_gap: float = KEEP_GAP) -> dict[str, Any]:
    """Everything a talking clip's render needs: kept sections, dead-air cuts and the shot plan (source time)."""
    samples = decode_mono(source)
    duration = float(probe_video(source)["duration"] or len(samples) / RATE)
    segments, detector = vad_segments(source) if trim else ([], "off")
    speech = speech_sections(segments, duration, min_gap=min_gap, keep_gap=keep_gap)
    if not trim:
        speech.update(sections=[[0.0, round(duration, 3)]], cuts=[], head=0.0, tail=0.0, speech_seconds=0.0,
                      kept_seconds=round(duration, 3))
    plan = shot_plan(speech["sections"], seg_min=seg_min, seg_max=seg_max, envelope=_envelope(samples))
    return {**speech, "detector": detector, "segments": plan, "seconds": round(sum(s["len"] for s in plan), 3)}


def trim_speech_audio(source: Path, sections: list[list[float]], out_wav: Path, *, reduce_noise: bool = True) -> float:
    """The source audio cut down to `sections` (sample-exact `atrim` + `concat`), denoised, as 48 kHz stereo WAV."""
    labels = [f"[s{i}]" for i in range(len(sections))]
    graph = [f"[0:a]asplit={len(sections)}{''.join(labels)}"] if len(sections) > 1 else []
    for index, (start, end) in enumerate(sections):
        origin = labels[index] if len(sections) > 1 else "[0:a]"
        graph.append(f"{origin}atrim=start={start:.3f}:end={end:.3f},asetpts=PTS-STARTPTS[a{index}]")
    joined = "".join(f"[a{i}]" for i in range(len(sections)))
    graph.append(f"{joined}concat=n={len(sections)}:v=0:a=1{',' + DENOISE_FILTER if reduce_noise else ''}[out]")
    out_wav.parent.mkdir(parents=True, exist_ok=True)
    tmp = out_wav.with_name(f".{out_wav.stem}.{uuid.uuid4().hex[:8]}.wav")
    try:
        res = run_subprocess([find_tool("ffmpeg"), "-hide_banner", "-nostdin", "-loglevel", "error", "-y", "-i", str(source),
                              *filter_complex_args(";".join(graph)), "-map", "[out]", "-ar", "48000", "-ac", "2",
                              "-c:a", "pcm_s16le", str(tmp)], timeout=300)
        if res.returncode != 0 or not tmp.is_file():
            raise RuntimeError(f"ตัดช่วงเงียบของเสียงต้นฉบับไม่สำเร็จ: {(res.stderr or b'').decode('utf-8', 'replace')[-400:]}")
        os.replace(tmp, out_wav)
    finally:
        tmp.unlink(missing_ok=True)
    return media_duration(out_wav)


__all__ = ["KEEP_AFTER", "KEEP_GAP", "LEAD_IN", "MIN_GAP", "MIN_SHOT", "TAIL", "decode_mono", "plan_speech", "shot_plan",
           "speech_sections", "to_output_time", "to_source_time", "trim_speech_audio", "vad_segments"]


if __name__ == "__main__":  # helper process of `vad_segments`: `python -m sj88_autocute.audio_dsp.speech --vad VIDEO`
    import sys

    print(json.dumps({"segments": [[round(start, 3), round(end, 3)] for start, end in _silero(decode_mono(Path(sys.argv[-1])))]}))
