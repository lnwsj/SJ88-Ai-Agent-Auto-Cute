"""Shared configuration for the browser service and media worker."""

from __future__ import annotations

import os
import re
from pathlib import Path

from . import ROOT

DATA = Path(os.environ.get("APP2_DATA", ROOT / "output" / "app2")).resolve()
JOBS = DATA / "jobs"
DB = DATA / "studio.sqlite3"
STATIC = Path(__file__).with_name("static")
WIDTH, HEIGHT = 1080, 1920
FILE_EXTENSIONS = {".mp4", ".mov", ".m4v"}
MAX_BYTES = int(os.environ.get("APP2_UPLOAD_MIB", "256")) * 1024**2
MAX_SECONDS = int(os.environ.get("APP2_MAX_SECONDS", "120"))
KEEP_SECONDS = int(os.environ.get("APP2_KEEP_HOURS", "24")) * 3600
MIN_DISK_BYTES = MAX_BYTES * 4
MAX_ACTIVE = 3
MAX_TOTAL_ACTIVE = 12
COOKIE_NAME = "sj88_app2"
PUBLIC_ORIGIN = os.environ.get("APP2_PUBLIC_ORIGIN", "")
BUILD = os.environ.get("APP2_BUILD", "local")
ASR_MODEL = Path(os.environ["APP2_ASR_MODEL"]) if os.environ.get("APP2_ASR_MODEL") else None
DENOISE_PYTHON = os.environ.get("APP2_DENOISE_PYTHON", "")
VIDEO_THREADS = int(os.environ.get("APP2_VIDEO_THREADS", "4"))
ACTIVE = ("uploading", "draft", "queued", "rendering", "verifying")


def job_dir(job_id: str) -> Path:
    if not re.fullmatch(r"[a-f0-9]{32}", job_id):
        raise ValueError("Invalid job identifier")
    return JOBS / job_id
