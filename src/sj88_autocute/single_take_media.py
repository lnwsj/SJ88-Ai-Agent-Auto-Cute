"""Keep one continuous source and one voice performance on the original timeline."""

from __future__ import annotations

from dataclasses import dataclass
from fractions import Fraction
import json
from pathlib import Path
import re
import subprocess
from tempfile import TemporaryDirectory

import numpy as np
from PIL import Image

from .locked_captions import write_ass
from .locked_voice import save, sha_file
from .locked_voice_media import RATE, clean, pcm, write_wav
from .subtitles import _TimeMap, write_srt

WIDTH, HEIGHT = 1080, 1920
TIMESCALE = 90_000
ENGLISH_CTA = "Interested? Tap the basket below."
POSITION = 78
THAI_SIZE = 140


@dataclass(frozen=True)
class VideoTimeline:
    """Times of displayed frames, measured from the first displayed frame."""

    pts: tuple[Fraction, ...]
    duration: Fraction
    stream: dict
    time_base: Fraction
    origin: Fraction = Fraction(0)

    @property
    def frames(self):
        return len(self.pts)


def timeline(path: Path) -> VideoTimeline:
    probe = subprocess.run(
        [
            "ffprobe",
            "-v",
            "error",
            "-select_streams",
            "v:0",
            "-show_packets",
            "-show_streams",
            "-show_entries",
            "packet=pts,duration:stream=index,time_base,codec_name,width,height,"
            "duration_ts,avg_frame_rate,sample_aspect_ratio:stream_side_data=rotation",
            "-of",
            "json",
            str(path),
        ],
        check=True,
        capture_output=True,
        encoding="utf8",
    )
    info = json.loads(probe.stdout)
    if not info.get("streams") or not info.get("packets"):
        raise ValueError(f"No usable video track in {path.name}")
    stream = info["streams"][0]
    base = Fraction(stream["time_base"])
    packets = info["packets"]
    if any("pts" not in p for p in packets):
        raise ValueError(f"Missing frame timestamps in {path.name}")
    packets.sort(key=lambda p: int(p["pts"]))
    first = int(packets[0]["pts"])
    ticks = tuple(int(p["pts"]) - first for p in packets)
    if any(a >= b for a, b in zip(ticks, ticks[1:])):
        raise ValueError(f"Source has repeated presentation timestamps: {path.name}")
    last_duration = int(packets[-1].get("duration") or 0)
    if last_duration > 0:
        seconds = base * (ticks[-1] + last_duration)
        # Packet durations may reflect decode order's last sample on reordered streams.
        # Prefer the stream duration when it describes the same visible frame interval.
        declared = base * int(stream.get("duration_ts") or 0)
        if ticks[-1] * base < declared and abs(declared - seconds) <= Fraction(1, 20):
            seconds = declared
    elif int(stream.get("duration_ts") or 0) > ticks[-1]:
        seconds = base * int(stream["duration_ts"])
    elif len(ticks) >= 2:
        seconds = base * (ticks[-1] + ticks[-1] - ticks[-2])
    else:
        raise ValueError(f"Cannot determine last frame duration: {path.name}")
    return VideoTimeline(tuple(t * base for t in ticks), seconds, stream, base, first * base)


def compare_timeline(source: VideoTimeline, output: VideoTimeline) -> dict:
    if source.frames != output.frames:
        raise ValueError(f"Frame count changed: {source.frames} -> {output.frames}")
    delta = max((abs(a - b) for a, b in zip(source.pts, output.pts)), default=0)
    if delta > Fraction(1, TIMESCALE):
        raise ValueError(f"Presentation timestamp changed by {float(delta):.6f} s")
    closing_delta = abs(source.duration - output.duration)
    # Muxers can round the final sample duration when VFR sources have no last-packet length.
    tail = source.duration - source.pts[-1]
    if closing_delta > max(Fraction(2, 1000), tail):
        raise ValueError(f"Video end changed by {float(closing_delta):.6f} s")
    if output.stream["width"] != WIDTH or output.stream["height"] != HEIGHT:
        raise ValueError("Output must be 1080x1920")
    return {
        "source_frames": source.frames,
        "output_frames": output.frames,
        "max_pts_error_s": float(delta),
        "video_end_delta_s": float(closing_delta),
        "source_time_base": str(source.time_base),
        "output_time_base": str(output.time_base),
    }


