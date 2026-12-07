"""Long-Form Video Viral Highlight Clipper (`clip-highlights`: Live/Podcast/YouTube -> 2-5 Viral Shorts)."""
from __future__ import annotations

from copy import deepcopy
import json
import os
from pathlib import Path
import sys
import time
from typing import Any
import uuid

from .agent_ops import append_usage_log
from .batch_report import export_deliverable_zip, generate_html_qa_gallery
from .config import ApiKeyRing, find_tool, load_env_files, vision_model
from .logging_util import get_logger
from .media import _video_encoder_args, discover_input_videos, has_encoder, probe_video, run_subprocess
from .subtitles import _load_whisper
from .vision_script import _call_gemini_generate, _parse_json

_log = get_logger("highlights")


def transcribe_timestamped_segments(
    video_path: Path,
    *,
    source_lang: str = "",
    whisper_model: str = "",
    whisper_device: str = "",
) -> tuple[list[dict[str, Any]], str]:
    """Transcribe a long video into timestamped speech segments using local faster-whisper."""
    load_env_files()
    model_name = (whisper_model or os.environ.get("AUTOCUTE_WHISPER_MODEL") or "small").strip()
    device = (whisper_device or os.environ.get("AUTOCUTE_WHISPER_DEVICE") or "auto").strip()
    model, _, _ = _load_whisper(model_name, device)
    lang = source_lang.strip().lower() or None
    segments, info = model.transcribe(str(video_path), language=lang, vad_filter=True, beam_size=1)
    out: list[dict[str, Any]] = []
    for seg in segments:
        txt = (seg.text or "").strip()
        if txt and seg.end > seg.start:
            out.append({"start": round(float(seg.start), 2), "end": round(float(seg.end), 2), "text": txt})
    return out, str(getattr(info, "language", lang or "th"))


def _fallback_highlight_windows(duration: float, count: int, min_sec: float, max_sec: float) -> list[dict[str, Any]]:
    dur = max(4.0, float(duration))
    n = max(1, min(6, int(count)))
    if dur <= max_sec:
        win = max(4.0, min(dur, max_sec))
        if n == 1 or dur < min_sec * 1.4:
            return [{
                "start": 0.0, "end": round(win, 2), "viral_score": 82,
                "title": "ไฮไลท์หลัก", "cover_lines": ["ไฮไลท์เด็ด", "ห้ามพลาด", "ดูให้จบ!"],
                "hook_reason": "ช่วงเนื้อหาหลักที่ครบถ้วนที่สุดของคลิป",
            }]
        step = max(3.0, dur / n)
        return [{
            "start": round(i * step, 2),
            "end": round(min(dur, (i + 1) * step), 2),
            "viral_score": max(70, 88 - i * 4),
            "title": f"ไฮไลท์ช่วงที่ {i + 1}",
            "cover_lines": [f"ไฮไลท์ที่ {i + 1}", "ช็อตเด็ดคัดมาแล้ว", "ดูเลย!"],
            "hook_reason": "แบ่งช่วงจังหวะสำคัญตามโครงสร้างคลิป",
        } for i in range(n) if (i + 1) * step - i * step >= 3.0]

    seg_len = max(min_sec, min(max_sec, dur / max(1, n)))
    gap = (dur - seg_len) / max(1, n - 1) if n > 1 else 0.0
    out = []
    for i in range(n):
        st = round(min(dur - seg_len, i * gap), 2)
        en = round(min(dur, st + seg_len), 2)
        out.append({
            "start": st, "end": en, "viral_score": max(72, 90 - i * 4),
            "title": f"ไฮไลท์ช่วงที่ {i + 1}",
            "cover_lines": [f"ช่วงเด็ด #{i + 1}", "คัดเน้น ๆ", "ห้ามพลาด"],
            "hook_reason": "ช่วงเวลาหลักกระจายทั่วคลิป",
        })
    return out


