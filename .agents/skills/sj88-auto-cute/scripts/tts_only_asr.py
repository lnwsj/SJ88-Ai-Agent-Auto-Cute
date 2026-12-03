"""Local speech model helpers of the TTS-only workflow: Whisper large-v3-turbo via `transformers` (no Gemini).

`gemini-3.8-flash-tts` (voice) is the only Google API this workflow calls; every timing / transcript check runs with
the open model cached by Hugging Face (`openai/whisper-large-v3-turbo`, ~1.6 GB, downloaded once).
"""
from __future__ import annotations

import os
import sys
import tempfile
import time
from pathlib import Path
from typing import Any

os.environ.setdefault("HF_HUB_OFFLINE", "1")  # use the local cache; load_large_asr() lifts this for a first download
sys.path.insert(0, str(Path(__file__).resolve().parent))
from tts_only_common import REPO_ROOT  # noqa: E402

sys.path.insert(0, str(REPO_ROOT / "src"))

WHISPER_LARGE = "openai/whisper-large-v3-turbo"
_WORKER: dict[str, Any] = {}  # the one inference thread (queue); see `_on_inference_thread`


def _on_inference_thread(work, *, timeout: float) -> Any:
    """Run `work()` on the process's single long-lived inference thread and return its result.

    The model used to be loaded on the main thread and called on a fresh thread per request; after several such
    requests in a row (a speech clip is transcribed window by window) the next OpenCV call in the process crashed
    with an access violation inside the Haar face detector (2026-11-28, 3 of 5 renders). Model load and every call
    now happen on one thread. A call that exceeds `timeout` fails that clip and the next one gets a fresh thread.
    """
    import queue
    import threading

    if "queue" not in _WORKER:
        jobs: "queue.Queue" = queue.Queue()

        def loop() -> None:
            while True:
                job = jobs.get()
                if job is None:
                    return
                function, done = job
                try:
                    _WORKER["result"] = function()
                except BaseException as exc:  # re-raised in the caller's thread
                    _WORKER["error"] = exc
                done.set()

        _WORKER["queue"] = jobs
        threading.Thread(target=loop, name="whisper-inference", daemon=True).start()
    _WORKER.pop("result", None)
    _WORKER.pop("error", None)
    done = threading.Event()
    _WORKER["queue"].put((work, done))
    if not done.wait(timeout):
        _WORKER.clear()  # a stuck call must not hold the queue
        raise TimeoutError(f"the local speech model did not return within {timeout:.0f}s — stuck GPU call")
    if "error" in _WORKER:
        raise _WORKER["error"]
    return _WORKER["result"]


def load_large_asr(device: str = "cuda:0"):
    """Local Whisper large-v3-turbo (transformers): the timing oracle of this workflow.

    Offline first (HF cache); when the model is not cached yet the hub is contacted once to download it.
    Built on the inference thread (`_on_inference_thread`), like every call made with it.
    """

    def build():
        # Transformers also invokes ffmpeg by name when decoding file inputs.
        ffmpeg_dir = REPO_ROOT / "runtime" / "ffmpeg"
        if (ffmpeg_dir / "ffmpeg.exe").is_file() and str(ffmpeg_dir) not in os.get_exec_path():
            os.environ["PATH"] = str(ffmpeg_dir) + os.pathsep + os.environ.get("PATH", "")
        import torch
        from transformers import pipeline

        options = {"model": WHISPER_LARGE, "device": device,
                   "dtype": torch.float16 if str(device).startswith("cuda") else torch.float32}
        bundled = REPO_ROOT / "runtime" / "whisper-large-v3-turbo"
        if bundled.is_dir():
            options["model"] = str(bundled)
            print(f"[asr] loading bundled model from {bundled}", file=sys.stderr, flush=True)
        elif os.environ.get("HF_HUB_OFFLINE", "") not in ("", "0"):
            from huggingface_hub import snapshot_download
            from huggingface_hub.errors import LocalEntryNotFoundError

            try:
                local = Path(snapshot_download(WHISPER_LARGE, local_files_only=True))
            except LocalEntryNotFoundError:
                local = None
            if local and all((local / f).is_file() for f in ("model.safetensors", "config.json", "preprocessor_config.json", "tokenizer.json")):
                options["model"] = str(local)
            else:
                print(f"[asr] {WHISPER_LARGE} needs local assets; downloading once", file=sys.stderr, flush=True)
                os.environ["HF_HUB_OFFLINE"] = "0"
        return pipeline("automatic-speech-recognition", **options)

    return _on_inference_thread(build, timeout=3600.0)


TRANSCRIBE_TIMEOUT = 240.0  # a 39 s take transcribes in ~7 s; a call that never returns must not hold the whole batch