def ffmpeg(args: list[str], *, cwd: Path | None = None) -> bytes:
    """Fail on decoder or encoder errors and keep diagnostic output short."""
    cmd = ["ffmpeg", "-hide_banner", "-loglevel", "error", "-nostdin", "-xerror", *args]
    result = subprocess.run(cmd, cwd=cwd, capture_output=True)
    if result.returncode or result.stderr:
        detail = result.stderr.decode("utf8", "replace")[-1500:]
        raise ValueError(f"FFmpeg ({result.returncode}): {detail}")
    return result.stdout


def video_flags(crf: int) -> list[str]:
    return [
        "-c:v",
        "libx264",
        "-preset",
        "veryfast",
        "-crf",
        str(crf),
        "-threads:v",
        "5",
        "-pix_fmt",
        "yuv420p",
        "-fps_mode:v",
        "passthrough",
        "-enc_time_base:v",
        f"1:{TIMESCALE}",
        "-video_track_timescale",
        str(TIMESCALE),
        "-map_metadata",
        "-1",
        "-movflags",
        "+faststart",
    ]


def lock_picture(
    source: Path, target: Path, *, zoom: float, focus_x: float, focus_y: float
) -> dict:
    original = timeline(source)
    cycles = 2 if original.duration >= 15 else 1
    amount = f"(1-1/(1+{zoom:.6f}*(0.5-0.5*cos({2*cycles}*PI*on/{max(1, original.frames-1)}))))"
    points = []
    for x, y in ((0, 0), (1, 0), (0, 1), (1, 1)):
        points.extend(
            [
                f"W*({x}+({focus_x-x:.6f})*{amount})",
                f"H*({y}+({focus_y-y:.6f})*{amount})",
            ]
        )
    filters = (
        f"scale={WIDTH}:{HEIGHT}:force_original_aspect_ratio=decrease:"
        "force_divisible_by=2:reset_sar=1,"
        f"pad={WIDTH}:{HEIGHT}:(ow-iw)/2:(oh-ih)/2,setsar=1,format=yuv420p,"
        f"perspective={':'.join(points)}:sense=source:eval=frame:interpolation=cubic,"
        f"settb=1/{TIMESCALE},setpts=PTS-STARTPTS"
    )
    target.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=target.parent) as scratch:
        pending = Path(scratch) / target.name
        ffmpeg(
            [
                "-filter_threads",
                "3",
                "-threads",
                "3",
                "-i",
                str(source),
                "-map",
                "0:v:0",
                "-vf",
                filters,
                "-an",
                "-sn",
                "-dn",
                *video_flags(15),
                str(pending),
            ]
        )
        locked = timeline(pending)
        audit = compare_timeline(original, locked)
        pending.replace(target)
    return {
        **audit,
        "duration": float(locked.duration),
        "source_duration": float(original.duration),
        "frames": locked.frames,
        "picture_path": str(target),
        "picture_sha256": sha_file(target),
        "zoom": {"peak": 1 + zoom, "cycles": cycles, "focus": [focus_x, focus_y]},
    }


def still(path: Path, seconds: float, dest: Path) -> None:
    dest.parent.mkdir(parents=True, exist_ok=True)
    ffmpeg(
        [
            "-y",
            "-threads",
            "2",
            "-ss",
            f"{seconds:.6f}",
            "-i",
            str(path),
            "-map",
            "0:v:0",
            "-frames:v",
            "1",
            "-vf",
            "scale=360:-2",
            "-q:v",
            "2",
            str(dest),
        ]
    )
    if not dest.is_file():
        raise ValueError(f"No video image at {seconds:.3f} s in {path.name}")


def check_cover(path: Path) -> dict:
    with Image.open(path) as image:
        if image.format != "PNG" or image.mode != "RGBA":
            raise ValueError(
                "Place generated RGBA title artwork in generated_art/clip_NNN.png"
            )
        alpha = image.getchannel("A")
        bounds = alpha.point(lambda level: 255 if level >= 64 else 0).getbbox()
        if alpha.getextrema()[0] > 32 or alpha.getextrema()[1] < 128 or bounds is None:
            raise ValueError(
                "Title PNG needs a transparent background and visible lettering"
            )
        return {
            "sha256": sha_file(path),
            "canvas": list(image.size),
            "bounds": list(bounds),
        }


