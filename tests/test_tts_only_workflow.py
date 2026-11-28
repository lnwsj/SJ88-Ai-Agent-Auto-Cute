"""TTS-only workflow (skill scripts): Gemini = voice only, content validation, local glossary translation, cue splitting."""
from __future__ import annotations

import json
import sys
import wave
from pathlib import Path

import httpx
import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = REPO_ROOT / ".agents" / "skills" / "sj88-auto-cute" / "scripts"
EXAMPLE = REPO_ROOT / ".agents" / "skills" / "sj88-auto-cute" / "references" / "tts_only_example.content.json"
sys.path.insert(0, str(SCRIPTS))

import tts_only_common as common  # noqa: E402
import tts_only_render  # noqa: E402
from sj88_autocute.subtitles import lexicon  # noqa: E402


@pytest.fixture(scope="module")
def example():
    content = json.loads(EXAMPLE.read_text(encoding="utf-8"))
    previous = lexicon._TOKENIZER
    common.install_tokenizer(content["extra_tokens"])
    yield content
    lexicon._TOKENIZER = previous


def test_every_skill_script_stays_within_the_line_budget():
    oversized = [path.name for path in sorted(SCRIPTS.glob("*.py")) if len(path.read_text(encoding="utf-8").splitlines()) > 400]
    assert not oversized, oversized


def test_example_content_is_valid_and_yields_one_cue_per_phrase(example):
    assert common.validate_content(example) == []
    for stem, clip in example["clips"].items():
        report = common.cue_report(clip)
        assert len(report) == len(clip["phrases"]), stem
        assert not any(cue["mixed"] for cue in report), stem
        assert all(cue["english"] for cue in report), stem
        assert [cue["text"] for cue in report] == [" ".join(thai.split()) for thai, _en in clip["phrases"]], stem


def test_every_example_script_sits_in_the_natural_fit_window(example):
    for stem, clip in example["clips"].items():
        low, high = common.natural_fit_window(clip["duration"], example["chars_per_sec"])
        assert low <= len(common.compact(common.script_of(clip))) <= high, stem


def test_phrase_tokens_follow_the_chunker_merge_rules(example):
    assert common.phrase_tokens("รสซีฟู้ดนุ่ม ๆ") == ["รส", "ซีฟู้ด", "นุ่ม ๆ"]  # "ๆ" keeps its space, as in the chunker
    assert common.phrase_tokens("ติดครัวไว้เลย") == ["ติด", "ครัว", "ไว้", "เลย"]
    assert common.cue_words("ติดครัวไว้เลย") == ["ติด", "ครัว", "ไว้เลย"]  # the chunker glues such tails onto the cue
    assert all(len(common.cue_words(thai)) in (2, 3) for clip in example["clips"].values() for thai, _en in clip["phrases"])


def test_glossary_translates_whole_phrases_and_reports_the_rest():
    translator = common.GlossTranslator([["ชาบูที่บ้าน", "Shabu at home"], ["จิ้มอะไรดี?", "what to dip in?"],
                                         ["ซองนี้เลย", "this pouch here"]])
    out = translator([{"text": "ชาบูที่บ้าน"}, {"text": "จิ้มอะไรดี?"}, {"text": "ซองนี้เลย"}, {"text": "ไม่มีในบท"}])
    assert [cue.get("secondary_text") for cue in out[:3]] == ["Shabu at home", "what to dip in?", "this pouch here"]
    assert "secondary_text" not in out[3]
    assert (translator.translated, translator.untranslated) == (3, 1)
    assert all("secondary_text" not in cue for cue in ({"text": "ชาบูที่บ้าน"}, {"text": "ซองนี้เลย"}))  # inputs untouched


def test_glossary_starts_over_for_every_export_and_handles_partial_phrases():
    translator = common.GlossTranslator([["ลวกเนื้อ", "blanch the meat"], ["ลวกผักสด ๆ", "and fresh veggies"]])
    first = translator([{"text": "ลวกเนื้อ"}, {"text": "ลวกผักสด ๆ"}])
    second = translator([{"text": "ลวกเนื้อ"}, {"text": "ลวกผักสด ๆ"}])
    assert first == second == [{"text": "ลวกเนื้อ", "secondary_text": "blanch the meat"},
                               {"text": "ลวกผักสด ๆ", "secondary_text": "and fresh veggies"}]
    split = common.GlossTranslator([["กินกับข้าวสวยร้อน ๆ", "eat with hot jasmine rice"]])
    # a phrase the chunker had to split: each cue gets the share of the English words matching its character share
    assert split.translate_text("กินกับข้าวสวย") == "eat with hot jasmine"
    assert split.translate_text("ร้อน ๆ") == "rice"


