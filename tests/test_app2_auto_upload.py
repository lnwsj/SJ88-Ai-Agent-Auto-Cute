"""Offline API and worker regression of one-upload review jobs."""

from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
import hashlib
import json
import sqlite3
import subprocess
from threading import Barrier, Event
import time
import uuid

from fastapi.testclient import TestClient
import pytest

from app2 import api, auto_qr, creative_job, narration, review_draft, settings, store, worker
from sj88_autocute.config import find_tool


@pytest.fixture
def studio(tmp_path, monkeypatch):
    jobs = tmp_path / "jobs"
    db = tmp_path / "studio.sqlite3"
    monkeypatch.setattr(settings, "JOBS", jobs)
    monkeypatch.setattr(store, "JOBS", jobs)
    monkeypatch.setattr(store, "DB", db)
    monkeypatch.setattr(api, "DATA", tmp_path)
    monkeypatch.setattr(review_draft, "review_draft_available", lambda: True)
    monkeypatch.setattr(narration, "narration_available", lambda: True)
    (tmp_path / "worker.heartbeat").touch()
    return db


@pytest.fixture(scope="module")
def clip_bytes(tmp_path_factory):
    clip = tmp_path_factory.mktemp("app2-upload-source") / "sample.mp4"
    subprocess.run([
        find_tool("ffmpeg"), "-v", "error", "-f", "lavfi", "-i", "testsrc2=size=180x320:rate=24",
        "-t", "7", "-pix_fmt", "yuv420p", "-c:v", "libx264", str(clip),
    ], check=True, capture_output=True, timeout=30)
    return clip.read_bytes()


def test_upload_starts_durable_worker_review_and_reuses_exact_script(studio, clip_bytes, monkeypatch):
    class WorkerInterrupted(BaseException):
        pass

    original_hash = hashlib.sha256(clip_bytes).hexdigest()
    script = "ลองซอสนี้กับซุปร้อน ๆ ค่อย ๆ เติมทีละนิดแล้วชิม"
    script_hash = hashlib.sha256(script.encode()).hexdigest()
    draft_sources = []
    render_scripts = []

    def draft(source, *, duration):
        assert duration >= 6
        draft_sources.append(source.read_bytes())
        return {"schema_version": review_draft.REVIEW_DRAFT_VERSION, "title": "ซอสปรุงรส",
                "cover": "ซุปเห็ดร้อน ๆ", "narration_text": script, "evidence": {}}

    def protect(source, scratch, *, source_sha256):
        assert source.read_bytes() == clip_bytes and source_sha256 == original_hash
        protected = scratch / "protected.mp4"
        protected.write_bytes(b"masked test visual")
        return protected, {"mode": "tracked_source_stickers", "sampled_frames": 14, "protected_intervals": [[0, 7]]}

    def render(source, scratch, folder, options, metadata, job_id):
        assert source.read_bytes() == b"masked test visual"
        assert metadata["sha256"] == original_hash
        assert options["subtitles"] and options["workflow"] == "creative"
        assert json.loads(store.owned(owner, job_id)["settings"])["narration_text"] == script
        render_scripts.append(options["narration_text"])
        if len(render_scripts) == 1:
            raise WorkerInterrupted
        final = scratch / "final.mp4"
        final.write_bytes(clip_bytes)
        (scratch / "captions.srt").write_text(script, encoding="utf-8")
        store.mark_verifying(job_id)
        return final, {"verified": True, "review_draft": options["review_draft"],
                       "narration": {"script_sha256": script_hash}}, [{}]

    monkeypatch.setattr(review_draft, "draft_review", draft)
    monkeypatch.setattr(auto_qr, "prepare_auto_visual", protect)
    monkeypatch.setattr(creative_job, "render_job", render)
    with TestClient(api.app) as client:
        client.get("/")
        cookie = client.cookies[settings.COOKIE_NAME]
        owner = hashlib.sha256(cookie.encode()).hexdigest()
        accepted = client.post("/api/uploads/auto", content=clip_bytes,
                               headers={"X-File-Name": "review.mp4", "X-Upload-ID": str(uuid.uuid4())})
        assert accepted.status_code == 202
        job = accepted.json()
        assert job["status"] == "queued" and job["settings"]["auto_review"]
        assert job["input"]["sha256"] == original_hash

    claimed = store.next_job()
    assert claimed["id"] == job["id"] and api.present(claimed)["stage"] == "reading_review"
    with pytest.raises(WorkerInterrupted):
        worker.run_job(claimed)
    store.resume_interrupted()
    worker.run_job(store.next_job())
    assert draft_sources == [clip_bytes] and render_scripts == [script, script]

    with TestClient(api.app, cookies={settings.COOKIE_NAME: cookie}) as client:
        result = client.get(f"/api/jobs/{job['id']}").json()
        receipt = result["verification"]
        assert result["status"] == "ready" and result["attempts"] == 2 and receipt["auto_review"]
        assert receipt["review_draft"]["source_sha256"] == receipt["source_sha256"] == original_hash
        assert receipt["review_draft"]["script_sha256"] == receipt["narration"]["script_sha256"] == script_hash
        assert receipt["qr_sampled_frames"] == 14
        assert client.get(result["video_url"]).content == clip_bytes
        assert client.get(result["captions_url"]).text == script