def transcribe(asr, audio: Path, *, language: str = "th", timeout: float = TRANSCRIBE_TIMEOUT) -> dict[str, Any]:
    """Phrase-level transcript + timestamps of a 16 kHz mono copy of `audio`.

    The model call has a deadline: once (2026-11-28, batch sjza88) the alignment of the sixth take in a row sat on
    the GPU for 30+ minutes without returning — the same call replayed in a fresh process took 6 s — so a stuck call
    now fails that clip after `timeout` seconds and the batch moves on.
    """
    from sj88_autocute.media import find_tool, run_subprocess

    handle, name = tempfile.mkstemp(prefix=f"sj88_asr16k_{Path(audio).stem}_", suffix=".wav")  # unique: never a stale copy
    os.close(handle)
    temp = Path(name)
    try:
        res = run_subprocess([find_tool("ffmpeg"), "-y", "-hide_banner", "-loglevel", "error", "-nostdin", "-i", str(audio),
                              "-vn", "-ac", "1", "-ar", "16000", str(temp)], timeout=300)
        if res.returncode != 0 or not temp.is_file():
            raise RuntimeError(f"could not make the 16 kHz copy of {Path(audio).name}: "
                               f"{(res.stderr or b'').decode('utf-8', 'replace')[-200:]}")
        return _on_inference_thread(
            lambda: asr(str(temp), return_timestamps="word", generate_kwargs={"language": language, "task": "transcribe"}),
            timeout=timeout,
        )
    finally:
        try:
            temp.unlink(missing_ok=True)
        except OSError:  # still open in a call that ran out of time
            pass


def word_anchors(result: dict[str, Any]) -> list[tuple[float, float, str]]:
    """Phrase timestamps -> word anchors (subtitle tokenizer), spreading each phrase by character count."""
    from sj88_autocute.subtitles import _tokenize

    anchors: list[tuple[float, float, str]] = []
    for chunk in result.get("chunks") or []:
        phrase = str(chunk.get("text", "")).strip()
        stamp = chunk.get("timestamp")
        if not phrase or not isinstance(stamp, (list, tuple)) or stamp[0] is None:
            continue
        start = float(stamp[0])
        end = float(stamp[1]) if stamp[1] is not None else start + 0.15
        if anchors and start < anchors[-1][1]:  # overlapping chunks (pooled passes): never run backwards
            start = anchors[-1][1]
        if end <= start:
            end = start + 0.02
        tokens = _tokenize(phrase) or [phrase]
        total = sum(len(token) for token in tokens) or 1
        cursor = start
        for token in tokens:
            following = cursor + (end - start) * len(token) / total
            anchors.append((round(cursor, 3), round(max(cursor + 0.02, following), 3), token))
            cursor = following
    return anchors


def silences(audio: Path, *, noise_db: float = -40.0, min_sec: float = 0.25) -> list[tuple[float, float]]:
    """Silent stretches (at least `min_sec` below `noise_db`, after light denoise) straight from FFmpeg."""
    import re

    from sj88_autocute.media import find_tool, run_subprocess

    res = run_subprocess([find_tool("ffmpeg"), "-hide_banner", "-nostdin", "-i", str(audio), "-map", "0:a:0", "-af",
                          f"afftdn=nr=12:nf=-42,silencedetect=n={noise_db}dB:d={min_sec}", "-f", "null", "-"], timeout=300)
    text = (res.stderr or b"").decode("utf-8", "replace")
    starts = re.findall(r"silence_start:\s*([-+\d.eE]+)", text)
    ends = re.findall(r"silence_end:\s*([-+\d.eE]+)", text)
    return [(float(a), float(b)) for a, b in zip(starts, ends)]


def speech_gaps(audio: Path, *, min_sec: float = 0.25) -> list[tuple[float, float]]:
    """Pauses between speech stretches: Silero voice activity (energy silences only when the model cannot run)."""
    from sj88_autocute.audio_dsp import vad_segments

    segments, detector = vad_segments(audio)
    if detector != "silero":
        return silences(audio)
    return [(before[1], after[0]) for before, after in zip(segments, segments[1:]) if after[0] - before[0] >= min_sec]


def chunk_bounds(duration: float, pauses: list[tuple[float, float]], max_len: float, *, shift: float = 0.0,
                 mode: str = "mid") -> list[tuple[float, float]]:
    """Windows of at most `max_len` seconds for a chunked transcription; each boundary goes to the longest pause in the
    allowed range — in its middle (`mode` "mid") or at its first instant ("start": the next window opens on a pause).
    A fixed point near the window end when there is no pause."""
    bounds = [0.0]
    while duration - bounds[-1] > max_len:
        low, high = bounds[-1], bounds[-1] + max_len
        earliest = low + max_len * 0.35 + shift
        if mode == "start":
            inside = [(start, end) for start, end in pauses if earliest <= start <= high - 0.4]
        else:
            inside = [(start, end) for start, end in pauses if earliest <= start and end <= high - 0.3]
        start, end = max(inside, key=lambda gap: gap[1] - gap[0]) if inside else (high - 0.3, high - 0.3)
        bounds.append(start if mode == "start" else (start + end) / 2)
    bounds.append(duration)
    return list(zip(bounds, bounds[1:]))


