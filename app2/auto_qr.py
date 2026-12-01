"""Protect reviewed QR locations in source coordinates before any crop or zoom."""

import json
import os
from pathlib import Path
import re
import subprocess

from sj88_autocute.config import find_tool
from sj88_autocute.cover.censor import append_censor_ass
from sj88_autocute.cover.tracker import track_seeds
from sj88_autocute.subtitles import write_ass

from .media import MediaError, check_qr, inspect_video
from .settings import DATA, VIDEO_THREADS


def prepare_auto_visual(source: Path, scratch: Path, *, source_sha256: str) -> tuple[Path, dict]:
    """Use a reviewed source-specific mask only on byte-identical uploads."""
    if not re.fullmatch(r"[a-f0-9]{64}", source_sha256):
        raise MediaError("QR_SOURCE", "ตรวจสอบไฟล์ต้นฉบับไม่ได้ กรุณาอัปโหลดอีกครั้ง")
    registry = Path(os.environ.get("APP2_QR_REGISTRY", DATA / "reviewed-qr"))
    record = registry / (source_sha256 + ".json")
    if not record.is_file():
        return source, {"mode": "scan", "sampled_frames": check_qr(source), "protected_intervals": []}

    config = json.loads(record.read_text(encoding="utf-8"))
    if config.get("source_sha256") != source_sha256 or not config.get("seeds"):
        raise MediaError("QR_SOURCE", "ข้อมูลสำหรับปิด QR ของคลิปนี้ยังไม่พร้อม")
    info = inspect_video(source)
    tracks = track_seeds(source, config["seeds"])
    if len(tracks) != len(config["seeds"]) or any(len(track) < 2 for track in tracks):
        raise MediaError("QR_TRACK", "ติดตามตำแหน่ง QR ในคลิปนี้ไม่ได้")

    intervals = []
    runs = []
    for index, points in enumerate(tracks):
        # Adjacent seeds describe the same moving target. Give each source
        # instant to one track and pad the endpoints between tracker samples.
        first, last = points[0], points[-1]
        begin = max(0, first["t"] - .2)
        end = last["t"] + .2
        if index:
            begin = max(begin, (tracks[index - 1][-1]["t"] + first["t"]) / 2)
        if index + 1 < len(tracks):
            end = min(end, (last["t"] + tracks[index + 1][0]["t"]) / 2)
        middle = [point for point in points if begin < point["t"] < end]
        runs.append([{**first, "t": begin}, *middle, {**last, "t": end}])
        intervals.append([round(begin, 3), round(min(end, info["duration"]), 3)])
    overlay = scratch / "protection.ass"
    write_ass([], overlay, width=info["width"], height=info["height"], font_family="sans-serif")
    applied = append_censor_ass(overlay, width=info["width"], height=info["height"],
                                runs=runs, animate_edges=False)
    if not applied.get("applied"):
        raise MediaError("QR_MASK", "ปิด QR ในคลิปนี้ไม่สำเร็จ")
    visual = scratch / "protected.mp4"
    result = subprocess.run([
        find_tool("ffmpeg"), "-v", "error", "-nostdin", "-y",
        "-threads", str(VIDEO_THREADS), "-i", str(source.resolve()), "-an",
        "-filter_threads", str(VIDEO_THREADS), "-vf", "ass=protection.ass,setsar=1",
        "-map_metadata", "-1", "-c:v", "libx264", "-threads", str(VIDEO_THREADS),
        "-preset", "ultrafast", "-crf", "17", "-pix_fmt", "yuv420p", str(visual.resolve()),
    ], cwd=scratch, capture_output=True, timeout=600)
    if result.returncode or not visual.is_file():
        raise MediaError("QR_MASK", "ปิด QR ในคลิปนี้ไม่สำเร็จ")
    checked = check_qr(visual)
    return visual, {"mode": "tracked_source_stickers", "source_sha256": source_sha256,
                    "sampled_frames": checked, "track_samples": sum(map(len, tracks)),
                    "protected_intervals": intervals}