def test_upload_key_recovers_the_same_owned_job_while_worker_is_offline(studio, clip_bytes, monkeypatch):
    before_probe, continue_probe = Event(), Event()
    probe = api.probe_source

    def pause_probe(source):
        before_probe.set()
        assert continue_probe.wait(10)
        return probe(source)

    monkeypatch.setattr(api, "probe_source", pause_probe)
    key = uuid.uuid4()
    headers = {"X-File-Name": "review.mp4", "X-Upload-ID": str(key)}
    lookup = f"/api/uploads/auto/{key}"
    with TestClient(api.app) as client:
        client.get("/")
        assert client.get(lookup).status_code == 404
        with ThreadPoolExecutor(max_workers=1) as pool:
            first = pool.submit(client.post, "/api/uploads/auto", content=clip_bytes, headers=headers)
            try:
                assert before_probe.wait(10)
                assert client.get(lookup).status_code == 409
                duplicate = client.post("/api/uploads/auto", content=clip_bytes, headers=headers)
                assert duplicate.status_code == 409 and duplicate.json()["error"] == "UPLOAD_IN_PROGRESS"
                assert client.get("/api/jobs").json()["jobs"] == []
            finally:
                continue_probe.set()
            response = first.result(timeout=15)
        assert response.status_code == 202
        accepted = response.json()
        assert accepted["upload_id"] == key.hex
        (studio.parent / "worker.heartbeat").unlink()
        replay = client.post("/api/uploads/auto", headers={"X-Upload-ID": key.hex})
        assert replay.status_code == 202 and replay.json()["id"] == accepted["id"]
        assert client.get(lookup).json()["id"] == accepted["id"]
        assert [job["id"] for job in client.get("/api/jobs").json()["jobs"]] == [accepted["id"]]
        with TestClient(api.app) as other:
            other.get("/")
            assert other.get(lookup).status_code == 404
        manual = client.post("/api/uploads", content=clip_bytes, headers={"X-File-Name": "manual.mp4"})
        assert manual.status_code == 201 and manual.json()["status"] == "draft"


def test_legacy_database_migrates_with_concurrent_workers_and_reserves_key_once(studio):
    now = time.time()
    with closing(sqlite3.connect(studio)) as connection:
        connection.execute("""CREATE TABLE job (
            id TEXT PRIMARY KEY, owner TEXT NOT NULL, name TEXT NOT NULL, extension TEXT NOT NULL,
            status TEXT NOT NULL, created REAL NOT NULL, updated REAL NOT NULL, expires REAL NOT NULL,
            info TEXT, settings TEXT, receipt TEXT, error TEXT, error_code TEXT, attempts INTEGER NOT NULL DEFAULT 0)""")
        connection.execute("INSERT INTO job(id,owner,name,extension,status,created,updated,expires,info) "
                           "VALUES(?,?,?,?,?,?,?,?,?)", ("old", "owner", "old.mp4", ".mp4", "draft", now, now, now+3600, "{}"))
        connection.commit()
    with ThreadPoolExecutor(max_workers=2) as pool:
        starts = [pool.submit(store.initialize) for _ in range(2)]
        for start in starts:
            start.result(timeout=15)
    assert store.owned("owner", "old")["upload_id"] is None

    key = uuid.uuid4().hex
    barrier = Barrier(4)

    def reserve():
        barrier.wait(timeout=5)
        try:
            job_id, existing = store.reserve("owner", "review.mp4", ".mp4", upload_id=key)
            assert existing is None
            return job_id
        except store.StoreError as error:
            assert error.code == "UPLOAD_IN_PROGRESS"
            return None

    with ThreadPoolExecutor(max_workers=4) as pool:
        claims = [pool.submit(reserve) for _ in range(4)]
        assert sum(bool(claim.result(timeout=15)) for claim in claims) == 1