def select_viral_highlights(
    transcript_segments: list[dict[str, Any]],
    duration: float,
    *,
    count: int = 3,
    min_sec: float = 12.0,
    max_sec: float = 45.0,
    note: str = "",
    key_ring: ApiKeyRing | None = None,
) -> list[dict[str, Any]]:
    """Ask Gemini to select top N self-contained viral highlight windows from timestamped ASR segments."""
    n = max(1, min(6, int(count)))
    dur = max(4.0, float(duration))
    eff_min = min(float(min_sec), max(4.0, dur * 0.45))
    eff_max = min(float(max_sec), dur)
    if not transcript_segments or len(transcript_segments) < 2:
        return _fallback_highlight_windows(dur, n, eff_min, eff_max)

    # Use `is not None` so an empty ApiKeyRing([]) is not replaced by .env keys.
    # An empty ring must skip Gemini entirely (otherwise httpx waits on invalid/missing keys).
    ring = key_ring if key_ring is not None else ApiKeyRing()
    if len(ring) == 0:
        return _fallback_highlight_windows(dur, n, eff_min, eff_max)

    # Keep prompt compact even for 30-minute recordings
    lines = [f"[{s['start']:.1f}-{s['end']:.1f}] {s['text']}" for s in transcript_segments[:280]]
    extra = f"\nบริบทสินค้า/หัวข้อ: {note.strip()}" if note.strip() else ""
    prompt = f"""คุณคือบรรณาธิการตัดต่อคลิปไวรัล TikTok/Reels/Shorts มืออาชีพ
ด้านล่างคือถอดเสียงพร้อมเวลา [start-end] ของวิดีโอยาว {dur:.1f} วินาที
คัดเลือกช่วงไฮไลท์ที่หยุดนิ้วดูที่สุดจำนวน {n} ช่วง (แต่ละช่วงยาวประมาณ {eff_min:.0f}–{eff_max:.0f} วินาที และไม่ซ้อนทับเวลากัน) โดยให้เริ่มและจบตรงขอบประโยคจริง{extra}

Transcript:
{chr(10).join(lines)}

ตอบกลับเป็น JSON รูปแบบนี้เท่านั้น:
{{
  "highlights": [
    {{
      "start": 0.0,
      "end": 18.5,
      "viral_score": 92,
      "title": "ชื่อไฮไลท์สั้น ๆ",
      "cover_lines": ["พาดหัวสั้นเด่น", "ประเด็นพีค", "คำปิดสั้น ๆ"],
      "hook_reason": "เหตุผลสั้น ๆ ว่าทำไมช่วงนี้จะไวรัล"
    }}
  ]
}}"""
    payload = {
        "contents": [{"parts": [{"text": prompt}]}],
        "generationConfig": {
            "responseMimeType": "application/json",
            "temperature": 0.45,
            "maxOutputTokens": 2048,
            "thinkingConfig": {"thinkingBudget": 0},
        },
    }
    try:
        raw_text, _, _ = _call_gemini_generate(vision_model(), payload, key_ring=ring, timeout=28.0)
        data = _parse_json(raw_text)
        picked: list[dict[str, Any]] = []
        for h in (data.get("highlights") or [])[:n]:
            if not isinstance(h, dict):
                continue
            try:
                st = max(0.0, min(dur - 3.0, float(h.get("start", 0.0))))
                en = max(st + 3.0, min(dur, float(h.get("end", st + eff_min))))
            except (TypeError, ValueError):
                continue
            if en - st > eff_max + 2.0:
                en = round(st + eff_max, 2)
            picked.append({
                "start": round(st, 2),
                "end": round(en, 2),
                "viral_score": max(1, min(100, int(h.get("viral_score") or 85))),
                "title": str(h.get("title") or "ไฮไลท์เด็ด").strip()[:60],
                "cover_lines": [str(x).strip() for x in (h.get("cover_lines") or []) if str(x).strip()][:3],
                "hook_reason": str(h.get("hook_reason") or "").strip()[:140],
            })
        if picked:
            picked.sort(key=lambda x: x["viral_score"], reverse=True)
            return picked[:n]
        _log.warning("Gemini highlight ranker returned no usable windows; using deterministic fallback")
    except Exception as exc:
        _log.warning("Gemini highlight ranker failed (%s); using deterministic fallback", exc)
    return _fallback_highlight_windows(dur, n, eff_min, eff_max)


def extract_subclip(src_mp4: Path, out_mp4: Path, start: float, end: float) -> Path:
    """Extract an accurate re-encoded sub-clip preserving audio sync for highlight editing."""
    dur = max(0.5, float(end) - float(start))
    out_mp4.parent.mkdir(parents=True, exist_ok=True)
    tmp = out_mp4.with_name(f".{out_mp4.stem}.{uuid.uuid4().hex[:8]}.sub.mp4")
    ffmpeg = find_tool("ffmpeg")
    encoders = ["h264_nvenc", "libx264"] if has_encoder("h264_nvenc") else ["libx264"]
    last_err = ""
    try:
        for enc in encoders:
            tmp.unlink(missing_ok=True)
            res = run_subprocess([
                ffmpeg, "-hide_banner", "-loglevel", "error", "-nostdin", "-y",
                "-ss", f"{max(0.0, float(start)):.3f}", "-t", f"{dur:.3f}", "-i", str(src_mp4),
                *_video_encoder_args(enc), "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "192k",
                "-movflags", "+faststart", str(tmp),
            ], timeout=300)
            if res.returncode == 0 and tmp.is_file() and tmp.stat().st_size > 0:
                os.replace(tmp, out_mp4)
                return out_mp4
            last_err = (res.stderr or b"").decode("utf-8", "replace")[-500:]
        raise RuntimeError(f"ตัดช่วงไฮไลท์ไม่สำเร็จ: {last_err}")
    finally:
        tmp.unlink(missing_ok=True)


