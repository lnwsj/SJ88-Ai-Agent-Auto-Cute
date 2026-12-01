"""Same-origin studio API. The worker owns all long-running media processing."""

from __future__ import annotations

import hashlib
import json
import re
import secrets
import shutil
import time
import uuid
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Literal
from urllib.parse import unquote

from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict, Field, field_validator
from starlette.concurrency import run_in_threadpool

from . import store
from .media import MediaError, generate_poster, preview_cover, probe_source
from .review_workflow import create_review, draft_provenance, review_available
from .settings import (
    ASR_MODEL, BUILD, COOKIE_NAME, DATA, FILE_EXTENSIONS, KEEP_SECONDS, MAX_BYTES,
    MAX_SECONDS, MIN_DISK_BYTES, PUBLIC_ORIGIN, STATIC, job_dir,
)


@asynccontextmanager
async def lifespan(_app: FastAPI):
    store.initialize()
    yield


app = FastAPI(title="SJ88 AutoCute Studio", lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
app.mount("/assets", StaticFiles(directory=STATIC), name="assets")


def problem(status: int, code: str, message: str) -> JSONResponse:
    return JSONResponse({"error": code, "detail": message}, status_code=status)


@app.middleware("http")
async def tagged_request(request: Request, call_next):
    request_id = request.headers.get("x-request-id", "")
    if not re.fullmatch(r"[A-Za-z0-9-]{12,64}", request_id):
        request_id = uuid.uuid4().hex
    origin = request.headers.get("origin")
    sites = {str(request.base_url).rstrip("/"), PUBLIC_ORIGIN}
    if request.method in {"POST", "DELETE"} and origin and origin not in sites:
        response = problem(403, "ORIGIN", "เปิดงานจากหน้า AutoCute แล้วลองใหม่")
    else:
        response = await call_next(request)
    response.headers["X-Request-ID"] = request_id
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Referrer-Policy"] = "same-origin"
    response.headers["Content-Security-Policy"] = ("default-src 'self'; img-src 'self' data: blob:; "
        "media-src 'self' blob:; object-src 'none'; base-uri 'self'; frame-ancestors 'none'")
    if request.url.path.startswith("/api/"):
        response.headers["Cache-Control"] = "private, no-store"
    return response


@app.exception_handler(store.StoreError)
def error_handler(_request: Request, exc: store.StoreError):
    return problem(exc.status, exc.code, str(exc))


@app.exception_handler(MediaError)
def media_error_handler(_request: Request, exc: MediaError):
    return problem(exc.status, exc.code, str(exc))


class ClipOptions(BaseModel):
    workflow: Literal["original","creative"] = "original"
    narration_text: str = Field(default="", max_length=600)
    cover: bool = True
    cover_text: str = Field(default="", max_length=66)
    subtitles: bool = True
    edit_mode: Literal["auto","keep","trim"] = "auto"
    caption_language: Literal["auto","th"] = "auto"

    @field_validator("cover_text")
    @classmethod
    def safe_caption(cls, text: str) -> str:
        if any(ch in "{}\\" or (ord(ch) < 32 and ch != "\n") for ch in text):
            raise ValueError("ใช้ข้อความปกภาษาไทยหรืออังกฤษได้ สูงสุด 3 บรรทัด")
        lines = [line.strip() for line in text.splitlines() if line.strip()]
        if len(lines) > 3 or any(len(line) > 22 for line in lines):
            raise ValueError("ข้อความปกได้ 3 บรรทัด บรรทัดละไม่เกิน 22 ตัวอักษร")
        return "\n".join(lines)


class ReviewRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")


def session(request: Request, *, required=True) -> str | None:
    key = request.cookies.get(COOKIE_NAME, "")
    if re.fullmatch(r"[a-zA-Z0-9_-]{43}", key):
        return hashlib.sha256(key.encode()).hexdigest()
    if required:
        raise store.StoreError("SESSION_REQUIRED", "เปิดหน้า AutoCute ใหม่ก่อนเลือกคลิป", 401)
    return None


def present(row) -> dict:
    base = f"/api/jobs/{row['id']}"
    info = json.loads(row["info"] or "{}")
    verified = json.loads(row["receipt"] or "{}")
    settings = json.loads(row["settings"] or "{}")
    stage = row["status"]
    if stage == "rendering" and settings.get("auto_review") and not settings.get("review_draft"):
        stage = "reading_review"
    retryable = row["status"] == "failed" and row["attempts"] < 3 and not store.retry_needs_changes(row, settings)
    return {"id":row["id"],"name":row["name"],"status":row["status"],"created_at":row["created"],
            "expires_at":row["expires"],"input":info,"settings":settings,"stage":stage,"retryable":retryable,
            "upload_id":row["upload_id"],
            "poster_url":f"{base}/poster","error":row["error"],
            "video_url":f"{base}/video" if row["status"]=="ready" and verified.get("verified") else None,
            "download_url":f"{base}/download" if row["status"]=="ready" and verified.get("verified") else None,
            "captions_url":f"{base}/captions" if row["status"]=="ready" and verified.get("subtitle_sha256") else None,
            "verification":verified or None,"attempts":row["attempts"],"error_code":row["error_code"]}


@app.get("/")
def index(request: Request):
    response = FileResponse(STATIC / "index.html", headers={"Cache-Control":"no-store"})
    if not session(request, required=False):
        response.set_cookie(COOKIE_NAME, secrets.token_urlsafe(32), httponly=True,
                            secure=(request.url.scheme=="https"), samesite="lax", max_age=KEEP_SECONDS*2)
    return response


def worker_online() -> bool:
    try:
        return time.time() - (DATA / "worker.heartbeat").stat().st_mtime < 25
    except OSError:
        return False


def subtitles_available() -> bool:
    return bool(ASR_MODEL and (ASR_MODEL / "model.bin").is_file())


@app.get("/api/health")
def health():
    from .narration import narration_available

    online = worker_online()
    review = review_available()
    creative = narration_available()
    return {"app":"sj88-autocute-app2","build":BUILD,"ok":online,"worker":online,
            "features":{"original_audio":True,"subtitles":subtitles_available(),"opening_cover":True,
                        "creative":creative,"review_draft":review,"auto_upload":review and creative},
            "limits":{"upload_mib":MAX_BYTES // (1024**2),"seconds":MAX_SECONDS,
                      "keep_hours":KEEP_SECONDS // 3600}, "queue":store.counts()}


@app.post("/api/uploads", status_code=201)
async def upload(request: Request):
    return await receive_upload(request, session(request))


def normalize_upload_id(value: str) -> str:
    if not re.fullmatch(r"[0-9a-fA-F]{32}|[0-9a-fA-F]{8}(?:-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}", value):
        raise MediaError("INVALID_UPLOAD_ID", "รหัสอัปโหลดใช้ไม่ได้ กรุณาเลือกคลิปอีกครั้ง")
    return uuid.UUID(value).hex


@app.post("/api/uploads/auto", status_code=202)
async def upload_auto(request: Request):
    from .narration import narration_available

    owner = session(request)
    raw = request.headers.get("x-upload-id")
    upload_id = normalize_upload_id(raw) if raw is not None else None
    if upload_id and (existing := store.associated_upload(owner, upload_id)) is not None:
        return present(existing)
    if not worker_online():
        raise store.StoreError("WORKER_OFFLINE", "เครื่องตัดต่อกำลังเริ่มทำงาน กรุณาลองอัปโหลดใหม่", 503)
    if not review_available():
        raise MediaError("REVIEW_OFFLINE", "ระบบอ่านฉลากยังไม่พร้อม กรุณาลองอัปโหลดใหม่ภายหลัง", 503)
    if not narration_available():
        raise MediaError("NARRATION_OFFLINE", "ระบบเสียงพากย์ยังไม่พร้อม กรุณาลองอัปโหลดใหม่ภายหลัง", 503)
    options = ClipOptions(workflow="creative", cover=False).model_dump()
    return await receive_upload(request, owner, settings={**options, "auto_review": True}, upload_id=upload_id)


@app.get("/api/uploads/auto/{upload_id}")
def recover_upload(request: Request, upload_id: str):
    row = store.associated_upload(session(request), normalize_upload_id(upload_id))
    if row is None:
        raise store.StoreError("UPLOAD_NOT_FOUND", "ไม่พบรายการนี้ กรุณาตรวจการอัปโหลดแล้วลองอีกครั้ง", 404)
    return present(row)


async def receive_upload(request: Request, owner: str, *, settings: dict | None = None, upload_id: str | None = None):
    raw = unquote(request.headers.get("x-file-name", ""))
    name = Path(raw.replace("\\", "/")).name[:100]
    ext = Path(name).suffix.lower()
    if not name or ext not in FILE_EXTENSIONS:
        raise MediaError("INVALID_TYPE", "ไฟล์นี้ใช้ไม่ได้ กรุณาเลือกวิดีโอ MP4 หรือ MOV", 415)
    if shutil.disk_usage(DATA).free < MIN_DISK_BYTES:
        raise MediaError("DISK_FULL", "พื้นที่ชั่วคราวเต็ม กรุณาลองใหม่ภายหลัง", 503)
    content_length = request.headers.get("content-length", "")
    if content_length.isdigit() and int(content_length) > MAX_BYTES:
        raise MediaError("FILE_TOO_LARGE", "วิดีโอมีขนาดเกินที่รับได้", 413)
    job_id, existing = store.reserve(owner, name, ext, upload_id=upload_id)
    if existing is not None:
        return present(existing)
    folder = job_dir(job_id)
    source = folder / f"input{ext}"
    digest = hashlib.sha256()
    size = 0
    ready = False
    try:
        folder.mkdir()
        with source.open("xb") as out:
            async for chunk in request.stream():
                size += len(chunk)
                if size > MAX_BYTES:
                    raise MediaError("FILE_TOO_LARGE", "วิดีโอมีขนาดเกินที่รับได้", 413)
                out.write(chunk)
                digest.update(chunk)
        info = await run_in_threadpool(probe_source, source)
        if settings is not None and info["duration"] < 6:
            raise MediaError("REVIEW_DURATION", "เลือกคลิปตั้งแต่ 6 วินาทีเพื่อทำรีวิวพร้อมเสียงพากย์")
        await run_in_threadpool(generate_poster, source, folder / "poster.jpg", info["duration"])
        info.update(size_bytes=size, sha256=digest.hexdigest())
        row = store.upload_ready(job_id, info, settings=settings)
        ready = True
        return present(row)
    finally:
        if not ready:
            store.abandon_upload(job_id)
            shutil.rmtree(folder, ignore_errors=True)


@app.get("/api/jobs")
def jobs(request: Request):
    return {"jobs":[present(row) for row in store.list_jobs(session(request))]}


@app.get("/api/jobs/{job_id}")
def read_job(request: Request, job_id: str):
    return present(store.owned(session(request), job_id))


@app.post("/api/jobs/{job_id}/review-draft")
def review_draft(request: Request, job_id: str, body: ReviewRequest):
    return create_review(session(request), job_id)


@app.post("/api/jobs/{job_id}/preview")
def cover_preview(request: Request, job_id: str, opts: ClipOptions):
    row = store.owned(session(request), job_id)
    text_key = hashlib.sha256(opts.cover_text.encode()).hexdigest()[:16]
    folder = job_dir(job_id)
    path = folder / f"cover-{text_key}.jpg"
    if not opts.cover:
        return {"preview_url":f"/api/jobs/{job_id}/poster"}
    if row["status"] != "draft":
        raise store.StoreError("JOB_STATE", "ดูตัวอย่างปกได้ระหว่างตั้งค่างาน")
    preview_cover(folder / "poster.jpg", path, opts.cover_text)
    return {"preview_url":f"/api/jobs/{job_id}/cover/{text_key}"}


@app.post("/api/jobs/{job_id}/submit", status_code=202)
def submit_job(request: Request, job_id: str, opts: ClipOptions):
    if not worker_online():
        raise store.StoreError("WORKER_OFFLINE", "เครื่องตัดต่อกำลังเริ่มทำงาน กรุณาลองใหม่", 503)
    owner = session(request)
    row = store.owned(owner, job_id)
    if opts.workflow == "creative":
        from .narration import narration_available, validate_script

        duration = json.loads(row["info"] or "{}").get("duration", 0)
        script = validate_script(opts.narration_text)
        if duration < 6:
            raise MediaError("CREATIVE_DURATION", "โหมดตัดต่อพร้อมพากย์รองรับคลิปตั้งแต่ 6 วินาที")
        if len(re.sub(r"\s+", "", script)) > duration * 10:
            raise MediaError("NARRATION_LENGTH", "ย่อบทพากย์ให้เหมาะกับความยาวคลิปก่อนเริ่ม")
        if not narration_available():
            raise MediaError("NARRATION_OFFLINE", "ระบบเสียงพากย์ยังไม่พร้อม กรุณาลองใหม่ภายหลัง", 503)
        opts.narration_text = script
    else:
        if opts.subtitles and not subtitles_available():
            raise store.StoreError("SUBTITLES_OFFLINE", "ระบบซับอัตโนมัติกำลังเตรียมตัว กรุณาลองใหม่หรือปิดซับ", 503)
        opts.narration_text = ""
    data = opts.model_dump()
    if opts.workflow == "original":
        data.pop("workflow")
        data.pop("narration_text")
    else:
        provenance = draft_provenance(job_dir(job_id), json.loads(row["info"])["sha256"], opts.narration_text)
        if provenance:
            data["review_draft"] = provenance
    return present(store.start(owner, job_id, data))


@app.post("/api/jobs/{job_id}/retry", status_code=202)
def retry_job(request: Request, job_id: str):
    owner = session(request)
    row = store.owned(owner, job_id)
    if not worker_online():
        raise store.StoreError("WORKER_OFFLINE", "เครื่องตัดต่อกำลังเริ่มทำงาน กรุณาลองใหม่", 503)
    return present(store.start(owner, job_id, json.loads(row["settings"]), retry=True))


@app.delete("/api/jobs/{job_id}", status_code=204)
def delete_draft(request: Request, job_id: str):
    owner = session(request)
    store.owned(owner, job_id)
    if not store.remove_draft(owner, job_id):
        raise store.StoreError("JOB_STATE", "ลบรายการได้ก่อนเริ่มงานเท่านั้น")
    shutil.rmtree(job_dir(job_id), ignore_errors=True)


def media_response(path: Path, kind: str, filename: str | None = None):
    if not path.is_file():
        raise store.StoreError("MEDIA_UNAVAILABLE", "ไฟล์ยังไม่พร้อมหรือหมดอายุแล้ว", 404)
    return FileResponse(path, media_type=kind, filename=filename)


@app.get("/api/jobs/{job_id}/poster")
def poster(request: Request, job_id: str):
    store.owned(session(request), job_id)
    return media_response(job_dir(job_id) / "poster.jpg", "image/jpeg")


@app.get("/api/jobs/{job_id}/cover/{key}")
def cover(request: Request, job_id: str, key: str):
    store.owned(session(request), job_id)
    if not re.fullmatch(r"[a-f0-9]{16}", key):
        raise store.StoreError("MEDIA_UNAVAILABLE", "ไม่พบภาพตัวอย่าง", 404)
    return media_response(job_dir(job_id) / f"cover-{key}.jpg", "image/jpeg")


@app.get("/api/jobs/{job_id}/{output}")
def output_media(request: Request, job_id: str, output: str):
    row = store.owned(session(request), job_id)
    if output not in ("video", "download", "captions"):
        raise store.StoreError("MEDIA_UNAVAILABLE", "ไม่พบไฟล์นี้", 404)
    receipt = json.loads(row["receipt"] or "{}")
    if row["status"] != "ready" or not receipt.get("verified"):
        raise store.StoreError("NOT_VERIFIED", "ดาวน์โหลดได้หลังตรวจคุณภาพผ่าน", 409)
    stem = Path(row["name"]).stem
    folder = job_dir(job_id)
    if output == "captions":
        if not receipt.get("subtitle_sha256"):
            raise store.StoreError("MEDIA_UNAVAILABLE", "งานนี้ไม่มีไฟล์ซับ", 404)
        return media_response(folder / "result.srt", "application/x-subrip", f"{stem}-reels.srt")
    return media_response(folder / "result.mp4", "video/mp4", f"{stem}-reels.mp4" if output == "download" else None)
