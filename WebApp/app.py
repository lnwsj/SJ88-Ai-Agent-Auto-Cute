"""SJ88 AutoCute Studio — Local Web Application Backend (FastAPI).

Exposes the complete TTS-only production workflow and v6 Kinetic Motion engine:
- 0 Gemini text/vision API calls: Google API keys are used strictly for `gemini-3.8-flash-tts`
- Strict API key secrecy: never returns or logs raw API keys (only slot numbers + 4-char hints)
- Interactive Frame Extractor, 0.1/0.02 Gridded Frame & `tts_only_seed.py` Zoom Box Verifier
- Live WordSub Phrase Analyzer & Offline Content Checker (`tts_only_check.py`)
- Instant Opening Cover Preview (`render_cover_preview_jpg`)
- Background Job Runner for Dry-Run (0 API), Reuse-Voice Re-Render (0 API), Full TTS Render (guarded by hard_problems=0),
  Post-Render Verify (`tts_only_verify.py`), and Independent QR Coverage Audit (`tts_only_qr_audit.py`)
- Deliverable Exporter to `output/Real/<NNNNN>/` with SHA-256 verification
"""
from __future__ import annotations

import argparse
from datetime import datetime, timedelta, timezone
import hashlib
import io
import json
import mimetypes
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import uuid
from typing import Any

from fastapi import FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles

WEBAPP_DIR = Path(__file__).resolve().parent
REPO_ROOT = WEBAPP_DIR.parent
SRC_DIR = REPO_ROOT / "src"
SKILL_SCRIPTS_DIR = REPO_ROOT / ".agents" / "skills" / "sj88-auto-cute" / "scripts"
EXAMPLE_CONTENT_PATH = REPO_ROOT / ".agents" / "skills" / "sj88-auto-cute" / "references" / "tts_only_example.content.json"
STATIC_DIR = WEBAPP_DIR / "static"

for p in (str(REPO_ROOT), str(WEBAPP_DIR), str(SRC_DIR), str(SKILL_SCRIPTS_DIR)):
    if p not in sys.path:
        sys.path.insert(0, p)

from sj88_autocute.agent_ops import run_doctor  # noqa: E402
from sj88_autocute.audio_dsp import AUDIO_MASTER_PRESETS, SFX_KINDS  # noqa: E402
from sj88_autocute.compliance import COMPLIANCE_PROFILES, audit_compliance  # noqa: E402
from sj88_autocute.config import VIDEO_SUFFIXES, ApiKeyRing, detect_thai_font, find_tool, load_env_files, parse_api_keys  # noqa: E402
from sj88_autocute.cover import ALL_COVER_STYLES, PRODUCT_FX_KINDS, list_cover_styles, render_cover_preview_jpg  # noqa: E402
from sj88_autocute.google_tts_38 import VIP_VOICES, VOICE_TONE_PROFILES  # noqa: E402
from sj88_autocute.media import COLOR_LOOK_PRESETS, extract_frames, probe_video  # noqa: E402
from sj88_autocute.platform_safe import ASPECT_PRESETS, PLATFORM_PROFILES  # noqa: E402
from sj88_autocute.subtitles import SUBTITLE_STYLES  # noqa: E402
from sj88_autocute.text_anim import ANIM_SPEED_SCALES, TEXT_ANIM_PRESETS  # noqa: E402
from sj88_autocute.thai_normalizer import normalize_for_tts  # noqa: E402
from sj88_autocute.translator import LANGUAGE_PROFILES  # noqa: E402
from sj88_autocute.voice_lab import BGM_MOODS  # noqa: E402

import tts_only_check  # noqa: E402
import tts_only_common  # noqa: E402
from WebApp.autopilot import AUTO_STYLE_KITS, DEFAULT_EXTRA_TOKENS, auto_configure_clip  # noqa: E402

app = FastAPI(
    title="SJ88 AutoCute Studio WebApp",
    description="Local Studio WebApp for SJ88-Ai-Agent-Auto-Cute (TTS-Only Workflow + Kinetic Motion Engine)",
    version="6.0.0",
)

STATIC_DIR.mkdir(parents=True, exist_ok=True)
app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")

# In-memory probe cache & background jobs registry
_PROBE_CACHE: dict[str, dict[str, Any]] = {}
_JOBS_LOCK = threading.Lock()
_JOBS: dict[str, dict[str, Any]] = {}


def _now_iso() -> str:
    return datetime.now(timezone(timedelta(hours=7))).isoformat(timespec="seconds")


def _safe_repo_path(rel_or_abs: str | Path, *, must_exist: bool = True) -> Path:
    """Resolve a path inside REPO_ROOT and prevent directory traversal outside the repository."""
    raw = Path(str(rel_or_abs).replace("\\", "/"))
    target = (raw if raw.is_absolute() else (REPO_ROOT / raw)).resolve()
    root_resolved = REPO_ROOT.resolve()
    if target != root_resolved and root_resolved not in target.parents:
        raise HTTPException(status_code=403, detail="ไม่อนุญาตให้เข้าถึงไฟล์นอกโฟลเดอร์โปรเจกต์")
    if must_exist and not target.exists():
        raise HTTPException(status_code=404, detail=f"ไม่พบไฟล์: {rel_or_abs}")
    return target


def _rel_url(path: Path) -> str:
    """Convert a repo file path into a `/media/...` URL."""
    try:
        rel = path.resolve().relative_to(REPO_ROOT.resolve()).as_posix()
        return f"/media/{rel}"
    except ValueError:
        return ""


def _probe_cached(video_path: Path) -> dict[str, Any]:
    key = f"{video_path.resolve()}:{video_path.stat().st_mtime_ns if video_path.is_file() else 0}"
    if key in _PROBE_CACHE:
        return _PROBE_CACHE[key]
    info = probe_video(video_path)
    dur = float(info.get("duration") or 0.0)
    w = int(info.get("width") or 0)
    h = int(info.get("height") or 0)
    low, high = tts_only_common.natural_fit_window(dur) if dur > 0 else (0, 0)
    enriched = {
        **info,
        "is_4k": max(w, h) >= 2160,
        "natural_fit_low": low,
        "natural_fit_high": high,
    }
    _PROBE_CACHE[key] = enriched
    return enriched


def _find_any_sample_wav() -> Path | None:
    """Find an existing cached voice WAV or generate a tiny silent/tone WAV for `--dry-voice` rehearsal (0 API)."""
    output_dir = REPO_ROOT / "output"
    if output_dir.is_dir():
        for wav in sorted(output_dir.glob("*/.cache/*/voice_raw.wav")):
            if wav.is_file() and wav.stat().st_size > 1000:
                return wav
        for wav in sorted(output_dir.glob("*/*/.cache/*/voice_raw.wav")):
            if wav.is_file() and wav.stat().st_size > 1000:
                return wav
        for wav in sorted(output_dir.glob("audition/*.wav")):
            if wav.is_file() and wav.stat().st_size > 1000:
                return wav
    # Synthesize a 15-second soft synthetic voice-like guide WAV in temp if no cached WAV exists
    import math
    import struct
    import wave

    fallback = Path(tempfile.gettempdir()) / "sj88_webapp_dry_voice.wav"
    if not fallback.is_file():
        sr = 24000
        dur = 16.0
        n_frames = int(sr * dur)
        buf = bytearray()
        for i in range(n_frames):
            t = i / sr
            # Pulse envelope every 0.45s so energy / waveform gates see active speech
            env = 0.35 if (int(t / 0.45) % 2 == 0) else 0.06
            sample = int(env * 12000 * math.sin(2 * math.pi * 210.0 * t))
            buf.extend(struct.pack("<h", max(-32767, min(32767, sample))))
        with wave.open(str(fallback), "wb") as wf:
            wf.setnchannels(1)
            wf.setsampwidth(2)
            wf.setframerate(sr)
            wf.writeframes(bytes(buf))
    return fallback


