"""Automated QA Gate, Contact Sheet generator, and pronunciation/audio/visual auditor.

Inspired by Voice8 `scripts/qa/v6_autocute_pro_face_geometry.py` and `verify_word_boundaries.py`:
1. Generates an annotated 5-frame QA Contact Sheet JPEG for instant visual verification.
2. Checks cover visibility during opening (0..cover_duration) and disappearance afterwards via pixel diff.
3. Checks audio loudness (LUFS / peak / clipping) via FFmpeg volumedetect & ebur128.
4. Audits Whisper ASR transcript vs intended TTS script to detect dropped/garbled narration.
5. Audits Thai SRT cues for stray leading punctuation (`!`, `?`, `ๆ`) and ungrounded price/promo claims.
"""
from __future__ import annotations

from difflib import SequenceMatcher
from pathlib import Path
import re
from typing import Any

from .config import find_tool
from .media import probe_video, run_subprocess

_PRICE_PROMO_RE = re.compile(r"(?:\d+\s*บาท|฿\s*\d+|ลด\s*\d+%|โปรโมชัน|ส่งฟรี|แถมฟรี|แฟลชเซล)")
_DANGLING_START_RE = re.compile(r"^[!?,.;:…ๆฯ！？]")
_LUFS_RE = re.compile(r"I:\s*(-?\d+(?:\.\d+)?)\s*LUFS")
_TRUE_PEAK_RE = re.compile(r"Peak:\s*(-?\d+(?:\.\d+)?)\s*dBFS")
_MAX_VOL_RE = re.compile(r"max_volume:\s*(-?\d+(?:\.\d+)?)\s*dB")
_MEAN_VOL_RE = re.compile(r"mean_volume:\s*(-?\d+(?:\.\d+)?)\s*dB")


def text_similarity(expected: str, observed: str) -> float:
    a = re.sub(r"[\s!?,.;:…\"'()\-]+", "", expected or "").lower()
    b = re.sub(r"[\s!?,.;:…\"'()\-]+", "", observed or "").lower()
    if not a or not b:
        return 0.0
    # autojunk=False: for strings over 200 chars difflib would treat the frequent Thai combining marks as
    # "junk" and report ~0.4 for a take that is really ~0.9 similar (which then triggers a needless TTS retry).
    return round(SequenceMatcher(None, a, b, autojunk=False).ratio(), 3)


def audit_audio_levels(media_path: Path) -> dict[str, Any]:
    ffmpeg = find_tool("ffmpeg")
    vol_res = run_subprocess([
        ffmpeg, "-hide_banner", "-nostdin", "-i", str(media_path),
        "-af", "volumedetect", "-f", "null", "-",
    ], timeout=120)
    vol_err = (vol_res.stderr or b"").decode("utf-8", "replace")
    max_db = float(m.group(1)) if (m := _MAX_VOL_RE.search(vol_err)) else None
    mean_db = float(m.group(1)) if (m := _MEAN_VOL_RE.search(vol_err)) else None

    ebur_res = run_subprocess([
        ffmpeg, "-hide_banner", "-nostdin", "-i", str(media_path),
        "-af", "ebur128=peak=true", "-f", "null", "-",
    ], timeout=120)
    ebur_err = (ebur_res.stderr or b"").decode("utf-8", "replace")
    lufs_matches = _LUFS_RE.findall(ebur_err)
    peak_matches = _TRUE_PEAK_RE.findall(ebur_err)
    integrated_lufs = float(lufs_matches[-1]) if lufs_matches else None
    true_peak = float(peak_matches[-1]) if peak_matches else None

    return {
        "integrated_lufs": integrated_lufs,
        "true_peak_dbfs": true_peak,
        "max_volume_db": max_db,
        "mean_volume_db": mean_db,
        "clipping_risk": (true_peak is not None and true_peak > -0.2) or (max_db is not None and max_db >= -0.1),
        "too_quiet": integrated_lufs is not None and integrated_lufs < -26.0,
    }


def audit_srt_and_copy(
    srt_path: Path | None,
    script: str,
    *,
    allowed_context: str = "",
) -> dict[str, Any]:
    dangling_cues: list[dict[str, Any]] = []
    cue_count = 0
    if srt_path and srt_path.is_file():
        blocks = [b.strip() for b in srt_path.read_text(encoding="utf-8").split("\n\n") if b.strip()]
        cue_count = len(blocks)
        for block in blocks:
            lines = block.splitlines()
            if len(lines) >= 3:
                text = " ".join(lines[2:]).strip()
                if _DANGLING_START_RE.match(text):
                    dangling_cues.append({"cue": lines[0], "text": text})

    # Fact guard: flag price/discount claims that were NOT in the user note / OCR context
    script_promos = set(_PRICE_PROMO_RE.findall(script or ""))
    context_promos = set(_PRICE_PROMO_RE.findall(allowed_context or ""))
    ungrounded_promos = sorted(script_promos - context_promos)

    return {
        "cue_count": cue_count,
        "dangling_punctuation_cues": dangling_cues,
        "ungrounded_price_promo_tokens": ungrounded_promos,
    }


