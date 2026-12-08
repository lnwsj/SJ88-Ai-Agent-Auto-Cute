"""Crash-safe controller for the picture-first, single-use AutoCute workflow.

Use start once for a source folder, then status or resume with the printed work
directory. The controller never resets an existing work tree and never deletes
source media. Editorial scripts and generated cover PNGs remain explicit review
gates; all deterministic stages can be resumed from their saved artifacts.
"""

from __future__ import annotations

import argparse
from contextlib import contextmanager
from datetime import UTC, datetime
import hashlib
import html
import json
import os
from pathlib import Path
import platform
import re
import secrets
import signal
import shutil
import subprocess
import sys
import tempfile
import time
import uuid
from zipfile import ZipFile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
STATE_NAME = "workflow_state.json"
EVENTS_NAME = "workflow_events.jsonl"
SCHEMA = "sj88.autocute.resumable_workflow.v1"
FPS = 30
CTA = "ใครสนใจ กดตะกร้าด้านล่างได้เลยนะ"
EXTENSIONS = {".mp4", ".mov", ".mkv", ".m4v", ".avi", ".webm"}
STAGES = ("preflight", "picture", "editorial", "covers", "voice", "report", "export")


class WorkflowError(RuntimeError):
    """A safe, actionable workflow stop. Existing artifacts are preserved."""


def utc_now() -> str:
    return datetime.now(UTC).isoformat()


def read_json(path: Path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def sha256_file(path: Path) -> str:
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def canonical_hash(value) -> str:
    body = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(body.encode("utf-8")).hexdigest()


def atomic_json(path: Path, value) -> None:
    """Replace one JSON file atomically on the same volume; retain the old file on error."""
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            newline="\n",
            prefix=f".{path.name}.",
            suffix=".writing",
            dir=path.parent,
            delete=False,
        ) as stream:
            temp = Path(stream.name)
            json.dump(value, stream, ensure_ascii=False, indent=2)
            stream.write("\n")
            stream.flush()
            os.fsync(stream.fileno())
        last_error = None
        for attempt in range(6):
            try:
                os.replace(temp, path)
                temp = None
                break
            except PermissionError as error:
                last_error = error
                if attempt == 5:
                    raise
                time.sleep(0.05 * (2**attempt))
        if temp is not None:
            raise last_error or OSError(f"Could not atomically replace {path}")
    finally:
        if temp is not None:
            temp.unlink(missing_ok=True)


def append_event(work: Path, event: dict) -> None:
    work = Path(work)
    path = work / EVENTS_NAME
    path.parent.mkdir(parents=True, exist_ok=True)
    record = {"utc": utc_now(), **event}
    with path.open("a", encoding="utf-8", newline="\n") as stream:
        stream.write(json.dumps(record, ensure_ascii=False, sort_keys=True) + "\n")
        stream.flush()
        os.fsync(stream.fileno())


def save_state(state: dict) -> None:
    state["revision"] = int(state.get("revision", 0)) + 1
    state["updated_utc"] = utc_now()
    atomic_json(Path(state["work"]) / STATE_NAME, state)
    append_event(
        Path(state["work"]),
        {
            "job_id": state["job_id"],
            "event": "checkpoint_saved",
            "revision": state["revision"],
            "status": state.get("status"),
            "current_stage": state.get("current_stage"),
        },
    )