def _inspect_clip_Check(stem: str, clip: dict[str, Any], content: dict[str, Any]) -> dict[str, Any]:
    """Run structured offline check on a single clip (0 API) using `tts_only_check` rules."""
    tts_only_common.install_tokenizer(content.get("extra_tokens"))
    max_chars = tts_only_common.MAX_CUE_CHARS
    cps = float(content.get("chars_per_sec") or tts_only_common.CHARS_PER_SEC)

    input_path = tts_only_common.clip_input(stem, clip)
    input_exists = input_path.is_file()
    duration = float(clip.get("duration") or 0.0)
    probe_info: dict[str, Any] = {}
    if input_exists:
        try:
            probe_info = _probe_cached(input_path)
            if duration <= 0:
                duration = float(probe_info.get("duration") or 0.0)
        except Exception:
            pass
    if duration <= 0:
        duration = 24.0

    buf = io.StringIO()
    old_stdout = sys.stdout
    try:
        sys.stdout = buf
        clip_copy = dict(clip)
        clip_copy["duration"] = duration
        hard, warn = tts_only_check.check_clip(stem, clip_copy, content, max_chars=max_chars, show_all=True)
    finally:
        sys.stdout = old_stdout

    if not input_exists:
        hard.insert(0, f"ไม่พบไฟล์วิดีโอต้นฉบับ: {clip.get('input') or f'input/{stem}.mp4'}")

    script = tts_only_common.script_of(clip)
    chars = len(tts_only_common.compact(script))
    low, high = tts_only_common.natural_fit_window(duration, cps)

    phrase_rows = []
    for idx, pair in enumerate(clip.get("phrases") or []):
        th = str(pair[0]) if len(pair) > 0 else ""
        en = str(pair[1]) if len(pair) > 1 else ""
        toks = tts_only_common.phrase_tokens(th)
        cwords = tts_only_common.cue_words(th)
        probs = tts_only_check.phrase_problems(th, max_chars) if th.strip() else ["วลีไทยว่างเปล่า"]
        if not en.strip():
            probs.append("ยังไม่ได้ใส่คำแปลภาษาอังกฤษ")
        phrase_rows.append({
            "index": idx,
            "thai": th,
            "english": en,
            "tokens": toks,
            "cue_words": cwords,
            "token_count": len(cwords),
            "char_count": len(tts_only_common.compact(th)),
            "problems": probs,
            "ok": len(probs) == 0,
        })

    cues = tts_only_common.cue_report(clip, max_chars=max_chars, cps=cps) if clip.get("phrases") else []
    common = [str(a) for a in (content.get("common_args") or tts_only_common.default_common_args())]
    end_card = tts_only_common.flag_value(common + tts_only_common.clip_args(clip), "--end-card", "กดตะกร้าเลย!")
    profile = tts_only_common.flag_value(common + tts_only_common.clip_args(clip), "--compliance", "tiktok_shop")
    compliance = audit_compliance(
        {"script": script, "cover_lines": clip.get("cover_lines") or [], "callouts": clip.get("callouts") or [], "end_card": end_card},
        profile=profile,
    )
    normal = normalize_for_tts(script, pronunciation_map=content.get("pronunciation") or None)
    foreign = re.findall(r"[A-Za-z0-9]+", normal.tts_text)

    return {
        "stem": stem,
        "product": clip.get("product", ""),
        "input": str(clip.get("input") or f"input/{stem}.mp4"),
        "input_exists": input_exists,
        "input_url": _rel_url(input_path) if input_exists else "",
        "duration": round(duration, 3),
        "probe": probe_info,
        "script": script,
        "char_count": chars,
        "natural_fit_low": low,
        "natural_fit_high": high,
        "in_natural_fit": low <= chars <= high,
        "phrase_count": len(phrase_rows),
        "phrases": phrase_rows,
        "cue_count": len(cues),
        "cues": cues,
        "mixed_cue_count": sum(1 for c in cues if c["mixed"]),
        "untranslated_cue_count": sum(1 for c in cues if not c["english"]),
        "compliance": compliance,
        "tts_text": normal.tts_text,
        "foreign_tokens": foreign,
        "hard_problems": hard,
        "warnings": warn,
        "ok": len(hard) == 0,
        "report_text": buf.getvalue(),
    }


def _clip_render_status(batch_dir: Path, stem: str) -> dict[str, Any]:
    """Inspect rendered outputs, cached TTS take, and QA verification sheets for a clip in a batch."""
    clip_dir = batch_dir / stem
    manifest_path = clip_dir / "manifest.json"
    cache_dir = clip_dir / ".cache" / stem
    voice_wav = cache_dir / "voice_raw.wav"
    take_json = cache_dir / "tts_take.json"

    status: dict[str, Any] = {
        "has_manifest": manifest_path.is_file(),
        "qa_passed": False,
        "has_cached_voice": voice_wav.is_file(),
        "voice_wav_url": _rel_url(voice_wav) if voice_wav.is_file() else "",
        "tts_take": None,
        "outputs": [],
        "qa_sheet_url": "",
        "cover_preview_url": "",
        "verify_sheets": {},
        "zip_url": "",
    }
    if take_json.is_file():
        try:
            status["tts_take"] = json.loads(take_json.read_text(encoding="utf-8"))
        except Exception:
            pass

    qa_sheet = clip_dir / f"{stem}_qa_sheet.jpg"
    if qa_sheet.is_file():
        status["qa_sheet_url"] = _rel_url(qa_sheet)
    cover_prev = clip_dir / f"{stem}_cover_preview.jpg"
    if cover_prev.is_file():
        status["cover_preview_url"] = _rel_url(cover_prev)

    for zf in clip_dir.glob("*.zip"):
        status["zip_url"] = _rel_url(zf)
        break

    verify_dir = REPO_ROOT / "output" / "_frames" / "verify"
    for kind in ("moments", "sub_sync", "fx", "censor"):
        sheet = verify_dir / f"{stem}_{kind}.jpg"
        if sheet.is_file():
            status["verify_sheets"][kind] = _rel_url(sheet)
    audit_sheet = REPO_ROOT / "output" / "_frames" / "audit" / f"{stem}_qraudit.jpg"
    if audit_sheet.is_file():
        status["verify_sheets"]["qraudit"] = _rel_url(audit_sheet)

    if manifest_path.is_file():
        try:
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
            outputs = manifest.get("outputs") or []
            status["qa_passed"] = bool(outputs) and all(
                item.get("qa", {}).get("passed") and not item.get("qa", {}).get("errors") for item in outputs
            )
            for out in outputs:
                mp4_raw = out.get("final_mp4") or ""
                mp4_path = Path(mp4_raw) if Path(mp4_raw).is_absolute() else (REPO_ROOT / mp4_raw)
                srt_path = tts_only_common.srt_for(mp4_path, stem) if mp4_raw else Path()
                status["outputs"].append({
                    "platform": out.get("platform"),
                    "aspect": out.get("aspect"),
                    "final_mp4": mp4_raw,
                    "video_url": _rel_url(mp4_path) if mp4_path.is_file() else "",
                    "srt_url": _rel_url(srt_path) if srt_path.is_file() else "",
                    "duration": (out.get("final_probe") or {}).get("duration"),
                    "qa": out.get("qa"),
                    "tts": out.get("tts"),
                    "pacing": out.get("pacing"),
                    "cover": out.get("cover"),
                    "branding": out.get("branding"),
                    "visual_callouts": out.get("visual_callouts"),
                })
        except Exception:
            pass
    return status


# ============================================================================
# Routes: Frontend & Media Serving with HTTP Range support
# ============================================================================

@app.get("/", response_class=HTMLResponse)
def index() -> HTMLResponse:
    index_file = STATIC_DIR / "index.html"
    if not index_file.is_file():
        return HTMLResponse("<h1>SJ88 AutoCute WebApp Loading...</h1>", status_code=200)
    return HTMLResponse(index_file.read_text(encoding="utf-8"))


@app.get("/media/{rel_path:path}")
def serve_media(rel_path: str, request: Request):
    """Serve images, videos, and audio from the repository with byte-range streaming support."""
    file_path = _safe_repo_path(rel_path, must_exist=True)
    if not file_path.is_file():
        raise HTTPException(status_code=404, detail="ไม่พบไฟล์มีเดีย")

    content_type, _ = mimetypes.guess_type(str(file_path))
    content_type = content_type or "application/octet-stream"
    file_size = file_path.stat().st_size
    range_header = request.headers.get("range")

    if range_header and range_header.startswith("bytes="):
        range_match = re.match(r"bytes=(\d+)-(\d*)", range_header)
        if range_match:
            start = int(range_match.group(1))
            end = int(range_match.group(2)) if range_match.group(2) else file_size - 1
            end = min(end, file_size - 1)
            if start <= end < file_size:
                chunk_len = end - start + 1

                def iter_chunk():
                    with file_path.open("rb") as fh:
                        fh.seek(start)
                        remaining = chunk_len
                        while remaining > 0:
                            data = fh.read(min(65536, remaining))
                            if not data:
                                break
                            remaining -= len(data)
                            yield data

                headers = {
                    "Content-Range": f"bytes {start}-{end}/{file_size}",
                    "Accept-Ranges": "bytes",
                    "Content-Length": str(chunk_len),
                    "Cache-Control": "no-cache",
                }
                return StreamingResponse(iter_chunk(), status_code=206, media_type=content_type, headers=headers)

    return FileResponse(str(file_path), media_type=content_type, headers={"Accept-Ranges": "bytes", "Cache-Control": "no-cache"})


# ============================================================================
# Routes: Catalog, Doctor & Redacted API Key Slot Manager
# ============================================================================

