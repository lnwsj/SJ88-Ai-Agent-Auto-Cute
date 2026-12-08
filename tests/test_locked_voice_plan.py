from pathlib import Path

import pytest

from sj88_autocute.locked_voice import CTA, provider_plan, save, sha_file


def test_retake_changes_only_the_intended_local_performance(tmp_path: Path):
    picture = tmp_path / "clip.mp4"
    picture.write_bytes(b"test picture fixture")
    picture_hash = sha_file(picture)
    save(
        tmp_path / "ledger/clip_001.json",
        {
            "clip": 1,
            "picture_path": "clip.mp4",
            "picture_sha256": picture_hash,
            "duration": 15,
            "shots": [{"source": "source.mp4"}],
        },
    )
    save(
        tmp_path / "scripts/clip_001.json",
        {
            "clip": 1,
            "picture_sha256": picture_hash,
            "tone_profile": "tiktok",
            "voice": "Kore",
            "direction": "Lift warmly at the light reveal.",
            "tagged_text": f"ดูไฟ <short pause> {CTA}",
            "cues": [
                {"th": "ดูไฟ", "en": "Look at the lights."},
                {"th": CTA, "en": "Interested? Tap the basket below."},
            ],
        },
    )
    google = provider_plan(tmp_path, 1, "google")
    assert "<short pause>" in google["body"]["input"][0]["content"][0]["text"]
    original = provider_plan(tmp_path, 1, "omnivoice", "RUN-001-L1")
    assert "…" in original["body"]["text"]
    assert "<" not in original["body"]["text"]
    save(tmp_path / "api/RUN-001-L1/response.json", {"wav_sha256": "a" * 64})
    save(
        tmp_path / "api/RUN-001-L1/request.json",
        {"clip": 1, "picture_sha256": picture_hash, "provider": "omnivoice"},
    )
    change = {
        "clip": 1,
        "picture_sha256": picture_hash,
        "prior_pair": "RUN-001-L1",
        "prior_raw_sha256": "a" * 64,
        "seed": 901,
        "instruct": "female, middle-aged, low pitch",
    }
    save(tmp_path / "voice_retakes/RUN-001-L2.json", change)
    retake = provider_plan(tmp_path, 1, "omnivoice", "RUN-001-L2")
    assert retake["body"] == {
        **original["body"],
        "seed": 901,
        "instruct": change["instruct"],
    }
    assert retake["spoken_text"] == original["spoken_text"]
    assert provider_plan(tmp_path, 1, "omnivoice", "RUN-001-L1") == original
    save(
        tmp_path / "voice_retakes/RUN-001-L2.json",
        {**change, "prior_raw_sha256": "b" * 64},
    )
    with pytest.raises(ValueError, match="Original take SHA differs"):
        provider_plan(tmp_path, 1, "omnivoice", "RUN-001-L2")
    picture.write_bytes(b"a later edit")
    with pytest.raises(ValueError, match="not bound"):
        provider_plan(tmp_path, 1, "google")
