from pathlib import Path
import re
import shutil

import pytest

from sj88_autocute.locked_captions import write_ass
from sj88_autocute.subtitles import detect_thai_font


@pytest.mark.skipif(not shutil.which("ffmpeg"), reason="Requires FFmpeg with libass")
def test_timed_thai_and_english_wrap_at_words(tmp_path):
    font, _, font_file = detect_thai_font()
    if not font_file or not Path(font_file).is_file():
        pytest.skip("A renderable Thai font is required")
    cues = [
        dict(
            text="พอเอาออกมาข้างนอก เม็ดดูใสขึ้นเลย",
            secondary_text="Step outside and the globes look clearer.",
            start=0.08,
            end=2.02,
        ),
        dict(text="ใครสนใจ", secondary_text="Interested?", start=2.02, end=3.34),
    ]
    file = tmp_path / "caption.ass"
    proof = write_ass(cues, file, width=1080, height=1920, font_family=font, font_ttf=font_file)
    rows = [
        line.split(",", 9)
        for line in file.read_text(encoding="utf8").splitlines()
        if line.startswith("Dialogue:")
    ]
    assert [row[1:3] for row in rows] == [["0:00:00.08", "0:00:02.02"]] * 2 + [
        ["0:00:02.02", "0:00:03.34"]
    ] * 2
    for cue, th, en in zip(cues, rows[::2], rows[1::2]):
        for target, txt in [(cue["text"], th[9]), (cue["secondary_text"], en[9])]:
            normalized = re.sub(r"^\{[^}]+\}", "", txt).replace(r"\N", "")
            assert "".join(normalized.split()) == "".join(target.split())
    first, last = proof["measurements"]
    assert len(first["thai_lines"]) == 2
    assert first["thai_fs"] >= 75
    assert first["english_fs"] >= 45
    assert last["thai_fs"] == 140
    assert first["thai_bottom"] < first["english_bottom"] < 0.8 * 1920


def test_disallows_unexpected_animation_mode(tmp_path):
    with pytest.raises(ValueError, match="static timed cues"):
        write_ass([], tmp_path / "not-written.ass", width=1080, height=1920, animate=True)