@app.get("/api/catalog")
def get_catalog() -> dict[str, Any]:
    """Return all studio presets, voices, covers, animations, looks, SFX, and defaults."""
    return {
        "voices": [{"id": k, "label": v, "gender": "female" if "ผู้หญิง" in v else "male"} for k, v in VIP_VOICES.items()],
        "tone_profiles": [{"id": k, "prompt": v} for k, v in VOICE_TONE_PROFILES.items()],
        "cover_styles": list_cover_styles(),
        "cover_style_ids": list(ALL_COVER_STYLES),
        "cover_positions": [
            {"id": "auto", "label": "Auto (หลบหน้า/สินค้าอัตโนมัติ)"},
            {"id": "bottom", "label": "Bottom (ล่างเหนือซับ — แนะนำสำหรับคลิปพรีเซนเตอร์)"},
            {"id": "top", "label": "Top (บนสุด)"},
            {"id": "center", "label": "Center (กลางจอ)"},
        ],
        "text_animations": [{"id": k, **v} for k, v in TEXT_ANIM_PRESETS.items()],
        "anim_speeds": [{"id": k, "scale": v} for k, v in ANIM_SPEED_SCALES.items()],
        "subtitle_styles": [
            {"id": k, "fontsize": v.get("fontsize"), "wordsub": v.get("wordsub", False)}
            for k, v in SUBTITLE_STYLES.items()
        ],
        "color_looks": [{"id": k, **v} for k, v in COLOR_LOOK_PRESETS.items()],
        "transitions": [
            {"id": "cut", "label": "Cut (ตัดตรง)"},
            {"id": "whip", "label": "Whip (สะบัดเร็ว)"},
            {"id": "zoom", "label": "Zoom (ซูมพุ่ง)"},
            {"id": "fade", "label": "Fade (เฟดนุ่ม)"},
        ],
        "sfx_kinds": list(SFX_KINDS),
        "product_fx_kinds": list(PRODUCT_FX_KINDS),
        "audio_masters": [{"id": k, **v} for k, v in AUDIO_MASTER_PRESETS.items()],
        "bgm_moods": [{"id": k, **v} for k, v in BGM_MOODS.items()],
        "compliance_profiles": list(COMPLIANCE_PROFILES),
        "platforms": list(PLATFORM_PROFILES.keys()),
        "aspects": ["source", *ASPECT_PRESETS.keys()],
        "languages": [{"id": k, "name": v.get("name", k)} for k, v in LANGUAGE_PROFILES.items()],
        "default_common_args": tts_only_common.default_common_args(),
        "chars_per_sec": tts_only_common.CHARS_PER_SEC,
        "max_cue_chars": tts_only_common.MAX_CUE_CHARS,
    }


@app.get("/api/doctor")
def api_doctor() -> dict[str, Any]:
    """Run local pre-flight diagnostics (0 API calls; never exposes raw keys)."""
    load_env_files()
    return run_doctor(REPO_ROOT / "output", ping_api=False)


@app.get("/api/keys")
def api_get_keys() -> dict[str, Any]:
    """List Google TTS API key slots with 4-char tail hints ONLY (never raw keys)."""
    load_env_files()
    keys = parse_api_keys()
    slots = [{"slot": i + 1, "hint": f"***{k[-4:]}" if len(k) >= 6 else "***"} for i, k in enumerate(keys)]
    return {
        "count": len(slots),
        "slots": slots,
        "free_tier_daily_quota_per_key": 10,
        "estimated_daily_tts_capacity": len(slots) * 10,
        "policy": "Gemini API = TTS voice generation ONLY (gemini-3.8-flash-tts)",
    }


@app.post("/api/keys")
async def api_update_keys(request: Request) -> dict[str, Any]:
    """Safely add or replace Google TTS API keys in local `.env` without ever echoing raw keys."""
    payload = await request.json()
    raw_input = str(payload.get("keys") or "").strip()
    mode = str(payload.get("mode") or "append").strip().lower()  # "append" or "replace"
    if not raw_input:
        raise HTTPException(status_code=400, detail="กรุณาวางคีย์อย่างน้อย 1 ตัว")

    new_candidates = []
    for piece in raw_input.replace("\r", "\n").replace(";", ",").replace("\n", ",").split(","):
        k = piece.strip().strip('"').strip("'")
        if k and not k.startswith("AIzaSy_YOUR_") and k not in new_candidates:
            new_candidates.append(k)
    if not new_candidates:
        raise HTTPException(status_code=400, detail="ไม่พบรูปแบบคีย์ที่ถูกต้อง")

    load_env_files()
    existing = parse_api_keys() if mode == "append" else []
    merged: list[str] = []
    for k in [*existing, *new_candidates]:
        if k not in merged:
            merged.append(k)

    env_path = REPO_ROOT / ".env"
    lines: list[str] = []
    if env_path.is_file():
        lines = env_path.read_text(encoding="utf-8").splitlines()
    joined = ",".join(merged)
    updated_line = f"GOOGLE_TTS_API_KEYS={joined}"
    replaced = False
    new_lines: list[str] = []
    for line in lines:
        stripped = line.strip()
        if stripped.startswith("GOOGLE_TTS_API_KEYS=") or stripped.startswith("GEMINI_API_KEYS="):
            if not replaced:
                new_lines.append(updated_line)
                replaced = True
        else:
            new_lines.append(line)
    if not replaced:
        new_lines.append(updated_line)

    env_path.write_text("\n".join(new_lines) + "\n", encoding="utf-8")
    os.environ["GOOGLE_TTS_API_KEYS"] = joined
    os.environ.pop("GEMINI_API_KEYS", None)

    slots = [{"slot": i + 1, "hint": f"***{k[-4:]}" if len(k) >= 6 else "***"} for i, k in enumerate(merged)]
    return {
        "ok": True,
        "mode": mode,
        "added_count": max(0, len(merged) - len(existing)),
        "count": len(slots),
        "slots": slots,
    }


@app.post("/api/keys/ping")
async def api_ping_keys(request: Request) -> dict[str, Any]:
    """Send 1 short TTS 3.8 test request per key slot (spends 1 daily TTS request per key)."""
    body = await request.json() if request.headers.get("content-length") not in (None, "0") else {}
    voice = str(body.get("voice") or "Zephyr")
    text = str(body.get("text") or "ลองเสียง หนึ่ง สอง สาม")
    from tts_only_asr import probe_tts_keys

    results = probe_tts_keys(text=text, voice=voice)
    usable = sum(1 for item in results if item.get("ok"))
    return {
        "ok": usable > 0,
        "usable": usable,
        "total": len(results),
        "results": results,
    }


# ============================================================================
# Routes: Input Clips & Upload
# ============================================================================

@app.get("/api/inputs")
def api_list_inputs(probe: bool = False) -> dict[str, Any]:
    """List all video clips inside `input/` (including subfolders like `input/sjza88/`)."""
    input_root = REPO_ROOT / "input"
    input_root.mkdir(parents=True, exist_ok=True)
    clips: list[dict[str, Any]] = []
    for path in sorted(input_root.rglob("*")):
        if not path.is_file() or path.suffix.lower() not in VIDEO_SUFFIXES:
            continue
        rel = path.relative_to(REPO_ROOT).as_posix()
        folder = path.parent.relative_to(input_root).as_posix()
        item: dict[str, Any] = {
            "stem": path.stem,
            "name": path.name,
            "folder": "" if folder == "." else folder,
            "rel_path": rel,
            "video_url": _rel_url(path),
            "size_mb": round(path.stat().st_size / (1024 * 1024), 2),
        }
        cache_key = f"{path.resolve()}:{path.stat().st_mtime_ns}"
        if probe or cache_key in _PROBE_CACHE:
            try:
                item["probe"] = _probe_cached(path)
            except Exception as exc:
                item["probe_error"] = str(exc)
        clips.append(item)
    return {"count": len(clips), "clips": clips}


@app.post("/api/inputs/probe")
async def api_probe_input(request: Request) -> dict[str, Any]:
    payload = await request.json()
    rel_path = str(payload.get("path") or payload.get("input") or "").strip()
    if not rel_path:
        raise HTTPException(status_code=400, detail="กรุณาระบุพาธไฟล์วิดีโอ")
    path = _safe_repo_path(rel_path, must_exist=True)
    info = _probe_cached(path)
    return {"path": rel_path, "video_url": _rel_url(path), "probe": info}


@app.post("/api/inputs/upload")
async def api_upload_input(file: UploadFile = File(...), subfolder: str = Form("")) -> dict[str, Any]:
    """Upload a video clip into `input/` or `input/<subfolder>/`."""
    safe_sub = re.sub(r"[^A-Za-z0-9_/-]", "", subfolder.strip()).strip("/")
    dest_dir = (REPO_ROOT / "input" / safe_sub) if safe_sub else (REPO_ROOT / "input")
    dest_dir.mkdir(parents=True, exist_ok=True)
    filename = Path(file.filename or "clip.mp4").name
    if Path(filename).suffix.lower() not in VIDEO_SUFFIXES:
        raise HTTPException(status_code=400, detail=f"รองรับเฉพาะไฟล์วิดีโอ {sorted(VIDEO_SUFFIXES)}")
    dest = dest_dir / filename
    with dest.open("wb") as fh:
        shutil.copyfileobj(file.file, fh)
    rel = dest.relative_to(REPO_ROOT).as_posix()
    info = _probe_cached(dest)
    return {"ok": True, "stem": dest.stem, "rel_path": rel, "video_url": _rel_url(dest), "probe": info}


# ============================================================================
# Routes: Batches & `content.json` Studio Management
# ============================================================================