def _rms_silences(waveform, threshold: float = 0.006) -> list[tuple[int, int]]:
    """Return near-silent runs in sample indices, using 10 ms RMS blocks."""
    block = RATE // 100
    complete = waveform[: len(waveform) // block * block].reshape(-1, block)
    quiet = np.sqrt(np.mean(complete**2, axis=1)) < threshold
    runs = np.flatnonzero(np.diff(np.r_[False, quiet, False])).reshape(-1, 2)
    return [(int(a) * block, int(b) * block) for a, b in runs]


def _cue_samples(
    script: dict, recognized: dict, start: int, end: int, alignment: list[float] | None
):
    if alignment is not None:
        if len(alignment) != len(script["cues"]):
            raise ValueError(
                "Alignment must contain one provider timestamp for each bilingual cue"
            )
        times = [round(float(t) * RATE) for t in alignment]
    else:
        canonical = "".join(clean(c["th"]) for c in script["cues"])
        mapper = _TimeMap(
            recognized["anchors"], len(canonical), display_clean=canonical
        )
        times = [start]
        offset = 0
        for cue in script["cues"][:-1]:
            offset += len(clean(cue["th"]))
            times.append(round(mapper.t(offset) * RATE))
    times = [max(start, times[0]), *times[1:], end]
    if any(b - a < 0.29 * RATE for a, b in zip(times, times[1:])):
        raise ValueError(
            "Cue boundaries are crowded or outside the recorded speech. Review cue text and alignment."
        )
    return times


def arrange_voice(waveform, script, recognized, duration, alignment=None):
    """Align cues and fit by editing quiet samples between phrases at 1× speed."""
    target = round(duration * RATE)
    lead, tail = round(0.085 * RATE), round(0.32 * RATE)
    quiet = _rms_silences(waveform)
    if not len(waveform) or (
        quiet and quiet[0][0] == 0 and quiet[0][1] >= len(waveform) - 240
    ):
        raise ValueError("Narration WAV contains no usable speech")
    head = quiet[0][1] if quiet and quiet[0][0] == 0 else 0
    foot = (
        quiet[-1][0] if quiet and quiet[-1][1] >= len(waveform) - 240 else len(waveform)
    )
    start = max(0, head - round(0.045 * RATE))
    end = min(len(waveform), foot + round(0.055 * RATE))
    if end - start < 0.6 * RATE:
        raise ValueError("Narration is too short to contain a sales line and the CTA")
    cues_at = _cue_samples(script, recognized, start, end, alignment)
    # Extend only gaps near an actual cue start, outside detected speech. Use every eligible
    # gap at most once so a long pause is not introduced inside a multi-syllable word.
    gaps = [(a, b) for a, b in quiet if start < a < b < end and b - a >= 0.075 * RATE]
    edits = {}
    for a, b in gaps:
        if b - a > 1.06 * RATE:
            edits[(a, b)] = round(0.47 * RATE) - (b - a)
    needed = target - (lead + (end - start) + tail + sum(edits.values()))
    if needed > 0:
        slots = sorted(
            {
                min(near, key=lambda gap: abs(sum(gap) / 2 - edge))
                for edge in cues_at[1:-1]
                if (
                    near := [
                        gap
                        for gap in gaps
                        if gap[0] - 0.18 * RATE <= edge <= gap[1] + 0.095 * RATE
                    ]
                )
            }
        )
        # A natural closing hold is useful for CTA. Keep it short and still
        # leave at most about 0.9 s total quiet between spoken phrases.
        spare_tail = min(needed, round(0.15 * RATE))
        needed -= spare_tail
        for idx, gap in enumerate(slots):
            current = gap[1] - gap[0] + edits.get(gap, 0)
            extra = min(
                max(0, round(0.83 * RATE) - current), round(needed / (len(slots) - idx))
            )
            if extra:
                edits[gap] = edits.get(gap, 0) + extra
                needed -= extra
        if needed > 0.06 * RATE:
            raise ValueError(
                f"Narration leaves {needed/RATE:.2f} s unfilled at natural pace. Retake with more breathing room or fit a fuller script."
            )
    elif needed < 0:
        for a, b in sorted(gaps, key=lambda g: g[1] - g[0], reverse=True):
            current = b - a + edits.get((a, b), 0)
            cut = min(-needed, max(0, current - round(0.13 * RATE)))
            if cut:
                edits[(a, b)] = edits.get((a, b), 0) - cut
                needed += cut
            if not needed:
                break
        if needed < 0:
            raise ValueError(
                f"Narration exceeds locked picture by {-needed/RATE:.2f} s. Retake brisker or shorten the copy."
            )

    def mapped(samples):
        return (
            lead
            + samples
            - start
            + sum(
                round(change * min(1.0, max(0.0, (samples - a) / (b - a))))
                for (a, b), change in edits.items()
            )
        ) / RATE

    parts = [np.zeros(lead, dtype=np.float32)]
    cursor = start
    pauses = []
    for (a, b), change in sorted(edits.items()):
        if not change:
            continue
        midpoint = (a + b) // 2
        left = midpoint - (abs(change) // 2 if change < 0 else 0)
        right = left + max(0, -change)
        if left < a or right > b:
            raise ValueError("Silence edit would affect recorded speech")
        parts.extend(
            [waveform[cursor:left], np.zeros(max(0, change), dtype=np.float32)]
        )
        cursor = right
        pauses.append({"raw_seconds": midpoint / RATE, "delta_seconds": change / RATE})
    parts.append(waveform[cursor:end])
    fitted = np.concatenate(parts)
    if len(fitted) > target:
        raise ValueError("Fitted narration exceeds locked picture")
    edges = [mapped(s) for s in cues_at]
    # Allow the preceding caption to clear before the spoken basket instruction.
    # The CTA correlation checker also considers a tolerance around the start.
    cues = []
    for i, cue in enumerate(script["cues"]):
        stop = edges[i + 1] - (0.18 if i == len(script["cues"]) - 2 else 0)
        if stop - edges[i] < 0.29:
            raise ValueError(
                "A bilingual caption is too short to read. Merge shorter phrases or retime."
            )
        cues.append(
            {
                "text": cue["th"],
                "secondary_text": cue["en"],
                "start": edges[i],
                "end": stop,
            }
        )
    return (
        np.pad(fitted, (0, target - len(fitted))),
        cues,
        {
            "tempo": 1.0,
            "raw_seconds": len(waveform) / RATE,
            "raw_trim_s": [start / RATE, end / RATE],
            "quiet_edits": pauses,
            "tail_s": (target - len(fitted)) / RATE,
            "alignment_s": edges,
        },
    )


def _loudness(args: list[str], *, cwd=None) -> dict:
    command = ["ffmpeg", "-hide_banner", "-nostdin", "-loglevel", "info", *args]
    result = subprocess.run(
        command,
        cwd=cwd,
        capture_output=True,
        check=True,
        encoding="utf8",
        errors="replace",
    )
    return json.loads(re.findall(r"\{[^{}]+\}", result.stderr)[-1])


def master_and_subtitle(raw, script, recognized, duration, assets, *, alignment=None):
    assets.mkdir(parents=True, exist_ok=True)
    filtered = ffmpeg(
        [
            "-i",
            str(raw),
            "-af",
            "highpass=f=75",
            "-ac",
            "1",
            "-ar",
            str(RATE),
            "-f",
            "f32le",
            "pipe:1",
        ]
    )
    voice, cues, fit = arrange_voice(
        np.frombuffer(filtered, dtype="<f4"), script, recognized, duration, alignment
    )
    dry, master = assets / "dry.wav", assets / "voice.wav"
    write_wav(dry, voice)
    # Preserve the attack and intonation of the original performance.
    filters = "acompressor=threshold=0.125:ratio=2:attack=9:release=115:makeup=1.5,loudnorm=I=-15:TP=-2:LRA=8:print_format=json"
    measured = _loudness(["-i", str(dry), "-af", filters, "-f", "null", "-"])
    for name, key in (
        ("I", "input_i"),
        ("TP", "input_tp"),
        ("LRA", "input_lra"),
        ("thresh", "input_thresh"),
        ("offset", "target_offset"),
    ):
        tag = name if name == "offset" else f"measured_{name}"
        filters += f":{tag}={measured[key]}"
    filters += f":linear=true,aresample={RATE},apad,atrim=end_sample={len(voice)}"
    _loudness(
        [
            "-y",
            "-i",
            str(dry),
            "-af",
            filters,
            "-ac",
            "1",
            "-ar",
            str(RATE),
            "-c:a",
            "pcm_s16le",
            str(master),
        ]
    )
    cta = cues[-1]
    a, b = round(cta["start"] * RATE), round(cta["end"] * RATE)
    write_wav(assets / "cta.wav", pcm(master)[a:b])
    write_srt(cues, assets / "subtitles.srt")
    style = write_ass(
        cues,
        assets / "subtitles.ass",
        width=WIDTH,
        height=HEIGHT,
        style_id="yellow_pop",
        position_percent=POSITION,
        font_size=THAI_SIZE,
    )
    save(assets / "cues.json", {"cues": cues, "performance": fit, "style": style})
    return cues, fit


def burn(picture, png, cover, duration, assets):
    a, b, c, d = cover["bounds"]
    # Crop only PNG padding, then limit the visible sticker to about 72% × 12% of the video.
    w, h = c - a, d - b
    scale = min(780 / w, 230 / h)
    width, height = max(2, 2 * int(w * scale / 2)), max(2, 2 * int(h * scale / 2))
    end = min(3.33, duration * 0.42)
    fade = min(0.28, end * 0.2)
    overlay = (
        f"[1:v]format=rgba,crop={w}:{h}:{a}:{b}:exact=1,scale={width}:{height}:flags=lanczos,"
        f"fade=t=out:st={end-fade:.6f}:d={fade:.6f}:alpha=1[title];"
        f"[0:v][title]overlay=x=(W-w)/2-12:y=154:eof_action=pass:enable='lt(t,{end:.6f})'[named];"
        "[named]ass=filename=subtitles.ass:shaping=complex,format=yuv420p[out]"
    )
    out = assets / "video.mp4"
    ffmpeg(
        [
            "-y",
            "-filter_complex_threads",
            "3",
            "-threads",
            "3",
            "-i",
            str(picture),
            "-loop",
            "1",
            "-framerate",
            "30",
            "-t",
            f"{end+.1:.6f}",
            "-i",
            str(png),
            "-i",
            "voice.wav",
            "-filter_complex",
            overlay,
            "-map",
            "[out]",
            "-map",
            "2:a:0",
            *video_flags(18),
            "-c:a",
            "aac",
            "-b:a",
            "160k",
            "-ar",
            "48000",
            out.name,
        ],
        cwd=assets,
    )
    return out, {
        "ends_at_s": end,
        "fade_s": fade,
        "shown_width": width,
        "shown_height": height,
    }


def audit_audio(path, master) -> dict:
    audio = pcm(path).astype(np.float64)
    gold = pcm(master).astype(np.float64)
    if len(audio) < len(gold) - 0.030 * RATE:
        raise ValueError("Final AAC ends before the mastered voice")
    common = min(len(gold), len(audio))
    corr = float(np.corrcoef(audio[:common], gold[:common])[0, 1])
    levels = _loudness(
        [
            "-i",
            str(path),
            "-vn",
            "-af",
            "loudnorm=I=-15:TP=-2:LRA=8:print_format=json",
            "-f",
            "null",
            "-",
        ]
    )
    lufs, tp = float(levels["input_i"]), float(levels["input_tp"])
    gaps = _rms_silences(audio, 0.009)
    longest = max(
        ((b - a) / RATE for a, b in gaps if a > 0 and b < len(audio) - 240), default=0
    )
    if not (
        0.975 <= corr <= 1.000001
        and -16.5 <= lufs <= -13
        and tp < -0.5
        and longest <= 1.16
    ):
        raise ValueError(
            f"Audio QC failed: correlation {corr:.4f}, {lufs:.2f} LUFS, {tp:.2f} dBTP, longest internal quiet {longest:.2f} s"
        )
    return {
        "integrated_lufs": lufs,
        "true_peak_dbtp": tp,
        "clipping_risk": False,
        "master_correlation": round(corr, 6),
        "longest_internal_quiet_s": round(longest, 3),
    }
