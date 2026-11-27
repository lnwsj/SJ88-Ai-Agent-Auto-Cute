"""Original-audio preparation: silence trimming, denoise and the 16 kHz ASR export."""
from __future__ import annotations

import re
import shutil
import tempfile
from pathlib import Path
from typing import Any

from ..config import find_tool
from ..media import has_encoder, probe_video, run_subprocess


SILENCE_FILTER = "silencedetect=n=-40dB:d=0.65"


DENOISE_FILTER = "afftdn=nr=12:nf=-42"


EDGE_PADDING = 0.12


_SILENCE_EVENT = re.compile(r"silence_(start|end):\s*([-+\d.eE]+)")


def kept_sections(events: str, duration: float) -> list[tuple[float, float]]:
    """Compute non-silent sections with edge padding (ported from Voice8 pf_media.py)."""
    silent: list[tuple[float, float]] = []
    start: float | None = None
    for kind, timecode in _SILENCE_EVENT.findall(events):
        second = max(0.0, min(duration, float(timecode)))
        if kind == "start":
            start = second
        elif start is not None:
            silent.append((start, second))
            start = None
    if start is not None:
        silent.append((start, duration))

    sections: list[tuple[float, float]] = []
    cursor = 0.0
    for s, e in silent:
        cut_start = s + EDGE_PADDING if s > 0.025 else 0.0
        cut_end = e - EDGE_PADDING if e < duration - 0.025 else duration
        if cut_end - cut_start < 0.08 or cut_end <= cursor:
            continue
        if cut_start > cursor:
            sections.append((cursor, cut_start))
        cursor = cut_end
    if duration > cursor:
        sections.append((cursor, duration))
    if sum(e - s for s, e in sections) < 0.4:
        return [(0.0, duration)]
    return sections


def prepare_original_media(
    source: Path,
    out_video: Path,
    out_wav_16k: Path,
    *,
    trim_silence: bool = True,
    reduce_noise: bool = True,
) -> dict[str, Any]:
    """Prepare original-speech video (silence cut + afftdn denoise + 16kHz ASR WAV; Voice8 pf_media.py)."""
    info = probe_video(source)
    if not info.get("has_audio"):
        raise RuntimeError("คลิปต้นฉบับไม่มีแทร็กเสียง ไม่สามารถใช้โหมด --audio-mode original ได้")
    duration = float(info["duration"])
    ffmpeg = find_tool("ffmpeg")

    sections = [(0.0, duration)]
    if trim_silence:
        analysis = f"{DENOISE_FILTER},{SILENCE_FILTER}" if reduce_noise else SILENCE_FILTER
        scan = run_subprocess([
            ffmpeg, "-hide_banner", "-nostdin", "-loglevel", "info",
            "-i", str(source), "-map", "0:a:0", "-af", analysis, "-f", "null", "-",
        ], timeout=300)
        if scan.returncode == 0:
            sections = kept_sections((scan.stderr or b"").decode("utf-8", "replace"), duration)

    cut_applied = sections != [(0.0, duration)]
    out_video.parent.mkdir(parents=True, exist_ok=True)
    out_wav_16k.parent.mkdir(parents=True, exist_ok=True)

    with tempfile.TemporaryDirectory(prefix="orig_prep_") as tmpdir:
        tmp_mp4 = Path(tmpdir) / "prepared.mp4"
        args = [ffmpeg, "-hide_banner", "-nostdin", "-loglevel", "error", "-y", "-i", str(source)]
        if cut_applied:
            count = len(sections)
            a_pre = f"asetpts=PTS-STARTPTS,{DENOISE_FILTER}" if reduce_noise else "asetpts=PTS-STARTPTS"
            v_labels = "".join(f"[v{i}]" for i in range(count))
            a_labels = "".join(f"[a{i}]" for i in range(count))
            graph = [
                f"[0:v:0]setpts=PTS-STARTPTS,split={count}{v_labels}",
                f"[0:a:0]{a_pre},asplit={count}{a_labels}",
            ]
            for i, (s, e) in enumerate(sections):
                graph.append(f"[v{i}]trim=start={s:.6f}:end={e:.6f},setpts=PTS-STARTPTS[vt{i}]")
                graph.append(f"[a{i}]atrim=start={s:.6f}:end={e:.6f},asetpts=PTS-STARTPTS[at{i}]")
            pairs = "".join(f"[vt{i}][at{i}]" for i in range(count))
            graph.append(f"{pairs}concat=n={count}:v=1:a=1[joined][outa]")
            graph.append("[joined]pad=ceil(iw/2)*2:ceil(ih/2)*2,format=yuv420p[outv]")
            script_file = Path(tmpdir) / "timeline.txt"
            script_file.write_text(";\n".join(graph), encoding="ascii")
            args += ["-filter_complex_script", str(script_file), "-map", "[outv]", "-map", "[outa]"]
        else:
            args += ["-map", "0:v:0", "-map", "0:a:0", "-vf", "pad=ceil(iw/2)*2:ceil(ih/2)*2,format=yuv420p"]
            if reduce_noise:
                args += ["-af", f"{DENOISE_FILTER},loudnorm=I=-15:TP=-1.5:LRA=9"]

        enc = "h264_nvenc" if has_encoder("h264_nvenc") else "libx264"
        enc_args = (
            ["-c:v", "h264_nvenc", "-preset", "p4", "-cq", "19", "-b:v", "0"]
            if enc == "h264_nvenc"
            else ["-c:v", "libx264", "-preset", "medium", "-crf", "18"]
        )
        args += [*enc_args, "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart", str(tmp_mp4)]
        res = run_subprocess(args, timeout=600)
        if res.returncode != 0 or not tmp_mp4.is_file():
            raise RuntimeError(f"เตรียมคลิปเสียงต้นฉบับไม่สำเร็จ: {(res.stderr or b'').decode('utf-8', 'replace')[-400:]}")
        shutil.copyfile(tmp_mp4, out_video)

    # Extract 16kHz mono PCM WAV for Whisper ASR
    wav_res = run_subprocess([
        ffmpeg, "-hide_banner", "-nostdin", "-loglevel", "error", "-y",
        "-i", str(out_video), "-vn", "-ac", "1", "-ar", "16000", "-c:a", "pcm_s16le", str(out_wav_16k),
    ], timeout=180)
    if wav_res.returncode != 0 or not out_wav_16k.is_file():
        raise RuntimeError("แยกไฟล์เสียง 16kHz จากคลิปต้นฉบับไม่สำเร็จ")

    prepared_info = probe_video(out_video)
    return {
        "trim_silence": trim_silence,
        "reduce_noise": reduce_noise,
        "silence_cut_applied": cut_applied,
        "source_duration": duration,
        "processed_duration": prepared_info["duration"],
        "trimmed_seconds": round(max(0.0, duration - float(prepared_info["duration"])), 3) if cut_applied else 0.0,
        "kept_sections": [[round(s, 3), round(e, 3)] for s, e in sections] if cut_applied else [],
    }
