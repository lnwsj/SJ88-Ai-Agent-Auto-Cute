"""Media validation, stock title rendering and the verified MP4 export."""

from __future__ import annotations

import hashlib
import json
import math
import subprocess
from pathlib import Path

import cv2
import numpy as np

from sj88_autocute.config import detect_thai_font, find_tool
from sj88_autocute.cover import append_opening_cover_ass, render_cover_preview_jpg
from sj88_autocute.media import render_cut
from sj88_autocute.media.exposure import exposure_report, final_target, source_luma
from sj88_autocute.qa_verify import check_cover_pixel_diff
from sj88_autocute.subtitles import burn_ass_to_mp4, write_ass, write_srt

from .settings import HEIGHT, MAX_SECONDS, VIDEO_THREADS, WIDTH


class MediaError(RuntimeError):
    def __init__(self, code: str, message: str, status=422):
        super().__init__(message)
        self.code = code
        self.status = status


CROP = f"scale={WIDTH}:{HEIGHT}:force_original_aspect_ratio=increase,crop={WIDTH}:{HEIGHT},setsar=1"
COVER_STYLE = "gold_editorial"
COVER_POSITION = "bottom"
COVER_LAYOUT = {"scale_factor": 0.74}


def ffmpeg(*args: str, timeout: int = 180):
    return subprocess.run(
        [find_tool("ffmpeg"), "-hide_banner", "-nostdin", "-loglevel", "error", "-y",
         "-filter_threads", str(VIDEO_THREADS), *args],
        capture_output=True, check=True, timeout=timeout,
    )


def inspect_video(path: Path) -> dict:
    raw = subprocess.run(
        [find_tool("ffprobe"), "-v", "error", "-protocol_whitelist", "file,pipe", "-show_streams", "-show_format",
         "-of", "json", str(path)],
        capture_output=True, check=True, timeout=20,
    )
    body = json.loads(raw.stdout)
    picture = next(s for s in body["streams"] if s["codec_type"] == "video" and not s.get("disposition", {}).get("attached_pic"))
    sound = next((s for s in body["streams"] if s["codec_type"] == "audio"), {})
    encoded_width, encoded_height = int(picture["width"]), int(picture["height"])
    rotation = next((entry["rotation"] for entry in picture.get("side_data_list", []) if "rotation" in entry),
                    picture.get("tags", {}).get("rotate", 0))
    rotation = round(float(rotation)) % 360
    width, height = (encoded_height, encoded_width) if rotation in (90, 270) else (encoded_width, encoded_height)
    return {"duration":round(float(body["format"]["duration"]), 4),"width":width,"height":height,
            "encoded_width":encoded_width,"encoded_height":encoded_height,"rotation":rotation,
            "video_codec":picture.get("codec_name"),"audio_codec":sound.get("codec_name"),
            "has_audio":bool(sound), "container":body["format"]["format_name"]}


def probe_source(path: Path) -> dict:
    try:
        info = inspect_video(path)
    except (subprocess.SubprocessError, KeyError, ValueError, StopIteration) as exc:
        raise MediaError("DAMAGED_VIDEO", "อ่านคลิปนี้ไม่ได้ ลองเปิดต้นฉบับแล้วส่งออกเป็น MP4 ใหม่") from exc
    if "mov" not in info["container"].split(","):
        raise MediaError("INVALID_CONTAINER", "กรุณาเลือกไฟล์ MP4 หรือ MOV ที่เปิดเล่นได้", 415)
    if not math.isfinite(info["duration"]) or info["duration"] < 1 or info["duration"] > MAX_SECONDS:
        raise MediaError("DURATION", f"เลือกระยะวิดีโอตั้งแต่ 1 ถึง {MAX_SECONDS} วินาที")
    if min(info["width"], info["height"]) < 32 or max(info["width"], info["height"]) > 4096:
        raise MediaError("RESOLUTION", "รับวิดีโอที่มีความกว้างและสูงไม่เกิน 4096 พิกเซล")
    return info


def generate_poster(source: Path, output: Path, duration: float):
    try:
        ffmpeg("-ss", f"{min(0.25, duration / 4):.3f}", "-i", str(source),
               "-vf", f"{CROP},scale=540:960", "-frames:v", "1", "-q:v", "3", str(output), timeout=40)
        if not output.is_file():
            raise MediaError("DAMAGED_VIDEO", "เปิดเฟรมแรกไม่ได้ กรุณาลองไฟล์อื่น")
    except subprocess.SubprocessError as exc:
        raise MediaError("DAMAGED_VIDEO", "เปิดตัวอย่างคลิปไม่ได้ กรุณาลองไฟล์อื่น") from exc


def title_lines(text: str) -> list[str]:
    return text.splitlines() if text else ["คลิปของฉัน"]


def preview_cover(poster: Path, output: Path, text: str):
    if output.is_file():
        return
    font, fonts, _ = detect_thai_font("")
    import uuid

    temporary = output.with_name(f".cover-{uuid.uuid4().hex}.jpg")
    try:
        render_cover_preview_jpg(poster, temporary, width=540, height=960, lines=title_lines(text), style=COVER_STYLE,
                                 font=font, fonts_dir=fonts, position=COVER_POSITION, adaptive_layout=COVER_LAYOUT,
                                 platform="reels")
        temporary.replace(output)
    except RuntimeError as exc:
        raise MediaError("PREVIEW_FAILED", "ทำตัวอย่างปกไม่สำเร็จ กรุณาลองอีกครั้ง") from exc
    finally:
        temporary.unlink(missing_ok=True)