def run_clip_highlights(
    base_cfg: Any,
    *,
    count: int = 3,
    min_sec: float = 12.0,
    max_sec: float = 45.0,
    source_lang: str = "",
) -> dict[str, Any]:
    """End-to-end Long-Video -> Viral Shorts Clipper (Whisper + Gemini ranker + AutoCute render + HTML Gallery)."""
    from .pipeline import run_autocute

    started = time.time()
    videos = discover_input_videos(base_cfg.input_path)
    primary = videos[0]
    info = probe_video(primary)
    duration = float(info["duration"])
    key_ring = ApiKeyRing() if not base_cfg.api_keys_raw else ApiKeyRing([k.strip() for k in base_cfg.api_keys_raw.split(",") if k.strip()])

    base_cfg.output_dir.mkdir(parents=True, exist_ok=True)
    sub_cache = base_cfg.output_dir / ".cache" / f"{primary.stem}_highlights"
    sub_cache.mkdir(parents=True, exist_ok=True)

    print(f"[highlights] Transcribing {primary.name} ({duration:.1f}s) for viral moment discovery...", file=sys.stderr, flush=True)
    segments, detected_lang = transcribe_timestamped_segments(
        primary, source_lang=source_lang, whisper_model=base_cfg.whisper_model, whisper_device=base_cfg.whisper_device,
    )
    print(f"[highlights] Ranking top {count} viral highlights ({len(segments)} ASR segments, lang={detected_lang})...", file=sys.stderr, flush=True)
    picks = select_viral_highlights(
        segments, duration, count=count, min_sec=min_sec, max_sec=max_sec, note=base_cfg.note, key_ring=key_ring,
    )

    all_outputs: list[dict[str, Any]] = []
    for idx, pick in enumerate(picks, 1):
        clip_raw = sub_cache / f"{primary.stem}_hl{idx:02d}.mp4"
        print(
            f"[highlights {idx}/{len(picks)}] Cutting {pick['start']}s..{pick['end']}s "
            f"(viral_score={pick['viral_score']}, title={pick['title']})...",
            file=sys.stderr, flush=True,
        )
        extract_subclip(primary, clip_raw, pick["start"], pick["end"])

        clip_cfg = deepcopy(base_cfg)
        clip_cfg.input_path = clip_raw
        clip_cfg.output_dir = base_cfg.output_dir
        clip_cfg.aspect = clip_cfg.aspect if clip_cfg.aspect != "source" else "9:16"
        clip_cfg.export_html = False
        clip_cfg.export_zip = False
        if pick.get("cover_lines") and not clip_cfg.cover_lines_override:
            clip_cfg.cover_lines_override = pick["cover_lines"]
        sub_manifest = run_autocute(clip_cfg)
        for out in sub_manifest["outputs"]:
            out["highlight"] = pick
            all_outputs.append(out)

    manifest: dict[str, Any] = {
        "ok": True,
        "mode": "clip_highlights",
        "source_video": str(primary),
        "source_duration": duration,
        "detected_language": detected_lang,
        "highlights_selected": picks,
        "outputs": all_outputs,
        "total_elapsed_seconds": round(time.time() - started, 2),
    }
    mp = base_cfg.output_dir / "highlights_manifest.json"
    manifest["manifest_path"] = str(mp)
    if base_cfg.export_html:
        manifest["html_report"] = generate_html_qa_gallery(manifest, base_cfg.output_dir / "report.html")
    mp.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    if base_cfg.export_zip:
        manifest["zip_export"] = export_deliverable_zip(manifest, base_cfg.output_dir / f"{primary.stem}_highlights.zip")
        mp.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    append_usage_log(base_cfg.output_dir, {
        "cmd": "clip_highlights",
        "stem": primary.stem,
        "vision_calls": 0,
        "text_calls": 1,
        "highlights": len(picks),
        "elapsed_seconds": manifest["total_elapsed_seconds"],
        "qa_passed": all(bool((o.get("qa") or {}).get("passed", True)) for o in all_outputs),
    })
    return manifest