def _grab_cv_frame(video_path: Path, second: float, width: int = 360, height: int = 640):
    import cv2

    cap = cv2.VideoCapture(str(video_path))
    try:
        cap.set(cv2.CAP_PROP_POS_MSEC, max(0.0, second) * 1000.0)
        ok, frame = cap.read()
        if not ok or frame is None:
            return None
        return cv2.resize(frame, (width, height), interpolation=cv2.INTER_AREA)
    finally:
        cap.release()


def check_cover_pixel_diff(
    clean_mp4: Path,
    final_mp4: Path,
    *,
    cover_duration: float = 3.0,
    cover_rect_norm: list[float] | None = None,
) -> dict[str, Any]:
    """Compare clean muxed video vs burned MP4 at early (1.0s) and post-cover timestamps."""
    import numpy as np

    w, h = 360, 640
    early_t = min(1.0, max(0.25, cover_duration * 0.4))
    late_t = cover_duration + 0.55

    c_early = _grab_cv_frame(clean_mp4, early_t, w, h)
    f_early = _grab_cv_frame(final_mp4, early_t, w, h)
    if c_early is None or f_early is None:
        return {"checked": False}

    if cover_rect_norm and len(cover_rect_norm) == 4:
        x1 = max(0, int(round(cover_rect_norm[0] * w)))
        y1 = max(0, int(round(cover_rect_norm[1] * h)))
        x2 = min(w, max(x1 + 10, int(round(cover_rect_norm[2] * w))))
        y2 = min(h, max(y1 + 10, int(round(cover_rect_norm[3] * h))))
    else:
        x1, y1, x2, y2 = 0, 0, w, int(h * 0.35)

    diff_early = np.max(np.abs(f_early[y1:y2, x1:x2].astype(np.int16) - c_early[y1:y2, x1:x2].astype(np.int16)), axis=2)
    early_changed_ratio = round(float(np.mean(diff_early >= 30)), 4)

    late_changed_ratio = None
    c_late = _grab_cv_frame(clean_mp4, late_t, w, h)
    f_late = _grab_cv_frame(final_mp4, late_t, w, h)
    if c_late is not None and f_late is not None:
        diff_late = np.max(np.abs(f_late[y1:y2, x1:x2].astype(np.int16) - c_late[y1:y2, x1:x2].astype(np.int16)), axis=2)
        late_changed_ratio = round(float(np.mean(diff_late >= 30)), 4)

    return {
        "checked": True,
        "early_second": round(early_t, 2),
        "early_cover_changed_ratio": early_changed_ratio,
        "cover_visible_early": early_changed_ratio >= 0.08,
        "late_second": round(late_t, 2),
        "late_zone_changed_ratio": late_changed_ratio,
        "cover_cleared_after_intro": (late_changed_ratio is None) or (late_changed_ratio < early_changed_ratio * 0.65),
    }


def generate_qa_contact_sheet(
    final_mp4: Path,
    out_jpg: Path,
    *,
    duration: float,
    cover_duration: float = 3.0,
    protected_boxes: list[dict[str, Any]] | None = None,
    cover_rect: list[float] | None = None,
    platform: str = "clean",
) -> str | None:
    """Create a crisp 5-panel horizontal QA contact sheet with timestamp banners, ROI boxes & optional platform UI HUD guides."""
    import cv2
    import numpy as np
    from .platform_safe import get_platform_profile

    prof = get_platform_profile(platform)
    hud_boxes = prof.get("hud_boxes") or []

    dur = max(1.0, float(duration))
    stamps = [
        min(dur * 0.15, max(0.4, min(1.0, cover_duration * 0.4))),
        min(dur - 0.3, max(cover_duration + 0.5, dur * 0.32)),
        min(dur - 0.3, dur * 0.54),
        min(dur - 0.3, dur * 0.76),
        max(0.2, dur - 0.65),
    ]
    info = probe_video(final_mp4)
    vw, vh = max(1, int(info.get("width") or 1080)), max(1, int(info.get("height") or 1920))
    pw = 360 if vw > vh else 324
    ph = max(180, min(576, int(round(pw * vh / vw))))
    panels = []
    for idx, ts in enumerate(stamps):
        frame = _grab_cv_frame(final_mp4, ts, pw, ph)
        if frame is None:
            continue
        if idx == 0:
            # Annotate protected boxes & cover rect on opening frame so occlusion is immediately visible
            for item in protected_boxes or []:
                b = item.get("box")
                if b and len(b) == 4:
                    color = (42, 220, 120) if item.get("kind") == "face" else (255, 196, 40)
                    cv2.rectangle(
                        frame,
                        (int(b[0] * pw), int(b[1] * ph)),
                        (int(b[2] * pw), int(b[3] * ph)),
                        color, 2,
                    )
            if cover_rect and len(cover_rect) == 4:
                cv2.rectangle(
                    frame,
                    (int(cover_rect[0] * pw), int(cover_rect[1] * ph)),
                    (int(cover_rect[2] * pw), int(cover_rect[3] * ph)),
                    (60, 120, 255), 2,
                )
        if idx == 1 and hud_boxes:
            # Draw translucent mobile app HUD zones on Beat 2 to visually verify safe-zone compliance
            overlay = frame.copy()
            for label, x1, y1, x2, y2 in hud_boxes:
                p1, p2 = (int(x1 * pw), int(y1 * ph)), (int(x2 * pw), int(y2 * ph))
                cv2.rectangle(overlay, p1, p2, (40, 40, 210), -1)
                cv2.rectangle(frame, p1, p2, (80, 90, 255), 1)
                cv2.putText(frame, label, (p1[0] + 4, min(ph - 6, p1[1] + 15)),
                            cv2.FONT_HERSHEY_SIMPLEX, 0.38, (240, 240, 255), 1, cv2.LINE_AA)
            cv2.addWeighted(overlay, 0.28, frame, 0.72, 0, frame)
        header = np.full((34, pw, 3), 22, dtype=np.uint8)
        tag = "COVER" if idx == 0 else (f"UI SAFE" if (idx == 1 and hud_boxes) else f"BEAT {idx + 1}")
        cv2.putText(header, f"{tag}  t={ts:.2f}s", (10, 23), cv2.FONT_HERSHEY_SIMPLEX, 0.54, (240, 240, 240), 1, cv2.LINE_AA)
        panels.append(cv2.vconcat([header, frame]))

    if not panels:
        return None
    sheet = cv2.hconcat(panels)
    out_jpg.parent.mkdir(parents=True, exist_ok=True)
    cv2.imwrite(str(out_jpg), sheet, [int(cv2.IMWRITE_JPEG_QUALITY), 88])
    return str(out_jpg)


