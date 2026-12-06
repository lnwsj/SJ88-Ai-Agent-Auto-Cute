"""Batch job runner and inbox watch automation."""
from __future__ import annotations

from copy import deepcopy
import hashlib
import json
import os
from pathlib import Path
import sys
import time
from typing import Any

from .agent_ops import append_usage_log, resolve_under_directory, sanitize_job_dirname
from .batch_report import discover_batch_jobs, export_deliverable_zip, generate_html_qa_gallery
from .config import VIDEO_SUFFIXES
from .config_model import AutoCuteConfig, apply_preset_file
from .contracts import stamp_manifest
from .logging_util import get_logger
from .photo_reel import IMAGE_SUFFIXES, discover_input_media
from .subtitles import warmup_whisper

_log = get_logger("factory")


def _job_fingerprint(job_input: Path, job_row: dict[str, Any], base_cfg: AutoCuteConfig) -> str:
    videos, images = discover_input_media(job_input)
    files = videos or images
    payload = {
        "files": [f"{v.name}:{v.stat().st_size}:{int(v.stat().st_mtime)}" for v in files],
        "row": {k: v for k, v in sorted(job_row.items())},
        "voice": job_row.get("voice") or base_cfg.voice,
        "platform": job_row.get("platform") or base_cfg.platform,
        "aspect": job_row.get("aspect") or base_cfg.aspect,
        "cover_style": job_row.get("cover_style") or base_cfg.cover_style,
        "variants": int(job_row.get("variants") or base_cfg.variants),
    }
    return hashlib.sha256(json.dumps(payload, ensure_ascii=False, sort_keys=True).encode("utf-8")).hexdigest()[:16]