def test_validate_content_reports_every_mistake():
    assert common.validate_content({"clips": {}}) == ["'clips' must be a non-empty object keyed by clip stem"]
    clip = {"phrases": [["เดียว"], "x"], "cover_lines": ["x" * 45], "callouts": [{"text": "ป้าย", "start": 5, "end": 3}],
            "product_boxes": [{"box": [0, 0, 2, 1]}], "social_pack": []}
    joined = "\n".join(common.validate_content({"clips": {"A": clip}}))
    for fragment in ("missing 'product'", "phrases[0]", "phrases[1]", "cover_lines[0]", "callouts[0]",
                     "product_boxes[0]", "social_pack"):
        assert fragment in joined


def test_draft_carries_everything_the_render_needs(example):
    stem, clip = next(iter(example["clips"].items()))
    draft = common.draft_for(stem, clip)
    assert draft["display_script"] == draft["raw_script"] == common.script_of(clip)
    assert draft["cover_lines"] == clip["cover_lines"] and draft["visual_callouts"] == clip["callouts"]
    assert draft["product_boxes"] == clip["product_boxes"] and draft["social_pack"] == clip["social_pack"]
    assert draft["cover_style"] == common.clip_flag(clip, "--cover-style")
    assert common.flag_value(["--transition", "zoom", "--transition", "whip"], "--transition") == "whip"
    assert common.flag_value(["--sfx"], "--transition", "cut") == "cut"


def test_gemini_text_models_are_blocked_but_the_tts_endpoint_is_not():
    from sj88_autocute import compliance, highlights, translator
    from sj88_autocute.vision_script import gemini_client, script_writer

    modules = (gemini_client, script_writer, compliance, highlights, translator)
    saved = [module._call_gemini_generate for module in modules]
    saved_http = (httpx.Client.post, httpx.Client.get)
    tts_only_render.STATS["gemini_text_attempts"] = 0
    try:
        tts_only_render.block_gemini_text_models()
        for module in modules:
            with pytest.raises(tts_only_render.GeminiTextBlocked):
                module._call_gemini_generate("gemini-3.8-flash", {}, key_ring=None)
        with pytest.raises(tts_only_render.GeminiTextBlocked):  # no network: the guard raises before sending
            httpx.Client(transport=httpx.MockTransport(lambda request: httpx.Response(200))).post(
                "https://generativelanguage.googleapis.com/v1beta/models/gemini-3.8-flash:generateContent", json={})
        client = httpx.Client(transport=httpx.MockTransport(lambda request: httpx.Response(200, json={"status": "completed"})))
        assert client.post("https://generativelanguage.googleapis.com/v1beta/interactions", json={}).status_code == 200
        assert tts_only_render.STATS["gemini_text_attempts"] == 6
    finally:
        for module, original in zip(modules, saved):
            module._call_gemini_generate = original
        httpx.Client.post, httpx.Client.get = saved_http


