"""Silero VAD, source-voice cleanup and offline Whisper subtitles."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from functools import lru_cache
from pathlib import Path

from pythainlp.util import normalize as normalize_thai

from sj88_autocute.audio_dsp.denoise import noise_floor
from sj88_autocute.audio_dsp.speech import speech_sections, to_output_time, trim_speech_audio
from sj88_autocute.subtitles import build_cues
from sj88_autocute.subtitles.chunker import MIN_WORD_CUE

from . import ROOT
from .settings import ASR_MODEL, DENOISE_PYTHON


def detect_sections(source: Path, duration: float, audio: bool) -> dict:
    regions = []
    if audio:
        from faster_whisper.audio import decode_audio
        from faster_whisper.vad import VadOptions, get_speech_timestamps

        samples = decode_audio(str(source), sampling_rate=16000)
        ranges = get_speech_timestamps(samples, VadOptions(min_speech_duration_ms=280, min_silence_duration_ms=600))
        regions = [(r["start"] / 16000, r["end"] / 16000) for r in ranges]
    return speech_sections(regions, duration)


def edit_timeline(analysis: dict, mode: str) -> dict:
    original = analysis["source_duration"]
    keep_all = mode == "keep" or (mode == "auto" and analysis["kept_seconds"] < original * 0.60)
    if keep_all:
        return {"mode":"keep","reason":"selected" if mode=="keep" else "preserve_footage",
                "sections":[[0.0,original]],"kept_seconds":original}
    return {"mode":"trim" if analysis["kept_seconds"] < original else "keep",
            "reason":"speech_pauses" if analysis["speech_seconds"] else "no_speech",
            "sections":analysis["sections"],"kept_seconds":analysis["kept_seconds"]}


def clean_source_voice(source: Path, folder: Path, sections: list[list[float]]) -> tuple[Path, dict]:
    raw, clean = folder / "voice-raw.wav", folder / "voice-clean.wav"
    trim_speech_audio(source, sections, raw, reduce_noise=False)
    env = dict(os.environ, PYTHONPATH=str(ROOT / "src"), OMP_NUM_THREADS="3", MKL_NUM_THREADS="3",
               HF_HUB_OFFLINE="1", TRANSFORMERS_OFFLINE="1", CUDA_VISIBLE_DEVICES="")
    proc = subprocess.run(
        [DENOISE_PYTHON or sys.executable, "-m", "sj88_autocute.audio_dsp.denoise", str(raw), str(clean)],
        cwd=folder, env=env, capture_output=True, encoding="utf-8", errors="replace", timeout=180,
    )
    if proc.returncode or not clean.is_file():
        raise RuntimeError("DeepFilterNet3: " + proc.stderr[-550:])
    details = json.loads(proc.stdout.splitlines()[-1])
    if details["tool"] != "deepfilternet3":
        raise RuntimeError("The requested voice cleanup did not run")
    details.update(noise_floor_before_dbfs=round(noise_floor(raw), 2),
                   noise_floor_after_dbfs=round(noise_floor(clean), 2))
    return clean, details


@lru_cache(maxsize=1)
def whisper_model():
    from faster_whisper import WhisperModel

    if ASR_MODEL is None:
        raise RuntimeError("Whisper model is not configured")
    return WhisperModel(str(ASR_MODEL), device="cpu", compute_type="int8", cpu_threads=4, local_files_only=True)


def subtitle_cues(source: Path, ordered_sections: list[list[float]], language: str) -> tuple[list[dict], str]:
    segments, info = whisper_model().transcribe(
        str(source), language=language if language != "auto" else None, beam_size=3, word_timestamps=True,
        vad_filter=True, condition_on_previous_text=False,
    )
    anchors = []
    for segment in segments:
        for word in segment.words or []:
            start = to_output_time(ordered_sections, word.start)
            end = to_output_time(ordered_sections, word.end)
            text = word.word.translate(str.maketrans("", "", "\\{}"))
            # Whisper can give two Thai fragments the same timestamp. A zero-length
            # mark or final consonant still belongs to the spelling.
            inside = any(word.end >= left and word.start <= right for left, right in ordered_sections)
            if inside and text.strip():
                anchors.append((start, end, text))
    if not anchors:
        return [], info.language

    duration = round(sum(end - start for start, end in ordered_sections), 3)
    transcript = normalize_thai("".join(text for _start, _end, text in anchors)).strip()
    cues = []
    for cue in build_cues(transcript, anchors, 25, wordsub=True):
        start = max(cues[-1]["end"] if cues else 0, round(cue["start"], 3))
        end = min(duration, round(cue["end"], 3))
        text = normalize_thai(cue["text"]).strip()
        if end > start and text:
            cues.append({"start":start,"end":end,"text":text})
    return readable_cues(cues, duration), info.language


def readable_cues(cues: list[dict], duration: float) -> list[dict]:
    index = 0
    while index < len(cues):
        cue = cues[index]
        following = cues[index + 1] if index + 1 < len(cues) else None
        previous = cues[index - 1] if index else None
        limit = following["start"] if following else duration
        cue["end"] = round(min(limit, max(cue["end"], cue["start"] + MIN_WORD_CUE)), 3)
        cue["start"] = round(max(previous["end"] if previous else 0, min(cue["start"], cue["end"] - MIN_WORD_CUE)), 3)
        if round(cue["end"] - cue["start"], 3) < MIN_WORD_CUE and len(cues) > 1:
            if following:
                following["start"] = cue["start"]
                following["text"] = cue["text"] + " " + following["text"]
                cues.pop(index)
                continue
            previous["end"] = cue["end"]
            previous["text"] += " " + cue["text"]
            cues.pop(index)
        index += 1
    return cues
