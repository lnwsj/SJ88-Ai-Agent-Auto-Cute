"""httpx-mocked Gemini Interactions TTS (success + 429 Retry-After failover)."""
from __future__ import annotations

import time
from pathlib import Path

import httpx
import pytest

from sj88_autocute.config import ApiKeyRing
from sj88_autocute.google_tts_38 import INTERACTIONS_ENDPOINT, synthesize_tts_38

from .conftest import FakeHttpxClient, FakeHttpxResponse, make_silent_wav_bytes, make_tts_interactions_payload


def test_synthesize_tts_38_httpx_success(tmp_path: Path, monkeypatch):
    wav = make_silent_wav_bytes(0.6)
    payload = make_tts_interactions_payload(wav)
    record: list = []
    client = FakeHttpxClient([FakeHttpxResponse(200, payload)], record=record)

    monkeypatch.setattr(httpx, "Client", lambda **kwargs: client)
    monkeypatch.setattr(time, "sleep", lambda *_: None)

    out = tmp_path / "voice.wav"
    ring = ApiKeyRing(["test-key-aaa"])
    audio, receipt = synthesize_tts_38(
        "สวัสดีซอสเผ็ด",
        voice="Zephyr",
        tone_profile="tiktok",
        key_ring=ring,
        output_wav=out,
        timeout=5.0,
    )

    assert out.is_file() and out.stat().st_size == len(wav)
    assert audio == wav
    assert receipt["provider"] == "gemini_38"
    assert receipt["voice"] == "Zephyr"
    assert receipt["duration_seconds"] > 0
    assert receipt["api_key_slot"] == 1
    assert record and record[0]["url"] == INTERACTIONS_ENDPOINT
    assert record[0]["headers"]["x-goog-api-key"] == "test-key-aaa"
    assert record[0]["json"]["generation_config"]["speech_config"][0]["voice"] == "Zephyr"


def test_synthesize_tts_38_retries_after_429_then_succeeds(tmp_path: Path, monkeypatch):
    wav = make_silent_wav_bytes(0.5)
    payload = make_tts_interactions_payload(wav)
    record: list = []
    client = FakeHttpxClient(
        [
            FakeHttpxResponse(429, {"error": {"message": "rate limited"}}, headers={"Retry-After": "1"}),
            FakeHttpxResponse(200, payload),
        ],
        record=record,
    )
    sleeps: list[float] = []

    monkeypatch.setattr(httpx, "Client", lambda **kwargs: client)
    monkeypatch.setattr(time, "sleep", lambda s: sleeps.append(float(s)))

    ring = ApiKeyRing(["key-one", "key-two"])
    audio, receipt = synthesize_tts_38(
        "ลองใหม่นะ",
        voice="Kore",
        key_ring=ring,
        output_wav=tmp_path / "retry.wav",
        timeout=5.0,
    )

    assert len(audio) == len(wav)
    assert receipt["http"] == 200
    assert len(record) >= 2
    assert sleeps  # cooldown applied after 429
    assert receipt["api_key_slot"] in {1, 2}


def test_synthesize_tts_38_rejects_unknown_voice():
    with pytest.raises(ValueError, match="ไม่รองรับเสียง"):
        synthesize_tts_38("hi", voice="NotARealVoice", key_ring=ApiKeyRing(["k"]))
