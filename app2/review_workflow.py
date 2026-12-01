"""Draft review copy from an owned upload and keep its source and text binding."""

from __future__ import annotations

import hashlib
import json
import logging
from collections.abc import Callable
from pathlib import Path
import re
import tempfile
from threading import BoundedSemaphore

from . import store
from .media import MediaError
from .settings import job_dir

CACHE = "review-draft.json"
LOGGER = logging.getLogger(__name__)
REVIEW_SLOTS = BoundedSemaphore(2)


def review_available() -> bool:
    from .review_draft import review_draft_available

    return review_draft_available()


def _read_draft(folder: Path, source_sha: str) -> dict | None:
    try:
        data = json.loads((folder / CACHE).read_text(encoding="utf-8"))
        if data["source_sha256"] == source_sha and hashlib.sha256(data["text"].encode()).hexdigest() == data["script_sha256"]:
            return data
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        pass
    return None


def draft_provenance(folder: Path, source_sha: str, script: str) -> dict | None:
    draft = _read_draft(folder, source_sha)
    if draft and draft["text"] == script:
        return _provenance(draft)
    return None


def _provenance(draft: dict) -> dict:
    fields = ("source_sha256", "script_sha256", "generator", "version")
    return {key: draft[key] for key in fields}


def _prepare_review(source: Path, job_id: str, info: dict, *,
                    before_publish: Callable[[], None] | None = None) -> dict:
    from .narration import _cue_groups, validate_script
    from .review_draft import REVIEW_DRAFT_VERSION, ReviewDraftError, draft_review

    if info["duration"] < 6:
        raise MediaError("REVIEW_DURATION", "เลือกรายการที่ยาวตั้งแต่ 6 วินาทีเพื่อสร้างบทรีวิว")
    folder = source.parent
    if (cached := _read_draft(folder, info["sha256"])) and cached.get("version") == REVIEW_DRAFT_VERSION:
        return cached
    if not review_available():
        raise MediaError("REVIEW_OFFLINE", "ระบบอ่านฉลากยังไม่พร้อม กรุณาลองใหม่ภายหลัง", 503)
    if not REVIEW_SLOTS.acquire(timeout=20):
        raise MediaError("REVIEW_BUSY", "ระบบกำลังอ่านคลิปอื่นอยู่ ลองสร้างบทอีกครั้ง", 429)
    try:
        if (cached := _read_draft(folder, info["sha256"])) and cached.get("version") == REVIEW_DRAFT_VERSION:
            return cached
        try:
            result = draft_review(source, duration=info["duration"])
        except ReviewDraftError as error:
            raise MediaError(error.code, str(error), error.status) from None
        except (OSError, RuntimeError):
            if not folder.is_dir():
                raise store.StoreError("JOB_NOT_FOUND", "ไม่พบงานนี้ หรือลิงก์หมดอายุแล้ว", 404) from None
            LOGGER.exception("Review engine failed for job %s", job_id)
            raise MediaError("REVIEW_RUNTIME", "ระบบอ่านคลิปทำงานไม่สำเร็จ ลองสร้างบทอีกครั้ง", 503) from None
        text = validate_script(result.pop("narration_text"))
        _cue_groups(text)
        if len(re.sub(r"\s+", "", text)) > info["duration"] * 10:
            raise MediaError("REVIEW_DURATION", "คลิปสั้นเกินไปสำหรับบทที่อ่านจากฉลากนี้")
        if before_publish:
            before_publish()
        draft = {
            **result, "id": job_id, "text": text, "source_sha256": info["sha256"],
            "script_sha256": hashlib.sha256(text.encode()).hexdigest(),
            "generator": result.get("generator", "local_food_review"),
            "version": result.get("schema_version", 1), "tts_requests": 0,
        }
        with tempfile.NamedTemporaryFile(mode="w", dir=folder, encoding="utf-8", delete=False) as pending:
            path = Path(pending.name)
            try:
                json.dump(draft, pending, ensure_ascii=False)
                pending.close()
                path.replace(folder / CACHE)
            finally:
                path.unlink(missing_ok=True)
        return draft
    finally:
        REVIEW_SLOTS.release()


def create_review(owner: str, job_id: str) -> dict:
    row = store.owned(owner, job_id)
    if row["status"] != "draft":
        raise store.StoreError("JOB_STATE", "สร้างบทรีวิวได้ก่อนเริ่มตัดต่อเท่านั้น", 409)

    def require_draft() -> None:
        if store.owned(owner, job_id)["status"] != "draft":
            raise store.StoreError("JOB_STATE", "รายการนี้เริ่มตัดต่อแล้ว", 409)

    source = job_dir(job_id) / f"input{row['extension']}"
    return _prepare_review(source, job_id, json.loads(row["info"]), before_publish=require_draft)


def prepare_automatic_review(source: Path, job_id: str, info: dict, settings: dict) -> dict:
    if pinned := settings.get("review_draft"):
        draft = _read_draft(source.parent, info["sha256"])
        if draft and draft["text"] == settings.get("narration_text") and _provenance(draft) == pinned:
            return settings
        raise MediaError("REVIEW_PROVENANCE", "ตรวจสอบบทรีวิวที่บันทึกไว้ไม่ได้ กรุณาเริ่มงานใหม่")

    draft = _prepare_review(source, job_id, info)
    return {**settings, "narration_text": draft["text"], "review_title": draft["title"],
            "review_draft": _provenance(draft)}