def _window_words(asr, audio: Path, bounds: list[tuple[float, float]], language: str, pad: float, tag: str) -> list[dict[str, Any]]:
    """Recogniser chunks (absolute times on the timeline of `audio`) of every window, minus the padding's repeats."""
    from sj88_autocute.media import find_tool, media_duration, run_subprocess
    from sj88_autocute.subtitles import _tokenize

    duration = media_duration(audio)
    folder = Path(tempfile.gettempdir()) / "sj88_asr16k_chunks"
    folder.mkdir(exist_ok=True)
    chunks: list[dict[str, Any]] = []
    for index, (low, high) in enumerate(bounds):
        start, end = max(0.0, low - pad), min(duration, high + pad)
        piece = folder / f"{Path(audio).stem}_{tag}_{index:02d}_{os.getpid()}.wav"
        run_subprocess([find_tool("ffmpeg"), "-y", "-v", "error", "-nostdin", "-ss", f"{start:.3f}", "-t", f"{end - start:.3f}",
                        "-i", str(audio), "-vn", "-ac", "1", "-ar", "16000", str(piece)], timeout=300)
        result = transcribe(asr, piece, language=language)
        piece.unlink(missing_ok=True)
        for chunk in result.get("chunks") or []:
            stamp = chunk.get("timestamp")
            text = str(chunk.get("text", "")).strip()
            if not text or not isinstance(stamp, (list, tuple)) or stamp[0] is None:
                continue
            if stamp[1] is None and len(_tokenize(text)) > 1:
                continue  # "no ending timestamp": a hallucinated repeat of the last words squeezed into 0.15 s at the window's end
            begin = start + float(stamp[0])
            finish = start + float(stamp[1]) if stamp[1] is not None else begin + 0.15
            if index and begin < low - 0.02:  # the padding repeats the words of the neighbouring window
                continue
            if high < duration and begin >= high + 0.02:
                continue
            if chunks and begin < chunks[-1]["timestamp"][1] - 0.05:
                begin = chunks[-1]["timestamp"][1]
            chunks.append({"text": str(chunk["text"]), "timestamp": (begin, max(begin + 0.02, finish))})
    return chunks


def transcribe_chunks(asr, audio: Path, *, language: str = "th", max_len: float = 11.0, pad: float = 0.3,
                      passes: int = 1) -> dict[str, Any]:
    """Word-timestamped transcript of REAL speech, every window transcribed on its own.

    One pass over a long take can derail on a pause or an "umm" and hallucinate a syllable loop for everything after
    it; a window transcribed on its own cannot poison the next one. `passes` 2-4 pool the words of up to four
    windowings (voice-activity gaps and energy silences, each also shifted by a third of the window): the passages a
    windowing loses differ, and `subtitles.word_align` takes from the pool what it can trust. Same result shape as
    `transcribe()` (`word_anchors()` applies), on the timeline of `audio`; `text` is the first windowing's.
    """
    from sj88_autocute.media import media_duration

    duration = media_duration(audio)
    gaps, quiet = speech_gaps(audio), silences(audio)
    plans = [chunk_bounds(duration, gaps, max_len)]
    if passes >= 2:
        plans.append(chunk_bounds(duration, quiet, max_len, mode="start"))
    if passes >= 3:
        plans.append(chunk_bounds(duration, gaps, max_len, shift=max_len / 3))
    if passes >= 4:
        plans.append(chunk_bounds(duration, quiet, max_len, mode="start", shift=max_len / 3))
    pooled: dict[tuple[float, str], dict[str, Any]] = {}
    texts: list[str] = []
    for number, plan in enumerate(plans):
        chunks = _window_words(asr, audio, plan, language, pad, f"p{number}")
        if number == 0:
            texts = [str(chunk["text"]) for chunk in chunks]
        for chunk in chunks:
            pooled.setdefault((round(chunk["timestamp"][0], 2), str(chunk["text"]).strip()), chunk)
    ordered = sorted(pooled.values(), key=lambda chunk: chunk["timestamp"][0])
    return {"text": "".join(texts), "chunks": ordered}


def probe_tts_keys(text: str, voice: str = "Zephyr", *, timeout: float = 60.0) -> list[dict[str, Any]]:
    """One short TTS 3.8 request per key slot in .env (spends 1 request of every key's daily quota). No key material leaves."""
    from sj88_autocute.config import ApiKeyRing, load_env_files
    from sj88_autocute.google_tts_38 import synthesize_tts_38

    load_env_files()
    keys = ApiKeyRing().keys
    redactor = ApiKeyRing(keys)
    results: list[dict[str, Any]] = []
    for index, key in enumerate(keys):
        started = time.time()
        try:
            _audio, receipt = synthesize_tts_38(
                text, voice=voice, tone_profile="tiktok", target_lang="th",
                key_ring=ApiKeyRing([key]), output_wav=None, timeout=timeout,
            )
            results.append({"slot": index + 1, "ok": True, "http": receipt.get("http"),
                            "duration_seconds": receipt.get("duration_seconds"), "seconds": round(time.time() - started, 1)})
        except Exception as exc:  # the message is redacted by the key ring before it is reported
            results.append({"slot": index + 1, "ok": False, "error": redactor.redact(str(exc))[:160],
                            "seconds": round(time.time() - started, 1)})
    return results
