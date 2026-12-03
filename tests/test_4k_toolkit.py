"""4K toolkit: zoom trajectories, hi-res working frame, auto exposure and censor stickers (real FFmpeg, tiny clips)."""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "src"))

from sj88_autocute.config import find_tool  # noqa: E402
from sj88_autocute.cover import censor  # noqa: E402
from sj88_autocute.cover import product_fx  # noqa: E402
from sj88_autocute.cover import tracker  # noqa: E402
from sj88_autocute.cover.censor import COVER_PAD, append_censor_ass, censor_runs, map_to_output, track_seeds  # noqa: E402
from sj88_autocute.media import COLOR_LOOK_PRESETS, RENDER_SHOTS, ken_burns, ken_burns_expr, render_cut, segment_offsets, zoom_at  # noqa: E402
from sj88_autocute.media import exposure  # noqa: E402
from sj88_autocute.pipeline.burn import _tracked_fx  # noqa: E402

FFMPEG = find_tool("ffmpeg")


def _lavfi(folder: Path, name: str, graph: str, seconds: float = 1.0) -> Path:
    path = folder / f"{name}.mp4"
    subprocess.run([FFMPEG, "-v", "error", "-y", "-f", "lavfi", "-i", graph, "-t", str(seconds),
                    "-c:v", "libx264", "-pix_fmt", "yuv420p", str(path)], check=True)
    return path


