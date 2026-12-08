import shutil
import subprocess
import sys

import pytest

from scripts import fresh_picture_pool as picture


def media(path, frames, color="blue"):
    subprocess.run(
        [
            "ffmpeg",
            "-nostdin",
            "-v",
            "error",
            "-f",
            "lavfi",
            "-i",
            f"color={color}:s=96x160:r=30",
            "-frames:v",
            str(frames),
            "-c:v",
            "libx264",
            "-threads",
            "1",
            "-pix_fmt",
            "yuv420p",
            str(path),
        ],
        check=True,
    )


def arguments(tmp_path, shot=1, clip=1):
    source, work, report = [tmp_path / p for p in ("source", "work", "reports")]
    source.mkdir(exist_ok=True)
    return (
        source,
        work,
        [
            "--input",
            str(source),
            "--work",
            str(work),
            "--report",
            str(report),
            "--shot-seconds",
            str(shot),
            "--clip-seconds",
            str(clip),
        ],
    )


def test_single_writer_and_owner_exit(tmp_path):
    _, work, args = arguments(tmp_path)
    with picture.work_lock(work):
        other = subprocess.run([sys.executable, picture.__file__, *args], capture_output=True, text=True)
        assert other.returncode and "locked by another process" in other.stderr
    with pytest.raises(ValueError, match="No video files"):
        picture.main(args)


def test_nonpositive_clip_is_rejected(tmp_path):
    _, _, args = arguments(tmp_path, clip=0)
    with pytest.raises(ValueError, match="positive"):
        picture.main(args)


@pytest.mark.skipif(
    not shutil.which("ffmpeg") or not shutil.which("ffprobe"), reason="Requires FFmpeg and FFprobe"
)
def test_native_split_resumes_and_checks_source_changes(tmp_path, monkeypatch):
    source, work, args = arguments(tmp_path)
    media(source / "blue day.mkv", 18)
    media(source / "red day.mp4", 18, "red")
    # Explicitly exercise the software encoder on hosts which also have an NVIDIA GPU.
    monkeypatch.setattr(picture, "nvenc_available", lambda: False)
    monkeypatch.setattr(picture.secrets, "randbits", lambda _: 915996)
    picture.main(args)
    plan = picture.read(work / "plan_3s.json")
    assert plan["seed"] == 915996
    gate = picture.read(tmp_path / "reports" / "picture_gate.json")
    assert (gate["clips"], gate["segments"], gate["frames"]) == (2, 3, 36)
    assert not (
        gate["overlap_native_frames"] or gate["uncovered_native_frames"] or gate["remaining_tmp_media"]
    )
    assert [g["frames"] for g in plan["groups"]] == [30, 6]
    assert all(len(g["parts"]) == len({p["parent_id"] for p in g["parts"]}) for g in plan["groups"])
    locks = list((work / "picture").glob("*.mp4"))
    snapshot = {p: (p.stat().st_mtime_ns, picture.sha(p)) for p in locks}

    # A completed run must not invoke any FFmpeg encodes or need the pool media again.
    def no_encode(*_):
        pytest.fail("resume attempted to encode already locked or consumed media")

    monkeypatch.setattr(picture, "run", no_encode)
    monkeypatch.setattr(picture.secrets, "randbits", no_encode)
    picture.main(args)
    picture.main([*args, "--seed", "915996"])
    assert {p: (p.stat().st_mtime_ns, picture.sha(p)) for p in locks} == snapshot
    with pytest.raises(ValueError, match="Requested seed differs"):
        picture.main([*args, "--seed", "100"])
    with pytest.raises(ValueError, match="timing differs"):
        picture.main([*args, "--clip-seconds", "2"])
    ledger_path = work / "ledger" / "clip_001.json"
    original_ledger = ledger_path.read_bytes()
    changed = picture.read(ledger_path)
    changed["shots"][0]["native_start"] += 1
    picture.write(ledger_path, changed)
    with pytest.raises(ValueError, match="Locked shot or pool receipt"):
        picture.main(args)
    ledger_path.write_bytes(original_ledger)
    stray = work / "tmp" / "unassigned.mp4"
    stray.write_bytes(b"unknown")
    with pytest.raises(ValueError, match="Unconsumed video"):
        picture.main(args)
    assert stray.read_bytes() == b"unknown"
    stray.unlink()
    original = source / "blue day.mkv"
    original.rename(source / "renamed.mkv")
    with pytest.raises(ValueError, match="file list changed"):
        picture.main(args)
    (source / "renamed.mkv").rename(original)
    with original.open("ab") as file:
        file.write(b"changed")
    with pytest.raises(ValueError, match="Original file changed"):
        picture.main(args)


@pytest.mark.skipif(
    not shutil.which("ffmpeg") or not shutil.which("ffprobe"), reason="Requires FFmpeg and FFprobe"
)
def test_short_source_count_partial_pool_and_explicit_seed(tmp_path, monkeypatch):
    source, work, args = arguments(tmp_path, shot=1, clip=2)
    media(source / "only.mov", 120)
    monkeypatch.setattr(picture, "nvenc_available", lambda: False)
    # Simulate loss of power while source 1 was being encoded, before the durable split receipt.
    folder = work / "tmp" / "src_01"
    folder.mkdir(parents=True)
    (folder / "part_000.mp4").write_bytes(b"unfinished")
    with pytest.raises(ValueError, match="no saved plan"):
        picture.main([*args, "--seed", "10"])
    assert (folder / "part_000.mp4").read_bytes() == b"unfinished"
    picture.build_plan(source, work, 30, 60, 10)
    picture.main([*args, "--seed", "10"])
    plan = picture.read(work / "plan_3s.json")
    ids = [p["parent_id"] for g in plan["groups"] for p in g["parts"]]
    assert len(ids) == len(set(ids)) == 4
    assert [g["frames"] for g in plan["groups"]] == [60, 60]
    assert len({p["source"] for g in plan["groups"] for p in g["parts"]}) == 1
    other = tmp_path / "another_work"
    other.mkdir()
    again = picture.build_plan(source, other, 30, 60, 10)
    assert ids == [p["parent_id"] for g in again["groups"] for p in g["parts"]]
