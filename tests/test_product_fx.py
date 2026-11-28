"""Product FX (sparkle / shine / flame): validation, phrase anchoring, ASS rows and a real libass burn."""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import numpy as np
from PIL import Image
import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "src"))

from sj88_autocute.config import find_tool  # noqa: E402
from sj88_autocute.cover import (  # noqa: E402
    PRODUCT_FX_KINDS, anchor_time, append_product_fx_ass, fx_view_for_output, normalize_fx_events,
)

CUES = [
    {"start": 0.0, "end": 1.0, "text": "บะหมี่ชามนี้"},
    {"start": 1.0, "end": 1.86, "text": "ต้องมีไก่ทอด"},
    {"start": 14.68, "end": 15.07, "text": "ยกด้วย"},
    {"start": 15.07, "end": 15.52, "text": "ตะเกียบ"},
]


def _event(kind: str, **overrides) -> dict:
    event = {"kind": kind, "start": 5.0, "dur": 1.2, "box": [0.1, 0.2, 0.6, 0.7]}
    event.update(overrides)
    return event


def test_kinds_and_view_mapping():
    assert PRODUCT_FX_KINDS == ("sparkle", "shine", "flame")
    assert fx_view_for_output((1080, 1920), (1080, 1920), (1080, 1920), (0.5, 0.5)) == (0.0, 0.0, 1.0, 1.0)
    # a 1:1 export of a portrait source shows the middle 1080/1920 of the height, shifted by the reframe centre
    top, bottom = 0.5 - 0.28125, 0.5 + 0.28125
    assert fx_view_for_output((1080, 1920), (1080, 1920), (1080, 1080), (0.5, 0.5)) == pytest.approx((0.0, top, 1.0, bottom))
    assert fx_view_for_output((1080, 1920), (1080, 1920), (1080, 1080), (0.5, 0.3)) == pytest.approx((0.0, 0.01875, 1.0, 0.58125))


def test_at_phrase_resolves_against_cues_not_raw_asr_words():
    assert anchor_time(CUES, "ยกด้วยตะเกียบ") == 14.68  # spans two cues
    assert anchor_time(CUES, "ต้องมีไก่ทอด") == 1.0
    assert anchor_time(CUES, "กิ่น") is None
    # the match has to start in the first cue of the run: never report an earlier, unrelated cue
    assert anchor_time([{"start": 0.0, "text": "บะหมี่ชามนี้"}, {"start": 9.0, "text": "จัดเต็ม"}], "ชามนี้จัดเต็ม") == 0.0
    assert anchor_time([{"start": 0.0, "text": "บะหมี่ชามนี้"}, {"start": 9.0, "text": "จัดเต็ม"}], "เนี้ยจัดเต็ม") is None
    assert anchor_time([(0.0, 1.0, "ยกด้วย"), (1.0, 1.4, "ตะเกียบ")], "ยกด้วยตะเกียบ") == 0.0  # Whisper anchor tuples


def test_normalize_drops_what_cannot_be_drawn():
    raw = [
        _event("sparkle", start=None, at="ยกด้วยตะเกียบ", offset=-0.2),
        _event("flame", start=None, at="ไม่มีคำนี้"),          # phrase not spoken
        _event("laser"),                                        # unknown kind
        _event("shine", box=[0.6, 0.7, 0.1, 0.2]),              # inverted box
        _event("flame", start=23.0, dur=3.0),                   # clipped to the clip end
        "junk",
    ]
    events = normalize_fx_events(raw, duration=23.2, cues=CUES)
    assert [e["kind"] for e in events] == ["sparkle", "flame"]
    assert events[0]["start"] == 14.48 and events[0]["at"] == "ยกด้วยตะเกียบ" and events[0]["end"] == 15.68
    assert events[1] == {**events[1], "start": 23.0, "end": 23.2, "count": 7}
    assert normalize_fx_events([_event("flame", start=23.15)], duration=23.2) == []  # under 0.2 s left


def _rows(kind: str, **overrides) -> list[str]:
    from sj88_autocute.cover import product_fx

    event = normalize_fx_events([_event(kind, **overrides)], duration=30.0)[0]
    to_px = lambda u, v: (round(u * 1080), round(v * 1920))  # noqa: E731
    builder = {"sparkle": product_fx._sparkle_rows, "shine": product_fx._shine_rows, "flame": product_fx._flame_rows}[kind]
    return builder(event, to_px, 1080, 1920)


def test_sparkles_twinkle_inside_the_box_and_the_first_lands_on_the_beat():
    rows = _rows("sparkle", count=9)
    assert len(rows) == 9
    assert rows[0].startswith("Dialogue: 0,0:00:05.00,")  # first twinkle exactly at `start`
    assert all(row.startswith("Dialogue: 0,") and ",SJ88FX,," in row for row in rows)
    assert all(r"\p1\bord" in row and r"\fscx0\fscy0" in row and r"\t(0,150,\fscx118\fscy118)" in row for row in rows)
    for row in rows:
        x, y = (int(v) for v in row.split(r"\pos(")[1].split(")")[0].split(","))
        assert 108 <= x <= 648 and 384 <= y <= 1344  # inside the box (8 % inset)


