"""Persistent jobs and transactional worker transitions."""

from __future__ import annotations

import json
import sqlite3
import time
import uuid
from contextlib import contextmanager
from typing import Any

from .settings import ACTIVE, DB, JOBS, KEEP_SECONDS, MAX_ACTIVE, MAX_TOTAL_ACTIVE


INPUT_ERRORS = {"VISIBLE_QR", "VERIFY_FAILED", "NO_CAPTIONS"}
AUTO_INPUT_ERRORS = {
    "REVIEW_LABEL_UNREADABLE", "REVIEW_PRODUCT_AMBIGUOUS", "REVIEW_CLIP_SHORT", "REVIEW_DURATION",
    "REVIEW_VIDEO_UNREADABLE", "REVIEW_PROVENANCE", "NARRATION_PROVENANCE", "NARRATION_LENGTH",
    "NARRATION_SCRIPT", "NARRATION_CLAIM", "NARRATION_ALIGNMENT", "NARRATION_CACHE_INVALID",
    "SOURCE_MISMATCH", "QR_TRACK",
}


class StoreError(RuntimeError):
    def __init__(self, code: str, message: str, status: int = 409):
        super().__init__(message)
        self.code = code
        self.status = status


@contextmanager
def connection():
    conn = sqlite3.connect(DB, timeout=10)
    conn.row_factory = sqlite3.Row
    try:
        with conn:
            yield conn
    finally:
        conn.close()


def initialize() -> None:
    JOBS.mkdir(parents=True, exist_ok=True)
    with connection() as conn:
        for attempt in range(8):
            try:
                conn.execute("PRAGMA journal_mode=WAL").fetchone()
                break
            except sqlite3.OperationalError as exc:
                if (exc.sqlite_errorcode & 0xff) not in (sqlite3.SQLITE_BUSY, sqlite3.SQLITE_LOCKED) or attempt == 7:
                    raise
                time.sleep(0.05 * (attempt + 1))
        conn.executescript("""
            CREATE TABLE IF NOT EXISTS job (
              id TEXT PRIMARY KEY, owner TEXT NOT NULL, name TEXT NOT NULL, extension TEXT NOT NULL,
              status TEXT NOT NULL, created REAL NOT NULL, updated REAL NOT NULL, expires REAL NOT NULL,
              info TEXT, settings TEXT, receipt TEXT, error TEXT, error_code TEXT, attempts INTEGER NOT NULL DEFAULT 0,
              upload_id TEXT
            );
            CREATE INDEX IF NOT EXISTS job_owner ON job(owner, created DESC);
            CREATE INDEX IF NOT EXISTS job_queue ON job(status, updated);
        """)
        conn.execute("BEGIN IMMEDIATE")
        if not any(column["name"] == "upload_id" for column in conn.execute("PRAGMA table_info(job)")):
            conn.execute("ALTER TABLE job ADD COLUMN upload_id TEXT")
        conn.execute("CREATE UNIQUE INDEX IF NOT EXISTS job_upload_id ON job(owner, upload_id) WHERE upload_id IS NOT NULL")


def _associated_upload(conn: sqlite3.Connection, owner: str, upload_id: str, now: float) -> sqlite3.Row | None:
    row = conn.execute("SELECT * FROM job WHERE owner=? AND upload_id=?", (owner, upload_id)).fetchone()
    if row is not None:
        if row["expires"] <= now:
            raise StoreError("UPLOAD_NOT_FOUND", "รายการอัปโหลดหมดอายุ กรุณาเลือกคลิปอีกครั้ง", 404)
        if row["status"] == "uploading":
            raise StoreError("UPLOAD_IN_PROGRESS", "คลิปนี้กำลังอัปโหลด กรุณารอแล้วตรวจสถานะอีกครั้ง", 409)
    return row


def associated_upload(owner: str, upload_id: str) -> sqlite3.Row | None:
    with connection() as conn:
        return _associated_upload(conn, owner, upload_id, time.time())


def reserve(owner: str, name: str, extension: str, *, upload_id: str | None = None) -> tuple[str, sqlite3.Row | None]:
    job_id = uuid.uuid4().hex
    at = time.time()
    active = ",".join("?" for _ in ACTIVE)
    with connection() as conn:
        conn.execute("BEGIN IMMEDIATE")
        if upload_id and (existing := _associated_upload(conn, owner, upload_id, at)) is not None:
            return existing["id"], existing
        owner_count = conn.execute(
            f"SELECT COUNT(*) FROM job WHERE owner=? AND expires>? AND status IN ({active})",
            (owner, at, *ACTIVE),
        ).fetchone()[0]
        pending = conn.execute(
            f"SELECT COUNT(*) FROM job WHERE expires>? AND status IN ({active}) AND status!='draft'",
            (at, *ACTIVE),
        ).fetchone()[0]
        if owner_count >= MAX_ACTIVE or pending >= MAX_TOTAL_ACTIVE:
            raise StoreError("QUEUE_LIMIT", "มีงานค้างอยู่เต็มแล้ว รอให้งานก่อนหน้าเสร็จแล้วลองใหม่", 429)
        conn.execute(
            "INSERT INTO job(id,owner,name,extension,status,created,updated,expires,upload_id) VALUES(?,?,?,?,?,?,?,?,?)",
            (job_id, owner, name, extension, "uploading", at, at, at + 1200, upload_id),
        )
    return job_id, None