@pytest.fixture(scope="module")
def moving_square(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """160x284 clip, 2 s: a white 40x40 square with a black cross sliding from x=20 to x=100 at y=100."""
    path = tmp_path_factory.mktemp("censor") / "moving.mp4"
    subprocess.run([FFMPEG, "-v", "error", "-y", "-f", "lavfi", "-i", "color=c=0x202020:s=160x284:r=10:d=2",
                    "-f", "lavfi", "-i", "color=c=white:s=40x40:r=10:d=2,drawbox=x=18:y=0:w=4:h=40:color=black:t=fill,"
                    "drawbox=x=0:y=18:w=40:h=4:color=black:t=fill",
                    "-filter_complex", "[0][1]overlay=x='20+40*t':y=100", "-t", "2", "-c:v", "libx264", "-pix_fmt", "yuv420p", str(path)],
                   check=True)
    return path


def _shot(**overrides) -> dict:
    base = {"index": 0, "src": 0, "start": 0.0, "dur": 2.0, "tempo": 1.0, "n_frames": 60, "fps": 30, "cx": 0.5, "cy": 0.5,
            "zoom": ken_burns(0, 1.0, drift=False, punch=False), "view": [0.0, 0.0, 1.0, 1.0], "out_start": 0.0}
    base.update(overrides)
    return base


# ------------------------------------------------------------------ zoom trajectories
def test_ken_burns_matches_the_legacy_shapes_at_the_legacy_cap():
    for shot in range(5):
        for zoom in (1.0, 1.06, 1.13, 1.16):
            kb = ken_burns(shot, zoom, drift=True, punch=shot >= 1, n_frames=90)
            z0, z1 = max(1.0, zoom), min(1.26, max(1.0, zoom) + 0.055)
            assert (kb["lo"], kb["hi"]) == pytest.approx((z0, z1))
            assert kb["punch"] == pytest.approx(0.12 if shot >= 1 else 0.0)
            assert kb["out"] == (shot % 2 == 1 and z0 > 1.04)
    assert ken_burns_expr(ken_burns(2, 1.13, punch=True, n_frames=90), 90).startswith("min(1.323,(1.130+0.0550*min(1,on/90))+0.120")


def test_ken_burns_scales_up_for_a_4k_source():
    kb = ken_burns(0, 1.13, zoom_max=2.0, drift=True, punch=False, n_frames=90)
    assert kb["lo"] == pytest.approx(1.5) and kb["hi"] == pytest.approx(1.5 + 0.211538, abs=1e-4) and not kb["out"]  # 1.13 -> 1.5, same travel ratio
    back = ken_burns(1, 1.13, zoom_max=2.0, drift=True, punch=True, n_frames=90)
    assert back["out"] and back["punch"] == pytest.approx(0.28) and back["cap"] == pytest.approx(2.1)
    assert zoom_at(kb, 1, 90) < zoom_at(kb, 45, 90) < zoom_at(kb, 90, 90)          # zooms in over the shot
    assert zoom_at(back, 1, 90) > back["hi"]                                          # punch on top right after the cut
    assert zoom_at(back, 1, 90) == pytest.approx(back["hi"] - (back["hi"] - back["lo"]) / 90 + 0.28 * (1 - 1 / 6) ** 2)
    assert zoom_at(back, 90, 90) == pytest.approx(back["lo"])                        # settles on the way out
    assert segment_offsets([3.0, 3.0, 3.0], 0.0) == [0.0, 3.0, 6.0]
    assert segment_offsets([3.0, 3.0, 3.0], 0.4) == [0.0, 2.6, 5.2]


def test_render_cut_crops_from_a_hi_res_working_frame(tmp_path: Path, monkeypatch):
    source = _lavfi(tmp_path, "hires_src", "testsrc2=s=540x960:r=30:d=3", seconds=3.0)
    seen: list[list[str]] = []
    real = subprocess.run

    def recorder(args, **kwargs):
        if str(args[0]) == FFMPEG and "-filter_complex" in args:
            seen.append(args)
            Path(args[-1]).write_bytes(b"0" * 64)
            return subprocess.CompletedProcess(args, 0)
        return real(args, **kwargs)

    monkeypatch.setattr("sj88_autocute.media.render.run_subprocess", recorder)
    plan = {"segments": [{"src": 0, "start": 0.0, "len": 1.0, "zoom": 1.13, "cx": 0.5, "cy": 0.4},
                         {"src": 0, "start": 1.0, "len": 1.0, "zoom": 1.13, "cx": 0.5, "cy": 0.4}]}
    render_cut({0: source}, plan, tmp_path / "out.mp4", 270, 480, motion="dynamic", punch_zoom=True, zoom_max=2.0)
    graph = seen[-1][seen[-1].index("-filter_complex") + 1]
    assert "scale=540:960:force_original_aspect_ratio=increase" in graph and ":s=270x480" in graph   # 2x working frame, then zoompan down
    assert "zoompan=z='(1.500+0.2115*min(1,on/30))'" in graph                                     # first shot: drifts in from 1.5x
    assert "zoompan=z='min(2.100,(1.712-0.2115*min(1,on/30))+0.280*pow(max(0,1-on/6),2))'" in graph  # second: travels out, punch on the cut
    shots = RENDER_SHOTS[str((tmp_path / "out.mp4").resolve())]
    assert len(shots) == 2 and shots[0]["zoom"]["lo"] == pytest.approx(1.5, abs=1e-6) and tuple(shots[0]["view"]) == (0.0, 0.0, 1.0, 1.0)
    assert shots[0]["out_start"] == 0.0 and shots[1]["out_start"] == pytest.approx(1.0)
    # same pixels as the output -> legacy chain, legacy zoom range
    render_cut({0: source}, plan, tmp_path / "small.mp4", 540, 960, motion="dynamic", punch_zoom=True)
    graph = seen[-1][seen[-1].index("-filter_complex") + 1]
    assert "scale=540:960:force_original_aspect_ratio=increase" in graph and "zoompan=z='min(1.323," in graph      # legacy cap


# ------------------------------------------------------------------ auto exposure
def test_auto_exposure_lifts_dark_and_tones_down_washed_out(tmp_path: Path):
    dark = _lavfi(tmp_path, "exp_dark", "color=c=0x404040:s=64x96:d=1")
    bright = _lavfi(tmp_path, "exp_bright", "color=c=0xC8C8C8:s=64x96:d=1")
    blown = _lavfi(tmp_path, "exp_blown", "color=c=0xB4B4B4:s=64x64:d=1,drawbox=x=0:y=0:w=32:h=64:color=white:t=fill")
    mid = _lavfi(tmp_path, "exp_mid", "color=c=0x808080:s=64x96:d=1")
    lifted = exposure.auto_exposure_filter(FFMPEG, dark, [])
    assert lifted and lifted.startswith("eq=gamma=") and float(lifted.split("gamma=")[1]) > 1.0
    assert exposure.eq_lut(FFMPEG, 0.0, 1.0, float(lifted.split("gamma=")[1]))[64] == pytest.approx(96, abs=6)   # 64 x NIGHT_GAIN
    toned = exposure.auto_exposure_filter(FFMPEG, bright, [])
    assert toned and float(toned.split("gamma=")[1]) < 1.0
    rolled = exposure.auto_exposure_filter(FFMPEG, blown, [])
    assert rolled == exposure.ROLLOFF  # half the frame is already pure white: only the highlights are rolled off
    assert exposure.auto_exposure_filter(FFMPEG, mid, []) is None
    assert exposure.look_factor(FFMPEG, []) == pytest.approx(1.0, abs=0.01)
    warm = COLOR_LOOK_PRESETS["appetizing_warm"]["filters"]
    assert exposure.look_factor(FFMPEG, warm) < 0.95 and exposure.look_factor(FFMPEG, COLOR_LOOK_PRESETS["film_moody"]["filters"]) < 0.8
    assert exposure.exposure_report(dark)["mode"] == "brighten"
    assert exposure.eq_lut(FFMPEG, 0.0, 1.0, float(toned.split("gamma=")[1]))[200] == pytest.approx(exposure.final_target(200), abs=6)
    # the vignette look hands a well-exposed clip back at its own level instead of darker
    kept = exposure.auto_exposure_filter(FFMPEG, mid, warm)
    report = exposure.exposure_report(mid)
    assert kept and kept.startswith("eq=gamma=") and float(kept.split("gamma=")[1]) > 1.0 and report["mode"] == "brighten"
    assert report["mean_final_est"] == pytest.approx(128, abs=6) and report["mean_before"] == pytest.approx(128, abs=1)
    assert exposure.final_target(100) == 132 and exposure.final_target(150) == 150 and exposure.final_target(189) == pytest.approx(177.1)
    assert exposure.target_for(150, 150 * 0.9, 0.0)[1] == "brighten" and exposure.target_for(200, 200, 0.0)[1] == "tone_down"
    assert exposure.target_for(150, 150, 0.2)[1] == "highlight_rolloff" and exposure.target_for(150, 147, 0.0) == (None, "off")


def test_night_scenes_are_lifted_by_half_and_light_sources_may_clip():
    import numpy as np

    assert exposure.final_target(80) == 120 and exposure.final_target(132) == 132 and exposure.final_target(100) == 132
    night = np.array([80] * 84 + [246] * 16, dtype=np.uint8)              # dusk scene with glowing bulbs (near-white plateau)
    ideal = exposure._gamma_for(night, 120)
    chosen = exposure.choose_exposure(FFMPEG, night, 120)
    assert chosen == round(ideal, 2) and chosen > 1.0                        # the bulbs may clip: the lift is not held back
    assert exposure.eq_lut(FFMPEG, 0.0, 1.0, chosen)[night].mean() == pytest.approx(120, abs=6)


def test_the_look_is_measured_on_the_clip_itself(tmp_path: Path):
    dark = _lavfi(tmp_path, "exp_shadow", "color=c=0x303030:s=64x96:d=1")   # a dark clip and a look that lifts only its shadows:
    shadows = ["curves=all='0/0 0.25/0.40 0.5/0.5 1/1'"]                   # mid grey stays put, so a grey probe learns nothing
    assert exposure.look_factor(FFMPEG, shadows) == pytest.approx(1.0, abs=0.02)
    plain, looked = exposure.source_luma(FFMPEG, dark), exposure.source_luma(FFMPEG, dark, shadows)
    assert exposure.measured_look_factor(plain, looked) > 1.4              # on the clip itself the look does the lifting
    result = exposure.auto_exposure_filter(FFMPEG, dark, shadows)
    report = exposure.exposure_report(dark)
    # the look already lifts the clip past its target, so the exposure tones it down — a grey probe would have lifted it again
    assert result and float(result.split("gamma=")[1]) < 1.0 and report["mode"] == "tone_down"
    assert report["look_factor_from"] == "clip" and report["look_factor"] > 1.4
    assert report["mean_final_est"] == pytest.approx(exposure.final_target(48), abs=6)
    assert exposure.measured_look_factor(plain[:0], looked) is None


# ------------------------------------------------------------------ censor stickers
def test_tracker_follows_a_moving_patch(moving_square: Path):
    tracks = track_seeds(moving_square, [{"at": 0.5, "box": [0.25, 0.352, 0.50, 0.493]}])
    assert len(tracks) == 1
    track = tracks[0]
    assert len(track) == 20 and track[0]["t"] == 0.0 and track[-1]["t"] == pytest.approx(1.9)
    expected = lambda t: (40 + 40 * t) / 160  # noqa: E731
    for sample in track:
        assert sample["cx"] == pytest.approx(expected(sample["t"]), abs=0.025)
        assert sample["w"] == pytest.approx(0.25, abs=0.04)


def test_map_to_output_pushes_a_track_through_the_cut(moving_square: Path):
    (track,) = track_seeds(moving_square, [{"at": 0.5, "box": [0.25, 0.352, 0.50, 0.493]}])
    (run,) = map_to_output(track, [_shot()])
    assert len(run) == len(track) and all(a["t"] == b["t"] for a, b in zip(run, track))
    assert run[-1]["cx"] == pytest.approx(track[-1]["cx"]) and run[-1]["w"] == pytest.approx(track[-1]["w"])
    # a 2x shot centred on the middle: everything moves twice as far from the centre and looks twice as big
    (zoomed,) = map_to_output(track, [_shot(zoom=ken_burns(0, 2.0, zoom_max=2.0, drift=False))])
    assert zoomed[-1]["cx"] == pytest.approx((track[-1]["cx"] - 0.25) * 2) and zoomed[-1]["w"] == pytest.approx(track[-1]["w"] * 2)
    # later shot that only shows source time 1.0-2.0 starting at output 5 s
    (late,) = map_to_output(track, [_shot(start=1.0, out_start=5.0)])
    assert late[0]["t"] == pytest.approx(5.0) and late[-1]["t"] == pytest.approx(5.9)            # track ends at source 1.9 s
    assert map_to_output(track, [_shot(src=1)]) == []  # another source: nothing to follow
    # what the burn step hands to the sticker writer: one flattened run per shot that shows the source
    two_shots = [_shot(dur=1.0, n_frames=30), _shot(start=1.0, out_start=1.0, dur=1.0, n_frames=30)]
    runs = censor_runs([track], two_shots)
    assert len(runs) == 2 and [len(r) for r in runs] == [11, 10] and runs[0][0]["t"] == 0.0 and runs[1][0]["t"] == 1.0
    assert all(isinstance(sample, dict) for run in runs for sample in run)


def test_badge_finder_and_seed_limits(moving_square: Path):
    """A red frame with a white square inside (the "Scan QR" badge) is found by colour; `since` / `until` bound a seed."""
    import numpy as np

    red, white = np.zeros((200, 300), np.uint8), np.zeros((200, 300), np.uint8)
    red[40:140, 100:200], white[55:125, 115:185] = 1, 1  # the badge: red frame, white square inside
    red[150:170, 20:40] = 1                              # red without white inside: not a badge
    assert tracker._badges(red, white) == [(150.0, 90.0, 100.0, 100.0)]
    box = [0.25, 0.352, 0.50, 0.493]
    (track,) = tracker.track_seeds(moving_square, [{"at": 0.5, "box": box, "since": 0.2, "until": 1.2}])
    assert track[0]["t"] == pytest.approx(0.2) and track[-1]["t"] == pytest.approx(1.2)
    # two seeds of one target: the first is tracked up to the later seed, the later one back to the first (0.0-1.4 / 0.6-1.9 s)
    first, second = tracker.track_seeds(moving_square, [{"at": 0.5, "box": box}, {"at": 1.5, "box": [0.625, 0.352, 0.875, 0.493]}])
    assert (first[0]["t"], first[-1]["t"], second[0]["t"], second[-1]["t"]) == pytest.approx((0.0, 1.4, 0.6, 1.9))


def test_censor_rows_move_the_sticker_and_sit_on_top(tmp_path: Path):
    ass = tmp_path / "x.ass"
    ass.write_text("[Events]\nFormat: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n"
                   "Dialogue: 0,0:00:00.00,0:00:01.00,Default,,0,0,0,,sub\n", encoding="utf-8")
    runs = [[{"t": 1.0, "cx": 0.4, "cy": 0.3, "w": 0.1, "h": 0.2}, {"t": 1.1, "cx": 0.5, "cy": 0.3, "w": 0.1, "h": 0.2}]]
    receipt = append_censor_ass(ass, width=1000, height=2000, runs=runs)
    rows = [line for line in ass.read_text(encoding="utf-8").splitlines() if line.startswith("Dialogue: 8,")]
    assert receipt["applied"] and receipt["rows"] == len(rows) == len(censor.sticker_layers()) and receipt["covered_seconds"] == pytest.approx(0.1)
    assert all(",SJ88FX,," in row and r"\move(400,600,500,600,0,100)" in row for row in rows)
    assert rf"\fscx{(0.1 * 1000 * COVER_PAD + 22) / 2:.1f}" in rows[0]          # width: padded box
    assert rf"\fscy{(0.2 * 2000 * COVER_PAD + 22) / 2:.1f}" in rows[0]          # height: padded box
    lines = ass.read_text(encoding="utf-8").splitlines()
    assert lines.index("Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text") < lines.index(rows[0])
    assert lines.count("Dialogue: 0,0:00:00.00,0:00:01.00,Default,,0,0,0,,sub") == 1  # the sticker rows are added, the subtitle row stays
    assert append_censor_ass(ass, width=1000, height=2000, runs=[[{"t": 1.0, "cx": 4.0, "cy": 0.3, "w": 0.1, "h": 0.2}]])["applied"] is False


def test_sticker_is_drawn_where_the_track_says(tmp_path: Path):
    """Through real libass: the sticker lands centred on the tracked point (an \\an5 anchor drew it half a sticker up-left)."""
    import numpy as np
    from PIL import Image

    from sj88_autocute.media import run_subprocess
    from sj88_autocute.subtitles import burn_ass_to_mp4, write_ass

    width, height = 360, 640
    black, burned, ass, png = (tmp_path / name for name in ("black.mp4", "burned.mp4", "x.ass", "frame.png"))
    subprocess.run([FFMPEG, "-v", "error", "-y", "-f", "lavfi", "-i", f"color=c=black:s={width}x{height}:d=2:r=30",
                    "-c:v", "libx264", "-pix_fmt", "yuv420p", str(black)], check=True)
    write_ass([], ass, width=width, height=height, font_family="Arial", platform="tiktok")
    point = {"t": 0.0, "cx": 0.6, "cy": 0.4, "w": 0.2, "h": 0.1}
    append_censor_ass(ass, width=width, height=height, runs=[[point, {**point, "t": 0.3}, {**point, "t": 1.5}]])
    burn_ass_to_mp4(black, ass, burned, fonts_dir=tmp_path)
    run_subprocess([FFMPEG, "-y", "-v", "error", "-ss", "0.8", "-i", str(burned), "-frames:v", "1", "-update", "1", str(png)])  # after the pop-in
    rgb = np.asarray(Image.open(png).convert("RGB"))
    ys, xs = np.where(rgb.min(axis=2) > 235)  # the die-cut white border around the yellow face
    assert xs.size > 500
    assert ((xs.min() + xs.max()) / 2, (ys.min() + ys.max()) / 2) == pytest.approx((0.6 * width, 0.4 * height), abs=3)
    assert xs.max() - xs.min() + 1 == pytest.approx(round(0.2 * width * COVER_PAD) + round(width * 0.022), abs=4)


def test_sticker_is_pulled_back_inside_the_frame(tmp_path: Path):
    """A target sitting on (or beyond) the frame edge keeps its sticker over the visible part."""
    from sj88_autocute.subtitles import write_ass

    ass = tmp_path / "y.ass"
    write_ass([], ass, width=1080, height=1920, font_family="Arial", platform="tiktok")
    run = [{"t": 1.0, "cx": 1.2, "cy": 0.5, "w": 0.1, "h": 0.1}, {"t": 1.5, "cx": 1.26, "cy": 0.5, "w": 0.1, "h": 0.1}]
    append_censor_ass(ass, width=1080, height=1920, runs=[run])
    rows = [line for line in ass.read_text(encoding="utf-8").splitlines() if line.startswith("Dialogue: 8,")]
    xs = [int(row.split("\move(")[1].split(",")[0]) for row in rows]
    half = (0.1 * 1080 * COVER_PAD + round(1080 * 0.022)) / 2
    assert xs and max(xs) == round((1.0 - 0.4 * 2 * half / 1080) * 1080) and max(xs) <= 1080 - 0.5 * half


def test_tracked_fx_and_time_keyed_boxes(moving_square: Path):
    events = [{"kind": "sparkle", "start": 0.2, "end": 1.4, "dur": 1.2, "count": 5, "size": 1.0, "seed_at": 0.5,
               "box": (0.25, 0.352, 0.50, 0.493), "box_end": (0.25, 0.352, 0.50, 0.493), "at": "x"}]
    (mapped,) = _tracked_fx(events, [_shot()], moving_square)
    assert mapped["start"] == pytest.approx(0.2) and mapped["end"] == pytest.approx(1.4) and len(mapped["path"]) == 13
    assert mapped["path"][-1][1][0] > mapped["path"][0][1][0] + 0.2          # the box travelled right with the patch
    late = dict(events[0], start=1.5, end=2.6)
    (clipped,) = _tracked_fx([late], [_shot()], moving_square)
    assert clipped["start"] == pytest.approx(1.5) and clipped["end"] == pytest.approx(1.9)  # clipped to what the shot shows
    assert _tracked_fx(events, [], moving_square) == [] and _tracked_fx(events, [_shot()], None) == []
    halfway = product_fx._box_at({**mapped, "start": 0.0, "end": 2.0}, 0.5)
    at_one = next(box for t, box in mapped["path"] if t == pytest.approx(1.0))
    assert halfway[0] == pytest.approx(at_one[0], abs=1e-6)                    # the tracked box at that output time
    assert product_fx._box_at({"box": (0.0, 0.0, 0.2, 0.2), "box_end": (0.8, 0.8, 1.0, 1.0)}, 0.5) == pytest.approx((0.4, 0.4, 0.6, 0.6))
    # two seeds at the same time are two targets: each is followed for the whole clip (the time is not split between them)
    twins = [dict(events[0], box=box, box_end=box) for box in ((0.25, 0.352, 0.50, 0.493), (0.28, 0.37, 0.47, 0.475))]
    both = _tracked_fx(twins, [_shot()], moving_square)
    assert len(both) == 2 and [len(event["path"]) for event in both] == [13, 13]


def test_match_keeps_the_size_when_the_target_is_half_covered():
    import numpy as np

    template = np.full((40, 40), 255, dtype=np.uint8)
    template[18:22, :], template[:, 18:22] = 0, 0
    frame = np.full((200, 200), 32, dtype=np.uint8)
    frame[80:120, 80:120] = template
    frame[80:120, 100:120] = 96  # the right half is covered by something flat
    score, cx, cy, scale = tracker._match(frame, template, 100.0, 100.0, 1.0, 40)
    assert score > 0 and scale > 0.85 and abs(cx - 100) <= 3 and abs(cy - 100) <= 3  # no shrinking onto the visible half

def test_cover_scale_shrinks_a_manually_placed_cover():
    """`--cover-position bottom --cover-scale 0.72`: a compact block that leaves a mid-frame product name visible."""
    from sj88_autocute.cover import choose_adaptive_cover_layout
    from sj88_autocute.cli.parser import _build_parser
    from sj88_autocute.cli.config_builder import build_config

    frames = sorted((REPO_ROOT / "tests").glob("_missing_cover_frame_*.jpg"))
    full = choose_adaptive_cover_layout(frames, 1080, 1920, requested_position="bottom", subtitle_position=84, platform="reels")
    small = choose_adaptive_cover_layout(frames, 1080, 1920, requested_position="bottom", subtitle_position=84, platform="reels",
                                         requested_scale=0.72)
    assert full["scale_factor"] == 1.0 and full["stage"] == "manual"
    assert small["scale_factor"] == 0.72
    top, _, bottom = (full["selected_rect"][1], full["selected_rect"][3], small["selected_rect"][3])
    assert top < small["selected_rect"][1] < 0.58 and small["selected_rect"][3] <= bottom + 1e-6          # lower and no taller
    assert small["selected_rect"][3] - small["selected_rect"][1] == pytest.approx((bottom - top) * 0.72, abs=0.005)  # 72 % of the block
    cfg = build_config(_build_parser().parse_args(["render", "--input", "in.mp4", "--cover-position", "bottom", "--cover-scale", "0.72"]), set())
    assert cfg.cover_position == "bottom" and cfg.cover_scale == 0.72


def test_cli_flags_reach_the_config():
    from sj88_autocute.cli.parser import _build_parser, _explicit_flags
    from sj88_autocute.cli.config_builder import build_config

    parser = _build_parser()
    args = parser.parse_args(["render", "--input", "in.mp4", "--zoom-max", "1.9", "--exposure", "auto", "--censor-json",
                              '[{"at": 9.5, "box": [0.7, 0.4, 0.9, 0.6]}]'])
    cfg = build_config(args, set())
    assert cfg.zoom_max == 1.9 and cfg.exposure == "auto" and cfg.censor == [{"at": 9.5, "box": [0.7, 0.4, 0.9, 0.6]}]
    assert _explicit_flags(["--zoom-max", "2"]) == {"zoom_max"} and _explicit_flags(["--exposure", "auto"]) == {"exposure"}
