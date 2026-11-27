"""SJ88 AutoCute v5 upgrade tests: vocal mastering, WordSub highlight, compliance, timeline, MCP, kinetic text."""
from __future__ import annotations

import json
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "src"))

from sj88_autocute.subtitles import build_lines
from sj88_autocute.audio_dsp import build_voice_dsp_filter


# ---------------------------------------------------------------------------
# SJ88 AutoCute v5 Upgrade Tests (All 5 New v5 Upgrades)
# ---------------------------------------------------------------------------

def test_audio_master_presets_and_amix_no_normalize_bug(tmp_path: Path):
    import math
    import struct
    import wave
    from sj88_autocute.audio_dsp import AUDIO_MASTER_PRESETS, process_voice_audio
    from sj88_autocute.qa_verify import audit_audio_levels
    from sj88_autocute.voice_lab import synthesize_mood_bgm

    assert set(AUDIO_MASTER_PRESETS.keys()) >= {"tiktok_punch", "broadcast", "podcast_warm", "asmr_soft"}
    f_punch = build_voice_dsp_filter(24000, master_preset="tiktok_punch")
    f_asmr = build_voice_dsp_filter(24000, master_preset="asmr_soft")
    assert "I=-14.5" in f_punch and "I=-16.5" in f_asmr

    # Synthesize a 3s speech-like tone + cooking BGM and verify BGM mixing NEVER causes a -6 dB drop!
    voice_in = tmp_path / "voice_in.wav"
    sr = 24000
    n = sr * 3
    with wave.open(str(voice_in), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        frames = bytearray()
        for i in range(n):
            t = i / sr
            env = 0.55 + 0.35 * math.sin(2 * math.pi * 3.0 * t)
            s = env * (0.6 * math.sin(2 * math.pi * 220 * t) + 0.25 * math.sin(2 * math.pi * 660 * t))
            frames.extend(struct.pack("<h", max(-32767, min(32767, int(s * 22000)))))
        wf.writeframes(bytes(frames))

    bgm_wav = synthesize_mood_bgm("cooking", 3.5, tmp_path / "bgm.wav")
    voice_out = tmp_path / "voice_mastered.wav"
    meta = process_voice_audio(
        voice_in, voice_out, bgm_path=bgm_wav, bgm_volume=0.16, bgm_ducking=True, master_preset="tiktok_punch"
    )
    assert meta["master_preset"] == "tiktok_punch"
    assert meta["bgm_used"] is True
    loud = audit_audio_levels(voice_out)
    assert loud["integrated_lufs"] is not None
    # With v5 normalize=0 + post-mix loudnorm, loudness must stay commercial (~-14.5 LUFS), never -21 LUFS!
    assert -17.0 <= loud["integrated_lufs"] <= -12.5


def test_clause_aware_thai_wordsub_and_keyword_highlight(tmp_path: Path):
    from sj88_autocute.subtitles import build_cues, write_ass

    sample = "สูตรเผ็ดจี๊ดจัดเต็ม ทำง่าย แค่คลุกไก่ทอดหรือมาม่าก็หอมฉ่ำ 100% ต้องลอง!"
    groups = build_lines(sample, max_chars=18, wordsub=True)
    rendered = ["".join(tok[0] for tok in g).strip() for g in groups]
    # Must NEVER split key compounds or strand dangling connectors like "แค่" / "หรือ" at cue ends
    for line in rendered:
        assert not line.endswith(" แค่") and line != "แค่"
        assert not line.endswith(" หรือ") and line != "หรือ"
    assert any("จัดเต็ม" in line for line in rendered)

    anchors = [(0.0, 1.5, "สูตรเผ็ดจี๊ดจัดเต็ม"), (1.5, 3.0, "ทำง่ายแค่คลุก"), (3.0, 4.5, "100%ต้องลอง")]
    cues = build_cues(sample, anchors, max_chars=18, wordsub=True)
    ass_auto = tmp_path / "hi_auto.ass"
    ass_off = tmp_path / "hi_off.ass"
    m_auto = write_ass(cues, ass_auto, width=1080, height=1920, highlight_keywords="auto")
    m_off = write_ass(cues, ass_off, width=1080, height=1920, highlight_keywords="off")
    assert m_auto["highlighted_keywords"] >= 2
    assert m_off["highlighted_keywords"] == 0
    assert r"\1c&H" in ass_auto.read_text(encoding="utf-8")


def test_ecommerce_compliance_guard_tiktok_shopee_fda():
    from sj88_autocute.compliance import audit_compliance

    bad = audit_compliance(
        {
            "script": "เซรั่มนี้ขาวถาวรใน 3 วัน หายขาด 100% สั่งได้เลย แอดไลน์หรือไปซื้อในช้อปปี้",
            "cover_lines": ["ขาวถาวร 3 วัน", "เห็นผล 100%"],
            "end_card": "ทักแชทแอดไลน์เลย",
        },
        profile="tiktok_shop",
    )
    assert bad["passed"] is False
    assert bad["blocker_count"] >= 4
    rule_ids = {v["rule_id"] for v in bad["violations"]}
    assert "fda_medical_cure" in rule_ids
    assert "fda_instant_result" in rule_ids
    assert "tt_offplatform_redirect" in rule_ids
    assert "tt_competitor_platform" in rule_ids

    shopee_bad = audit_compliance({"script": "กดตามไปดูในติ๊กต๊อกได้เลย"}, profile="shopee")
    assert shopee_bad["passed"] is False

    clean = audit_compliance(
        {
            "script": "ซอสเคลือบไก่เพียวฟู้ดส์ สูตรเผ็ด x2 แค่คลุกกับไก่ทอดก็หอมฉ่ำ อร่อยเข้มข้น กดตะกร้าได้เลย!",
            "cover_lines": ["ซอสเคลือบไก่", "สูตรเผ็ด X2", "หอมฉ่ำต้องลอง"],
            "end_card": "กดตะกร้าเลย!",
        },
        profile="all",
    )
    assert clean["passed"] is True
    assert clean["blocker_count"] == 0


def test_timeline_json_roundtrip_and_export_matrix_parser(tmp_path: Path):
    from sj88_autocute.timeline import export_timeline_json, load_timeline_json, parse_export_matrix

    targets = parse_export_matrix("tiktok,reels,clean:1:1,shorts:9:16")
    assert len(targets) == 4
    assert targets[0] == {"platform": "tiktok", "aspect": "9:16", "suffix": "tiktok"}
    assert targets[2] == {"platform": "clean", "aspect": "1:1", "suffix": "clean_1x1"}

    tl_path = export_timeline_json(
        tmp_path / "demo_timeline.json",
        stem="demo", source_video="input/a.mp4", width=1080, height=1920, duration=15.0,
        platform="tiktok", aspect="9:16",
        display_script="ซอสเผ็ด x2", tts_script="ซอสเผ็ด คูณสอง",
        cut_segments=[{"src": 0, "start": 0.0, "len": 5.0, "shot": "wide"}],
        cover={"style": "red_tape_header", "lines": ["ซอสเผ็ด X2"]},
        visual_callouts=[{"start": 3.0, "end": 5.5, "text": "หอมฉ่ำ"}],
        cues=[{"start": 0.0, "end": 1.2, "text": "ซอสเผ็ด x2", "words": []}],
        sfx_events=[(0.08, "pop")],
        audio={"voice": "Zephyr", "master_preset": "tiktok_punch"},
        branding={"end_card": {"cta_text": "กดตะกร้าเลย!"}},
    )
    loaded = load_timeline_json(Path(tl_path))
    assert loaded["schema"] == "sj88.autocute.timeline.v1"
    assert loaded["script"]["display"] == "ซอสเผ็ด x2"
    assert len(loaded["video_track"]) == 1 and len(loaded["sfx_track"]) == 1


def test_mcp_server_jsonrpc_and_highlight_fallback():
    import importlib.util
    from sj88_autocute.highlights import select_viral_highlights

    spec = importlib.util.spec_from_file_location("mcp_server", REPO_ROOT / "scripts" / "mcp_server.py")
    assert spec and spec.loader
    mcp_mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mcp_mod)

    init_resp = mcp_mod.handle_rpc_request({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}})
    assert init_resp["result"]["serverInfo"]["name"] == "sj88-auto-cute-mcp"

    list_resp = mcp_mod.handle_rpc_request({"jsonrpc": "2.0", "id": 2, "method": "tools/list", "params": {}})
    tool_names = {t["name"] for t in list_resp["result"]["tools"]}
    assert len(tool_names) == 9
    assert {"autocute_doctor", "autocute_render", "autocute_compliance_check", "autocute_clip_highlights"} <= tool_names

    cat_resp = mcp_mod.handle_rpc_request({
        "jsonrpc": "2.0", "id": 3, "method": "tools/call",
        "params": {"name": "autocute_list_catalog", "arguments": {}},
    })
    assert cat_resp["result"]["isError"] is False
    cat_data = json.loads(cat_resp["result"]["content"][0]["text"])
    assert "tiktok_punch" in cat_data["audio_master_presets"]
    assert "tiktok_shop" in cat_data["compliance_profiles"]

    comp_resp = mcp_mod.handle_rpc_request({
        "jsonrpc": "2.0", "id": 4, "method": "tools/call",
        "params": {"name": "autocute_compliance_check", "arguments": {"script": "ขาวถาวรใน 3 วัน แอดไลน์", "profile": "tiktok_shop"}},
    })
    comp_data = json.loads(comp_resp["result"]["content"][0]["text"])
    assert comp_data["passed"] is False and comp_data["blocker_count"] >= 2

    # Deterministic fallback highlight selector (no API call)
    segs = [
        {"start": 0.0, "end": 8.0, "text": "ทักทายทุกคน"},
        {"start": 8.0, "end": 18.0, "text": "ซอสเคลือบไก่เผ็ด x2 แค่คลุกก็หอมฉ่ำ"},
        {"start": 18.0, "end": 30.0, "text": "อร่อยเข้มข้นเหมือนที่ร้าน"},
        {"start": 30.0, "end": 42.0, "text": "สรุปวิธีทำง่ายๆ ภายใน 1 นาที"},
    ]
    hls = select_viral_highlights(segs, 42.0, count=2, min_sec=10.0, max_sec=20.0, key_ring=None)
    assert len(hls) == 2
    assert all(h["end"] > h["start"] for h in hls)