def upload_ready(job_id: str, info: dict[str, Any], *, settings: dict[str, Any] | None = None) -> sqlite3.Row:
    now = time.time()
    status = "queued" if settings is not None else "draft"
    saved = json.dumps(settings, ensure_ascii=False, sort_keys=True) if settings is not None else None
    with connection() as conn:
        conn.execute("BEGIN IMMEDIATE")
        if settings is not None:
            count = conn.execute("SELECT COUNT(*) FROM job WHERE status IN ('queued','rendering','verifying') "
                                 "AND expires>?", (now,)).fetchone()[0]
            if count >= MAX_TOTAL_ACTIVE:
                raise StoreError("QUEUE_LIMIT", "คิวเต็มชั่วคราว กรุณาลองอัปโหลดอีกครั้ง", 429)
        updated = conn.execute("UPDATE job SET status=?,info=?,settings=?,updated=?,expires=? "
                               "WHERE id=? AND status='uploading'",
                               (status, json.dumps(info), saved, now, now + KEEP_SECONDS, job_id))
        if updated.rowcount != 1:
            raise StoreError("UPLOAD_EXPIRED", "การอัปโหลดหมดเวลา กรุณาอัปโหลดคลิปอีกครั้ง")
        return conn.execute("SELECT * FROM job WHERE id=?", (job_id,)).fetchone()


def abandon_upload(job_id: str) -> None:
    with connection() as conn:
        conn.execute("DELETE FROM job WHERE id=? AND status='uploading'", (job_id,))


def owned(owner: str, job_id: str) -> sqlite3.Row:
    with connection() as conn:
        row = conn.execute("SELECT * FROM job WHERE owner=? AND id=? AND expires>? AND status!='uploading'",
                           (owner, job_id, time.time())).fetchone()
    if row is None:
        raise StoreError("JOB_NOT_FOUND", "ไม่พบงานนี้ หรือลิงก์หมดอายุแล้ว", 404)
    return row


def list_jobs(owner: str) -> list[sqlite3.Row]:
    with connection() as conn:
        return conn.execute("SELECT * FROM job WHERE owner=? AND expires>? AND status!='uploading' "
                            "ORDER BY created DESC LIMIT 30", (owner, time.time())).fetchall()


def ready_auto_voice_jobs(owner: str, source_sha256: str, script_sha256: str, *, shared: bool) -> list[sqlite3.Row]:
    with connection() as conn:
        return conn.execute(
            "SELECT id, settings, receipt, expires FROM job WHERE (owner=? OR ?) AND status='ready' AND expires>? "
            "AND json_extract(info, '$.sha256')=? AND json_extract(settings, '$.workflow')='creative' "
            "AND json_extract(settings, '$.auto_review')=1 AND json_extract(receipt, '$.auto_review')=1 "
            "AND json_extract(receipt, '$.verified')=1 AND json_extract(receipt, '$.source_sha256')=? "
            "AND json_extract(receipt, '$.review_draft.source_sha256')=? "
            "AND json_extract(receipt, '$.review_draft.script_sha256')=? "
            "ORDER BY (owner=?) DESC, created DESC",
            (owner, shared, time.time(), source_sha256, source_sha256, source_sha256, script_sha256, owner),
        ).fetchall()


def retry_needs_changes(row: sqlite3.Row, settings: dict[str, Any]) -> bool:
    code = row["error_code"]
    return code in INPUT_ERRORS or (bool(settings.get("auto_review")) and code in AUTO_INPUT_ERRORS)


