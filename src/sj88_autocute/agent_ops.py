"""AI-Agent Control Plane: `doctor` pre-flight diagnostics, Atomic SKU filenames, Usage Ledger, and Watch daemon."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
import json
import platform
from pathlib import Path
import re
import shutil
import sqlite3
import sys
import time
from typing import Any

from .config import ApiKeyRing, detect_thai_font, find_tool, parse_api_keys
from .logging_util import get_logger
from .media import has_encoder
from .subtitles import whisper_cache_stats

_log = get_logger("agent_ops")

# Rough planning estimates (USD). Update when Google list prices change; not billing-grade.
_COST_VISION_CALL_USD = 0.0025
_COST_TEXT_CALL_USD = 0.0015
_COST_TTS_PER_1K_CHARS_USD = 0.016


def estimate_usage_cost_usd(
    *,
    vision_calls: int = 0,
    text_calls: int = 0,
    tts_chars: int = 0,
) -> float:
    """Estimate API spend for a single usage-log row (local Whisper is $0)."""
    return round(
        max(0, int(vision_calls)) * _COST_VISION_CALL_USD
        + max(0, int(text_calls)) * _COST_TEXT_CALL_USD
        + (max(0, int(tts_chars)) / 1000.0) * _COST_TTS_PER_1K_CHARS_USD,
        6,
    )


def summarize_usage_log(output_dir: Path) -> dict[str, Any]:
    """Aggregate ``.usage_log.jsonl`` for doctor / agent cost dashboards."""
    log_path = Path(output_dir) / ".usage_log.jsonl"
    if not log_path.is_file():
        return {"entries": 0, "estimated_usd_total": 0.0, "by_cmd": {}}
    entries = 0
    usd_total = 0.0
    by_cmd: dict[str, int] = {}
    for line in log_path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            row = json.loads(line)
        except json.JSONDecodeError:
            continue
        entries += 1
        cmd = str(row.get("cmd") or "unknown")
        by_cmd[cmd] = by_cmd.get(cmd, 0) + 1
        try:
            usd_total += float(row.get("estimated_usd") or 0.0)
        except (TypeError, ValueError):
            pass
    return {
        "entries": entries,
        "estimated_usd_total": round(usd_total, 6),
        "by_cmd": by_cmd,
        "path": str(log_path),
    }

# Windows device names that cannot be used as a bare directory segment.
_WIN_RESERVED_NAMES = frozenset(
    {
        "CON", "PRN", "AUX", "NUL",
        *(f"COM{i}" for i in range(1, 10)),
        *(f"LPT{i}" for i in range(1, 10)),
    }
)


def sanitize_job_dirname(name: str, *, fallback: str = "job", max_len: int = 80) -> str:
    """Collapse an untrusted job/drop name into a single safe directory segment.

    Strips path separators and ``..`` so CSV/JSON ``name`` fields (or inbox
    stems) cannot escape the intended output / outbox root.
    """
    text = str(name or "").strip().replace("\\", "/")
    text = text.rstrip("/").split("/")[-1] if text else ""
    text = "".join(ch for ch in text if ch.isprintable() and ch not in '<>:"|?*')
    text = re.sub(r"[^\w.\-]+", "_", text, flags=re.UNICODE)
    text = text.strip("._")
    if not text or text in {".", ".."}:
        text = fallback
    stem = text.split(".", 1)[0].upper()
    if stem in _WIN_RESERVED_NAMES:
        text = f"_{text}"
    return text[: max(1, int(max_len))]


def resolve_under_directory(root: Path, *parts: str | Path) -> Path:
    """Join ``parts`` under ``root`` and reject any result that escapes ``root``."""
    root_resolved = Path(root).expanduser().resolve()
    candidate = root_resolved.joinpath(*(str(p) for p in parts)).resolve()
    try:
        candidate.relative_to(root_resolved)
    except ValueError as exc:
        raise ValueError(f"path escapes output root: {candidate}") from exc
    return candidate


def allocate_sku_stem(output_dir: Path, sku: str, *, created_at: float | None = None) -> str:
    """Allocate an atomic collision-free `{sku}_{YYYYMMDDHHMM}_v{n}` stem (ported from Voice8 tt/sp_download_names.py)."""
    clean_sku = re.sub(r"[^A-Za-z0-9_-]", "", str(sku or "").strip())[:32]
    if not clean_sku:
        raise ValueError("รหัส --sku ต้องมีตัวอักษรหรือตัวเลขอย่างน้อย 1 ตัว")
    ts = float(created_at) if created_at is not None else time.time()
    stamp = datetime.fromtimestamp(ts, timezone(timedelta(hours=7))).strftime("%Y%m%d%H%M")
    output_dir.mkdir(parents=True, exist_ok=True)
    db_path = output_dir / ".sku_names.sqlite3"

    conn = sqlite3.connect(str(db_path), timeout=15.0)
    try:
        conn.execute(
            """CREATE TABLE IF NOT EXISTS sku_versions (
                sku TEXT NOT NULL,
                stamp TEXT NOT NULL,
                version INTEGER NOT NULL,
                created_at REAL NOT NULL,
                PRIMARY KEY (sku, stamp, version)
            )"""
        )
        conn.execute("BEGIN IMMEDIATE")
        row = conn.execute(
            "SELECT COALESCE(MAX(version), 0) + 1 FROM sku_versions WHERE sku = ? AND stamp = ?",
            (clean_sku, stamp),
        ).fetchone()
        version = int(row[0]) if row else 1
        conn.execute(
            "INSERT INTO sku_versions (sku, stamp, version, created_at) VALUES (?, ?, ?, ?)",
            (clean_sku, stamp, version, ts),
        )
        conn.commit()
    finally:
        conn.close()
    return f"{clean_sku}_{stamp}_v{version}"


def append_usage_log(output_dir: Path, entry: dict[str, Any]) -> Path:
    """Append a redacted telemetry record to ``output/.usage_log.jsonl``.

    Schema ``sj88.autocute.usage.v1`` fields (optional unless noted):
    ``cmd`` (required), ``stem``, ``elapsed_seconds``, ``tts_chars``, ``tts_calls``,
    ``vision_calls``, ``text_calls``, ``whisper_sec``, ``api_key_slot(s)``,
    ``qa_passed``, ``warnings``, ``estimated_usd`` (auto-filled when omitted).
    """
    output_dir.mkdir(parents=True, exist_ok=True)
    log_path = output_dir / ".usage_log.jsonl"
    payload = dict(entry or {})
    if "elapsed" in payload and "elapsed_seconds" not in payload:
        payload["elapsed_seconds"] = payload.pop("elapsed")
    vision_calls = int(payload.get("vision_calls") or 0)
    text_calls = int(payload.get("text_calls") or 0)
    tts_chars = int(payload.get("tts_chars") or 0)
    if "estimated_usd" not in payload:
        payload["estimated_usd"] = estimate_usage_cost_usd(
            vision_calls=vision_calls, text_calls=text_calls, tts_chars=tts_chars,
        )
    record = {
        "schema": "sj88.autocute.usage.v1",
        "ts": datetime.now(timezone(timedelta(hours=7))).isoformat(timespec="seconds"),
        **payload,
    }
    with log_path.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(record, ensure_ascii=False) + "\n")
    _log.info(
        "usage cmd=%s stem=%s usd≈%s qa=%s",
        record.get("cmd"),
        record.get("stem"),
        record.get("estimated_usd"),
        record.get("qa_passed"),
    )
    return log_path


def run_doctor(output_dir: Path = Path("output"), *, ping_api: bool = False) -> dict[str, Any]:
    """Run fast pre-flight environment diagnostics so AI Agents immediately see readiness & blockers."""
    checks: dict[str, Any] = {}
    issues: list[str] = []

    # 1. Python & core packages
    pkgs = {}
    for mod in ("httpx", "cv2", "numpy", "PIL", "pythainlp", "faster_whisper", "torch"):
        try:
            __import__(mod)
            pkgs[mod] = True
        except Exception:
            pkgs[mod] = False
            if mod in ("httpx", "cv2", "numpy", "PIL"):
                issues.append(f"missing_package_{mod}")
    checks["python"] = {"version": platform.python_version(), "executable": sys.executable, "packages": pkgs}

    # 2. FFmpeg / FFprobe / NVENC
    ff_info: dict[str, Any] = {"ffmpeg": None, "ffprobe": None, "h264_nvenc": False}
    try:
        ff_info["ffmpeg"] = find_tool("ffmpeg")
        ff_info["ffprobe"] = find_tool("ffprobe")
        ff_info["h264_nvenc"] = has_encoder("h264_nvenc")
    except Exception as exc:
        issues.append(f"ffmpeg_unavailable: {exc}")
    checks["ffmpeg"] = ff_info

    # 3. GPU / CUDA & local Whisper cache
    cuda_ok = False
    gpu_name = None
    if pkgs.get("torch"):
        try:
            import torch
            cuda_ok = bool(torch.cuda.is_available())
            gpu_name = torch.cuda.get_device_name(0) if cuda_ok else None
        except Exception:
            pass
    hf_cache = Path.home() / ".cache" / "huggingface" / "hub"
    whisper_cached = sorted(p.name for p in hf_cache.glob("models--*whisper*")) if hf_cache.is_dir() else []
    checks["compute"] = {
        "cuda_available": cuda_ok,
        "gpu_name": gpu_name,
        "whisper_cached_models": whisper_cached,
        "whisper_process_cache": whisper_cache_stats(),
    }

    # 4. Thai Font
    font_fam, font_dir, font_ttf = detect_thai_font("")
    checks["thai_font"] = {
        "family": font_fam,
        "dir": str(font_dir),
        "ttf_found": bool(font_ttf and font_ttf.is_file()),
    }

    # 5. Google API Keys (NEVER expose full keys — show only count + last 4 chars)
    keys = parse_api_keys()
    slots = [{"slot": i + 1, "hint": f"***{k[-4:]}" if len(k) >= 6 else "***"} for i, k in enumerate(keys)]
    if not keys:
        issues.append("no_google_api_keys_configured")
    api_probe: dict[str, Any] = {"checked": False}
    if ping_api and keys:
        import httpx
        ring = ApiKeyRing(keys)
        live_slots = []
        with httpx.Client(timeout=httpx.Timeout(12.0, connect=5.0)) as client:
            for idx, k in enumerate(keys):
                try:
                    r = client.get(
                        "https://generativelanguage.googleapis.com/v1beta/models?pageSize=1",
                        headers={"x-goog-api-key": k},
                    )
                    live_slots.append({"slot": idx + 1, "http": r.status_code, "ok": r.is_success})
                except Exception as exc:
                    live_slots.append({"slot": idx + 1, "http": 0, "ok": False, "error": ring.redact(exc)})
        api_probe = {"checked": True, "slots": live_slots}
        if not any(s["ok"] for s in live_slots):
            issues.append("all_google_api_keys_failed_ping")
    checks["api_keys"] = {"count": len(keys), "slots": slots, "ping": api_probe}

    # 6. Disk space & recent usage log summary
    target_disk = output_dir if output_dir.exists() else Path.cwd()
    usage = shutil.disk_usage(str(target_disk))
    free_gb = round(usage.free / (1024 ** 3), 2)
    if free_gb < 1.0:
        issues.append("low_disk_space_under_1gb")
    usage_summary = summarize_usage_log(output_dir)
    checks["storage"] = {
        "free_gb": free_gb,
        "usage_log_entries": usage_summary["entries"],
        "usage_log": usage_summary,
    }

    return {
        "ok": len(issues) == 0,
        "ready_for_render": len(issues) == 0,
        "issues": issues,
        "checks": checks,
    }
