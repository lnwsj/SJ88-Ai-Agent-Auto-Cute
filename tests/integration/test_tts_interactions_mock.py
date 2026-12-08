"""httpx-mocked Gemini Interactions TTS (success + 429 Retry-After failover)."""
from __future__ import annotations

import time
import hashlib
from pathlib import Path

import httpx
import pytest

from sj88_autocute.config import ApiKeyRing
from sj88_autocute.google_tts_38 import INTERACTIONS_ENDPOINT, synthesize_tts_38
from sj88_autocute.speech_delivery import prepare_speech_text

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
    assert record[0]["json"]["input"][0]["content"][0]["text"] == "<breath> สวัสดีซอสเผ็ด"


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
    assert record[0]["json"] == record[1]["json"]
    assert sleeps  # cooldown applied after 429
    assert receipt["api_key_slot"] in {1, 2}


def test_synthesize_tts_38_rejects_unknown_voice():
    with pytest.raises(ValueError, match="ไม่รองรับเสียง"):
        synthesize_tts_38("hi", voice="NotARealVoice", key_ring=ApiKeyRing(["k"]))


def test_explicit_events_reach_provider_with_style_and_plain_script_hash(monkeypatch):
    original = "ลองเปิดพวงนี้ดู โอ้โห กดตะกร้าด้านล่างได้เลยนะ"
    tagged = "ลองเปิดพวงนี้ดู <gasp> โอ้โห <short pause> กดตะกร้าด้านล่างได้เลยนะ"
    direction = "เร้าใจ accent the reveal on โอ้โห, then soften the CTA."
    record = []
    client = FakeHttpxClient([FakeHttpxResponse(200, make_tts_interactions_payload())], record=record)
    monkeypatch.setattr(httpx, "Client", lambda **kwargs: client)

    _, receipt = synthesize_tts_38(
        original, tagged_text=tagged, tone_profile="high_energy", delivery_style=direction,
        voice="Zephyr", key_ring=ApiKeyRing(["test-key"]),
    )
    submitted = record[0]["json"]["input"][0]["content"][0]
    assert submitted["text"] == receipt["tagged_text"] == tagged
    style = submitted["annotations"][0]["style"]
    assert submitted["annotations"][0]["type"] == "speech_metadata"
    assert receipt["style"] == style
    assert direction in style and "bright and quick" in style
    assert receipt["script_sha256"] == hashlib.sha256(original.encode()).hexdigest()
    assert receipt["tagged_text_sha256"] == hashlib.sha256(tagged.encode()).hexdigest()
    assert receipt["style_sha256"] == hashlib.sha256(style.encode()).hexdigest()
    assert receipt["inline_events"] == [
        {"tag": "<gasp>", "text_offset": tagged.index("<gasp>")},
        {"tag": "<short pause>", "text_offset": tagged.index("<short pause>")},
    ]


@pytest.mark.parametrize("tagged", [
    "ลอง <gasp> เปิดเลย", "ลอง <feeling excited> เปิดดู", "ลอง <gasp เปิดดู", "ลอง เปิดดู",
    "ลอง <<gasp>> เปิดดู", "ลอง <short pause/> เปิดดู", "ลอง &lt;gasp&gt; เปิดดู",
])
def test_bad_authored_delivery_rejected_before_network(tagged):
    with pytest.raises(ValueError):
        synthesize_tts_38("ลอง เปิดดู", tagged_text=tagged, key_ring=ApiKeyRing([]))


def test_defaults_bind_events_to_the_script_without_rewriting_words():
    for text, profile, expected in (
        ("แสงติดครบ โอ้โห สวยมาก", "high_energy", "แสงติดครบ <gasp> โอ้โห สวยมาก"),
        ("ดูแสงบนมือ ใครสนใจกดเลย", "urgent", "ดูแสงบนมือ <short pause> ใครสนใจกดเลย"),
        ("Measured.", "documentary", "Measured."),
        ("ดูสิ! ชัดเลย", "friendly", "ดูสิ! <short pause> ชัดเลย"),
    ):
        assert prepare_speech_text(text, profile) == (text, expected)


def test_receipt_style_can_be_reused_without_stacking_language_or_profile():
    from sj88_autocute.google_tts_38 import resolve_style

    style = resolve_style("high_energy", "Lift the reveal.")
    assert resolve_style("high_energy", style) == style


def test_size_limit_applies_to_actual_provider_text_before_network():
    from sj88_autocute.google_tts_38 import VIP_MAX_TEXT

    script = "ก" * VIP_MAX_TEXT
    with pytest.raises(ValueError, match="รวมแท็ก"):
        synthesize_tts_38(script, tagged_text="<short pause>" + script, key_ring=ApiKeyRing([]))


def test_mathematical_comparison_in_verbatim_speech_survives():
    plain = "Use x < 3 when y > 1."
    assert prepare_speech_text(plain, "explainer") == (plain, plain)