def start(owner: str, job_id: str, settings: dict[str, Any], *, retry: bool = False) -> sqlite3.Row:
    saved = json.dumps(settings, ensure_ascii=False, sort_keys=True)
    now = time.time()
    with connection() as conn:
        conn.execute("BEGIN IMMEDIATE")
        row = conn.execute("SELECT * FROM job WHERE owner=? AND id=? AND expires>?",
                           (owner, job_id, now)).fetchone()
        if row is None:
            raise StoreError("JOB_NOT_FOUND", "ไม่พบงานนี้ หรือลิงก์หมดอายุแล้ว", 404)
        if row["status"] in {"queued", "rendering", "verifying", "ready"} and row["settings"] == saved:
            return row
        if row["status"] != ("failed" if retry else "draft"):
            raise StoreError("JOB_STATE", "รายการนี้เริ่มไปแล้ว เปิดสถานะได้ในงานของฉัน")
        if retry and retry_needs_changes(row, settings):
            raise StoreError("CHANGES_REQUIRED", "กรุณาแก้คลิปหรือการตั้งค่าแล้วเริ่มงานใหม่")
        if retry and row["attempts"] >= 3:
            raise StoreError("RETRY_LIMIT", "งานนี้ลองซ้ำครบแล้ว กรุณาตรวจคลิปและเริ่มงานใหม่")
        count = conn.execute("SELECT COUNT(*) FROM job WHERE status IN ('queued','rendering','verifying')").fetchone()[0]
        if count >= MAX_TOTAL_ACTIVE:
            raise StoreError("QUEUE_LIMIT", "คิวเต็มชั่วคราว กรุณาลองอีกครั้ง", 429)
        conn.execute("UPDATE job SET status='queued', settings=?, updated=?, expires=?, error=NULL,error_code=NULL WHERE id=?",
                     (saved, now, now + KEEP_SECONDS, job_id))
        return conn.execute("SELECT * FROM job WHERE id=?", (job_id,)).fetchone()


def next_job() -> sqlite3.Row | None:
    now = time.time()
    with connection() as conn:
        conn.execute("BEGIN IMMEDIATE")
        row = conn.execute("SELECT * FROM job WHERE status='queued' AND expires>? ORDER BY updated LIMIT 1",
                           (now,)).fetchone()
        if row is None:
            return None
        conn.execute("UPDATE job SET status='rendering', updated=?, attempts=attempts+1 WHERE id=?",
                     (now, row["id"]))
        return conn.execute("SELECT * FROM job WHERE id=?", (row["id"],)).fetchone()


def save_render_settings(job_id: str, attempt: int, settings: dict[str, Any]) -> None:
    with connection() as conn:
        saved = json.dumps(settings, ensure_ascii=False, sort_keys=True)
        updated = conn.execute("UPDATE job SET settings=?,updated=? WHERE id=? AND status='rendering' AND attempts=?",
                               (saved, time.time(), job_id, attempt))
        if updated.rowcount != 1:
            raise RuntimeError("Job is no longer in this rendering attempt")


def mark_verifying(job_id: str) -> None:
    with connection() as conn:
        conn.execute("UPDATE job SET status='verifying', updated=? WHERE id=? AND status='rendering'",
                     (time.time(), job_id))


def finish(job_id: str, *, receipt: dict[str, Any] | None = None, error: str | None = None,
           error_code: str | None = None) -> None:
    now = time.time()
    if (receipt is None) == (error is None):
        raise ValueError("Supply a verified receipt or an error")
    if receipt is not None and not receipt.get("verified"):
        raise ValueError("A passing verification receipt is required")
    values = ("failed", None, error) if error else ("ready", json.dumps(receipt), None)
    with connection() as conn:
        cur = conn.execute("UPDATE job SET status=?, receipt=?, error=?, error_code=?, updated=?, expires=? "
                           "WHERE id=? AND status IN ('rendering','verifying')",
                           (*values, error_code, now, now + KEEP_SECONDS, job_id))
        if cur.rowcount != 1:
            raise RuntimeError("Job is no longer active")


def resume_interrupted() -> None:
    with connection() as conn:
        conn.execute("UPDATE job SET status='queued', updated=? WHERE status IN ('rendering','verifying') AND attempts<3",
                     (time.time(),))
        conn.execute("UPDATE job SET status='failed', error=?, updated=? "
                     "WHERE status IN ('rendering','verifying') AND attempts>=3",
                     ("งานหยุดหลายครั้ง กรุณาเปิดงานใหม่", time.time()))


def remove_draft(owner: str, job_id: str) -> bool:
    with connection() as conn:
        return conn.execute("DELETE FROM job WHERE owner=? AND id=? AND status='draft'",
                            (owner, job_id)).rowcount == 1


def expired() -> list[str]:
    with connection() as conn:
        conn.execute("BEGIN IMMEDIATE")
        rows = conn.execute("SELECT id FROM job WHERE expires<? AND status NOT IN ('rendering','verifying')",
                            (time.time(),)).fetchall()
        conn.executemany("DELETE FROM job WHERE id=?", [(row[0],) for row in rows])
    return [row[0] for row in rows]


def counts() -> dict[str, int]:
    with connection() as conn:
        rows = conn.execute("SELECT status, COUNT(*) FROM job WHERE status IN ('queued','rendering','verifying') "
                            "AND expires>? GROUP BY status", (time.time(),)).fetchall()
    count = dict(rows)
    return {"waiting": count.get("queued", 0), "processing": count.get("rendering", 0) + count.get("verifying", 0)}