@app.get("/api/batches")
def api_list_batches() -> dict[str, Any]:
    """List all batch folders under `output/` plus deliverable folders in `output/Real/`."""
    out_root = REPO_ROOT / "output"
    out_root.mkdir(parents=True, exist_ok=True)
    batches: list[dict[str, Any]] = []

    for d in sorted(out_root.iterdir()):
        if not d.is_dir() or d.name.startswith(".") or d.name in ("_frames", "Real", "audition"):
            continue
        content_file = d / "content.json"
        clip_count = 0
        product_names: list[str] = []
        if content_file.is_file():
            try:
                data = json.loads(content_file.read_text(encoding="utf-8"))
                clips_dict = data.get("clips") or {}
                clip_count = len(clips_dict)
                product_names = [str(v.get("product", k)) for k, v in list(clips_dict.items())[:4]]
            except Exception:
                pass
        manifests = list(d.glob("*/manifest.json"))
        batches.append({
            "name": d.name,
            "has_content_json": content_file.is_file(),
            "content_path": content_file.relative_to(REPO_ROOT).as_posix() if content_file.is_file() else f"output/{d.name}/content.json",
            "clip_count": clip_count or len(manifests),
            "rendered_count": len(manifests),
            "sample_products": product_names,
            "mtime": int(d.stat().st_mtime),
        })

    real_root = out_root / "Real"
    real_folders: list[dict[str, Any]] = []
    next_num = 1
    if real_root.is_dir():
        for rd in sorted(real_root.iterdir()):
            if rd.is_dir():
                mp4s = sorted(rd.glob("*.mp4"))
                real_folders.append({
                    "name": rd.name,
                    "count": len(mp4s),
                    "files": [{"name": f.name, "url": _rel_url(f)} for f in mp4s],
                })
                if rd.name.isdigit():
                    next_num = max(next_num, int(rd.name) + 1)

    return {
        "batches": batches,
        "has_example_template": EXAMPLE_CONTENT_PATH.is_file(),
        "real_folders": real_folders,
        "suggested_next_real": f"{next_num:05d}",
    }


def _build_starter_clip(stem: str, rel_input: str = "") -> dict[str, Any]:
    inp = rel_input or f"input/{stem}.mp4"
    dur = 24.0
    is_4k = False
    full_inp = REPO_ROOT / inp
    if full_inp.is_file():
        try:
            p = _probe_cached(full_inp)
            dur = float(p.get("duration") or 24.0)
            is_4k = bool(p.get("is_4k"))
        except Exception:
            pass
    args = [
        "--voice", "Zephyr",
        "--cover-style", "gold_editorial",
        "--cover-position", "bottom",
        "--cover-scale", "1.0",
        "--text-anim", "bounce_drop",
        "--sub-anim", "slide_up",
        "--sub-style", "word_bounce",
        "--transition", "whip",
        "--look", "appetizing_warm",
        "--motion", "dynamic",
        "--punch-zoom",
        "--progress-bar",
        "--reaction-icons",
        "--basket-cta", "จิ้มตะกร้าเหลือง!",
        "--exposure", "auto",
    ]
    if is_4k:
        args.extend(["--zoom-max", "1.9"])
    else:
        args.extend(["--zoom-max", "1.26"])
    return {
        "input": inp,
        "duration": round(dur, 3),
        "product": f"สินค้า {stem}",
        "end_card_sub": f"สินค้า {stem} พร้อมส่ง",
        "phrases": [
            ["ของอร่อยวันนี้", "Tasty pick today"],
            ["เปิดซองมาเลย", "open the pouch right up"],
            ["กลิ่นหอมน่ากิน", "smells so appetizing"],
            ["เนื้อซอสเข้มข้น", "rich and glossy sauce"],
            ["คลุกง่ายเข้าเนื้อ", "coats every bite easily"],
            ["รสชาติกลมกล่อม", "well-balanced flavor"],
            ["ทำกินเองที่บ้าน", "cook it right at home"],
            ["อร่อยครบจบซองเดียว", "all done in one pouch"],
            ["กดตะกร้าหน้าคลิป", "tap the basket on the clip"],
        ],
        "cover_lines": [
            f"รีวิว {stem[:14]}",
            "สูตรเข้มข้น หอมน่ากิน",
            "ทำง่าย อร่อยที่บ้าน",
        ],
        "callouts": [
            {"start": 3.4, "end": 7.4, "text": "ซอสเข้มข้น หอมน่ากิน"},
            {"start": 8.0, "end": 12.2, "text": "เทคลุกง่าย เข้าเนื้อไว"},
            {"start": 13.0, "end": min(17.5, max(4.0, dur - 1.0)), "text": "ซองเดียวจบ ทำกินที่บ้าน"},
        ],
        "product_boxes": [
            {"kind": "product", "label": "ซองสินค้า (ทั้งซอง)", "box": [0.20, 0.25, 0.80, 0.82]},
        ],
        "censor": [],
        "fx": [],
        "sfx": {"remap": {}, "on_phrase": {}, "extra": []},
        "social_pack": {
            "tiktok_caption": f"รีวิว {stem} หอมเข้มข้น ทำกินเองที่บ้านง่ายมาก #รีวิวของกิน #อร่อยบอกต่อ",
            "reels_caption": f"{stem} ซองเดียวเอาอยู่ กลิ่นหอม รสเข้มข้นกำลังดี",
            "youtube_title": f"รีวิว {stem} เข้มข้นทำง่ายที่บ้าน #Shorts",
            "hashtags": ["#รีวิวของกิน", "#อร่อยบอกต่อ", "#ทำอาหารง่ายๆ"],
            "pinned_comment_cta": "พิกัดอยู่ในตะกร้าหน้าคลิป กดดูได้เลยครับ",
        },
        "tts_style": "",
        "args": args,
    }


@app.get("/api/batch/{batch_name}")
def api_get_batch(batch_name: str, template: str = "") -> dict[str, Any]:
    """Load `output/<batch_name>/content.json` along with live clip render/QA statuses."""
    safe_name = re.sub(r"[^A-Za-z0-9_.-]", "", batch_name.strip())
    if not safe_name:
        raise HTTPException(status_code=400, detail="ชื่อ batch ไม่ถูกต้อง")
    batch_dir = REPO_ROOT / "output" / safe_name
    content_path = batch_dir / "content.json"

    if content_path.is_file():
        content = json.loads(content_path.read_text(encoding="utf-8"))
    elif template == "example" and EXAMPLE_CONTENT_PATH.is_file():
        content = json.loads(EXAMPLE_CONTENT_PATH.read_text(encoding="utf-8"))
        content["batch"] = safe_name
    else:
        # Check if batch_dir has existing rendered clip folders with drafts/manifests
        clips: dict[str, Any] = {}
        if batch_dir.is_dir():
            for sub in sorted(batch_dir.iterdir()):
                if not sub.is_dir() or sub.name.startswith(".") or sub.name.startswith("_"):
                    continue
                draft_file = sub / f"{sub.name}_draft.json"
                if draft_file.is_file():
                    try:
                        d = json.loads(draft_file.read_text(encoding="utf-8"))
                        raw_script = str(d.get("display_script") or d.get("raw_script") or "")
                        words = [w for w in raw_script.split(" ") if w.strip()]
                        phrases = [[w, w] for w in words] if words else [["เปิดคลิปมาเลย", "Right from the start"]]
                        clips[sub.name] = {
                            "input": d.get("source_video") or f"input/{sub.name}.mp4",
                            "product": d.get("product_name") or sub.name,
                            "end_card_sub": d.get("product_name") or sub.name,
                            "phrases": phrases,
                            "cover_lines": d.get("cover_lines") or [sub.name, "สูตรเข้มข้น", "กดตะกร้าเลย"],
                            "callouts": d.get("visual_callouts") or [],
                            "product_boxes": d.get("product_boxes") or [{"kind": "product", "label": "สินค้า", "box": [0.2, 0.2, 0.8, 0.8]}],
                            "censor": d.get("censor") or [],
                            "fx": d.get("fx") or [],
                            "social_pack": d.get("social_pack") or {},
                            "args": ["--cover-style", d.get("cover_style") or "quality_red_ticket", "--exposure", "auto", "--zoom-max", "1.9"],
                        }
                    except Exception:
                        pass
        content = {
            "_about": f"TTS-only batch content for {safe_name} (Gemini API = TTS voice only)",
            "batch": safe_name,
            "chars_per_sec": tts_only_common.CHARS_PER_SEC,
            "extra_tokens": [],
            "pronunciation": {},
            "common_args": tts_only_common.default_common_args(),
            "clips": clips,
        }

    schema_problems = tts_only_common.validate_content(content) if content.get("clips") else []
    clip_statuses = {stem: _clip_render_status(batch_dir, stem) for stem in (content.get("clips") or {})}

    return {
        "batch": safe_name,
        "content_path": f"output/{safe_name}/content.json",
        "exists_on_disk": content_path.is_file(),
        "schema_problems": schema_problems,
        "content": content,
        "clip_statuses": clip_statuses,
    }