def check_qr(source: Path) -> int:
    """Reject a visible, decodable QR before making a downloadable artifact."""
    size = 400
    frame = size * size
    result = ffmpeg(
        "-i", str(source), "-an", "-vf", f"fps=2,scale={size}:{size}:force_original_aspect_ratio=decrease,"
        f"pad={size}:{size}:(ow-iw)/2:(oh-ih)/2,format=gray", "-f", "rawvideo", "-pix_fmt", "gray", "-", timeout=90,
    )
    detector = cv2.QRCodeDetector()
    for offset in range(0, len(result.stdout) - frame + 1, frame):
        picture = np.frombuffer(result.stdout, dtype=np.uint8, count=frame, offset=offset).reshape(size, size)
        text, _points, _cleaned = detector.detectAndDecode(picture)
        if text:
            raise MediaError("VISIBLE_QR", "พบ QR ในคลิป กรุณาปิด QR แล้วอัปโหลดไฟล์ใหม่")
    return len(result.stdout) // frame


def assemble(
    source: Path, folder: Path, sections: list[list[float]], sound: Path | None,
    options: dict, cues: list[dict], *, has_audio: bool, prepared_encoder: str | None = None,
) -> tuple[Path, Path, str]:
    video = folder / "cut.mp4"
    plain = folder / "plain.mp4"
    target = folder / "rendered.mp4"
    encoder = prepared_encoder
    if encoder is None:
        plan = {"segments":[{"src":0,"start":start,"len":round(end-start, 3)} for start,end in sections]}
        encoder = render_cut({0:source}, plan, video, WIDTH, HEIGHT, fit_mode="center", zoom_max=1.9, exposure="auto")
    if has_audio:
        pad = ["-af", "apad"] if prepared_encoder else []
        ffmpeg("-i", str(video), "-i", str(sound or source), "-map", "0:v:0", "-map", "1:a:0", *pad,
               "-c:v", "copy", "-c:a", "aac", "-b:a", "160k", "-shortest", "-movflags", "+faststart", str(plain))
    else:
        video.replace(plain)

    if not options["cover"] and not cues:
        return plain, plain, encoder
    font, fonts, font_file = detect_thai_font("")
    ass = folder / "overlays.ass"
    write_ass(cues, ass, width=WIDTH, height=HEIGHT, style_id="yellow_pop", position_percent=82, font_size=72,
              font_family=font, font_ttf=font_file, platform="reels", animate=False)
    if cues:
        write_srt(cues, folder / "captions.srt")
    if options["cover"]:
        append_opening_cover_ass(ass, width=WIDTH, height=HEIGHT, duration=inspect_video(plain)["duration"],
                                 lines=title_lines(options["cover_text"]), style=COVER_STYLE, font=font,
                                 position=COVER_POSITION, adaptive_layout=COVER_LAYOUT, animate=True)
    encoder = burn_ass_to_mp4(plain, ass, target, fonts_dir=fonts)
    return target, plain, encoder


def verify(source: Path, target: Path, plain: Path, *, expected: float, audio: bool, cover: bool,
           cues: list[dict], speech: bool, denoise: dict) -> dict:
    info = inspect_video(target)
    ffmpeg("-ss", f"{min(info['duration'] / 2, 0.4):.3f}", "-i", str(target), "-frames:v", "1",
           "-f", "null", "-", timeout=30)
    ffmpeg("-ss", f"{max(0.1, info['duration'] - 0.3):.3f}", "-i", str(target), "-frames:v", "1",
           "-f", "null", "-", timeout=30)
    overlay = check_cover_pixel_diff(plain, target, cover_rect_norm=[0.08,0.40,0.92,0.88]) if cover else {}
    lighting = exposure_report(source)
    ffmpeg_path = find_tool("ffmpeg")
    # Grade the footage itself. Title and subtitle pixels intentionally change the final mean.
    footage = source_luma(ffmpeg_path, plain)
    output = footage if plain == target else source_luma(ffmpeg_path, target)
    mean = round(float(footage.mean()), 2) if footage.size else 0
    output_mean = round(float(output.mean()), 2) if output.size else 0
    original_mean = float(lighting.get("mean_before") or 0)
    threshold = final_target(original_mean) if original_mean else 0
    checks = {
        "portrait_h264":(info["width"],info["height"],info["video_codec"])==(WIDTH,HEIGHT,"h264"),
        "duration":abs(info["duration"] - expected)<=max(.65, expected*.04),
        "original_audio":(info["audio_codec"]=="aac") if audio else not info["has_audio"],
        "cover_burned":not cover or (overlay.get("cover_visible_early") is True and overlay.get("cover_cleared_after_intro") is True),
        "cue_order":all(0<=c["start"]<c["end"]<=info["duration"]+.15 for c in cues)
                    and all(b["start"]>=a["end"] for a,b in zip(cues,cues[1:])),
        "brightness":mean>=max(18,threshold-8) and output_mean>=18,
        "speech_cleanup":not speech or denoise.get("model")=="DeepFilterNet3",
    }
    return {"verified":all(checks.values()),"checks":checks,"media":info,"cover":overlay,
            "luma":{"input":original_mean,"footage":mean,"output":output_mean,"target":threshold},"subtitle_cues":len(cues),
            "audio":"original","tts_requests":0,"denoise":denoise}


def file_hash(path: Path) -> str:
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()