def test_reuse_voice_only_accepts_an_unchanged_script(tmp_path):
    clip = {"phrases": [["ชาบูที่บ้าน", "Shabu at home"]], "tts_style": ""}
    cache = tmp_path / "Demo" / ".cache" / "Demo"
    cache.mkdir(parents=True)
    with wave.open(str(cache / "voice_raw.wav"), "wb") as stream:
        stream.setnchannels(1)
        stream.setsampwidth(2)
        stream.setframerate(24000)
        stream.writeframes(b"\x00\x00" * (24000 // 2))
    (cache / "state.json").write_text(json.dumps({"tts_script": "ชาบูที่บ้าน", "delivery_style": ""}), encoding="utf-8")
    (tmp_path / "Demo" / "manifest.json").write_text(json.dumps({"outputs": [{"tts": {"api_key_slot": 3}}]}), encoding="utf-8")
    cached = tts_only_render.reuse_voice(tmp_path, "Demo", clip, {})
    assert cached is not None and cached[0][:4] == b"RIFF" and cached[1]["api_key_slot"] == 3
    assert cached[1]["duration_seconds"] == 0.5 and cached[1]["provider"] == "gemini_38_reused"
    assert tts_only_render.reuse_voice(tmp_path, "Demo", {"phrases": [["บทใหม่", "new"]], "tts_style": ""}, {}) is None
    assert tts_only_render.reuse_voice(tmp_path, "Demo", {**clip, "tts_style": "slower"}, {}) is None
    assert tts_only_render.render_done(tmp_path, "Demo") is False
    assert tts_only_render.render_done(tmp_path, "Missing") is False


def test_reuse_voice_reads_the_take_journal_of_a_crashed_render(tmp_path):
    """The journal is written right after the TTS call, so a crash before state.json does not cost a new take."""
    cache = tmp_path / "Crash" / ".cache" / "Crash"
    cache.mkdir(parents=True)
    with wave.open(str(cache / "voice_raw.wav"), "wb") as stream:
        stream.setnchannels(1)
        stream.setsampwidth(2)
        stream.setframerate(24000)
        stream.writeframes(b"\x00\x00" * (24000 // 2))
    (cache / "tts_take.json").write_text(json.dumps({
        "tts_text": "บทใหม่", "delivery_style": "calm", "voice": "Puck", "receipt": {"api_key_slot": 4, "model": "gemini-3.8-flash-tts"},
    }), encoding="utf-8")
    assert not (cache / "state.json").exists()
    assert tts_only_render.reuse_voice(tmp_path, "Crash", {"phrases": [["ชาบูที่บ้าน", "x"]], "tts_style": "calm"}, {}) is None
    assert tts_only_render.reuse_voice(tmp_path, "Crash", {"phrases": [["บทใหม่", "new"]], "tts_style": ""}, {}) is None
    cached = tts_only_render.reuse_voice(tmp_path, "Crash", {"phrases": [["บทใหม่", "new"]], "tts_style": "calm"}, {})
    assert cached is not None and cached[1]["provider"] == "gemini_38_reused" and cached[1]["voice"] == "Puck"
    assert cached[1]["api_key_slot"] == 4 and cached[1]["model"] == "gemini-3.8-flash-tts" and cached[1]["duration_seconds"] == 0.5


def test_text_similarity_is_not_distorted_by_difflib_autojunk():
    """Long Thai take vs script (homophone spellings only) must score high — the stock metric reported 0.435
    for a take that is 0.90 similar, which would trigger a needless second TTS request."""
    from sj88_autocute.qa_verify import text_similarity

    script = ("บะหมี่ชามนี้ ต้องมีไก่ทอด เคลือบซอสเผ็ด ๆ แซ่บแบบจัดเต็ม ซองนี้เลย ซอสเคลือบไก่ทอด จากเพียวฟู้ดส์ สูตรเผ็ด คูณสอง "
              "ฉลากยังบอก เผ็ดระดับคราซี คลุกไก่ทอด เคลือบทุกชิ้น เคลือบเงา ๆ กินกับบะหมี่ ยกด้วยตะเกียบ เผ็ดจัดจี๊ด กินไม่หยุด "
              "อร่อยจัดเต็ม มื้อนี้จัดเต็ม สายแซ่บต้องมี ติดครัวไว้เลย กดตะกร้าเหลืองเลย!")
    heard = ("บัมมี่ชามเนี้ยต้องมีไก่ทอดเคลือบซอสเผ็ดๆแซ็ปเบิบจัดเต็มซองนี้เลยซอสเกลือบไก่ทอดจากเพียวฟูดสุดเผ็ดคุณสองฉลากยังบอก"
             "เผ็ดระดับเครซี่ครุกไก่ทอดเคลือบทุกชิ้นเคลือบเงาๆกินกับบัมมี่ยกด้วยตะเกียบเผ็ดจริตกินไม่หยุดอร่อยจัดเต็มมือนี้จัดเต็ม"
             "สายแซ็ปต้องมี่ติดครัวไว้เลยกดกล้าเหลืองเลย")
    assert len(script) > 200 and text_similarity(script, heard) > 0.85
    assert text_similarity(script, script) == 1.0 and 0.7 < text_similarity("กินไม่หยุด", "กินหยุด") < 1.0
