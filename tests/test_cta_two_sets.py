from fractions import Fraction
from types import SimpleNamespace

import numpy as np
import pytest

from scripts.autocute_workflow import atomic_json
from scripts.cta_two_sets_media import (
    cut_candidates,
    omit_final_ass,
    reference_index,
    spoken_basket,
)
from scripts.cta_two_sets_workflow import FOLDERS, discover, verify_contents
from sj88_autocute.locked_voice import CTA, sha_file
from sj88_autocute.locked_voice_media import RATE, clean


def test_spoken_cta_is_anchored_after_the_product():
    product = clean("ไฟหัวเสาตั้งที่มุมสวนได้เลย")
    anchors = [(0.2, 2.1, product), (2.6, 4.3, clean(CTA))]
    start, phrase, before, match = spoken_basket(anchors)
    assert start == pytest.approx(2.6)
    assert phrase == clean(CTA)
    assert before == product
    assert match == 1.0


def test_repeated_or_missing_basket_invitation_is_rejected():
    neutral = clean("วางไฟไว้ข้างทางเดินสวน")
    with pytest.raises(ValueError, match="earlier basket"):
        spoken_basket([(0, 2, clean(CTA)), (2, 4, neutral), (4, 6, clean(CTA))])
    with pytest.raises(ValueError, match="does not contain"):
        spoken_basket([(0, 3, neutral)])


def test_cut_uses_frame_boundary_in_real_pause():
    video = SimpleNamespace(pts=tuple(Fraction(n, 30) for n in range(150)))
    audio = np.full(RATE * 5, 0.18, dtype=np.float32)
    audio[int(2.61 * RATE) : int(3.05 * RATE)] = 0
    candidate = cut_candidates(video, audio, 3.06)[0]
    assert 2.62 < candidate["seconds"] < 3.03
    assert float(video.pts[candidate["frame"]]) == candidate["seconds"]
    assert cut_candidates(video, np.full_like(audio, 0.18), 3.06) == []


def test_subtitle_edit_removes_only_the_two_cta_events(tmp_path):
    source, out = tmp_path / "full.ass", tmp_path / "product.ass"
    source.write_text(
        "[Events]\n"
        "Dialogue: 0,0:00:01.00,0:00:02.80,Default,,0,0,0,,ใช้ไฟในสวน\n"
        "Dialogue: 1,0:00:01.00,0:00:02.80,Default,,0,0,0,,Light your garden.\n"
        "Dialogue: 0,0:00:03.00,0:00:05.00,Default,,0,0,0,,ใครสนใจ กดตะกร้า\\Nด้านล่างได้เลยนะ\n"
        "Dialogue: 1,0:00:03.00,0:00:05.00,Default,,0,0,0,,Interested? Tap the basket below.\n",
        encoding="utf-8",
    )
    omit_final_ass(source, out, 3.0, 3.18)
    text = out.read_text(encoding="utf-8")
    assert text.count("Dialogue:") == 2
    assert text.count("0:00:03.18") == 2
    assert "ใช้ไฟในสวน" in text and "Light your garden." in text
    assert "ตะกร้า" not in text and "basket" not in text


def test_reference_is_selected_by_verified_mp4_bytes(tmp_path):
    captions = [
        {
            "start": 8,
            "end": 9,
            "text": "ใช้ไฟในสวน",
            "secondary_text": "Light your garden.",
        },
        {
            "start": 9.2,
            "end": 12,
            "text": CTA,
            "secondary_text": "Interested? Tap the basket below.",
        },
    ]
    file = tmp_path / "reference.json"
    item = {
        "video_sha256": "matched-hash",
        "clip": 1,
        "video_path": str(tmp_path / "mp4" / "file.mp4"),
        "cta": {"passed": True},
        "captions": captions,
    }
    atomic_json(file, {"status": "PASS", "outputs": [item]})
    match = reference_index([file], ["matched-hash", "different"])
    assert set(match) == {"matched-hash"}
    assert match["matched-hash"]["start"] == 9.2
    atomic_json(file, {"status": "BLOCKED", "outputs": [item]})
    assert reference_index([file], ["matched-hash"]) == {}


def test_only_mp4_leaf_files_are_discovered(tmp_path):
    (tmp_path / "คลิป.MP4").write_bytes(b"mp4")
    (tmp_path / "other.txt").touch()
    (tmp_path / "folder").mkdir()
    (tmp_path / "folder" / "lower.mp4").touch()
    assert [p.name for p in discover(tmp_path)] == ["คลิป.MP4"]


def test_release_readback_rejects_changed_or_extra_files(tmp_path):
    files = []
    for name in FOLDERS:
        location = tmp_path / name
        location.mkdir()
        path = location / "item.mp4"
        path.write_bytes(name.encode())
        files.append(path)
    a, b = files
    row = {
        "a_path": str(a),
        "b_path": str(b),
        "a_hash": sha_file(a),
        "b_hash": sha_file(b),
    }
    verify_contents(tmp_path, [row])
    b.write_bytes(b"modified")
    with pytest.raises(ValueError, match="SHA-256"):
        verify_contents(tmp_path, [row])
    (b.parent / "unknown.mp4").touch()
    with pytest.raises(ValueError, match="รายการตรวจ"):
        verify_contents(tmp_path, [row])