@contextmanager
def job_lock(work: Path):
    """OS-backed exclusive lock. The lock file is deliberately never unlinked."""
    work.mkdir(parents=True, exist_ok=True)
    path = work / ".workflow.lock"
    with path.open("a+b") as stream:
        if stream.seek(0, os.SEEK_END) == 0:
            stream.write(b"0")
            stream.flush()
        stream.seek(0)
        if os.name == "nt":
            import msvcrt

            acquire = lambda: msvcrt.locking(stream.fileno(), msvcrt.LK_NBLCK, 1)
            release = lambda: msvcrt.locking(stream.fileno(), msvcrt.LK_UNLCK, 1)
        else:
            import fcntl

            acquire = lambda: fcntl.flock(stream.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
            release = lambda: fcntl.flock(stream.fileno(), fcntl.LOCK_UN)
        try:
            acquire()
        except OSError as error:
            raise WorkflowError(
                f"งานนี้กำลังถูกใช้อยู่: {work}\nรอให้ process เดิมจบก่อน แล้วเรียก resume อีกครั้ง"
            ) from error
        try:
            yield
        finally:
            stream.seek(0)
            release()


def source_inventory(source: Path) -> dict:
    source = source.resolve(strict=True)
    if not source.is_dir():
        raise WorkflowError(f"โฟลเดอร์ต้นฉบับไม่มีอยู่: {source}")
    files = sorted(
        path.resolve(strict=True)
        for path in source.iterdir()
        if path.is_file() and path.suffix.lower() in EXTENSIONS
    )
    if not files:
        raise WorkflowError(f"ไม่พบวิดีโอโดยตรงในโฟลเดอร์ต้นฉบับ: {source}")
    entries = []
    for path in files:
        stat = path.stat()
        entries.append(
            {
                "name": path.name,
                "path": str(path),
                "bytes": stat.st_size,
                "sha256": sha256_file(path),
            }
        )
    identity = [{"path": row["path"], "bytes": row["bytes"], "sha256": row["sha256"]} for row in entries]
    return {
        "path": str(source),
        "files": entries,
        "file_count": len(entries),
        "total_bytes": sum(row["bytes"] for row in entries),
        "fingerprint": canonical_hash(identity),
    }


def _slug(value: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", value.lower()).strip("-")
    return (slug[:32].rstrip("-") or "footage")


def default_job_id(inventory: dict, shot_seconds: int, clip_seconds: int) -> str:
    return (
        f"{_slug(Path(inventory['path']).name)}_"
        f"{inventory['fingerprint'][:12]}_{shot_seconds}s{clip_seconds}s"
    )


def default_pair_prefix(job_id: str) -> str:
    safe = re.sub(r"[^A-Za-z0-9_]", "_", job_id).upper()
    return ("AUTO_" + safe)[:64]


def default_paths(job_id: str) -> tuple[Path, Path]:
    return ROOT / "output" / f"autocute_{job_id}", ROOT / "docs" / "reports" / f"autocute_{job_id}"


def _overlap(first: Path, second: Path) -> bool:
    return first == second or first in second.parents or second in first.parents


def validate_paths(source: Path, work: Path, report: Path) -> tuple[Path, Path, Path]:
    source = source.resolve(strict=True)
    work = work.resolve()
    report = report.resolve()
    if _overlap(source, work) or _overlap(source, report):
        raise WorkflowError("input, work และ report ต้องแยกโฟลเดอร์กัน และห้ามซ้อนกัน")
    if _overlap(work, report):
        raise WorkflowError("work และ report ต้องแยกโฟลเดอร์กัน และห้ามซ้อนกัน")
    return source, work, report


def _run_check(command: list[str], timeout=20) -> tuple[int, str]:
    try:
        result = subprocess.run(command, capture_output=True, text=True, timeout=timeout, check=False)
    except (OSError, subprocess.TimeoutExpired) as error:
        return 127, str(error)
    return result.returncode, (result.stdout + result.stderr).strip()


def _pid_is_running(pid: int | None) -> bool:
    if not isinstance(pid, int) or pid <= 0:
        return False
    try:
        os.kill(pid, 0)
        return True
    except ProcessLookupError:
        return False
    except PermissionError:
        # A process owned by another account is still a live writer; fail safe.
        return True
    except OSError as error:
        # Windows reports a missing PID as a generic OSError on some builds.
        if getattr(error, "winerror", None) in (87, 1168):
            return False
        return True


def preflight(
    source: Path,
    work: Path,
    report: Path,
    provider: str,
    omni_python: Path | None,
    inventory: dict | None = None,
) -> dict:
    source, work, report = validate_paths(source, work, report)
    if sys.version_info < (3, 11):
        raise WorkflowError("ต้องใช้ Python 3.11 ขึ้นไป; เรียกด้วย py -3.11")
    missing = [name for name in ("ffmpeg", "ffprobe") if shutil.which(name) is None]
    if missing:
        raise WorkflowError("ไม่พบคำสั่งที่ต้องใช้: " + ", ".join(missing))
    version_rows = {}
    for name in ("ffmpeg", "ffprobe"):
        code, output = _run_check([name, "-version"])
        if code:
            raise WorkflowError(f"เรียก {name} ไม่สำเร็จ: {output[-500:]}")
        version_rows[name] = output.splitlines()[0] if output else "unknown"
    code, filters = _run_check(["ffmpeg", "-hide_banner", "-filters"], timeout=30)
    if code or not re.search(r"\bass\b", filters):
        raise WorkflowError("FFmpeg ไม่มีตัวกรอง ass/libass ที่ใช้ฝังซับ")
    try:
        import numpy  # noqa: F401
        from PIL import Image  # noqa: F401
        import markdown  # noqa: F401
        from playwright.async_api import async_playwright  # noqa: F401
    except ImportError as error:
        raise WorkflowError(f"Python environment ขาด package สำหรับ workflow: {error.name}") from error
    if provider == "omnivoice":
        interpreter = omni_python or Path(os.environ.get("AUTOCUTE_OMNI_PYTHON", sys.executable))
        interpreter = interpreter.expanduser().resolve()
        if not interpreter.is_file():
            raise WorkflowError(f"หา OmniVoice Python ไม่พบ: {interpreter}")
        code, output = _run_check(
            [
                str(interpreter),
                "-c",
                "import torch, transformers; print('cuda=' + str(torch.cuda.is_available()))",
            ],
            timeout=60,
        )
        if code:
            raise WorkflowError(f"OmniVoice runtime import ไม่ผ่านใน {interpreter}: {output[-800:]}")
        if "cuda=True" not in output:
            raise WorkflowError("OmniVoice runtime ต้องเห็น CUDA ก่อนเริ่มพากย์; ตรวจ --omni-python")
        omni_path = str(interpreter)
    elif provider == "google":
        keys = [item.strip() for item in os.environ.get("GOOGLE_TTS_API_KEYS", "").split(",") if item.strip()]
        if not keys and not (ROOT / ".env").is_file():
            raise WorkflowError("เลือก Google TTS แต่ไม่พบ GOOGLE_TTS_API_KEYS หรือ .env (ค่า key จะไม่ถูกบันทึก)")
        omni_path = None
    else:
        raise WorkflowError(f"provider ไม่รองรับ: {provider}")
    work_parent = work if work.exists() else work.parent
    while not work_parent.exists() and work_parent != work_parent.parent:
        work_parent = work_parent.parent
    free = shutil.disk_usage(work_parent).free
    inventory = inventory or source_inventory(source)
    required = max(2 * 1024**3, int(inventory["total_bytes"] * 1.25))
    warnings = []
    if free < required:
        warnings.append(f"พื้นที่ว่าง {free} bytes ต่ำกว่าคำแนะนำ {required} bytes")
    return {
        "status": "PASS_WITH_WARNINGS" if warnings else "PASS",
        "python": platform.python_version(),
        "ffmpeg": version_rows["ffmpeg"],
        "ffprobe": version_rows["ffprobe"],
        "provider": provider,
        "omni_python": omni_path,
        "disk_free_bytes": free,
        "recommended_free_bytes": required,
        "warnings": warnings,
    }


def _empty_or_missing(path: Path) -> bool:
    if not path.exists():
        return True
    if not path.is_dir():
        return False
    # start() acquires the lock before inspecting the directory, so its stable
    # lock file is the only allowed entry in an otherwise-new work directory.
    return all(item.name == ".workflow.lock" for item in path.iterdir())


def _new_state(
    job_id: str,
    source: dict,
    work: Path,
    report: Path,
    shot_seconds: int,
    clip_seconds: int,
    seed: int,
    provider: str,
    attempt: str,
    pair_prefix: str,
    omni_python: Path | None,
) -> dict:
    return {
        "schema": SCHEMA,
        "job_id": job_id,
        "project": "SJ88-Ai-Agent-Auto-Cute",
        "status": "initialized",
        "current_stage": None,
        "created_utc": utc_now(),
        "updated_utc": utc_now(),
        "revision": 0,
        "source": source,
        "work": str(work),
        "report": str(report),
        "settings": {
            "shot_seconds": shot_seconds,
            "clip_seconds": clip_seconds,
            "seed": seed,
            "provider": provider,
            "attempt": attempt,
            "pair_prefix": pair_prefix,
            "omni_python": str(omni_python.resolve()) if omni_python else None,
        },
        "stages": {name: {"status": "pending"} for name in STAGES},
        "voice": {"clips": {}, "history": []},
        "attempts": [],
        "pause": None,
        "failure": None,
        "adopted_from_legacy": False,
    }


def _load_state(work: Path) -> dict:
    path = work / STATE_NAME
    if not path.is_file():
        raise WorkflowError(f"ไม่พบ {path}; ใช้ start สำหรับงานใหม่ หรือ adopt สำหรับงานเก่า")
    try:
        state = read_json(path)
    except (OSError, json.JSONDecodeError) as error:
        raise WorkflowError(f"checkpoint อ่านไม่ได้; ต้นฉบับไม่ถูกลบ: {path}: {error}") from error
    if not isinstance(state, dict):
        raise WorkflowError(f"รูปแบบ checkpoint ต้องเป็น JSON object: {path}")
    if state.get("schema") != SCHEMA:
        raise WorkflowError(f"ไม่รู้จัก workflow state schema ใน {path}; เก็บโฟลเดอร์เดิมไว้และใช้เวอร์ชันโปรแกรมที่ตรงกัน")
    work_value, report_value = state.get("work"), state.get("report")
    source_value = state.get("source")
    if not isinstance(work_value, str) or not work_value or not isinstance(report_value, str) or not report_value:
        raise WorkflowError(f"checkpoint ไม่มี work/report path: {path}")
    if not isinstance(source_value, dict) or not isinstance(source_value.get("files"), list):
        raise WorkflowError(f"checkpoint ไม่มี source inventory: {path}")
    source_path = source_value.get("path")
    if not isinstance(source_path, str) or not source_path:
        raise WorkflowError(f"checkpoint ไม่มี source path: {path}")
    recorded_work = Path(work_value).expanduser().resolve()
    recorded_report = Path(report_value).expanduser().resolve()
    recorded_source = Path(source_path).expanduser().resolve()
    if recorded_work != work.resolve():
        raise WorkflowError(f"checkpoint ผูกกับ work คนละตำแหน่ง: {recorded_work}")
    try:
        validate_paths(recorded_source, recorded_work, recorded_report)
    except (OSError, WorkflowError) as error:
        raise WorkflowError(f"พาธใน checkpoint ไม่ถูกต้องหรือซ้อนกัน: {error}") from error
    required_settings = {"shot_seconds", "clip_seconds", "seed", "provider", "attempt", "pair_prefix"}
    if not isinstance(state.get("settings"), dict) or not required_settings.issubset(state["settings"]):
        raise WorkflowError(f"checkpoint ขาด settings: {path}")
    if not isinstance(state.get("stages"), dict):
        raise WorkflowError(f"checkpoint ขาด settings/stages: {path}")
    return state


def _picture_rows(work: Path) -> list[dict]:
    path = work / "picture_manifest.json"
    if not path.is_file():
        return []
    manifest = read_json(path)
    rows = manifest.get("clips")
    return rows if isinstance(rows, list) else []


def _picture_gate(report: Path) -> dict | None:
    path = report / "evidence" / "picture_gate.json"
    if not path.is_file():
        return None
    try:
        return read_json(path)
    except (OSError, json.JSONDecodeError):
        return None


def _picture_ready(work: Path, report: Path) -> bool:
    plan = work / "plan_3s.json"
    manifest = work / "picture_manifest.json"
    gate = _picture_gate(report)
    if not (plan.is_file() and manifest.is_file() and gate and gate.get("status") == "PASS"):
        return False
    try:
        return bool(_picture_rows(work)) and int(gate.get("reused_ids", -1)) == 0 and int(
            gate.get("overlap_native_frames", -1)
        ) == 0 and int(gate.get("uncovered_native_frames", -1)) == 0 and int(
            gate.get("remaining_tmp_media", -1)
        ) == 0
    except (ValueError, TypeError):
        return False


def _script_issue(work: Path, row: dict) -> str | None:
    clip = int(row["clip"])
    path = work / "scripts" / f"clip_{clip:03d}.json"
    if not path.is_file():
        return str(path)
    try:
        script = read_json(path)
    except (OSError, json.JSONDecodeError) as error:
        return f"{path} (JSON อ่านไม่ได้: {error})"
    if script.get("clip") != clip:
        return f"{path} (clip id ไม่ตรง)"
    if script.get("picture_sha256") != row.get("picture_sha256"):
        return f"{path} (picture_sha256 ไม่ตรงกับภาพที่ล็อก)"
    cues = script.get("cues")
    if not isinstance(cues, list) or not cues or any(
        not isinstance(cue, dict)
        or not isinstance(cue.get("th"), str)
        or not cue["th"].strip()
        or not isinstance(cue.get("en"), str)
        or not cue["en"].strip()
        for cue in cues
    ):
        return f"{path} (ต้องมี cues ไทย/อังกฤษที่ไม่ว่างทุกบรรทัด)"
    if cues[-1].get("th") != CTA:
        return f"{path} (cue สุดท้ายต้องมี CTA: {CTA})"
    if not all(isinstance(script.get(key), str) and script[key].strip() for key in ("tone_profile", "direction", "voice", "tagged_text")):
        return f"{path} (ขาด tone_profile/direction/voice/tagged_text)"
    title = script.get("cover_title_lines")
    if not isinstance(title, list) or not title or any(not isinstance(line, str) or not line.strip() for line in title):
        return f"{path} (ขาด cover_title_lines สำหรับปก)"
    return None


def _validate_provider_scripts(work: Path, rows: list[dict], provider: str) -> None:
    sys.path.insert(0, str(ROOT / "src"))
    try:
        from sj88_autocute.locked_voice import provider_plan
    except ImportError as error:
        raise WorkflowError(f"โหลดตัวตรวจบท/แท็กไม่สำเร็จ: {error}") from error
    for row in rows:
        clip = int(row["clip"])
        try:
            provider_plan(work, clip, provider, f"PREFLIGHT-{clip:03d}-R0")
        except Exception as error:  # provider plans perform strict text, tag, and voice validation
            raise WorkflowError(f"บทคลิป {clip:03d} ไม่ผ่าน preflight: {error}") from error


def _brief_issues(work: Path, rows: list[dict]) -> list[str]:
    path = work / "cover_requests" / "badge_briefs.json"
    if not path.is_file():
        return [str(path)]
    try:
        briefs = read_json(path)
    except (OSError, json.JSONDecodeError) as error:
        return [f"{path} (JSON อ่านไม่ได้: {error})"]
    by_clip = {int(item.get("number", -1)): item for item in briefs if isinstance(item, dict)}
    issues = []
    for row in rows:
        clip = int(row["clip"])
        script = read_json(work / "scripts" / f"clip_{clip:03d}.json")
        brief = by_clip.get(clip)
        if not brief:
            issues.append(f"clip_{clip:03d}: ไม่มี prompt ใน {path}")
        elif brief.get("picture_sha256") != row.get("picture_sha256") or brief.get("lines") != script.get("cover_title_lines"):
            issues.append(f"clip_{clip:03d}: prompt ปกไม่ตรงภาพหรือ cover_title_lines ปัจจุบัน")
    return issues


def _cover_registration_issues(work: Path, rows: list[dict]) -> list[str]:
    issues = []
    art_hashes: dict[str, int] = {}
    for row in rows:
        clip = int(row["clip"])
        name = f"clip_{clip:03d}"
        art = work / "generated_art" / f"{name}.png"
        receipt_path = work / "covers" / f"{name}.json"
        rendered = work / "covers" / f"{name}.png"
        if not receipt_path.is_file() or not rendered.is_file():
            issues.append(str(art))
            continue
        try:
            receipt = read_json(receipt_path)
            digest = sha256_file(rendered)
            if receipt.get("clip") != clip or receipt.get("picture_sha256") != row.get("picture_sha256"):
                issues.append(f"{name}: ใบปกไม่ผูกกับภาพที่ล็อก")
            if receipt.get("cover_sha256") != digest:
                issues.append(f"{name}: hash ปกไม่ตรงกับไฟล์")
            art_hash = receipt.get("art_sha256")
            if art_hash in art_hashes and art_hashes[art_hash] != clip:
                issues.append(f"{name}: ปกซ้ำกับ clip_{art_hashes[art_hash]:03d}")
            elif art_hash:
                art_hashes[art_hash] = clip
        except (OSError, json.JSONDecodeError) as error:
            issues.append(f"{name}: {error}")
    return issues


def _cross_run_cover_reuse(work: Path, clip_numbers: list[int]) -> list[str]:
    """Reject exact reuse of generated cover art from another known work folder."""
    current = work.resolve()
    parents = {current.parent.resolve(), (ROOT / "output").resolve()}
    previous: dict[str, str] = {}
    for parent in parents:
        if not parent.is_dir():
            continue
        for candidate in parent.iterdir():
            if not candidate.is_dir() or candidate.resolve() == current:
                continue
            if not ((candidate / "workflow_state.json").is_file() or (candidate / "plan_3s.json").is_file()):
                continue
            receipts = candidate / "covers"
            if receipts.is_dir():
                for receipt_path in receipts.glob("clip_*.json"):
                    try:
                        receipt = read_json(receipt_path)
                        digest = receipt.get("art_sha256")
                        if digest:
                            previous.setdefault(digest, f"{candidate.name}/{receipt_path.name}")
                    except (OSError, json.JSONDecodeError):
                        continue
            art_dir = candidate / "generated_art"
            if art_dir.is_dir():
                for art in art_dir.glob("clip_*.png"):
                    try:
                        previous.setdefault(sha256_file(art), f"{candidate.name}/{art.name}")
                    except OSError:
                        continue
    reused = []
    for clip in clip_numbers:
        art = current / "generated_art" / f"clip_{clip:03d}.png"
        if not art.is_file():
            continue
        digest = sha256_file(art)
        if digest in previous:
            reused.append(f"clip_{clip:03d}: PNG hash matches another run ({previous[digest]})")
    return reused


def _pair_is_pass(report: Path, pair_id: str) -> bool:
    binding_path = report / "pairs" / f"{pair_id}__binding.json"
    if not binding_path.is_file():
        return False
    try:
        binding = read_json(binding_path)
        if binding.get("pair_verdict") != "PASS" or not binding.get("request_id_match") or not binding.get("mode_text_hash_match"):
            return False
        checks = binding.get("checks", {})
        if any(value is False for value in checks.values()):
            return False
        files = list(binding.get("screenshots", [])) + [
            binding.get("request_file"), binding.get("response_file"), binding.get("timing_file")
        ]
        if len(binding.get("screenshots", [])) != 5 or any(not item for item in files):
            return False
        for item in files:
            path = (report / item).resolve()
            if report.resolve() not in path.parents or not path.is_file():
                return False
        return True
    except (OSError, json.JSONDecodeError, TypeError, ValueError):
        return False


def _voice_receipt(work: Path, report: Path, row: dict, provider: str, expected_script_hash: str | None = None) -> dict | None:
    clip = int(row["clip"])
    receipt_path = work / "verify" / f"clip_{clip:03d}.json"
    if not receipt_path.is_file():
        return None
    try:
        receipt = read_json(receipt_path)
        final = Path(receipt["final"])
        if not final.is_absolute():
            final = work / final
        final = final.resolve(strict=True)
        if work.resolve() not in final.parents:
            return None
        if receipt.get("clip") != clip or receipt.get("provider") != provider:
            return None
        if receipt.get("picture_sha256") != row.get("picture_sha256"):
            return None
        if expected_script_hash and sha256_file(work / "scripts" / f"clip_{clip:03d}.json") != expected_script_hash:
            raise WorkflowError(f"clip_{clip:03d} บทถูกแก้หลังเลือกเสียงแล้ว; ตรวจบท/เสียงเดิมก่อนเริ่มงานใหม่")
        if not final.is_file() or sha256_file(final) != receipt.get("sha256"):
            return None
        if not _pair_is_pass(report, receipt.get("pair_id", "")):
            return None
        cover = read_json(work / "covers" / f"clip_{clip:03d}.json")
        if cover.get("cover_sha256") != receipt.get("cover_sha256"):
            return None
        return receipt
    except WorkflowError:
        raise
    except (OSError, KeyError, TypeError, json.JSONDecodeError):
        return None


def _report_is_pass(report: Path, clip_count: int) -> bool:
    try:
        summary = read_json(report / "summary.json")
        matrix = read_json(report / "test_matrix.json")
        return (
            summary.get("verdict") == "PASS"
            and int(summary.get("planned_clips", -1)) == clip_count
            and int(summary.get("playback_confirmed", -1)) == clip_count
            and int(summary.get("checks_passed", -1)) == int(summary.get("checks_total", -2))
            and float(summary.get("pair_completeness", -1)) == 100.0
            and float(summary.get("pair_consistency", -1)) == 100.0
            and int(summary.get("critical_errors", -1)) == 0
            and len(matrix.get("testcases", [])) >= clip_count
            and all((report / name).is_file() for name in ("report.md", "report.html"))
        )
    except (OSError, KeyError, TypeError, ValueError, json.JSONDecodeError):
        return False


def _export_is_valid(work: Path, clip_count: int) -> dict | None:
    manifest_path = work / "delivery_manifest.json"
    if not manifest_path.is_file():
        return None
    try:
        manifest = read_json(manifest_path)
        rows = manifest.get("clips", [])
        if len(rows) != clip_count:
            return None
        for row in rows:
            for key, digest_key in (("mp4", "video_sha256"), ("srt", "subtitle_sha256")):
                path = (work / row[key]).resolve(strict=True)
                if work.resolve() not in path.parents or sha256_file(path) != row[digest_key]:
                    return None
        archive = work / f"AutoCute-{clip_count}-MP4-TH-EN.zip"
        if not archive.is_file() or archive.stat().st_size <= 0:
            return None
        with ZipFile(archive) as bundle:
            if bundle.testzip() is not None:
                return None
            if len(bundle.namelist()) != clip_count * 2 + 2:
                return None
        return {"zip": str(archive), "sha256": sha256_file(archive), "clips": clip_count}
    except (OSError, KeyError, TypeError, ValueError, json.JSONDecodeError):
        return None


def inspect_job(work: Path, state: dict | None = None) -> dict:
    work = work.resolve()
    if state is None:
        state_path = work / STATE_NAME
        if not state_path.is_file():
            legacy = (work / "plan_3s.json").is_file()
            return {
                "status": "LEGACY_NEEDS_ADOPT" if legacy else "NO_WORKFLOW_STATE",
                "work": str(work),
                "next_action": "autocute_workflow.py adopt --work <work>" if legacy else "autocute_workflow.py start --input <folder>",
                "state_file": str(state_path),
            }
        state = _load_state(work)
    report = Path(state["report"])
    settings = state["settings"]
    rows = _picture_rows(work)
    gate = _picture_gate(report)
    picture_ready = _picture_ready(work, report)
    script_issues = [] if not picture_ready else [issue for row in rows if (issue := _script_issue(work, row))]
    briefs = _brief_issues(work, rows) if picture_ready and not script_issues else []
    art_missing = []
    if picture_ready and not script_issues and not briefs:
        for row in rows:
            clip = int(row["clip"])
            if not (work / "generated_art" / f"clip_{clip:03d}.png").is_file() and not (
                work / "covers" / f"clip_{clip:03d}.json"
            ).is_file():
                art_missing.append(clip)
    cover_issues = _cover_registration_issues(work, rows) if picture_ready and not script_issues and not briefs else []
    cover_ready = picture_ready and not script_issues and not briefs and not art_missing and not cover_issues
    voice_rows = []
    if cover_ready:
        for row in rows:
            clip = int(row["clip"])
            saved = state.get("voice", {}).get("clips", {}).get(str(clip), {})
            proof = _voice_receipt(
                work,
                report,
                row,
                settings["provider"],
                saved.get("script_sha256") if saved.get("status") == "complete" else None,
            )
            voice_rows.append({"clip": clip, "complete": proof is not None, "pair_id": proof.get("pair_id") if proof else None})
    complete_voice = sum(1 for row in voice_rows if row["complete"])
    expected = len(rows)
    report_ready = _report_is_pass(report, expected) if expected else False
    export = _export_is_valid(work, expected) if expected else None
    if not picture_ready:
        next_action = "resume จะเตรียม/กู้ขั้นตัดภาพจาก plan และ ledger เดิม"
    elif script_issues:
        next_action = "เติมหรือแก้บทใน scripts/clip_NNN.json ให้ผูก picture_sha256 ปัจจุบัน"
    elif briefs:
        next_action = "สร้าง/ทบทวน cover_requests/badge_briefs.json ให้ตรงบทและภาพ"
    elif art_missing:
        next_action = "วาง PNG ปกที่เจนใหม่ใน generated_art/clip_NNN.png แล้วเรียก resume"
    elif cover_issues:
        next_action = "แก้ปกหรือใบปกที่ระบุแล้วเรียก resume"
    elif complete_voice < expected:
        next_action = "resume จะทำเฉพาะคลิปที่ยังไม่มีหลักฐานเสียง/MP4 ผ่าน"
    elif not report_ready:
        next_action = "resume จะสร้าง/ตรวจ report และ playback ให้ครบ"
    elif not export:
        next_action = "resume จะตรวจและสร้าง ZIP จาก final ที่ผ่าน gate"
    else:
        next_action = "ไม่มีงานค้าง; output ผ่านตรวจแล้ว"
    return {
        "schema": state.get("schema"),
        "job_id": state.get("job_id"),
        "status": state.get("status"),
        "current_stage": state.get("current_stage"),
        "source": state.get("source", {}).get("path"),
        "work": str(work),
        "report": str(report),
        "clip_count": expected,
        "picture_ready": picture_ready,
        "picture_gate": gate.get("status") if gate else None,
        "scripts_ready": picture_ready and not script_issues,
        "script_issues": script_issues,
        "cover_briefs_ready": picture_ready and not briefs,
        "brief_issues": briefs,
        "missing_artwork_clips": art_missing,
        "cover_ready": cover_ready,
        "cover_issues": cover_issues,
        "voice_complete": complete_voice,
        "voice_expected": expected,
        "voice_clips": voice_rows,
        "report_ready": report_ready,
        "export_ready": export is not None,
        "next_action": next_action,
        "pause": state.get("pause"),
        "failure": state.get("failure"),
    }


def _stage_call(state: dict, stage: str, args: list[str]) -> None:
    work = Path(state["work"])
    log_dir = work / "logs" / "workflow"
    log_dir.mkdir(parents=True, exist_ok=True)
    serial = len(state.get("attempts", [])) + 1
    label = datetime.now(UTC).strftime("%Y%m%dT%H%M%S_%fZ")
    log = log_dir / f"{serial:03d}_{stage}_{label}.log"
    command = [sys.executable, "-X", "utf8", str(HERE / "rebuild_reels.py"), stage, *args]
    attempt = {"number": serial, "stage": stage, "status": "running", "started_utc": utc_now(), "log": str(log)}
    state.setdefault("attempts", []).append(attempt)
    state["status"] = "running"
    state["pause"] = None
    state["failure"] = None
    # `prepare` is the command name; persist it under the stable `picture` stage.
    state_stage = "picture" if stage == "prepare" else stage
    state["current_stage"] = state_stage
    state["stages"].setdefault(state_stage, {})["status"] = "running"
    state["stages"][state_stage]["last_attempt"] = serial
    save_state(state)
    append_event(state["work"], {"job_id": state["job_id"], "event": "stage_started", "stage": stage, "attempt": serial})
    try:
        with log.open("wb") as stream:
            options = {"creationflags": getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)} if os.name == "nt" else {"start_new_session": True}
            process = subprocess.Popen(command, cwd=ROOT, stdout=stream, stderr=subprocess.STDOUT, **options)
            attempt["pid"] = process.pid
            save_state(state)
            append_event(state["work"], {"job_id": state["job_id"], "event": "stage_process_started", "stage": stage, "attempt": serial, "pid": process.pid})
            returncode = process.wait()
        attempt["returncode"] = returncode
        attempt["finished_utc"] = utc_now()
        if returncode:
            attempt["status"] = "failed"
            state["stages"][state_stage]["status"] = "failed"
            state["status"] = "failed"
            tail = log.read_text(encoding="utf-8", errors="replace")[-1600:]
            state["failure"] = {"stage": stage, "returncode": returncode, "log": str(log), "tail": tail}
            save_state(state)
            append_event(state["work"], {"job_id": state["job_id"], "event": "stage_failed", "stage": stage, "returncode": returncode, "log": str(log)})
            raise WorkflowError(f"ขั้น {stage} ไม่ผ่าน (exit {returncode}); เก็บไฟล์เดิมไว้ ตรวจ log: {log}\n{tail}")
    except KeyboardInterrupt:
        if "process" in locals() and process.poll() is None:
            try:
                if os.name == "nt":
                    subprocess.run(["taskkill", "/PID", str(process.pid), "/T", "/F"], capture_output=True, timeout=10, check=False)
                else:
                    os.killpg(process.pid, signal.SIGTERM)
                process.wait(timeout=10)
            except (OSError, subprocess.TimeoutExpired):
                process.kill()
                process.wait()
        attempt["status"] = "interrupted"
        attempt["finished_utc"] = utc_now()
        state["stages"][state_stage]["status"] = "interrupted"
        state["status"] = "interrupted"
        state["failure"] = {"stage": stage, "reason": "keyboard_interrupt", "log": str(log)}
        save_state(state)
        append_event(state["work"], {"job_id": state["job_id"], "event": "stage_interrupted", "stage": stage, "log": str(log)})
        raise
    except OSError as error:
        attempt["status"] = "failed"
        attempt["finished_utc"] = utc_now()
        state["stages"][state_stage]["status"] = "failed"
        state["status"] = "failed"
        state["failure"] = {"stage": stage, "reason": str(error), "log": str(log)}
        save_state(state)
        raise WorkflowError(f"เริ่ม subprocess ขั้น {stage} ไม่สำเร็จ: {error}; ตรวจ log: {log}") from error
    attempt["status"] = "complete"
    state["stages"][state_stage]["status"] = "complete"
    state["stages"][state_stage]["completed_utc"] = utc_now()
    state["stages"][state_stage]["log"] = str(log)
    save_state(state)
    append_event(state["work"], {"job_id": state["job_id"], "event": "stage_completed", "stage": stage, "attempt": serial})


def _pause(state: dict, stage: str, code: str, message: str, details=None) -> dict:
    state["status"] = "waiting_for_user"
    state["current_stage"] = stage
    state["stages"].setdefault(stage, {})["status"] = "waiting_for_user"
    state["pause"] = {"code": code, "message": message, "details": details or [], "updated_utc": utc_now()}
    state["failure"] = None
    save_state(state)
    append_event(state["work"], {"job_id": state["job_id"], "event": "stage_waiting_for_user", "stage": stage, "code": code})
    return {"status": state["status"], "job_id": state["job_id"], "work": state["work"], "report": state["report"], "pause": state["pause"]}


def _fail(state: dict, stage: str, code: str, message: str) -> None:
    state["status"] = "blocked"
    state["current_stage"] = stage
    state["stages"].setdefault(stage, {})["status"] = "blocked"
    state["failure"] = {"code": code, "message": message, "updated_utc": utc_now()}
    state["pause"] = None
    save_state(state)
    append_event(state["work"], {"job_id": state["job_id"], "event": "workflow_blocked", "stage": stage, "code": code})
    raise WorkflowError(message)


def _preflight_recovery(message: str) -> tuple[str, str]:
    lowered = message.lower()
    if "package" in lowered or "python environment" in lowered:
        return (
            "ติดตั้งแพ็กเกจจาก requirements.txt ด้วย Python 3.11 ที่จะใช้รัน AutoCute",
            "รัน py -3.11 -m pip install -r requirements.txt แล้วตรวจ py -3.11 scripts/autocute_workflow.py --help",
        )
    if "ffmpeg" in lowered or "ffprobe" in lowered or "ass" in lowered:
        return (
            "ติดตั้ง FFmpeg/ffprobe รุ่นที่มีตัวกรอง subtitles/ass และเพิ่ม executable ลง PATH",
            "เปิด PowerShell ใหม่ ตรวจ ffmpeg -version, ffprobe -version และตัวกรอง ass แล้วเรียกคำสั่ง start หรือ resume เดิม",
        )
    if "omnivoice" in lowered or "cuda" in lowered or "transformers" in lowered:
        return (
            "เครื่องต้องมี OmniVoice Python runtime ที่ import torch/transformers ได้และเห็น CUDA; ใช้ --omni-python ระบุ interpreter ที่ถูกต้อง",
            "ตรวจ runtime ที่เลือกด้วย torch.cuda.is_available() จากนั้นเรียก resume --work ด้วยพาธเดิม",
        )
    if "google tts" in lowered or "google_tts_api_keys" in lowered:
        return (
            "ตั้งค่า GOOGLE_TTS_API_KEYS หรือ repository .env โดยเก็บ secret ไว้นอก checkpoint/log/report",
            "ตั้งค่า key ใน environment ของ process แล้วเรียก start หรือ resume เดิมอีกครั้ง",
        )
    return (
        "แก้ blocker ตามข้อความ preflight และตรวจว่า input, environment และ provider ที่เลือกถูกต้อง",
        "ทำตาม blocker ที่ระบุ แล้วเรียกคำสั่งเดิมอีกครั้ง; เก็บรายงานนี้ไว้เป็นประวัติ",
    )


def _write_preflight_report(report_root: Path, state: dict, error: WorkflowError) -> dict:
    """Write an isolated BLOCKED report without overwriting the active run report."""
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
    report = report_root.with_name(f"{report_root.name}_preflight_{stamp}")
    report.mkdir(parents=True, exist_ok=False)
    for name in ("screenshots", "api", "pairs", "logs"):
        (report / name).mkdir()

    message = str(error)
    required_access, next_step = _preflight_recovery(message)
    source = state.get("source", {})
    details = {
        "task": "AutoCute workflow preflight",
        "project": state.get("project", "SJ88-Ai-Agent-Auto-Cute"),
        "job_id": state.get("job_id"),
        "status": "BLOCKED",
        "verdict": "BLOCKED",
        "stage": "preflight",
        "blocker": message,
        "required_access": required_access,
        "next_step": next_step,
        "source_path": source.get("path"),
        "source_fingerprint": source.get("fingerprint"),
        "source_file_count": source.get("file_count"),
        "pair_completeness": None,
        "pair_consistency": None,
        "checks_passed": 0,
        "checks_total": 1,
        "critical_errors": 1,
        "testcases": 0,
        "note": "No TTS testcase started; browser screenshots and provider API artifacts do not apply to this preflight blocker.",
    }
    md = (
        "# BLOCKED: AutoCute workflow preflight\n\n"
        f"**Project:** {details['project']}  \n"
        f"**Job:** {details['job_id']}  \n"
        "**Stage:** preflight  \n"
        f"**Input:** {details['source_path']}  \n"
        "**Verdict:** BLOCKED\n\n"
        "## Exact blocker\n\n"
        f"{message}\n\n"
        "## Required access or configuration\n\n"
        f"{required_access}\n\n"
        "## Next step\n\n"
        f"{next_step}\n\n"
        "## Test evidence\n\n"
        "No testcase was submitted to Browser UI or provider API because preflight stopped before the media workflow started. "
        "The required evidence folders are present and intentionally empty; this report does not claim a UI/API pair passed.\n"
    )
    (report / "report.md").write_text(md, encoding="utf-8")
    escaped = html.escape(message)
    html_doc = (
        '<!doctype html><html lang="th"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width,initial-scale=1">'
        '<title>BLOCKED AutoCute Preflight</title>'
        '<style>body{font-family:Segoe UI,Tahoma,sans-serif;max-width:900px;margin:36px auto;padding:0 24px;line-height:1.65;color:#1c2633}'
        '.blocked{color:#8b1e1e;background:#fff0f0;padding:14px;border-left:5px solid #b3261e}code{white-space:pre-wrap}</style>'
        f'</head><body><h1>BLOCKED: AutoCute workflow preflight</h1><p class="blocked"><code>{escaped}</code></p>'
        f'<h2>Required access or configuration</h2><p>{html.escape(required_access)}</p>'
        f'<h2>Next step</h2><p>{html.escape(next_step)}</p>'
        '<p>No UI/API testcase was submitted. See summary.json and test_matrix.json.</p></body></html>\n'
    )
    (report / "report.html").write_text(html_doc, encoding="utf-8")
    (report / "summary.json").write_text(json.dumps(details, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    matrix = {
        "testcases": [],
        "checks": [{"id": "preflight_ready", "verdict": "BLOCKED", "evidence": message}],
        "checks_passed": 0,
        "checks_total": 1,
        "critical_errors": 1,
        "pair_completeness": None,
        "pair_consistency": None,
        "attempt_history": [{"stage": "preflight", "verdict": "BLOCKED", "blocker": message}],
    }
    (report / "test_matrix.json").write_text(json.dumps(matrix, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    (report / "logs" / "preflight_blocked.log").write_text(
        f"status=BLOCKED\nstage=preflight\nblocker={message}\nrequired_access={required_access}\nnext_step={next_step}\n",
        encoding="utf-8",
    )
    return {"report": str(report), **details}


def _record_preflight_block(state: dict, error: WorkflowError, *, persist_checkpoint: bool) -> dict:
    report = _write_preflight_report(Path(state["report"]), state, error)
    report_ref = {"path": report["report"], "blocker": str(error), "created_utc": utc_now()}
    if persist_checkpoint:
        state["status"] = "blocked"
        state["current_stage"] = "preflight"
        state["stages"]["preflight"] = {
            "status": "blocked",
            "blocker": str(error),
            "report": report["report"],
            "checked_utc": utc_now(),
        }
        state["failure"] = {
            "stage": "preflight",
            "code": "PREFLIGHT_BLOCKED",
            "message": str(error),
            "required_access": report["required_access"],
            "next_step": report["next_step"],
            "report": report["report"],
        }
        state["pause"] = None
        state.setdefault("preflight_reports", []).append(report_ref)
        save_state(state)
        append_event(Path(state["work"]), {
            "job_id": state["job_id"],
            "event": "preflight_blocked",
            "report": report["report"],
        })
    return {
        "status": "blocked",
        "job_id": state["job_id"],
        "work": state["work"],
        "report": report["report"],
        "failure": report,
        "resume_action": "แก้ blocker แล้วเรียก resume --work ด้วยพาธเดิม" if persist_checkpoint else "แก้ blocker แล้วเรียก start ด้วย input เดิมอีกครั้ง",
    }


def _seed_from_plan(work: Path, settings: dict) -> None:
    plan_path = work / "plan_3s.json"
    if not plan_path.is_file():
        return
    plan = read_json(plan_path)
    if int(plan.get("seed", -1)) != int(settings["seed"]):
        raise WorkflowError("seed ใน plan_3s.json ไม่ตรง checkpoint; ปฏิเสธการเปลี่ยนลำดับภาพ")
    if int(plan.get("shot_frames", -1)) != int(settings["shot_seconds"]) * FPS or int(
        plan.get("clip_frames", -1)
    ) != int(settings["clip_seconds"]) * FPS:
        raise WorkflowError("ความยาวช็อต/คลิปไม่ตรง checkpoint; ใช้ work directory เดิมกับค่าที่บันทึก")


def _validate_saved_sources(state: dict) -> dict:
    current = source_inventory(Path(state["source"]["path"]))
    if current["fingerprint"] != state["source"]["fingerprint"] or current["files"] != state["source"]["files"]:
        raise WorkflowError(
            "ต้นฉบับเปลี่ยนจากตอนเริ่มงาน; หยุดเพื่อไม่ให้ช่วง/ภาพ/เสียงคนละรุ่นปนกัน "
            "เก็บ work เดิมไว้ แล้วเริ่ม run ใหม่จากโฟลเดอร์ต้นฉบับที่ถูกต้อง"
        )
    return current


def _attempt_for_clip(state: dict, clip: int) -> str:
    prefix = state["settings"]["pair_prefix"]
    base = state["settings"]["attempt"]
    saved = state.get("voice", {}).get("clips", {}).get(str(clip), {})
    previous = saved.get("attempt") or base
    pair_id = f"{prefix}-{clip:03d}-{previous}"
    report = Path(state["report"])
    work = Path(state["work"])
    used = any(
        (root / f"{pair_id}__binding.json").exists()
        for root in (report / "pairs", work / "pairs")
    ) or (report / "api" / pair_id).exists() or (work / "api" / pair_id).exists()
    if not used:
        return previous
    binding = report / "pairs" / f"{pair_id}__binding.json"
    proof = work / "verify" / f"clip_{clip:03d}.json"
    if proof.is_file() and binding.is_file():
        try:
            if read_json(binding).get("pair_verdict") == "PASS":
                return previous
        except (OSError, json.JSONDecodeError):
            pass
    match = re.fullmatch(r"([A-Z_]*?)(\d+)", previous)
    if match:
        stem, number = match.groups()
        candidate = f"{stem}{int(number) + 1}"
    else:
        candidate = f"{previous}_R1"
    serial = 1
    while True:
        candidate_id = f"{prefix}-{clip:03d}-{candidate}"
        if not (
            (report / "pairs" / f"{candidate_id}__binding.json").exists()
            or (report / "api" / candidate_id).exists()
            or (work / "api" / candidate_id).exists()
        ):
            return candidate
        serial += 1
        candidate = f"{stem}{int(number) + serial}" if match else f"{previous}_R{serial}"


def _complete_voice(state: dict, row: dict, attempt: str) -> dict | None:
    work, report = Path(state["work"]), Path(state["report"])
    clip = int(row["clip"])
    saved = state.setdefault("voice", {}).setdefault("clips", {}).get(str(clip), {})
    receipt = _voice_receipt(
        work,
        report,
        row,
        state["settings"]["provider"],
        saved.get("script_sha256") if saved.get("status") == "complete" else None,
    )
    if not receipt:
        return None
    script_path = work / "scripts" / f"clip_{clip:03d}.json"
    cover_path = work / "covers" / f"clip_{clip:03d}.png"
    script_hash = sha256_file(script_path)
    cover_hash = sha256_file(cover_path)
    if saved:
        if saved.get("script_sha256") and saved["script_sha256"] != script_hash:
            raise WorkflowError(f"clip_{clip:03d} บทปัจจุบันต่างจาก checkpoint ที่ใช้เลือกเสียง")
        if saved.get("cover_sha256") and saved["cover_sha256"] != cover_hash:
            raise WorkflowError(f"clip_{clip:03d} ปกเปลี่ยนหลังเลือกเสียง; ตรวจงานเดิมก่อนทำต่อ")
        if saved.get("pair_id") and saved["pair_id"] != receipt["pair_id"]:
            raise WorkflowError(f"clip_{clip:03d} pair_id ใน checkpoint กับใบเสียงไม่ตรง")
    saved.update(
        status="complete",
        attempt=receipt["pair_id"].rsplit("-", 1)[-1],
        pair_id=receipt["pair_id"],
        script_sha256=script_hash,
        picture_sha256=receipt["picture_sha256"],
        cover_sha256=cover_hash,
        mp4_sha256=receipt["sha256"],
        provider=receipt["provider"],
        model=receipt.get("model"),
    )
    return receipt


def _call_args_base(state: dict) -> list[str]:
    return ["--work", state["work"], "--report", state["report"]]


def _resume_locked(state: dict) -> dict:
    work, report = Path(state["work"]), Path(state["report"])
    if state.get("status") == "running" and state.get("current_stage"):
        stage = state["current_stage"]
        last_active = next(
            (
                item
                for item in reversed(state.get("attempts", []))
                if item.get("status") == "running" and item.get("stage") in (stage, "prepare" if stage == "picture" else stage)
            ),
            None,
        )
        if last_active and _pid_is_running(last_active.get("pid")):
            raise WorkflowError(
                f"ยังมี subprocess ขั้น {stage} ทำงานอยู่ (PID {last_active['pid']}); "
                "รอให้จบก่อนแล้วเรียก resume ใหม่ เพื่อไม่ให้เขียนทับพร้อมกัน"
            )
        state["stages"].setdefault(stage, {})["status"] = "interrupted_recovered"
        state.setdefault("attempts", []).append(
            {"stage": stage, "status": "recovered_after_process_exit", "observed_utc": utc_now()}
        )
        append_event(work, {"job_id": state["job_id"], "event": "recovered_stale_running_checkpoint", "stage": stage})
        state["status"] = "interrupted"
        save_state(state)
    state["status"] = "running"
    state["failure"] = None
    state["pause"] = None
    save_state(state)
    settings = state["settings"]
    try:
        inventory = _validate_saved_sources(state)
        check = preflight(
            work=work,
            report=report,
            source=Path(inventory["path"]),
            provider=settings["provider"],
            omni_python=Path(settings["omni_python"]) if settings.get("omni_python") else None,
            inventory=inventory,
        )
    except WorkflowError as error:
        return _record_preflight_block(state, error, persist_checkpoint=True)
    state["stages"]["preflight"] = {"status": "complete", "checked_utc": utc_now(), "evidence": check}
    save_state(state)
    _seed_from_plan(work, settings)

    if not re.fullmatch(r"[A-Z0-9_]{2,64}", settings.get("pair_prefix", "")):
        if any(item.get("status") == "complete" for item in state.get("voice", {}).get("clips", {}).values()):
            raise WorkflowError("pair-prefix ใน checkpoint ไม่รองรับ แต่มีเสียงที่เลือกแล้ว; ห้ามเปลี่ยน ID ย้อนหลัง")
        previous = settings.get("pair_prefix", "")
        settings["pair_prefix"] = default_pair_prefix(state["job_id"])
        save_state(state)
        append_event(work, {"job_id": state["job_id"], "event": "pair_prefix_normalized", "previous": previous, "current": settings["pair_prefix"]})

    if not _picture_ready(work, report):
        state["current_stage"] = "picture"
        args = [
            "--input", state["source"]["path"],
            *_call_args_base(state),
            "--shot-seconds", str(settings["shot_seconds"]),
            "--clip-seconds", str(settings["clip_seconds"]),
            "--seed", str(settings["seed"]),
        ]
        _stage_call(state, "prepare", args)
        if not _picture_ready(work, report):
            _fail(state, "picture", "PICTURE_GATE_INCOMPLETE", "prepare จบแต่ไม่มี picture_gate PASS ครบ; ดู report/evidence/picture_gate.json และ logs/workflow")
        plan = read_json(work / "plan_3s.json")
        source_rows = {row["path"]: row["sha256"] for row in inventory["files"]}
        plan_rows = {str(row["path"]): row["sha256"] for row in plan["sources"].values()}
        if source_rows != plan_rows:
            _fail(state, "picture", "PLAN_SOURCE_MISMATCH", "SHA ใน plan ไม่ตรงกับ snapshot ต้นทางของ workflow")
        state["stages"]["picture"] = {"status": "complete", "clips": len(_picture_rows(work)), "plan_sha256": sha256_file(work / "plan_3s.json"), "picture_manifest_sha256": sha256_file(work / "picture_manifest.json")}
        save_state(state)

    rows = _picture_rows(work)
    (work / "scripts").mkdir(parents=True, exist_ok=True)
    missing_scripts = [issue for row in rows if (issue := _script_issue(work, row))]
    if missing_scripts:
        return _pause(state, "editorial", "WAITING_FOR_SCRIPTS", "ภาพถูกล็อกแล้ว; เติมบทไทย/อังกฤษที่พูดขายสินค้า ไม่อ่านภาพ และผูก picture_sha256 ก่อนพากย์", missing_scripts)
    try:
        _validate_provider_scripts(work, rows, settings["provider"])
    except WorkflowError as error:
        return _pause(state, "editorial", "SCRIPT_REVIEW_REQUIRED", str(error), [])
    state["stages"]["editorial"] = {"status": "complete", "script_count": len(rows), "scripts_sha256": canonical_hash({str(r["clip"]): sha256_file(work / "scripts" / f"clip_{int(r['clip']):03d}.json") for r in rows})}
    save_state(state)

    brief_path = work / "cover_requests" / "badge_briefs.json"
    if not brief_path.is_file():
        _stage_call(state, "briefs", _call_args_base(state))
    brief_issues = _brief_issues(work, rows)
    if brief_issues:
        return _pause(state, "covers", "COVER_BRIEF_REVIEW_REQUIRED", "prompt ปกไม่ตรงกับบท/ภาพปัจจุบัน; เก็บ prompt เดิมไว้ ตรวจและแก้ manifest ก่อนเจนต่อ", brief_issues)

    missing_art = [str(work / "generated_art" / f"clip_{int(row['clip']):03d}.png") for row in rows if not (work / "generated_art" / f"clip_{int(row['clip']):03d}.png").is_file() and not (work / "covers" / f"clip_{int(row['clip']):03d}.json").is_file()]
    if missing_art:
        return _pause(state, "covers", "WAITING_FOR_COVER_ART", "วาง PNG ปกเจนใหม่ตาม cover_requests/badge_briefs.json แล้วเรียก resume; โปรแกรมไม่ใช้ปกเก่าหรือเจนแทนเอง", missing_art)

    unregistered = []
    for row in rows:
        clip = int(row["clip"])
        if not (work / "covers" / f"clip_{clip:03d}.json").is_file() or not (work / "covers" / f"clip_{clip:03d}.png").is_file():
            unregistered.append(clip)
    if unregistered:
        reused_art = _cross_run_cover_reuse(work, unregistered)
        if reused_art:
            _fail(state, "covers", "COVER_REUSED_ACROSS_RUNS", "ปกที่ยังไม่ลงทะเบียนซ้ำกับงานก่อนหน้า; เจน PNG ใหม่สำหรับคลิปนี้", reused_art)
        pngs = [sha256_file(work / "generated_art" / f"clip_{clip:03d}.png") for clip in unregistered]
        if len(set(pngs)) != len(pngs):
            _fail(state, "covers", "DUPLICATE_COVER_ART", "มี PNG ปก hash ซ้ำระหว่างคลิป; เจนปกให้ต่างกันก่อน register")
        args = [*_call_args_base(state), "--clips", *map(str, unregistered)]
        _stage_call(state, "covers", args)
    cover_issues = _cover_registration_issues(work, rows)
    if cover_issues:
        return _pause(state, "covers", "COVER_REGISTRATION_INCOMPLETE", "ปกยังไม่ผ่านการผูกกับภาพ/แฮช; ตรวจไฟล์ที่ระบุโดยไม่ลบหลักฐานเดิม", cover_issues)
    state["stages"]["covers"] = {"status": "complete", "count": len(rows), "briefs_sha256": sha256_file(brief_path)}
    save_state(state)

    settings = state["settings"]
    completed = []
    pending_groups: dict[str, list[int]] = {}
    for row in rows:
        clip = int(row["clip"])
        prior = state.get("voice", {}).get("clips", {}).get(str(clip), {})
        receipt = _complete_voice(state, row, prior.get("attempt", settings["attempt"]))
        if receipt:
            completed.append(clip)
            continue
        attempt = _attempt_for_clip(state, clip)
        script_hash = sha256_file(work / "scripts" / f"clip_{clip:03d}.json")
        cover_hash = sha256_file(work / "covers" / f"clip_{clip:03d}.png")
        pair_id = f"{settings['pair_prefix']}-{clip:03d}-{attempt}"
        state.setdefault("voice", {}).setdefault("clips", {})[str(clip)] = {
            "status": "running",
            "attempt": attempt,
            "pair_id": pair_id,
            "script_sha256": script_hash,
            "picture_sha256": row["picture_sha256"],
            "cover_sha256": cover_hash,
            "provider": settings["provider"],
        }
        state["voice"]["history"].append({"clip": clip, "pair_id": pair_id, "attempt": attempt, "status": "scheduled", "utc": utc_now()})
        pending_groups.setdefault(attempt, []).append(clip)
    save_state(state)

    for attempt, clips in pending_groups.items():
        args = [*_call_args_base(state), "--provider", settings["provider"], "--attempt", attempt, "--pair-prefix", settings["pair_prefix"], "--clips", *map(str, clips)]
        _stage_call(state, "voice", args)
        for row in rows:
            clip = int(row["clip"])
            if clip not in clips:
                continue
            receipt = _complete_voice(state, row, attempt)
            if not receipt:
                _fail(state, "voice", "VOICE_RECEIPT_MISSING", f"clip_{clip:03d}: คำสั่ง voice จบแต่ receipt หรือคู่ UI/API ไม่ครบ; ตรวจ evidence ก่อนเรียก resume ซ้ำ")
            completed.append(clip)
            state["voice"]["history"].append({"clip": clip, "pair_id": receipt["pair_id"], "attempt": attempt, "status": "complete", "utc": utc_now()})
            save_state(state)
    if len(set(completed)) != len(rows):
        _fail(state, "voice", "VOICE_SET_INCOMPLETE", f"เสียงผ่าน {len(set(completed))}/{len(rows)} คลิป; เก็บผลเดิมไว้")
    state["stages"]["voice"] = {"status": "complete", "clips": len(rows), "pair_ids": [state["voice"]["clips"][str(int(row['clip']))]["pair_id"] for row in rows]}
    save_state(state)

    if not _report_is_pass(report, len(rows)):
        args = [*_call_args_base(state), "--clips", *[str(int(row["clip"])) for row in rows]]
        _stage_call(state, "report", args)
    if not _report_is_pass(report, len(rows)):
        _fail(state, "report", "REPORT_GATE_FAILED", "รายงาน/คู่ UI+API/playback ยังไม่ผ่านครบ; เปิด summary.json และ test_matrix.json")
    state["stages"]["report"] = {"status": "complete", "summary_sha256": sha256_file(report / "summary.json"), "test_matrix_sha256": sha256_file(report / "test_matrix.json")}
    save_state(state)

    export = _export_is_valid(work, len(rows))
    if not export:
        _stage_call(state, "export", _call_args_base(state))
        export = _export_is_valid(work, len(rows))
    if not export:
        _fail(state, "export", "EXPORT_GATE_FAILED", "ZIP/delivery_manifest ไม่ผ่าน CRC หรือ hash; final เดิมยังเก็บไว้")
    state["stages"]["export"] = {"status": "complete", **export, "completed_utc": utc_now()}
    state["status"] = "complete"
    state["current_stage"] = None
    state["pause"] = None
    state["failure"] = None
    save_state(state)
    append_event(work, {"job_id": state["job_id"], "event": "workflow_complete", "zip_sha256": export["sha256"], "clips": len(rows)})
    return inspect_job(work, state)


def _build_job(args) -> tuple[dict, Path, Path, Path]:
    source = Path(args.input).expanduser().resolve(strict=True)
    inventory = source_inventory(source)
    job_id = default_job_id(inventory, args.shot_seconds, args.clip_seconds)
    if args.new_run:
        job_id += "_" + datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ") + "_" + secrets.token_hex(3)
    default_work, default_report = default_paths(job_id)
    work = Path(args.work).expanduser().resolve() if args.work else default_work.resolve()
    report = Path(args.report).expanduser().resolve() if args.report else (ROOT / "docs" / "reports" / work.name).resolve()
    source, work, report = validate_paths(source, work, report)
    if args.shot_seconds <= 0 or args.clip_seconds <= 0 or args.clip_seconds % args.shot_seconds:
        raise WorkflowError("clip-seconds ต้องเป็นจำนวนบวกที่หารด้วย shot-seconds ลงตัว")
    if args.seed is not None and args.seed < 0:
        raise WorkflowError("seed ต้องเป็นจำนวนเต็มไม่ติดลบ")
    if not re.fullmatch(r"[A-Z0-9_]{1,24}", args.attempt):
        raise WorkflowError("attempt ต้องเป็นตัวพิมพ์ใหญ่ A-Z, 0-9 หรือ _ ไม่เกิน 24 ตัว")
    pair_prefix = args.pair_prefix or default_pair_prefix(job_id)
    if not re.fullmatch(r"[A-Z0-9_]{2,64}", pair_prefix):
        raise WorkflowError("pair-prefix ต้องเป็นตัวพิมพ์ใหญ่ A-Z, 0-9 หรือ _ จำนวน 2–64 ตัว")
    settings = {
        "shot_seconds": args.shot_seconds,
        "clip_seconds": args.clip_seconds,
        "seed": args.seed if args.seed is not None else secrets.randbits(63),
        "provider": args.provider,
        "attempt": args.attempt,
        "pair_prefix": pair_prefix,
        "omni_python": str(Path(args.omni_python).expanduser().resolve()) if args.omni_python else None,
    }
    state = _new_state(job_id, inventory, work, report, settings["shot_seconds"], settings["clip_seconds"], settings["seed"], settings["provider"], settings["attempt"], settings["pair_prefix"], Path(settings["omni_python"]) if settings["omni_python"] else None)
    return state, source, work, report


def start(args) -> dict:
    state, source, work, report = _build_job(args)
    # Fail on missing tools/model before creating a partial work tree.
    try:
        check = preflight(
            source,
            work,
            report,
            state["settings"]["provider"],
            Path(state["settings"]["omni_python"]) if state["settings"].get("omni_python") else None,
            inventory=state["source"],
        )
    except WorkflowError as error:
        # If this is the same checkpoint, preserve it as blocked. For a new
        # run, the isolated blocker report allows a clean retry after setup.
        if (work / STATE_NAME).is_file():
            with job_lock(work):
                existing = _load_state(work)
                compatible = (
                    existing.get("source", {}).get("path") == state["source"]["path"]
                    and existing.get("source", {}).get("fingerprint") == state["source"]["fingerprint"]
                    and existing.get("report") == str(report)
                    and existing.get("settings", {}).get("shot_seconds") == state["settings"]["shot_seconds"]
                    and existing.get("settings", {}).get("clip_seconds") == state["settings"]["clip_seconds"]
                    and existing.get("settings", {}).get("provider") == state["settings"]["provider"]
                )
                if compatible:
                    return _record_preflight_block(existing, error, persist_checkpoint=True)
        return _record_preflight_block(state, error, persist_checkpoint=False)
    state["stages"]["preflight"] = {"status": "complete", "checked_utc": utc_now(), "evidence": check}
    with job_lock(work):
        state_path = work / STATE_NAME
        if state_path.exists():
            existing = _load_state(work)
            if existing.get("source", {}).get("fingerprint") != state["source"]["fingerprint"] or existing.get("source", {}).get("path") != state["source"]["path"]:
                raise WorkflowError("work directory ถูกผูกกับต้นฉบับอื่น; ไม่เขียนทับ ใช้ --new-run หรือเลือก work ใหม่")
            if existing.get("settings", {}).get("shot_seconds") != state["settings"]["shot_seconds"] or existing.get("settings", {}).get("clip_seconds") != state["settings"]["clip_seconds"]:
                raise WorkflowError("ความยาวช็อต/คลิปไม่ตรง checkpoint; resume งานเดิมด้วยค่าที่บันทึกไว้")
            if existing.get("work") != str(work) or existing.get("report") != str(report):
                raise WorkflowError("work/report ไม่ตรง checkpoint; ใช้พาธที่บันทึกไว้หรือเริ่ม --new-run แยก")
            if args.provider and existing["settings"].get("provider") != args.provider:
                raise WorkflowError("provider ไม่ตรงกับงานเดิม; แยก work ใหม่และตรวจรายการเสียงก่อนเปลี่ยน provider")
            if args.pair_prefix and existing["settings"].get("pair_prefix") != args.pair_prefix:
                raise WorkflowError("pair-prefix ไม่ตรง checkpoint; resume งานเดิมหรือเลือก work ใหม่")
            state = existing
        else:
            if not _empty_or_missing(work) or not _empty_or_missing(report):
                raise WorkflowError("work/report มีไฟล์อยู่แล้วแต่ไม่มี workflow_state; ไม่เขียนทับ ใช้ adopt กับงาน legacy หรือเลือกโฟลเดอร์ใหม่")
            work.mkdir(parents=True, exist_ok=True)
            report.mkdir(parents=True, exist_ok=True)
            state["stages"]["preflight"] = {"status": "complete", "checked_utc": utc_now(), "evidence": check}
            save_state(state)
            append_event(work, {"job_id": state["job_id"], "event": "workflow_initialized", "source_fingerprint": state["source"]["fingerprint"]})
        return _resume_locked(state)


def _resolve_work(args) -> Path:
    if args.work:
        return Path(args.work).expanduser().resolve(strict=True)
    if not args.input:
        raise WorkflowError("ระบุ --work หรือ --input")
    source = Path(args.input).expanduser().resolve(strict=True)
    inventory = source_inventory(source)
    shot = getattr(args, "shot_seconds", 3)
    clip = getattr(args, "clip_seconds", 15)
    job_id = default_job_id(inventory, shot, clip)
    candidate = ROOT / "output" / f"autocute_{job_id}"
    if candidate.is_dir() and (candidate / STATE_NAME).is_file():
        return candidate.resolve()
    # Repeated timing settings may have produced more than one run for this exact source.
    matches = []
    for path in (ROOT / "output").glob(f"autocute_{_slug(source.name)}_*" ):
        state_path = path / STATE_NAME
        if not state_path.is_file():
            continue
        try:
            state = read_json(state_path)
            if state.get("source", {}).get("path") == str(source) and state.get("source", {}).get("fingerprint") == inventory["fingerprint"]:
                matches.append(path.resolve())
        except (OSError, json.JSONDecodeError):
            continue
    if len(matches) == 1:
        return matches[0]
    if len(matches) > 1:
        raise WorkflowError("พบหลาย run ของ input นี้; ระบุ --work จากผล start เพื่อเลือกให้ชัดเจน")
    raise WorkflowError("ไม่พบ run ที่มี checkpoint สำหรับ input นี้; ใช้ start เพื่อสร้างงาน หรือ --work ที่ถูกต้อง")


def resume(args) -> dict:
    work = _resolve_work(args)
    with job_lock(work):
        state = _load_state(work)
        if args.input:
            requested = Path(args.input).expanduser().resolve(strict=True)
            if str(requested) != state.get("source", {}).get("path"):
                raise WorkflowError("--input ไม่ตรง source ที่ผูกอยู่กับ checkpoint")
        if args.provider and args.provider != state["settings"]["provider"]:
            if any(item.get("status") == "complete" for item in state.get("voice", {}).get("clips", {}).values()):
                raise WorkflowError("มีเสียงที่เลือกแล้ว; provider เปลี่ยนไม่ได้ใน run เดิม")
            state["settings"]["provider"] = args.provider
        if args.omni_python:
            if any(item.get("status") == "complete" for item in state.get("voice", {}).get("clips", {}).values()):
                raise WorkflowError("มีเสียงที่เลือกแล้ว; OmniVoice Python เปลี่ยนไม่ได้ใน run เดิม")
            state["settings"]["omni_python"] = str(Path(args.omni_python).expanduser().resolve(strict=True))
        if args.attempt:
            if not re.fullmatch(r"[A-Z0-9_]{1,24}", args.attempt):
                raise WorkflowError("attempt ต้องเป็นตัวพิมพ์ใหญ่ A-Z, 0-9 หรือ _ ไม่เกิน 24 ตัว")
            state["settings"]["attempt"] = args.attempt
        if args.pair_prefix:
            if not re.fullmatch(r"[A-Z0-9_]{2,64}", args.pair_prefix):
                raise WorkflowError("pair-prefix ต้องเป็นตัวพิมพ์ใหญ่ A-Z, 0-9 หรือ _ จำนวน 2–64 ตัว")
            if any(item.get("status") == "complete" for item in state.get("voice", {}).get("clips", {}).values()):
                raise WorkflowError("มีเสียงที่เลือกแล้ว; pair-prefix เปลี่ยนไม่ได้ใน run เดิม")
            state["settings"]["pair_prefix"] = args.pair_prefix
        return _resume_locked(state)


def status(args) -> dict:
    work = _resolve_work(args)
    return inspect_job(work)


def adopt(args) -> dict:
    work = Path(args.work).expanduser().resolve(strict=True)
    plan_path = work / "plan_3s.json"
    if not plan_path.is_file():
        raise WorkflowError(f"งานเก่าไม่มี plan_3s.json; ไม่เดาสถานะหรือสร้าง state: {work}")
    if (work / STATE_NAME).exists():
        raise WorkflowError(f"มี checkpoint แล้ว; ใช้ resume แทน adopt: {work / STATE_NAME}")
    plan = read_json(plan_path)
    source = Path(args.input or plan["source_dir"]).expanduser().resolve(strict=True)
    inventory = source_inventory(source)
    expected = {str(Path(row["path"]).resolve()): row["sha256"] for row in plan["sources"].values()}
    actual = {row["path"]: row["sha256"] for row in inventory["files"]}
    if str(source) != str(Path(plan["source_dir"]).resolve()) or expected != actual:
        raise WorkflowError("งานเก่าผูกกับต้นฉบับคนละชุด; adopt ถูกปฏิเสธและไม่มีไฟล์ถูกเขียน")
    shot = int(plan["shot_frames"]) // FPS
    clip = int(plan["clip_frames"]) // FPS
    report = Path(args.report).expanduser().resolve() if args.report else (ROOT / "docs" / "reports" / work.name).resolve()
    source, work, report = validate_paths(source, work, report)
    if not _empty_or_missing(report) and not (report / "evidence" / "original_inputs.json").exists():
        raise WorkflowError("report directory มีไฟล์แต่ไม่มี input manifest; ระบุ --report ที่ถูกต้องโดยไม่ลบทิ้ง")
    job_id = work.name.removeprefix("autocute_")
    if not re.fullmatch(r"[A-Z0-9_]{1,24}", args.attempt):
        raise WorkflowError("attempt ต้องเป็นตัวพิมพ์ใหญ่ A-Z, 0-9 หรือ _ ไม่เกิน 24 ตัว")
    pair_prefix = args.pair_prefix or default_pair_prefix(job_id)
    if not re.fullmatch(r"[A-Z0-9_]{2,64}", pair_prefix):
        raise WorkflowError("pair-prefix ต้องเป็นตัวพิมพ์ใหญ่ A-Z, 0-9 หรือ _ จำนวน 2–64 ตัว")
    state = _new_state(job_id, inventory, work, report, shot, clip, int(plan["seed"]), args.provider, args.attempt, pair_prefix, Path(args.omni_python) if args.omni_python else None)
    state["adopted_from_legacy"] = True
    state["status"] = "adopted"
    state["stages"]["picture"] = {"status": "complete" if _picture_ready(work, report) else "pending", "plan_sha256": sha256_file(plan_path)}
    with job_lock(work):
        atomic_json(work / STATE_NAME, state)
        append_event(work, {"job_id": job_id, "event": "legacy_work_adopted", "source_fingerprint": inventory["fingerprint"]})
    return inspect_job(work, state)


def parser() -> argparse.ArgumentParser:
    root = argparse.ArgumentParser(description=__doc__)
    sub = root.add_subparsers(dest="command", required=True)
    p_start = sub.add_parser("start", help="ตรวจต้นฉบับและเริ่มหรือกลับไป run ที่ผูกกับ source hash")
    p_start.add_argument("--input", required=True, type=Path)
    p_start.add_argument("--work", type=Path)
    p_start.add_argument("--report", type=Path)
    p_start.add_argument("--shot-seconds", type=int, default=3)
    p_start.add_argument("--clip-seconds", type=int, default=15)
    p_start.add_argument("--seed", type=int)
    p_start.add_argument("--provider", choices=("omnivoice", "google"), default="omnivoice")
    p_start.add_argument("--attempt", default="L1")
    p_start.add_argument("--pair-prefix")
    p_start.add_argument("--omni-python", type=Path)
    p_start.add_argument("--new-run", action="store_true", help="สร้าง work ใหม่แบบไม่ทับงานเดิม")

    p_resume = sub.add_parser("resume", help="ตรวจ checkpoint และรันเฉพาะ stage/clip ที่ยังไม่ผ่าน")
    p_resume.add_argument("--work", type=Path)
    p_resume.add_argument("--input", type=Path)
    p_resume.add_argument("--shot-seconds", type=int, default=3)
    p_resume.add_argument("--clip-seconds", type=int, default=15)
    p_resume.add_argument("--provider", choices=("omnivoice", "google"))
    p_resume.add_argument("--attempt")
    p_resume.add_argument("--omni-python", type=Path)
    p_resume.add_argument("--pair-prefix")

    p_status = sub.add_parser("status", help="อ่าน checkpoint และแสดง next action แบบไม่แก้ไฟล์")
    p_status.add_argument("--work", type=Path)
    p_status.add_argument("--input", type=Path)
    p_status.add_argument("--shot-seconds", type=int, default=3)
    p_status.add_argument("--clip-seconds", type=int, default=15)
    p_status.add_argument("--json", action="store_true")

    p_adopt = sub.add_parser("adopt", help="ผูก state ให้ work รุ่นเก่าหลังตรวจ plan/source hashes")
    p_adopt.add_argument("--work", required=True, type=Path)
    p_adopt.add_argument("--input", type=Path)
    p_adopt.add_argument("--report", type=Path)
    p_adopt.add_argument("--provider", choices=("omnivoice", "google"), default="omnivoice")
    p_adopt.add_argument("--attempt", default="L1")
    p_adopt.add_argument("--pair-prefix")
    p_adopt.add_argument("--omni-python", type=Path)
    return root


def main(argv=None) -> int:
    # Windows PowerShell/cmd may default to cp1252; help and status are Thai.
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    args = parser().parse_args(argv)
    try:
        if args.command == "start":
            result = start(args)
        elif args.command == "resume":
            result = resume(args)
        elif args.command == "status":
            result = status(args)
        else:
            result = adopt(args)
        print(json.dumps(result, ensure_ascii=False, indent=2))
        if result.get("status") == "waiting_for_user":
            return 2
        return 1 if result.get("status") in {"blocked", "BLOCKED", "failed", "FAIL"} else 0
    except (WorkflowError, OSError, ValueError, KeyError, json.JSONDecodeError) as error:
        print(json.dumps({"status": "BLOCKED", "error": str(error)}, ensure_ascii=False, indent=2), file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print("หยุดตามผู้ใช้; checkpoint และไฟล์เดิมถูกเก็บไว้ ให้เรียก resume หลังตรวจ process เดิม", file=sys.stderr)
        return 130


if __name__ == "__main__":
    raise SystemExit(main())
