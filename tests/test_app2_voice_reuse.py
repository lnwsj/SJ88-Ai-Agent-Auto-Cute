"""Verified automatic voice-cache reuse without a provider request."""

from hashlib import sha256
import json
import time
import wave

import pytest

from app2 import narration, settings, store


SCRIPT = "ลองซอสนี้กับซุปร้อน ๆ แล้วค่อยชิม"
SOURCE_HASH = sha256(b"identical uploaded video bytes").hexdigest()


@pytest.fixture
def ready_take(tmp_path, monkeypatch):
    job_root = tmp_path / "jobs"
    monkeypatch.setattr(settings, "JOBS", job_root)
    monkeypatch.setattr(store, "JOBS", job_root)
    monkeypatch.setattr(store, "DB", tmp_path / "jobs.sqlite3")
    monkeypatch.delenv("APP2_REUSABLE_SOURCES", raising=False)
    store.initialize()

    take_id, script_hash, tts_hash = narration._take_identity(SCRIPT, narration.normalize_for_tts(SCRIPT).tts_text)
    job_id, _ = store.reserve("previous-owner", "source.mp4", ".mp4")
    draft = {"source_sha256": SOURCE_HASH, "script_sha256": script_hash,
             "generator": "local_food_review", "version": 2}
    store.upload_ready(job_id, {"sha256": SOURCE_HASH}, settings={"workflow": "creative", "auto_review": True,
                                                                "narration_text": SCRIPT, "review_draft": draft})
    assert store.next_job()["id"] == job_id
    cache = settings.job_dir(job_id) / "narration" / take_id
    cache.mkdir(parents=True)
    raw = cache / "voice_raw.wav"
    with wave.open(str(raw), "wb") as audio:
        audio.setparams((1, 2, 24000, 0, "NONE", "not compressed"))
        audio.writeframes(b"\x00\x01" * 2400)
    provider = {"provider": "gemini_38", "model": narration.VIP_MODEL, "voice": narration.VOICE,
                "http": 200, "api_key_slot": 2, "raw_duration_seconds": 0.1,
                "script_sha256": script_hash, "tts_text_sha256": tts_hash,
                "audio_sha256": sha256(raw.read_bytes()).hexdigest(), "raw_bytes": raw.stat().st_size}
    (cache / "tts_take.json").write_text(json.dumps(provider), encoding="utf-8")
    store.finish(job_id, receipt={"auto_review": True, "verified": True, "source_sha256": SOURCE_HASH,
                                  "review_draft": draft, "narration": provider})
    return job_id, raw


@pytest.mark.parametrize("owner,enrolled", [("previous-owner", False), ("new-owner", True)])
def test_eligible_verified_take_uses_no_google_call(tmp_path, monkeypatch, ready_take, owner, enrolled):
    prior_job, source = ready_take
    if enrolled:
        monkeypatch.setenv("APP2_REUSABLE_SOURCES", f"{'0' * 64},{SOURCE_HASH}")
    cache = tmp_path / "new-narration"
    assert narration.reuse_verified_auto_take(cache, SCRIPT, owner=owner, source_sha256=SOURCE_HASH)
    assert not narration.reuse_verified_auto_take(cache, SCRIPT, owner=owner, source_sha256=SOURCE_HASH)

    asr = tmp_path / "asr"
    asr.mkdir()
    (asr / "model.bin").touch()
    monkeypatch.setattr(narration, "ASR_MODEL", asr)
    monkeypatch.setattr(narration, "_key_slots", lambda: pytest.fail("Cached take accessed provider keys"))
    monkeypatch.setattr(narration, "_request_voice", lambda *_: pytest.fail("Cached take called Google"))
    monkeypatch.setattr(narration, "_align", lambda *_: ([], 1.0))

    sample = source.read_bytes()
    source.unlink()  # Expiration of the earlier job must leave the copied take usable.

    def master(raw, mixed, **_opts):
        assert raw.read_bytes() == sample
        with wave.open(str(mixed), "wb") as audio:
            audio.setparams((2, 2, 48000, 0, "NONE", "not compressed"))
            audio.writeframes(b"\x00\x01\x00\x01" * 4800)
        return {"master_preset": "tiktok_punch", "target_lufs": -14.5}

    monkeypatch.setattr(narration, "process_voice_audio", master)
    _, _, receipt = narration.synthesize(SCRIPT, tmp_path, cache_dir=cache)
    assert receipt["reused"] and receipt["cache_hit"] and receipt["tts_requests"] == 0
    assert receipt["audio_sha256"] == sha256(sample).hexdigest()
    assert "api_key_slot" not in receipt and prior_job not in json.dumps(receipt)


def test_reuse_rejects_other_owners_wrong_identity_expiry_and_corruption(tmp_path, monkeypatch, ready_take):
    job_id, raw = ready_take
    target = tmp_path / "unwanted-cache"
    assert not narration.reuse_verified_auto_take(target, SCRIPT, owner="other", source_sha256=SOURCE_HASH)
    monkeypatch.setenv("APP2_REUSABLE_SOURCES", SOURCE_HASH[:32])
    assert not narration.reuse_verified_auto_take(target, SCRIPT, owner="other", source_sha256=SOURCE_HASH)
    assert not narration.reuse_verified_auto_take(target, SCRIPT + " อีกนิด", owner="previous-owner", source_sha256=SOURCE_HASH)
    assert not narration.reuse_verified_auto_take(target, SCRIPT, owner="previous-owner", source_sha256="0" * 64)
    with monkeypatch.context() as other_voice:
        other_voice.setattr(narration, "TONE_PROFILE", "friendly")
        assert not narration.reuse_verified_auto_take(target, SCRIPT, owner="previous-owner", source_sha256=SOURCE_HASH)
    saved = raw.read_bytes()
    raw.write_bytes(b"\x00" * len(saved))
    assert not narration.reuse_verified_auto_take(target, SCRIPT, owner="previous-owner", source_sha256=SOURCE_HASH)
    assert list(target.iterdir()) == []
    raw.write_bytes(saved)
    with store.connection() as conn:
        conn.execute("UPDATE job SET expires=? WHERE id=?", (time.time() - 1, job_id))
    assert not narration.reuse_verified_auto_take(target, SCRIPT, owner="previous-owner", source_sha256=SOURCE_HASH)