def test_kinetic_text_enter_exit_animations(tmp_path: Path):
    from sj88_autocute.cover import append_opening_cover_ass, append_visual_callouts_ass
    from sj88_autocute.subtitles import write_ass
    from sj88_autocute.text_anim import TEXT_ANIM_PRESETS, build_animated_dialogues

    assert {"slide_alt", "slide_lr", "slide_rl", "whip_pan", "slide_up", "drop_in", "zoom_pop", "pop", "none"} <= set(TEXT_ANIM_PRESETS)

    # 1. Exact enter + exit centisecond abutment (zero gap, zero double-draw)
    pair = build_animated_dialogues(
        layer=3, start=0.0, end=3.0, x=540, y=300, align=5,
        width=1080, height=1920, base_tags=r"\fs60", enter_text="ซอสเผ็ด X2",
        preset="slide_lr", role="cover",
    )
    assert len(pair) == 2
    p1_end = pair[0].split(",")[2]
    p2_start = pair[1].split(",")[1]
    assert p1_end == p2_start  # seamless handoff!
    assert r"\move(" in pair[0] and r"\move(" in pair[1]

    # 2. Whip-pan uses kinetic \fax shear on text, NEVER on \p1 vector shapes
    whip_txt = build_animated_dialogues(
        layer=3, start=0.0, end=3.0, x=540, y=300, align=5,
        width=1080, height=1920, base_tags=r"\fs60", enter_text="ต้องลอง!",
        preset="whip_pan", role="cover", is_shape=False,
    )
    whip_shp = build_animated_dialogues(
        layer=1, start=0.0, end=3.0, x=100, y=200, align=7,
        width=1080, height=1920, base_tags=r"\p1", enter_text="m 0 0 l 100 0 100 50 0 50",
        preset="whip_pan", role="cover", is_shape=True,
    )
    assert r"\fax" in whip_txt[0] and r"\fax" in whip_txt[1]
    assert r"\fax" not in whip_shp[0] and r"\move(" in whip_shp[0]

    # 3. Full cover + callouts + karaoke bilingual subtitles emit synchronized enter/exit moves
    ass = tmp_path / "anim_all.ass"
    cues = [{
        "text": "เผ็ดจัดเต็ม ต้องลอง!",
        "secondary_text": "Full spice! Must try!",
        "start": 0.0,
        "end": 1.4,
        "words": [
            {"text": "เผ็ดจัดเต็ม", "start": 0.0, "end": 0.7, "phrase": True},
            {"text": "ต้องลอง!", "start": 0.7, "end": 1.4, "phrase": True},
        ],
    }]
    sub_meta = write_ass(cues, ass, width=1080, height=1920, text_anim="slide_alt", anim_speed="fast")
    assert sub_meta["text_anim"] == "slide_alt"
    cov = append_opening_cover_ass(
        ass, width=1080, height=1920, duration=10.0,
        lines=["ซอสเคลือบไก่", "เผ็ด X2", "ลองยัง!"],
        style="quality_red_ticket", animate=True, text_anim="slide_alt",
    )
    assert cov["text_anim"] == "slide_alt"
    cals = append_visual_callouts_ass(
        ass, width=1080, height=1920,
        callouts=[{"start": 3.5, "end": 6.0, "text": "ทำง่ายมากกก"}],
        animate=True, text_anim="whip_pan",
    )
    assert len(cals) == 1
    content = ass.read_text(encoding="utf-8")
    # Every moving element splits into enter/hold & exit; opening cover starts solid at Frame 0 (\pos) and flies OUT (\move)!
    assert content.count(r"\move(") >= 16
    cover_l1 = [ln for ln in content.splitlines() if ln.startswith("Dialogue: 3,") and "ซอสเคลือบไก่" in ln]
    assert len(cover_l1) == 2
    assert cover_l1[0].startswith("Dialogue: 3,0:00:00.00,") and r"\pos(" in cover_l1[0] and r"\move(" not in cover_l1[0]
    assert r"\move(" in cover_l1[1]
    # Exit phase of karaoke subtitle must NOT reset \kf tags
    sub_lines = [ln for ln in content.splitlines() if ln.startswith("Dialogue: 0,") and "ต้องลอง!" in ln]
    assert len(sub_lines) == 2
    assert r"\kf" in sub_lines[0] and r"\kf" not in sub_lines[1]