def test_events_follow_a_moving_subject_through_box_end():
    twinkles = _rows("sparkle", count=12, box=[0.0, 0.0, 0.2, 0.2], box_end=[0.8, 0.8, 1.0, 1.0])
    xs = sorted(int(row.split(r"\pos(")[1].split(",")[0]) for row in twinkles)
    assert xs[0] < 0.25 * 1080 and xs[-1] > 0.35 * 1080  # late twinkles drifted right of the start box
    flames = _rows("flame", count=6, box=[0.0, 0.4, 0.2, 0.6], box_end=[0.8, 0.4, 1.0, 0.6])
    ends = sorted(int(row.split(r"\move(")[1].split(")")[0].split(",")[0]) for row in flames)
    assert ends[0] < 0.3 * 1080 and ends[-1] > 0.7 * 1080


def test_shine_and_flame_rows():
    sheen, sweep = _rows("shine")
    assert r"\blur" in sheen and " b " in sheen and sheen.rstrip().endswith("-281 0")  # blurred ellipse body
    assert r"\frz-26" in sweep and r"\clip(" in sweep and r"\fad(" in sweep
    assert float(sweep.split(r"\move(")[1].split(",")[0]) < 108  # the sweep starts outside the box...
    assert float(sweep.split(r"\move(")[1].split(")")[0].split(",")[2]) > 648  # ...and ends on the far side
    flames = _rows("flame", count=6, dur=1.2)
    outer, inner = flames[0::2], flames[1::2]
    assert len(outer) == len(inner) and 12 <= len(outer) <= 18  # 6 flames x 2-3 cycles each
    assert all("&H1E5AFF&" in row and r"\t(0,660,\fscx48\fscy36)" in row for row in outer)  # red-orange body
    assert all("&H3CE2FF&" in row for row in inner)  # yellow core


HEADER = (
    "[Script Info]\nScriptType: v4.00+\nWrapStyle: 2\nScaledBorderAndShadow: yes\nPlayResX: 320\nPlayResY: 180\n\n"
    "[V4+ Styles]\nFormat: Name,Fontname,Fontsize,PrimaryColour,SecondaryColour,OutlineColour,BackColour,Bold,Italic,"
    "Underline,StrikeOut,ScaleX,ScaleY,Spacing,Angle,BorderStyle,Outline,Shadow,Alignment,MarginL,MarginR,MarginV,Encoding\n"
    "Style: Default,Bai Jamjuree,20,&H00FFFFFF&,&H00FFFFFF&,&H00271811&,&HC7000000&,1,0,0,0,100,100,0,0,3,2,0,5,2,2,0,1\n\n"
    "[Events]\nFormat: Layer,Start,End,Style,Name,MarginL,MarginR,MarginV,Effect,Text\n"
    "Dialogue: 1,0:00:00.00,0:00:01.00,Default,,0,0,0,,{\\an5\\pos(160,90)}x\n"
)


def test_rows_go_below_the_subtitles_and_libass_draws_them(tmp_path: Path):
    ass = tmp_path / "fx.ass"
    ass.write_text(HEADER, encoding="utf-8")
    applied = append_product_fx_ass(
        ass, width=320, height=180,
        events=normalize_fx_events([_event("sparkle", start=0.0, count=4, size=0.6)], duration=2.0),
    )
    assert len(applied) == 1 and "seed" not in applied[0]
    lines = ass.read_text(encoding="utf-8").splitlines()
    assert "Style: SJ88FX," in lines[lines.index(next(l for l in lines if l.startswith("Format: Name,"))) + 1]
    first_fx = next(i for i, line in enumerate(lines) if line.startswith("Dialogue: 0,") and ",SJ88FX,," in line)
    assert first_fx < next(i for i, line in enumerate(lines) if line.endswith("}x"))  # drawn underneath the text

    ffmpeg = find_tool("ffmpeg")
    still = tmp_path / "dark.png"
    Image.new("RGB", (320, 180), (30, 30, 30)).save(still)
    ass_opt = str(ass).replace("\\", "/").replace(":", r"\:")
    shot = tmp_path / "shot.png"
    subprocess.run([ffmpeg, "-hide_banner", "-loglevel", "error", "-y", "-loop", "1", "-framerate", "30", "-i", str(still),
                    "-ss", "0.3", "-frames:v", "1", "-vf", f"ass='{ass_opt}'", str(shot)], check=True)
    luma = np.asarray(Image.open(shot).convert("L"), dtype=np.float32)
    box = luma[round(0.2 * 180):round(0.7 * 180), round(0.1 * 320):round(0.6 * 320)]
    assert box.max() > 200 and luma[:20, :20].max() < 40  # a white twinkle inside the box, frame untouched elsewhere