def run_qa_audit(
    *,
    final_mp4: Path,
    clean_mp4: Path | None,
    srt_path: Path | None,
    display_script: str,
    tts_script: str,
    asr_observed_text: str,
    cover_receipt: dict[str, Any],
    allowed_context: str = "",
    qa_sheet_path: Path | None = None,
    platform: str = "clean",
) -> dict[str, Any]:
    """Run all visual, audio, pronunciation, and copy QA checks and return a verdict dict."""
    info = probe_video(final_mp4)
    duration = float(info.get("duration") or 0.0)
    audio_audit = audit_audio_levels(final_mp4)
    copy_audit = audit_srt_and_copy(srt_path, display_script, allowed_context=allowed_context)

    similarity = text_similarity(tts_script, asr_observed_text) if asr_observed_text else None
    cover_applied = cover_receipt.get("status") == "applied"
    cover_dur = float(cover_receipt.get("duration_seconds") or 3.0)
    cover_full = cover_receipt.get("duration_mode") == "full"
    placement = cover_receipt.get("placement") or {}
    cover_rect = placement.get("selected_rect")
    protected_boxes = placement.get("protected_boxes") or []

    visual_diff = (
        check_cover_pixel_diff(clean_mp4, final_mp4, cover_duration=cover_dur, cover_rect_norm=cover_rect)
        if (cover_applied and not cover_full and clean_mp4 and clean_mp4.is_file())
        else {"checked": False}
    )

    sheet_out = (
        generate_qa_contact_sheet(
            final_mp4,
            qa_sheet_path,
            duration=duration,
            cover_duration=min(3.0, cover_dur),
            protected_boxes=protected_boxes,
            cover_rect=cover_rect,
            platform=platform,
        )
        if qa_sheet_path
        else None
    )

    errors: list[str] = []
    warnings: list[str] = []

    if not info.get("has_audio"):
        errors.append("missing_audio_stream")
    if duration <= 0.5:
        errors.append("invalid_duration")
    if copy_audit["dangling_punctuation_cues"]:
        errors.append(f"dangling_punctuation_in_{len(copy_audit['dangling_punctuation_cues'])}_cues")
    if audio_audit["clipping_risk"]:
        warnings.append("audio_peak_near_clipping")
    if audio_audit["too_quiet"]:
        warnings.append("audio_too_quiet")
    if visual_diff.get("checked") and not visual_diff.get("cover_visible_early"):
        errors.append("cover_not_visible_in_opening_frame")
    if placement.get("selected_face_overlap", 0) > 0.15:
        warnings.append(f"cover_face_overlap_{placement['selected_face_overlap']:.2f}")
    if placement.get("selected_product_overlap", 0) > 0.25:
        warnings.append(f"cover_product_overlap_{placement['selected_product_overlap']:.2f}")
    if similarity is not None and similarity < 0.65:
        warnings.append(f"low_tts_asr_similarity_{similarity:.2f}")
    if copy_audit["ungrounded_price_promo_tokens"]:
        warnings.append("ungrounded_price_or_promo_claims")

    return {
        "passed": len(errors) == 0,
        "errors": errors,
        "warnings": warnings,
        "audio": audio_audit,
        "copy": copy_audit,
        "pronunciation_similarity": similarity,
        "visual_cover_diff": visual_diff,
        "qa_sheet": sheet_out,
    }