def run_batch(
    base_cfg: AutoCuteConfig,
    batch_source: Path,
    *,
    resume: bool = True,
    export_zip: bool = False,
) -> dict[str, Any]:
    """Run independent product jobs from a folder or CSV/JSON manifest with SHA256 checkpoint resume & unified QA gallery."""
    from .pipeline import run_autocute

    started = time.time()
    jobs = discover_batch_jobs(batch_source)
    if os.environ.get("AUTOCUTE_SKIP_WHISPER_WARM", "").strip().lower() not in {"1", "true", "yes"}:
        warm = warmup_whisper(base_cfg.whisper_model, base_cfg.whisper_device)
        print(
            f"[batch] Whisper warm: model={warm.get('model')} device={warm.get('device')} "
            f"cached={warm.get('cached')} ({warm.get('elapsed_seconds')}s)",
            file=sys.stderr,
            flush=True,
        )
    base_cfg.output_dir.mkdir(parents=True, exist_ok=True)
    checkpoint_path = base_cfg.output_dir / ".batch_checkpoint.json"
    checkpoints: dict[str, Any] = {}
    if resume and checkpoint_path.is_file():
        try:
            checkpoints = json.loads(checkpoint_path.read_text(encoding="utf-8"))
        except Exception:
            checkpoints = {}

    all_outputs: list[dict[str, Any]] = []
    job_reports: list[dict[str, Any]] = []
    skipped_count = 0
    failed_count = 0

    for idx, row in enumerate(jobs, 1):
        in_path = Path(row["input"])
        if not in_path.is_absolute() and not in_path.exists() and batch_source.is_file():
            rel_candidate = batch_source.parent / in_path
            if rel_candidate.exists():
                in_path = rel_candidate
        job_name = sanitize_job_dirname(str(row.get("name") or in_path.stem), fallback=f"job{idx:02d}")
        fp = _job_fingerprint(in_path, row, base_cfg)

        prev = checkpoints.get(fp)
        if resume and prev and prev.get("ok") and all(Path(o["final_mp4"]).is_file() for o in prev.get("outputs", [])):
            print(f"[batch {idx}/{len(jobs)}] SKIP (cached/resumed): {job_name}", file=sys.stderr, flush=True)
            all_outputs.extend(prev["outputs"])
            job_reports.append({"job": job_name, "status": "resumed", "fingerprint": fp, "outputs": len(prev["outputs"])})
            skipped_count += 1
            continue

        job_cfg = deepcopy(base_cfg)
        job_cfg.input_path = in_path
        job_cfg.output_dir = (
            resolve_under_directory(base_cfg.output_dir, job_name)
            if len(jobs) > 1
            else Path(base_cfg.output_dir).expanduser().resolve()
        )
        job_cfg.export_html = False
        job_cfg.export_zip = False
        if row.get("preset"):
            apply_preset_file(job_cfg, Path(row["preset"]))
        for str_key in ("note", "voice", "voice_b", "platform", "aspect", "cover_style", "sub_style", "watermark", "motion", "transition", "sku", "bgm_mood", "end_card", "bilingual_sub"):
            if row.get(str_key):
                setattr(job_cfg, str_key, str(row[str_key]))
        if row.get("variants"):
            job_cfg.variants = max(1, min(3, int(row["variants"])))
        if row.get("voice_file"):
            job_cfg.voice_file = Path(row["voice_file"])

        print(f"[batch {idx}/{len(jobs)}] Processing {job_name} ({in_path})...", file=sys.stderr, flush=True)
        try:
            sub_manifest = run_autocute(job_cfg)
            all_outputs.extend(sub_manifest["outputs"])
            checkpoints[fp] = {"ok": True, "job": job_name, "outputs": sub_manifest["outputs"]}
            checkpoint_path.write_text(json.dumps(checkpoints, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            job_reports.append({"job": job_name, "status": "completed", "fingerprint": fp, "outputs": len(sub_manifest["outputs"])})
        except Exception as exc:
            failed_count += 1
            job_reports.append({"job": job_name, "status": "failed", "fingerprint": fp, "error": str(exc)})
            _log.warning("batch job failed name=%s error=%s", job_name, exc)
            print(f"[batch {idx}/{len(jobs)}] FAILED {job_name}: {exc}", file=sys.stderr, flush=True)

    batch_manifest: dict[str, Any] = {
        "ok": failed_count == 0,
        "mode": "batch",
        "batch_source": str(batch_source),
        "jobs_total": len(jobs),
        "jobs_resumed": skipped_count,
        "jobs_failed": failed_count,
        "jobs": job_reports,
        "outputs": all_outputs,
        "total_elapsed_seconds": round(time.time() - started, 2),
    }
    manifest_path = base_cfg.output_dir / "batch_manifest.json"
    batch_manifest["manifest_path"] = str(manifest_path)

    if base_cfg.export_html:
        batch_manifest["html_report"] = generate_html_qa_gallery(batch_manifest, base_cfg.output_dir / "report.html")

    batch_manifest = stamp_manifest(batch_manifest)
    manifest_path.write_text(json.dumps(batch_manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    if export_zip or base_cfg.export_zip:
        batch_manifest["zip_export"] = export_deliverable_zip(batch_manifest, base_cfg.output_dir / "batch_deliverables.zip")
        batch_manifest = stamp_manifest(batch_manifest)
        manifest_path.write_text(json.dumps(batch_manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    append_usage_log(base_cfg.output_dir, {
        "cmd": "batch",
        "jobs_total": len(jobs),
        "jobs_resumed": skipped_count,
        "jobs_failed": failed_count,
        "jobs_completed": len(jobs) - skipped_count - failed_count,
        "elapsed_seconds": batch_manifest["total_elapsed_seconds"],
        "qa_passed": failed_count == 0,
        "warnings": [j["error"] for j in job_reports if j.get("status") == "failed"][:12],
    })
    return batch_manifest


def run_watch(
    base_cfg: AutoCuteConfig,
    inbox: Path,
    outbox: Path,
    *,
    interval: float = 3.0,
    once: bool = False,
) -> dict[str, Any]:
    """Watch an inbox directory and automatically process newly dropped videos or photo folders."""
    from .pipeline import run_autocute

    inbox = Path(inbox)
    outbox = Path(outbox)
    inbox.mkdir(parents=True, exist_ok=True)
    outbox.mkdir(parents=True, exist_ok=True)
    if os.environ.get("AUTOCUTE_SKIP_WHISPER_WARM", "").strip().lower() not in {"1", "true", "yes"}:
        warm = warmup_whisper(base_cfg.whisper_model, base_cfg.whisper_device)
        print(
            f"[watch] Whisper warm: model={warm.get('model')} device={warm.get('device')} "
            f"cached={warm.get('cached')} ({warm.get('elapsed_seconds')}s)",
            file=sys.stderr,
            flush=True,
        )
    state_file = outbox / ".watch_state.json"
    processed: dict[str, Any] = json.loads(state_file.read_text(encoding="utf-8")) if state_file.is_file() else {}
    completed_now: list[dict[str, Any]] = []

    def _scan_once() -> int:
        new_count = 0
        candidates: list[Path] = []
        for child in sorted(inbox.iterdir()):
            if child.name.startswith("."):
                continue
            if child.is_file() and child.suffix.lower() in VIDEO_SUFFIXES:
                candidates.append(child)
            elif child.is_dir():
                media = [c for c in child.iterdir() if c.is_file() and c.suffix.lower() in (VIDEO_SUFFIXES | IMAGE_SUFFIXES)]
                if media:
                    candidates.append(child)
        for item in candidates:
            sig = f"{item.name}:{item.stat().st_size}:{int(item.stat().st_mtime)}" if item.is_file() else f"dir:{item.name}:{len(list(item.iterdir()))}"
            if processed.get(str(item)) == sig:
                continue
            job_cfg = deepcopy(base_cfg)
            job_cfg.input_path = item
            drop_name = sanitize_job_dirname(item.stem, fallback="drop")
            job_cfg.output_dir = resolve_under_directory(outbox, drop_name)
            print(f"[watch] New drop detected: {item.name} -> {job_cfg.output_dir}", file=sys.stderr, flush=True)
            drop_started = time.time()
            manifest = run_autocute(job_cfg)
            processed[str(item)] = sig
            state_file.write_text(json.dumps(processed, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            completed_now.append({"item": item.name, "outputs": len(manifest["outputs"]), "manifest": manifest["manifest_path"]})
            append_usage_log(outbox, {
                "cmd": "watch",
                "stem": drop_name,
                "item": item.name,
                "elapsed_seconds": round(time.time() - drop_started, 2),
                "qa_passed": all(bool((o.get("qa") or {}).get("passed", True)) for o in manifest.get("outputs") or []),
            })
            new_count += 1
        return new_count

    if once:
        _scan_once()
        return {"ok": True, "mode": "watch", "once": True, "processed_now": completed_now, "total_tracked": len(processed)}

    print(f"[watch] Watching {inbox} -> {outbox} every {interval}s (Ctrl+C to stop)...", file=sys.stderr, flush=True)
    try:
        while True:
            _scan_once()
            time.sleep(max(1.0, float(interval)))
    except KeyboardInterrupt:
        pass
    return {"ok": True, "mode": "watch", "once": False, "processed_now": completed_now, "total_tracked": len(processed)}
