import json

import pytest

from sj88_autocute.config import ApiKeyRing
from sj88_autocute.translator import translate_cues_bilingual


def test_bilingual_translation_requires_every_cue(monkeypatch):
    cues = [{"text": "ใครสนใจ"}, {"text": "กดตะกร้า"}]
    ring = ApiKeyRing(["test-secret"])
    monkeypatch.setattr("sj88_autocute.translator._call_gemini_generate",
                        lambda *args, **kwargs: (json.dumps({"translations": [{"i": 0, "t": "Interested?"}]}), 0, "test"))
    with pytest.raises(RuntimeError, match="indices"):
        translate_cues_bilingual(cues, target_lang="en", key_ring=ring)
    monkeypatch.setattr("sj88_autocute.translator._call_gemini_generate",
                        lambda *args, **kwargs: (json.dumps({"translations": [{"i": 0, "t": "Interested?"},
                                                                              {"i": 1, "t": "Tap the basket"}]}), 0, "test"))
    result = translate_cues_bilingual(cues, target_lang="en", key_ring=ring)
    assert [c["secondary_text"] for c in result] == ["Interested?", "Tap the basket"]


def test_bilingual_translation_failure_redacts_key(monkeypatch):
    def fail(*args, **kwargs):
        raise RuntimeError("invalid test-secret")
    monkeypatch.setattr("sj88_autocute.translator._call_gemini_generate", fail)
    with pytest.raises(RuntimeError) as exc:
        translate_cues_bilingual([{"text": "ข้อความ"}], target_lang="en", key_ring=ApiKeyRing(["test-secret"]))
    assert "test-secret" not in str(exc.value)