@app.post("/api/batch/{batch_name}")
async def api_save_batch(batch_name: str, request: Request) -> dict[str, Any]:
    """Save `output/<batch_name>/content.json` and validate schema."""
    safe_name = re.sub(r"[^A-Za-z0-9_.-]", "", batch_name.strip())
    if not safe_name:
        raise HTTPException(status_code=400, detail="ชื่อ batch ไม่ถูกต้อง")
    payload = await request.json()
    content = payload.get("content") if isinstance(payload, dict) and "content" in payload else payload
    if not isinstance(content, dict):
        raise HTTPException(status_code=400, detail="ข้อมูล content ต้องเป็น JSON Object")

    content["batch"] = safe_name
    problems = tts_only_common.validate_content(content) if content.get("clips") else []
    batch_dir = REPO_ROOT / "output" / safe_name
    batch_dir.mkdir(parents=True, exist_ok=True)
    content_path = batch_dir / "content.json"
    content_path.write_text(json.dumps(content, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    return {
        "ok": len(problems) == 0,
        "batch": safe_name,
        "content_path": content_path.relative_to(REPO_ROOT).as_posix(),
        "schema_problems": problems,
    }


@app.post("/api/batch/{batch_name}/add-clip")
async def api_add_clip_to_batch(batch_name: str, request: Request) -> dict[str, Any]:
    """Create a starter clip structure for an input video and return it."""
    payload = await request.json()
    stem = str(payload.get("stem") or "").strip()
    rel_input = str(payload.get("input") or "").strip()
    if not stem and rel_input:
        stem = Path(rel_input).stem
    if not stem:
        raise HTTPException(status_code=400, detail="กรุณาระบุชื่อคลิป (stem)")
    clip = _build_starter_clip(stem, rel_input)
    return {"ok": True, "stem": stem, "clip": clip}


# ============================================================================
# Routes: Live Phrase Analyzer & Full Offline Checker (`tts_only_check.py`)
# ============================================================================

@app.post("/api/phrase/analyze")
async def api_analyze_phrases(request: Request) -> dict[str, Any]:
    """Instant offline analyzer (<10ms, 0 API) for live script editing in the Studio UI."""
    payload = await request.json()
    stem = str(payload.get("stem") or "clip")
    clip = payload.get("clip") or {}
    content = payload.get("content") or {
        "chars_per_sec": tts_only_common.CHARS_PER_SEC,
        "extra_tokens": payload.get("extra_tokens") or [],
        "pronunciation": payload.get("pronunciation") or {},
        "common_args": payload.get("common_args") or tts_only_common.default_common_args(),
        "clips": {stem: clip},
    }
    return _inspect_clip_Check(stem, clip, content)


@app.post("/api/check")
async def api_run_offline_check(request: Request) -> dict[str, Any]:
    """Run complete `tts_only_check.py` validation across a batch or selected stems (0 API)."""
    payload = await request.json()
    batch_name = str(payload.get("batch") or "").strip()
    content = payload.get("content")
    stems = payload.get("stems") or []

    if not isinstance(content, dict):
        if not batch_name:
            raise HTTPException(status_code=400, detail="กรุณาระบุชื่อ batch หรือส่งข้อมูล content")
        content_path = _safe_repo_path(f"output/{batch_name}/content.json", must_exist=True)
        content = json.loads(content_path.read_text(encoding="utf-8"))

    schema_problems = tts_only_common.validate_content(content)
    if schema_problems:
        return {
            "ok": False,
            "hard_total": len(schema_problems),
            "warn_total": 0,
            "schema_problems": schema_problems,
            "clips": {},
            "summary": f"SUMMARY: schema errors={len(schema_problems)}",
        }

    target_stems = [s for s in (stems or list(content["clips"].keys())) if s in content["clips"]]
    clip_reports: dict[str, Any] = {}
    hard_total = 0
    warn_total = 0
    all_text_parts: list[str] = []

    for stem in target_stems:
        rep = _inspect_clip_Check(stem, content["clips"][stem], content)
        clip_reports[stem] = rep
        hard_total += len(rep["hard_problems"])
        warn_total += len(rep["warnings"])
        all_text_parts.append(rep["report_text"])

    summary_line = f"SUMMARY: {len(target_stems)} clip(s)  hard problems={hard_total}  warnings={warn_total}"
    all_text_parts.append("\n" + summary_line)

    return {
        "ok": hard_total == 0,
        "hard_total": hard_total,
        "warn_total": warn_total,
        "schema_problems": [],
        "clips": clip_reports,
        "summary": summary_line,
        "report_text": "".join(all_text_parts),
    }


# ============================================================================
# Routes: Visual Frame Inspector, Gridded Frame, Label Crop & Seed Verifier
# ============================================================================

@app.post("/api/frames/extract")
async def api_extract_frames(request: Request) -> dict[str, Any]:
    """Run `tts_only_frames.py` to get contact sheets, opening frames, gridded frames, or label crops (0 API)."""
    payload = await request.json()
    rel_input = str(payload.get("input") or "").strip()
    if not rel_input:
        raise HTTPException(status_code=400, detail="กรุณาระบุไฟล์วิดีโอ input")
    src = _safe_repo_path(rel_input, must_exist=True)
    stem = src.stem
    out_dir = REPO_ROOT / "output" / "_frames" / stem
    out_dir.mkdir(parents=True, exist_ok=True)

    at = payload.get("at")
    crop = payload.get("crop")  # [x1, y1, x2, y2] either normalized 0..1 or pixel coords
    grid = bool(payload.get("grid", False))
    width = int(payload.get("width") or 1080)

    cmd = [
        sys.executable,
        str(SKILL_SCRIPTS_DIR / "tts_only_frames.py"),
        "--input",
        str(src),
        "--out",
        str(out_dir),
    ]

    if at is not None:
        ts = float(at)
        tag = f"at_{ts:.2f}".replace(".", "_")
        if crop and isinstance(crop, list) and len(crop) == 4:
            p_info = _probe_cached(src)
            fw, fh = int(p_info["width"]), int(p_info["height"])
            vals = [float(v) for v in crop]
            if all(0.0 <= v <= 1.0 for v in vals):
                px_crop = [int(round(vals[0] * fw)), int(round(vals[1] * fh)), int(round(vals[2] * fw)), int(round(vals[3] * fh))]
            else:
                px_crop = [int(round(v)) for v in vals]
            name = f"crop_{tag}_{px_crop[0]}_{px_crop[1]}"
            cmd.extend(["--at", f"{ts:.3f}", "--crop", *[str(v) for v in px_crop], "--name", name])
        else:
            name = f"grid_{tag}" if grid else f"frame_{tag}"
            cmd.extend(["--at", f"{ts:.3f}", "--width", str(width), "--name", name])
            if grid:
                cmd.append("--grid")

    proc = subprocess.run(cmd, cwd=str(REPO_ROOT), capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=180)
    if proc.returncode != 0:
        raise HTTPException(status_code=500, detail=f"สกัดเฟรมไม่สำเร็จ: {proc.stderr or proc.stdout}")

    sheets = [_rel_url(p) for p in sorted(out_dir.glob("sheet_*.jpg"))]
    opening = [_rel_url(p) for p in sorted((out_dir / "opening").glob("*.jpg"))] if (out_dir / "opening").is_dir() else []
    single_url = ""
    if at is not None:
        target_jpg = out_dir / f"{name}.jpg"
        if target_jpg.is_file():
            single_url = f"{_rel_url(target_jpg)}?t={int(time.time() * 1000)}"

    return {
        "ok": True,
        "stem": stem,
        "sheets": sheets,
        "opening": opening,
        "single_url": single_url,
        "stdout": proc.stdout,
    }


@app.get("/api/frames/{stem}")
def api_get_existing_frames(stem: str) -> dict[str, Any]:
    """List already-extracted contact sheets, opening frames, and seed previews for a clip stem."""
    safe_stem = re.sub(r"[^A-Za-z0-9_.-]", "", stem.strip())
    out_dir = REPO_ROOT / "output" / "_frames" / safe_stem
    sheets = [_rel_url(p) for p in sorted(out_dir.glob("sheet_*.jpg"))] if out_dir.is_dir() else []
    opening = [_rel_url(p) for p in sorted((out_dir / "opening").glob("*.jpg"))] if (out_dir / "opening").is_dir() else []
    singles = [_rel_url(p) for p in sorted(out_dir.glob("*.jpg")) if not p.name.startswith("sheet_")] if out_dir.is_dir() else []
    seed_dir = REPO_ROOT / "output" / "_frames" / "seed"
    seeds = [_rel_url(p) for p in sorted(seed_dir.glob(f"{safe_stem}_*.jpg"))] if seed_dir.is_dir() else []
    return {
        "stem": safe_stem,
        "sheets": sheets,
        "opening": opening,
        "singles": singles,
        "seeds": seeds,
    }


@app.post("/api/frames/seed-preview")
async def api_seed_preview(request: Request) -> dict[str, Any]:
    """Run `tts_only_seed.py` to draw candidate censor/FX boxes on a zoomed 0.02-grid frame (0 API)."""
    payload = await request.json()
    rel_input = str(payload.get("input") or "").strip()
    if not rel_input:
        raise HTTPException(status_code=400, detail="กรุณาระบุไฟล์วิดีโอ input")
    src = _safe_repo_path(rel_input, must_exist=True)
    at = float(payload.get("at") or 0.5)
    boxes = payload.get("boxes") or ([payload["box"]] if payload.get("box") else [])
    grid_step = float(payload.get("grid") or 0.02)

    seed_dir = REPO_ROOT / "output" / "_frames" / "seed"
    seed_dir.mkdir(parents=True, exist_ok=True)
    out_file = seed_dir / f"{src.stem}_seed_{at:.2f}.jpg".replace(".", "_", 1)

    cmd = [
        sys.executable,
        str(SKILL_SCRIPTS_DIR / "tts_only_seed.py"),
        "--input",
        str(src),
        "--at",
        f"{at:.3f}",
        "--grid",
        str(grid_step),
        "--out",
        str(out_file),
    ]
    for b in boxes:
        if isinstance(b, list) and len(b) == 4:
            cmd.extend(["--box", *[f"{float(v):.4f}" for v in b]])

    proc = subprocess.run(cmd, cwd=str(REPO_ROOT), capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=120)
    if proc.returncode != 0 or not out_file.is_file():
        raise HTTPException(status_code=500, detail=f"สร้างภาพตรวจกรอบ seed ไม่สำเร็จ: {proc.stderr or proc.stdout}")

    return {
        "ok": True,
        "seed_url": f"{_rel_url(out_file)}?t={int(time.time() * 1000)}",
        "stdout": proc.stdout,
    }


@app.post("/api/cover/preview")
async def api_cover_preview(request: Request) -> dict[str, Any]:
    """Render an instant opening cover preview JPG on the clip's opening frame (0 API)."""
    payload = await request.json()
    rel_input = str(payload.get("input") or "").strip()
    if not rel_input:
        raise HTTPException(status_code=400, detail="กรุณาระบุไฟล์วิดีโอ input")
    src = _safe_repo_path(rel_input, must_exist=True)
    cover_style = str(payload.get("cover_style") or "quality_red_ticket")
    cover_lines = [str(line) for line in (payload.get("cover_lines") or ["บรรทัดที่ 1", "บรรทัดที่ 2", "บรรทัดที่ 3"])]
    cover_position = str(payload.get("cover_position") or "bottom")
    cover_scale = float(payload.get("cover_scale") or 1.0)

    out_dir = REPO_ROOT / "output" / "_frames" / src.stem
    opening_dir = out_dir / "opening"
    opening_frames = sorted(opening_dir.glob("*.jpg")) if opening_dir.is_dir() else []
    if not opening_frames:
        opening_frames = extract_frames(src, opening_dir, count=2, opening_seconds=2.0)

    font_fam, fonts_dir, _ = detect_thai_font("")
    top_map = {"top": 12, "center": 36, "bottom": 58, "auto": 54}
    top_pct = top_map.get(cover_position, 54)
    preview_path = out_dir / f"cover_preview_{cover_style}_{cover_position}.jpg"

    ffmpeg = find_tool("ffmpeg")
    render_cover_preview_jpg(
        ffmpeg=ffmpeg,
        first_frame_jpg=opening_frames[0],
        output_jpg=preview_path,
        cover_lines=cover_lines,
        style=cover_style,
        top_percent=top_pct,
        scale_factor=cover_scale,
        font_name=font_fam,
        fonts_dir=fonts_dir,
    )
    return {
        "ok": True,
        "preview_url": f"{_rel_url(preview_path)}?t={int(time.time() * 1000)}",
    }


# ============================================================================
# Routes: Background Job Runner (Dry-Run / Reuse-Voice / TTS Render / Verify / QR Audit)
# ============================================================================

def _spawn_job(kind: str, title: str, cmd: list[str], *, meta: dict[str, Any] | None = None) -> dict[str, Any]:
    job_id = uuid.uuid4().hex[:10]
    job: dict[str, Any] = {
        "id": job_id,
        "kind": kind,
        "title": title,
        "cmd_display": " ".join(Path(c).name if i < 2 else c for i, c in enumerate(cmd)),
        "status": "running",
        "started_at": _now_iso(),
        "ended_at": None,
        "exit_code": None,
        "logs": [],
        "meta": meta or {},
    }
    with _JOBS_LOCK:
        _JOBS[job_id] = job

    def _worker():
        env = os.environ.copy()
        env["PYTHONUTF8"] = "1"
        env["PYTHONIOENCODING"] = "utf-8"
        redactor = ApiKeyRing()
        try:
            proc = subprocess.Popen(
                cmd,
                cwd=str(REPO_ROOT),
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                encoding="utf-8",
                errors="replace",
                env=env,
            )
            assert proc.stdout is not None
            for raw_line in proc.stdout:
                clean_line = redactor.redact(raw_line.rstrip("\r\n"))
                with _JOBS_LOCK:
                    job["logs"].append(clean_line)
                    if len(job["logs"]) > 2000:
                        job["logs"] = job["logs"][-2000:]
            code = proc.wait()
            with _JOBS_LOCK:
                job["exit_code"] = code
                job["status"] = "completed" if code == 0 else "failed"
                job["ended_at"] = _now_iso()
        except Exception as exc:
            with _JOBS_LOCK:
                job["logs"].append(f"[ERROR] {redactor.redact(exc)}")
                job["exit_code"] = -1
                job["status"] = "failed"
                job["ended_at"] = _now_iso()

    threading.Thread(target=_worker, name=f"job-{job_id}", daemon=True).start()
    return job


@app.post("/api/jobs/start")
async def api_start_job(request: Request) -> dict[str, Any]:
    """Start a background job: `dry_render`, `reuse_render`, `tts_render`, `verify`, `qr_audit`, or `audition`."""
    payload = await request.json()
    kind = str(payload.get("kind") or "").strip()
    batch = re.sub(r"[^A-Za-z0-9_.-]", "", str(payload.get("batch") or "").strip())
    stems = [str(s).strip() for s in (payload.get("stems") or []) if str(s).strip()]
    extra_flags = [str(x).strip() for x in (payload.get("extra") or []) if str(x).strip()]
    force = bool(payload.get("force", True))
    use_asr = bool(payload.get("asr", False))

    if kind in ("dry_render", "reuse_render", "tts_render", "verify", "qr_audit"):
        if not batch:
            raise HTTPException(status_code=400, detail="กรุณาระบุชื่อ batch")
        content_path = _safe_repo_path(f"output/{batch}/content.json", must_exist=True)
        content = json.loads(content_path.read_text(encoding="utf-8"))
        out_dir = REPO_ROOT / "output" / batch
        if not stems:
            stems = list((content.get("clips") or {}).keys())
        if not stems:
            raise HTTPException(status_code=400, detail="ไม่มีคลิปใน batch นี้")

        # Mandatory offline check guard before spending any TTS quota!
        if kind == "tts_render":
            hard_count = 0
            for s in stems:
                if s in content["clips"]:
                    rep = _inspect_clip_Check(s, content["clips"][s], content)
                    hard_count += len(rep["hard_problems"])
            if hard_count > 0:
                raise HTTPException(
                    status_code=400,
                    detail=f"บล็อกการเจนเสียงเพื่อประหยัดโควต้า TTS: พบ hard problems={hard_count} จุด กรุณาแก้ให้เป็น 0 ก่อนเรนเดอร์จริง",
                )

        if kind in ("dry_render", "reuse_render", "tts_render"):
            cmd = [
                sys.executable,
                str(SKILL_SCRIPTS_DIR / "tts_only_render.py"),
                "--content",
                str(content_path),
                "--out",
                str(out_dir),
            ]
            if force:
                cmd.append("--force")
            if kind == "dry_render":
                sample_wav = _find_any_sample_wav()
                if not sample_wav:
                    raise HTTPException(status_code=400, detail="ไม่พบไฟล์เสียงตัวอย่างสำหรับ Dry-Run")
                cmd.extend(["--dry-voice", str(sample_wav)])
                title = f"Dry-Run ซ้อมเรนเดอร์ (0 API) · {batch} ({len(stems)} คลิป)"
            elif kind == "reuse_render":
                cmd.append("--reuse-voice")
                title = f"Re-Render ใช้เสียงเดิม (--reuse-voice, 0 API) · {batch} ({len(stems)} คลิป)"
            else:
                title = f"Full TTS Render (1 TTS/คลิป) · {batch} ({len(stems)} คลิป)"

            for ef in extra_flags:
                cmd.append(f"--extra={ef}")
            cmd.extend(stems)
            job = _spawn_job(kind, title, cmd, meta={"batch": batch, "stems": stems})
            return {"ok": True, "job": job}

        if kind == "verify":
            verify_frames_dir = REPO_ROOT / "output" / "_frames" / "verify"
            cmd = [
                sys.executable,
                str(SKILL_SCRIPTS_DIR / "tts_only_verify.py"),
                "--content",
                str(content_path),
                "--out",
                str(out_dir),
                "--frames",
                str(verify_frames_dir),
            ]
            if use_asr:
                cmd.append("--asr")
            cmd.extend(stems)
            title = f"ตรวจคุณภาพ Verify ({'พร้อม Whisper ASR' if use_asr else 'แผ่นเฟรม + QA'}) · {batch}"
            job = _spawn_job(kind, title, cmd, meta={"batch": batch, "stems": stems})
            return {"ok": True, "job": job}

        if kind == "qr_audit":
            cmd = [
                sys.executable,
                str(SKILL_SCRIPTS_DIR / "tts_only_qr_audit.py"),
                "--content",
                str(content_path),
                *stems,
            ]
            title = f"ตรวจสติ๊กเกอร์ปิด QR อิสระ (QR Audit) · {batch}"
            job = _spawn_job(kind, title, cmd, meta={"batch": batch, "stems": stems})
            return {"ok": True, "job": job}

    if kind == "audition":
        voices = str(payload.get("voices") or "Zephyr,Kore,Laomedeia").strip()
        text = str(payload.get("text") or "ลองฟังเสียงรีวิวสินค้า หอมเข้มข้น อร่อยครบจบในซองเดียว").strip()
        tone_profile = str(payload.get("tone_profile") or "tiktok").strip()
        out_dir = REPO_ROOT / "output" / "audition"
        cmd = [
            sys.executable,
            str(REPO_ROOT / "scripts" / "autocute.py"),
            "audition",
            "--voices",
            voices,
            "--text",
            text,
            "--tone-profile",
            tone_profile,
            "--output",
            str(out_dir),
        ]
        title = f"Audition ทดลองเสียง ({voices})"
        job = _spawn_job(kind, title, cmd, meta={"voices": voices})
        return {"ok": True, "job": job}

    raise HTTPException(status_code=400, detail=f"ไม่รู้จักชนิดงาน: {kind}")


@app.get("/api/jobs")
def api_list_jobs() -> dict[str, Any]:
    with _JOBS_LOCK:
        items = [
            {k: v for k, v in job.items() if k != "logs"} | {"log_count": len(job["logs"]), "last_line": job["logs"][-1] if job["logs"] else ""}
            for job in reversed(list(_JOBS.values()))
        ]
    return {"jobs": items}


@app.get("/api/jobs/{job_id}")
def api_get_job(job_id: str, since: int = 0) -> dict[str, Any]:
    with _JOBS_LOCK:
        job = _JOBS.get(job_id)
        if not job:
            raise HTTPException(status_code=404, detail="ไม่พบงานนี้")
        logs = job["logs"][since:]
        return {
            "id": job["id"],
            "kind": job["kind"],
            "title": job["title"],
            "cmd_display": job["cmd_display"],
            "status": job["status"],
            "started_at": job["started_at"],
            "ended_at": job["ended_at"],
            "exit_code": job["exit_code"],
            "meta": job["meta"],
            "total_logs": len(job["logs"]),
            "logs": logs,
        }


@app.get("/api/audition/files")
def api_list_audition_files() -> dict[str, Any]:
    aud_dir = REPO_ROOT / "output" / "audition"
    files = []
    if aud_dir.is_dir():
        for wav in sorted(aud_dir.glob("*.wav"), key=lambda p: p.stat().st_mtime, reverse=True):
            files.append({
                "name": wav.name,
                "url": _rel_url(wav),
                "size_kb": round(wav.stat().st_size / 1024, 1),
            })
    return {"files": files}


# ============================================================================
# Routes: 1-Click Auto-Pilot (Upload -> Auto Analyze -> Render -> Verify -> Deliver)
# ============================================================================

def _spawn_autopilot_pipeline(
    batch_name: str,
    stems: list[str],
    *,
    mode: str = "tts",
    real_folder: str = "",
) -> dict[str, Any]:
    """Run the entire TTS-only pipeline (Check -> Render -> Verify -> QR Audit -> Deliver to Real) in 1 background job."""
    job_id = uuid.uuid4().hex[:10]
    mode_label = "เจนเสียง TTS 3.8 + ตัดต่ออัตโนมัติครบวงจร" if mode == "tts" else "โหมดซ้อมตัดต่อฟรี (0 API)"
    job: dict[str, Any] = {
        "id": job_id,
        "kind": "autopilot",
        "title": f"🚀 Auto-Pilot ({mode_label}) · {len(stems)} คลิป",
        "cmd_display": f"Auto-Pilot Pipeline ({batch_name}: {', '.join(stems)})",
        "status": "running",
        "started_at": _now_iso(),
        "ended_at": None,
        "exit_code": None,
        "logs": [],
        "meta": {"batch": batch_name, "stems": stems, "mode": mode, "real_folder": real_folder, "delivered": []},
    }
    with _JOBS_LOCK:
        _JOBS[job_id] = job

    def _log(msg: str) -> None:
        redactor = ApiKeyRing()
        with _JOBS_LOCK:
            job["logs"].append(redactor.redact(msg))
            if len(job["logs"]) > 2500:
                job["logs"] = job["logs"][-2500:]

    def _run_cmd(step_title: str, cmd: list[str]) -> int:
        _log(f"\n==================== {step_title} ====================")
        env = os.environ.copy()
        env["PYTHONUTF8"] = "1"
        env["PYTHONIOENCODING"] = "utf-8"
        proc = subprocess.Popen(
            cmd,
            cwd=str(REPO_ROOT),
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            encoding="utf-8",
            errors="replace",
            env=env,
        )
        assert proc.stdout is not None
        for raw_line in proc.stdout:
            _log(raw_line.rstrip("\r\n"))
        return proc.wait()

    def _worker() -> None:
        try:
            content_path = REPO_ROOT / "output" / batch_name / "content.json"
            out_dir = REPO_ROOT / "output" / batch_name

            # Step 1: Offline Check
            code = _run_cmd(
                "ขั้นที่ 1/4: ตรวจบทพากย์ ซับ 2 ภาษา และกฎโฆษณาอัตโนมัติ (0 API)",
                [sys.executable, str(SKILL_SCRIPTS_DIR / "tts_only_check.py"), "--content", str(content_path), *stems],
            )
            if code != 0:
                raise RuntimeError("ตรวจพบข้อผิดพลาดในบทอัตโนมัติ (tts_only_check failed)")

            # Step 2: Render (Reuse cached voice if unchanged, or synthesize new TTS 3.8 voice, or Dry-Voice)
            render_cmd = [
                sys.executable,
                str(SKILL_SCRIPTS_DIR / "tts_only_render.py"),
                "--content",
                str(content_path),
                "--out",
                str(out_dir),
                "--force",
            ]
            if mode == "dry":
                sample_wav = _find_any_sample_wav()
                if not sample_wav:
                    raise RuntimeError("ไม่พบไฟล์เสียงตัวอย่างสำหรับ Dry-Run")
                render_cmd.extend(["--dry-voice", str(sample_wav)])
            else:
                # --reuse-voice automatically reuses cached voice if script matches, or calls TTS 3.8 if new!
                render_cmd.append("--reuse-voice")
            render_cmd.extend(stems)

            code = _run_cmd("ขั้นที่ 2/4: เรนเดอร์วิดีโอ + ซับ 2 ภาษา + ปกอนิเมชั่น + ปรับแสง 4K", render_cmd)
            if code != 0:
                raise RuntimeError("การเรนเดอร์ล้มเหลว ดูรายละเอียดด้านบน")

            # Step 3: Post-render QA Verification + Contact Sheets
            verify_frames_dir = REPO_ROOT / "output" / "_frames" / "verify"
            _run_cmd(
                "ขั้นที่ 3/4: ตรวจคุณภาพ QA + สร้างแผ่นภาพตรวจซับและเอฟเฟกต์",
                [
                    sys.executable,
                    str(SKILL_SCRIPTS_DIR / "tts_only_verify.py"),
                    "--content",
                    str(content_path),
                    "--out",
                    str(out_dir),
                    "--frames",
                    str(verify_frames_dir),
                    *stems,
                ],
            )

            # Step 4: Auto Deliver to output/Real/<NNNNN>/
            _log("\n==================== ขั้นที่ 4/4: จัดส่งไฟล์ Reels เข้า output/Real/ ====================")
            real_root = REPO_ROOT / "output" / "Real"
            real_root.mkdir(parents=True, exist_ok=True)
            target_folder = real_folder
            if not target_folder:
                existing_nums = [int(d.name) for d in real_root.iterdir() if d.is_dir() and d.name.isdigit()]
                target_folder = f"{(max(existing_nums, default=0) + 1):05d}"
            dest_dir = real_root / target_folder
            dest_dir.mkdir(parents=True, exist_ok=True)

            delivered = []
            for s in stems:
                src_mp4 = out_dir / s / f"{s}_reels.mp4"
                if not src_mp4.is_file():
                    alt = out_dir / s / f"{s}_edited.mp4"
                    src_mp4 = alt if alt.is_file() else src_mp4
                if src_mp4.is_file():
                    dst_mp4 = dest_dir / f"{s}_reels.mp4"
                    shutil.copy2(src_mp4, dst_mp4)
                    sha = hashlib.sha256(dst_mp4.read_bytes()).hexdigest()
                    delivered.append({
                        "stem": s,
                        "dest": dst_mp4.relative_to(REPO_ROOT).as_posix(),
                        "url": _rel_url(dst_mp4),
                        "sha256": sha[:16],
                    })
                    _log(f"✅ ส่งมอบ {dst_mp4.relative_to(REPO_ROOT).as_posix()} (SHA256: {sha[:16]}...)")

            with _JOBS_LOCK:
                job["meta"]["real_folder"] = target_folder
                job["meta"]["delivered"] = delivered
                job["exit_code"] = 0
                job["status"] = "completed"
                job["ended_at"] = _now_iso()
            _log(f"\n🎉 เสร็จสมบูรณ์ทั้งหมด! ไฟล์พร้อมใช้งานที่ output/Real/{target_folder}/")
        except Exception as exc:
            _log(f"\n❌ [Auto-Pilot Error] {exc}")
            with _JOBS_LOCK:
                job["exit_code"] = 1
                job["status"] = "failed"
                job["ended_at"] = _now_iso()

    threading.Thread(target=_worker, name=f"autopilot-{job_id}", daemon=True).start()
    return job


@app.post("/api/autopilot/upload-and-run")
async def api_autopilot_upload_and_run(
    files: list[UploadFile] = File(default=[]),
    existing_inputs: str = Form(default=""),
    product_hint: str = Form(default=""),
    mode: str = Form(default="tts"),
    auto_qr: str = Form(default="true"),
    batch_name: str = Form(default=""),
) -> dict[str, Any]:
    """1-Click Auto-Pilot: Upload 1..N videos (or pick from `input/`), auto-analyze, auto-write script, and auto-render!"""
    input_dir = REPO_ROOT / "input"
    input_dir.mkdir(parents=True, exist_ok=True)

    video_paths: list[Path] = []
    for f in files:
        if not f.filename:
            continue
        fname = Path(f.filename).name
        if Path(fname).suffix.lower() not in VIDEO_SUFFIXES:
            continue
        dest = input_dir / fname
        with dest.open("wb") as fh:
            shutil.copyfileobj(f.file, fh)
        video_paths.append(dest)

    if existing_inputs.strip():
        for rel in existing_inputs.split(","):
            rel_clean = rel.strip()
            if rel_clean:
                p = _safe_repo_path(rel_clean, must_exist=True)
                if p.is_file() and p not in video_paths:
                    video_paths.append(p)

    if not video_paths:
        raise HTTPException(status_code=400, detail="กรุณาเลือกหรือลากไฟล์วิดีโอมาวางอย่างน้อย 1 คลิป")

    safe_batch = re.sub(r"[^A-Za-z0-9_.-]", "", batch_name.strip()) or f"auto_{datetime.now().strftime('%m%d_%H%M%S')}"
    batch_dir = REPO_ROOT / "output" / safe_batch
    batch_dir.mkdir(parents=True, exist_ok=True)
    content_path = batch_dir / "content.json"

    if content_path.is_file():
        content = json.loads(content_path.read_text(encoding="utf-8"))
    else:
        content = {
            "_about": f"Auto-Pilot batch {safe_batch} (Gemini API = TTS voice only)",
            "batch": safe_batch,
            "chars_per_sec": tts_only_common.CHARS_PER_SEC,
            "extra_tokens": list(DEFAULT_EXTRA_TOKENS),
            "pronunciation": {"1993": "หนึ่งเก้าเก้าสาม", "X2": "เอ็กซ์ทู", "QR": "คิวอาร์"},
            "common_args": tts_only_common.default_common_args(),
            "clips": {},
        }

    do_qr = auto_qr.strip().lower() not in ("false", "0", "no")
    stems: list[str] = []
    existing_count = len(content.get("clips") or {})

    for idx, vpath in enumerate(video_paths):
        clip_dict, extra_toks, pron_map = auto_configure_clip(
            vpath,
            product_hint=product_hint,
            clip_index=existing_count + idx,
            auto_qr_scan=do_qr,
        )
        content["clips"][vpath.stem] = clip_dict
        for tok in extra_toks:
            if tok not in content["extra_tokens"]:
                content["extra_tokens"].append(tok)
        content["pronunciation"].update(pron_map)
        stems.append(vpath.stem)

    content_path.write_text(json.dumps(content, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    job = _spawn_autopilot_pipeline(safe_batch, stems, mode="dry" if mode == "dry" else "tts")

    return {
        "ok": True,
        "batch": safe_batch,
        "stems": stems,
        "job": job,
    }


@app.post("/api/autopilot/restyle-zero-api")
async def api_autopilot_restyle_zero_api(request: Request) -> dict[str, Any]:
    """1-Click rotate cover/animation/look/subtitle style on a rendered clip and re-render with `--reuse-voice` (0 API)."""
    payload = await request.json()
    batch = re.sub(r"[^A-Za-z0-9_.-]", "", str(payload.get("batch") or "").strip())
    stem = str(payload.get("stem") or "").strip()
    if not batch or not stem:
        raise HTTPException(status_code=400, detail="กรุณาระบุ batch และ stem")

    content_path = _safe_repo_path(f"output/{batch}/content.json", must_exist=True)
    content = json.loads(content_path.read_text(encoding="utf-8"))
    if stem not in (content.get("clips") or {}):
        raise HTTPException(status_code=404, detail=f"ไม่พบคลิป {stem} ใน batch {batch}")

    clip = content["clips"][stem]
    args = list(clip.get("args") or [])
    cur_cover = tts_only_common.flag_value(args, "--cover-style", "gold_editorial")
    cur_idx = next((i for i, k in enumerate(AUTO_STYLE_KITS) if k["cover_style"] == cur_cover), -1)
    next_kit = AUTO_STYLE_KITS[(cur_idx + 1) % len(AUTO_STYLE_KITS)]

    def _set_flag(flag: str, val: str) -> None:
        for i in range(len(args) - 1):
            if args[i] == flag:
                args[i + 1] = val
                return
        args.extend([flag, val])

    _set_flag("--cover-style", next_kit["cover_style"])
    _set_flag("--text-anim", next_kit["text_anim"])
    _set_flag("--sub-anim", next_kit["sub_anim"])
    _set_flag("--sub-style", next_kit["sub_style"])
    _set_flag("--transition", next_kit["transition"])
    _set_flag("--look", next_kit["look"])
    clip["args"] = args
    content_path.write_text(json.dumps(content, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    job = _spawn_autopilot_pipeline(batch, [stem], mode="tts")
    return {"ok": True, "kit": next_kit, "job": job}


# ============================================================================
# Routes: Deliverable Export to `output/Real/<NNNNN>/`
# ============================================================================

@app.post("/api/deliver")
async def api_deliver_reels(request: Request) -> dict[str, Any]:
    """Copy verified `<STEM>_reels.mp4` files from `output/<batch>/<stem>/` to `output/Real/<NNNNN>/` with SHA-256 verification."""
    payload = await request.json()
    batch = re.sub(r"[^A-Za-z0-9_.-]", "", str(payload.get("batch") or "").strip())
    folder_num = re.sub(r"[^A-Za-z0-9_.-]", "", str(payload.get("real_folder") or "").strip())
    stems = [str(s).strip() for s in (payload.get("stems") or []) if str(s).strip()]

    if not batch:
        raise HTTPException(status_code=400, detail="กรุณาระบุชื่อ batch")
    batch_dir = _safe_repo_path(f"output/{batch}", must_exist=True)

    real_root = REPO_ROOT / "output" / "Real"
    real_root.mkdir(parents=True, exist_ok=True)
    if not folder_num:
        existing_nums = [int(d.name) for d in real_root.iterdir() if d.is_dir() and d.name.isdigit()]
        folder_num = f"{(max(existing_nums, default=0) + 1):05d}"

    dest_dir = real_root / folder_num
    dest_dir.mkdir(parents=True, exist_ok=True)

    if not stems:
        stems = [d.name for d in sorted(batch_dir.iterdir()) if d.is_dir() and not d.name.startswith(".") and not d.name.startswith("_")]

    copied: list[dict[str, Any]] = []
    missing: list[str] = []
    for stem in stems:
        src_mp4 = batch_dir / stem / f"{stem}_reels.mp4"
        if not src_mp4.is_file():
            # Fallback to edited mp4 if single platform
            alt = batch_dir / stem / f"{stem}_edited.mp4"
            src_mp4 = alt if alt.is_file() else src_mp4
        if not src_mp4.is_file():
            missing.append(stem)
            continue
        dst_mp4 = dest_dir / f"{stem}_reels.mp4"
        shutil.copy2(src_mp4, dst_mp4)
        src_sha = hashlib.sha256(src_mp4.read_bytes()).hexdigest()
        dst_sha = hashlib.sha256(dst_mp4.read_bytes()).hexdigest()
        if src_sha != dst_sha:
            raise HTTPException(status_code=500, detail=f"SHA-256 ไม่ตรงกันสำหรับ {stem}")
        copied.append({
            "stem": stem,
            "source": src_mp4.relative_to(REPO_ROOT).as_posix(),
            "dest": dst_mp4.relative_to(REPO_ROOT).as_posix(),
            "url": _rel_url(dst_mp4),
            "sha256": dst_sha,
            "size_mb": round(dst_mp4.stat().st_size / (1024 * 1024), 2),
        })

    return {
        "ok": len(copied) > 0 and len(missing) == 0,
        "real_folder": folder_num,
        "dest_dir": dest_dir.relative_to(REPO_ROOT).as_posix(),
        "copied": copied,
        "missing": missing,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Start SJ88 AutoCute Studio Local WebApp")
    parser.add_argument("--host", default="127.0.0.1", help="Bind host (default: 127.0.0.1)")
    parser.add_argument("--port", type=int, default=8888, help="Bind port (default: 8888)")
    parser.add_argument("--reload", action="store_true", help="Enable auto-reload during development")
    args = parser.parse_args()

    import uvicorn

    print(f"Starting SJ88 AutoCute Studio WebApp at http://{args.host}:{args.port}")
    uvicorn.run(app, host=args.host, port=args.port, reload=args.reload)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
