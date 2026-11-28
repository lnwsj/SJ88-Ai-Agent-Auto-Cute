"""Original-speech mode: dead-air sections, shot plan, trimmed speech track, FFmpeg 9 graph files, alignment gaps (real FFmpeg, tiny clips)."""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "src"))
sys.path.insert(0, str(REPO_ROOT / ".agents" / "skills" / "sj88-auto-cute" / "scripts"))

from sj88_autocute.audio_dsp import (  # noqa: E402
    MIN_GAP, MIN_SHOT, kept_sections, plan_speech, prepare_original_media, shot_plan, speech_sections,
    to_output_time, to_source_time, trim_speech_audio, vad_segments,
)
from sj88_autocute.config import find_tool  # noqa: E402
from sj88_autocute.media import RENDER_SHOTS, filter_complex_args, media_duration, render_cut  # noqa: E402
from sj88_autocute.pipeline.helpers import _draft_vision, stock_sfx_events  # noqa: E402
from sj88_autocute.subtitles import _TimeMap, build_cues  # noqa: E402
from tts_only_asr import chunk_bounds  # noqa: E402
from tts_only_speech import is_speech, speech_plan  # noqa: E402

FFMPEG = find_tool("ffmpeg")


@pytest.fixture(scope="module")
def bursts(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """160x284 clip, 30 fps, 6 s: three 1.2 s tone bursts (0, 2, 4 s) separated by 0.8 s of silence."""
    path = tmp_path_factory.mktemp("speech") / "bursts.mp4"
    subprocess.run([FFMPEG, "-v", "error", "-y", "-f", "lavfi", "-i", "testsrc2=s=160x284:r=30:d=6", "-f", "lavfi", "-i",
                    "aevalsrc=0.6*sin(2*PI*440*t)*between(mod(t\\,2)\\,0\\,1.2):s=48000:d=6", "-shortest",
                    "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", str(path)], check=True)
    return path


BURSTS = [(0.02, 1.18), (2.02, 3.18), (4.02, 5.18)]  # where a recogniser would put the three bursts


# ------------------------------------------------------------------ kept sections and the dead-air cuts
def test_short_pauses_stay_and_long_ones_are_shortened_to_keep_gap():
    speech = speech_sections([(1.0, 3.0), (3.4, 5.0), (7.0, 8.0)], 10.0)
    assert speech["sections"] == [[0.8, 5.15], [6.8, 8.45]]        # lead-in before the first word, TAIL after the last
    assert speech["cuts"] == [{"out": 4.35, "from": 5.15, "to": 6.8, "removed": 1.65}]
    assert speech["speech_seconds"] == 5.0 and speech["kept_seconds"] == 6.0
    assert speech["head"] == 0.8 and speech["tail"] == pytest.approx(1.55)
    assert len(speech_sections([(1, 3), (3 + MIN_GAP, 5)], 10)["cuts"]) == 0   # a pause of exactly MIN_GAP is kept
    assert len(speech_sections([(1, 3), (3 + MIN_GAP + 0.01, 5)], 10)["cuts"]) == 1


def test_a_short_passage_between_two_cuts_gets_some_pause_back_and_never_overlaps():
    speech = speech_sections([(0.5, 4.0), (6.0, 6.4), (9.0, 12.0)], 14.0)
    first, short, last = speech["sections"]
    assert short == [5.8, 7.2] and short[1] - short[0] == pytest.approx(MIN_SHOT)   # 0.4 s of speech + its pauses + 0.6 s more
    assert first[1] < short[0] < short[1] < last[0]                                 # ordered, never overlapping
    assert speech["cuts"] == [{"out": 3.85, "from": 4.15, "to": 5.8, "removed": 1.65},
                              {"out": 5.25, "from": 7.2, "to": 8.8, "removed": 1.6}]
    assert speech["kept_seconds"] == pytest.approx(8.9)


def test_without_speech_the_whole_clip_is_kept():
    speech = speech_sections([], 7.25)
    assert speech["sections"] == [[0.0, 7.25]] and speech["cuts"] == [] and speech["kept_seconds"] == 7.25


def test_source_and_output_times_map_both_ways():
    sections = [[0.5, 3.0], [4.0, 6.0], [7.5, 9.0]]
    for start, end in sections:
        for when in (start + 0.01, (start + end) / 2, end - 0.01):
            assert to_source_time(sections, to_output_time(sections, when)) == pytest.approx(when, abs=1e-9)
    assert to_output_time(sections, 3.6) == 2.5                     # inside a removed pause -> the junction
    assert to_output_time(sections, 20.0) == 6.0 and to_source_time(sections, 20.0) == 9.0


# ------------------------------------------------------------------ shot plan
def test_shots_tile_the_sections_inside_the_length_window():
    plan = shot_plan([[0.0, 13.0], [14.0, 16.5]], seg_min=2.4, seg_max=4.2)
    assert [(s["start"], s["len"]) for s in plan] == [(0.0, 3.25), (3.25, 3.25), (6.5, 3.25), (9.75, 3.25), (14.0, 2.5)]
    assert shot_plan([[0.0, 1.3]], seg_min=2.4, seg_max=4.2) == [{"src": 0, "start": 0.0, "len": 1.3}]   # shorter than seg_min: whole


def test_inner_boundaries_go_to_the_quietest_point_near_the_ideal_place():
    envelope = np.zeros(1000) - 20.0
    envelope[650:660] = -60.0                                         # a pause at 6.50–6.60 s
    plan = shot_plan([[0.0, 10.0]], seg_min=2.4, seg_max=4.2, envelope=envelope)
    assert [s["start"] for s in plan] == [0.0, 2.86, 6.5]             # ideal 3.33 / 6.67: the second one lands in the pause
    assert all(2.4 <= s["len"] <= 4.2 for s in plan)


def test_shot_plan_without_a_pause_cuts_at_the_ideal_places():
    plan = shot_plan([[0.0, 6.0]], seg_min=1.0, seg_max=2.0)
    assert sum(s["len"] for s in plan) == 6.0 and [s["len"] for s in plan] == [2.0, 2.0, 2.0]


# ------------------------------------------------------------------ real FFmpeg: trimmed track, A/V lengths, graph files
def test_trimmed_speech_track_has_exactly_the_kept_duration(bursts: Path, tmp_path: Path):
    speech = speech_sections(BURSTS, 6.0)
    assert speech["sections"] == [[0.0, 1.4], [1.82, 3.33], [3.82, 5.63]]   # the first passage borrows 0.07 s of its pause
    wav = tmp_path / "voice_raw.wav"
    assert trim_speech_audio(bursts, speech["sections"], wav) == pytest.approx(4.72, abs=0.03)
    assert media_duration(wav) == pytest.approx(4.72, abs=0.03)


def test_cut_video_and_trimmed_track_have_the_same_length(bursts: Path, tmp_path: Path):
    sections = speech_sections(BURSTS, 6.0)["sections"]
    plan = {"segments": shot_plan(sections, seg_min=1.0, seg_max=2.0), "seconds": 4.72}
    cut = tmp_path / "cut_base.mp4"
    render_cut({0: bursts}, plan, cut, 160, 284, fps=30, color_grade=False, motion="none", transition="cut")
    wav = tmp_path / "voice.wav"
    trim_speech_audio(bursts, sections, wav, reduce_noise=False)
    assert media_duration(cut) == pytest.approx(media_duration(wav), abs=0.1)    # within three frames of 30 fps
    shots = RENDER_SHOTS[str(cut.resolve())]
    assert [s["start"] for s in shots] == [0.0, 1.82, 3.82] and [round(s["out_start"], 2) for s in shots] == [0.0, 1.4, 2.91]


def test_vad_runs_in_its_own_process_and_reports_a_detector(bursts: Path):
    segments, detector = vad_segments(bursts)
    assert detector in {"silero", "energy"} and isinstance(segments, list)   # tones are not speech: Silero may hear nothing
    if detector == "energy":
        assert segments


def test_ffmpeg_9_reads_long_filter_graphs_from_a_file(tmp_path: Path):
    assert filter_complex_args("[0:a]volume=0.5[o]") == ["-filter_complex", "[0:a]volume=0.5[o]"]
    graph = ";".join(f"[{i}:a]volume=1.0[o{i}]" for i in range(600))
    args = filter_complex_args(graph, tmp_path)
    assert args[0] == "-/filter_complex" and Path(args[1]).read_text(encoding="utf-8") == graph


def test_prepare_original_media_cuts_silence_on_this_ffmpeg(bursts: Path, tmp_path: Path):
    prepared, wav16 = tmp_path / "prepared.mp4", tmp_path / "prepared16k.wav"
    meta = prepare_original_media(bursts, prepared, wav16)
    assert meta["silence_cut_applied"] and 3.8 < meta["processed_duration"] < 4.9     # 6 s minus most of three 0.8 s pauses
    assert len(meta["kept_sections"]) == 3 and sum(e - s for s, e in meta["kept_sections"]) == pytest.approx(meta["processed_duration"], abs=0.1)
    assert [(round(a, 3), round(b, 3)) for a, b in kept_sections("silence_start: 1.2\nsilence_end: 2.0\n", 6.0)] == [(0.0, 1.32), (1.88, 6.0)]


def test_plan_speech_follows_the_trim_and_shot_flags(bursts: Path):
    plan = speech_plan("bursts", {"input": str(bursts), "args": ["--no-trim-silence", "--seg-min", "1", "--seg-max", "2"]})
    assert plan["sections"] == [[0.0, 6.0]] and plan["cuts"] == [] and [s["len"] for s in plan["segments"]] == [2.0, 2.0, 2.0]
    assert is_speech({"audio": "speech"}) and not is_speech({"audio": "tts"}) and not is_speech({})
    trimmed = plan_speech(bursts, seg_min=1.0, seg_max=2.0)
    assert trimmed["detector"] == "silero" and trimmed["kept_seconds"] <= 6.0 + 1e-6


# ------------------------------------------------------------------ alignment: word by word (subtitles.word_align)
def test_unheard_display_words_are_spread_over_the_real_time_gap():
    from sj88_autocute.subtitles import build_lines

    anchors = [(0.0, 0.5, "สวัสดี"), (3.0, 3.5, "ผม")]                 # the recogniser never heard "ครับ"
    tmap = _TimeMap(anchors, 12, display_clean="สวัสดีครับผม")
    tmap.set_tokens([(w, a, b) for line in build_lines("สวัสดี ครับ ผม", 15, wordsub=True) for (w, a, b, _nf) in line])  # as build_cues does
    assert tmap.t(0) == 0.0 and tmap.t(10) == 3.0 and tmap.t(12) == 3.75        # the last word lingers 0.25 s past its heard end
    assert (tmap.heard(0), tmap.heard(7), tmap.heard(10)) == (True, False, True)
    assert 0.5 < tmap.t(7) < tmap.t(9) < 3.0                           # spread over the gap, never bunched on one boundary
    words = build_cues("สวัสดี ครับ ผม", anchors, 15, wordsub=True)[0]["words"]
    assert [w["text"] for w in words] == ["สวัสดี", "ครับ", "ผม"] and [w["heard"] for w in words] == [True, False, True]
    assert words[0]["end"] <= words[1]["start"] < words[1]["end"] <= words[2]["start"]


def test_heard_words_keep_their_exact_times_when_the_anchors_are_contiguous():
    anchors = [(0.0, 0.5, "สวัสดี"), (0.5, 1.0, "ผม")]
    words = build_cues("สวัสดี ครับ ผม", anchors, 15, wordsub=True)[0]["words"]
    assert [(w["text"], w["start"], w["end"]) for w in (words[0], words[2])] == [("สวัสดี", 0.0, 0.5), ("ผม", 0.5, 1.25)]
    assert not words[1]["heard"] and 0.3 <= words[1]["start"] < words[1]["end"] <= 0.5   # a short slot before the next word


def test_word_aligner_pairs_repeats_in_order_and_skips_fillers():
    from sj88_autocute.subtitles.word_align import heard_pairs, word_times

    display = ["ไป", "มา", "ไป", "กิน"]
    anchors = [(0.0, 0.3, "ไป"), (0.4, 0.6, "อ่า"), (1.0, 1.3, "มา"), (1.5, 1.6, "อืม"), (2.0, 2.3, "ไป"), (2.4, 2.6, "กับ"), (3.0, 3.4, "กิน")]
    assert heard_pairs(display, anchors) == [(0.0, 0.3), (1.0, 1.3), (2.0, 2.3), (3.0, 3.4)]
    times = word_times(display, anchors)
    assert [heard for _s, _e, heard in times] == [True, True, True, True] and all(e - s >= 0.06 for s, e, _h in times)


def test_word_aligner_prefers_a_real_word_over_a_squeezed_hallucination():
    from sj88_autocute.subtitles.word_align import heard_pairs

    real = [(20.28, 20.50, "ผม"), (20.50, 21.36, "แนะนำตัว"), (21.68, 22.01, "เลย")]
    junk = [(24.48, 24.50, "ผม"), (24.49, 24.51, "แนะนำตัว"), (24.50, 24.52, "เลย")]   # 0.02 s each: not speech
    assert heard_pairs(["ผม", "แนะนำ", "เลย"], real + junk) == [(20.28, 20.5), (20.5, 21.36), (21.68, 22.01)]


def test_word_aligner_interpolates_unheard_words_and_never_collapses():
    from sj88_autocute.subtitles.word_align import word_times

    times = word_times(["ก", "ข", "ค", "ง", "จ"], [(0.0, 0.4, "ก"), (5.0, 5.5, "จ")])
    assert [round(s, 3) for s, _e, _h in times] == pytest.approx([0.0, 1.505, 2.67, 3.835, 5.0])
    assert [h for _s, _e, h in times] == [True, False, False, False, True] and all(e - s >= 0.06 for s, e, _h in times)
    squeezed = word_times(["ก", "ข", "ค"], [(0.0, 0.4, "ก"), (0.4, 0.9, "ค")])
    assert all(e - s >= 0.04 for s, e, _h in squeezed) and squeezed[2][:2] == (0.4, 1.15)  # the heard word keeps its start
    trailing = word_times(["ก", "ข", "ค"], [(1.0, 1.5, "ค")])                            # leading words nobody heard
    assert trailing[2][:2] == (1.0, 1.75) and all(0.0 <= s < e <= 1.0 for s, e, _h in trailing[:2])


def test_words_are_held_until_the_next_one_so_subtitles_do_not_blink_in_a_pause():
    from sj88_autocute.subtitles.word_align import word_times

    anchors = [(0.0, 0.5, "ก"), (1.3, 1.6, "ข"), (3.0, 3.4, "ค"), (3.6, 4.0, "ง")]
    times = word_times(["ก", "ข", "ค", "ง"], anchors)
    assert [(round(s, 2), round(e, 2)) for s, e, _h in times] == [(0.0, 1.3), (1.3, 1.85), (3.0, 3.6), (3.6, 4.25)]
    # 0.8 s before the next word: held until it starts | 1.4 s pause: lingers 0.25 s | 0.2 s: held | last word: lingers 0.25 s
    cue = build_cues("ก ข ค ง", anchors, 8, wordsub=True)[0]                  # a cue ends with its last word
    assert (cue["start"], cue["end"]) == (0.0, 4.25)


def test_a_word_timed_cue_is_never_shorter_than_half_a_second_when_a_pause_is_next_to_it():
    anchors = [(0.0, 1.0, "ไฟแต่งสวน"), (1.0, 1.08, "สวย"), (1.08, 1.14, "มาก"), (1.14, 1.2, "เลย"), (3.0, 4.0, "แนะนำเลย")]
    cues = build_cues("ไฟแต่งสวน สวยมากเลย แนะนำเลย", anchors, 15, wordsub=True)
    # "สวยมากเลย" was recognised in 0.20 s + 0.25 s hold = 0.45 s: it borrows 0.05 s from the pause before "แนะนำเลย"
    assert [(c["text"], round(c["start"], 2), round(c["end"], 2)) for c in cues] == [
        ("ไฟแต่งสวน", 0.0, 1.0), ("สวยมากเลย", 1.0, 1.5), ("แนะนำเลย", 3.0, 4.25)]
    assert (cues[1]["words"][0]["start"], cues[1]["words"][-1]["end"]) == (1.0, 1.5)


def test_a_flash_cue_between_two_contiguous_cues_borrows_from_the_longer_neighbour():
    anchors = [(0.0, 1.0, "ไฟแต่งสวน"), (1.0, 1.08, "สวย"), (1.08, 1.14, "มาก"), (1.14, 1.22, "เลย"), (1.47, 3.0, "แนะนำ"), (3.0, 3.4, "เลย")]
    cues = build_cues("ไฟแต่งสวน สวยมากเลย แนะนำเลย", anchors, 15, wordsub=True)
    # no pause anywhere: "สวยมากเลย" (0.47 s) takes 0.03 s from the start of "แนะนำเลย" (2.18 s -> 2.15 s)
    assert [(c["text"], round(c["start"], 2), round(c["end"], 2)) for c in cues] == [
        ("ไฟแต่งสวน", 0.0, 1.0), ("สวยมากเลย", 1.0, 1.5), ("แนะนำเลย", 1.5, 3.65)]
    assert cues[2]["words"][0]["start"] == 1.5


def test_a_word_never_runs_into_the_next_one_and_cues_never_overlap():
    from sj88_autocute.subtitles.word_align import word_times

    # two recogniser passes stamped "เนี่ย" twice: a long drawn-out one and a short duplicate that starts inside it
    assert word_times(["ก", "ข"], [(0.0, 2.0, "ก"), (1.0, 1.2, "ข")]) == [(0.0, 1.0, True), (1.0, 1.45, True)]
    anchors = [(0.0, 1.0, "ไฟแต่งสวน"), (1.0, 1.3, "สวย"), (1.3, 1.6, "มาก"), (1.6, 2.6, "เลย"), (2.0, 2.3, "แนะนำ"), (2.3, 2.6, "เลย")]
    cues = build_cues("ไฟแต่งสวน สวยมากเลย แนะนำเลย", anchors, 15, wordsub=True)
    assert [(c["text"], round(c["start"], 2), round(c["end"], 2)) for c in cues] == [
        ("ไฟแต่งสวน", 0.0, 1.0), ("สวยมากเลย", 1.0, 2.0), ("แนะนำเลย", 2.0, 2.85)]
    assert all(cues[i]["end"] <= cues[i + 1]["start"] + 1e-9 and cues[i]["end"] - cues[i]["start"] >= 0.5 - 1e-9 for i in range(len(cues) - 1))
    # a cue that cannot give up its tail (it would fall under half a second) makes the next one wait instead
    tight = build_cues("ไฟแต่งสวน สวยมากเลย แนะนำเลย", [(0.0, 1.0, "ไฟแต่งสวน"), (1.0, 1.3, "สวย"), (1.3, 1.6, "มาก"), (1.6, 2.6, "เลย"),
                                                       (2.0, 2.3, "แนะนำ"), (2.3, 2.6, "เลย")], 15, wordsub=True)
    assert tight[2]["start"] >= tight[1]["end"] and tight[2]["end"] - tight[2]["start"] >= 0.5 - 1e-9


def test_word_anchors_never_run_backwards_on_overlapping_chunks():
    from tts_only_asr import word_anchors

    anchors = word_anchors({"chunks": [{"text": "ก ข", "timestamp": [0.0, 1.0]}, {"text": "ค", "timestamp": [0.5, 0.6]}]})
    assert anchors == [(0.0, 0.5, "ก"), (0.5, 1.0, "ข"), (1.0, 1.02, "ค")]


# ------------------------------------------------------------------ draft data and stock SFX of the speech branch
def test_draft_vision_and_stock_sfx_events():
    draft = {"product_name": "ไฟ", "raw_script": "ก", "cover_lines": ["a"], "visual_callouts": [{"start": 3.3, "end": 5}],
             "product_boxes": [{"box": [0, 0, 1, 1]}], "fx": [], "censor": [], "social_pack": {"caption": "x"}}
    vision = _draft_vision(draft)
    assert vision["script"] == "ก" and vision["product_boxes"] == draft["product_boxes"] and _draft_vision({})["script"] == ""
    cfg = SimpleNamespace(cover_duration_mode="intro_3s", cover_duration=3.0, enable_cover=True, basket_cta="กดตะกร้า")
    events = stock_sfx_events(cfg, ["a"], [{"start": 3.3}, {"start": 1.0}], [0.0, 3.0, 6.0, 9.0], 12.0)
    assert events == [(0.04, "impact_sub"), (2.56, "whoosh_out"), (3.0, "impact_sub"), (6.0, "whoosh"), (9.0, "whoosh"),
                      (3.3, "pop"), (8.34, "riser"), (8.8, "ding_cta")]


def test_chunk_boundaries_sit_in_pauses_and_never_exceed_the_window():
    pauses = [(5.0, 6.0), (11.5, 12.0), (18.0, 18.4), (26.0, 27.0)]
    bounds = chunk_bounds(30.0, pauses, 11.0)
    assert [(round(lo, 2), round(hi, 2)) for lo, hi in bounds] == [(0.0, 5.5), (5.5, 11.75), (11.75, 18.2), (18.2, 26.5), (26.5, 30.0)]
    assert chunk_bounds(8.0, [], 11.0) == [(0.0, 8.0)]
    assert chunk_bounds(30.0, [], 11.0)[0][1] == pytest.approx(10.7)             # no pause: a fixed point near the window end
    # mode "start": the boundary is the first instant of the pause, so the next window opens on silence
    assert chunk_bounds(30.0, pauses, 11.0, mode="start") == [(0.0, 5.0), (5.0, 11.5), (11.5, 18.0), (18.0, 26.0), (26.0, 30.0)]
