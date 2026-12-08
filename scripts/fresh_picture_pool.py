"""Produce locked silent montage pictures from a fresh native-frame inventory and a single-use segment pool."""

from __future__ import annotations

import argparse
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor, as_completed
from contextlib import contextmanager
import csv
from functools import partial
from fractions import Fraction
from functools import lru_cache
import hashlib
import itertools
import json
import os
from pathlib import Path
import random
import secrets
import subprocess

from PIL import Image, ImageDraw

FPS = 30
FRAME_SIZE = (1080, 1920)
EXTENSIONS = {".mp4", ".mov", ".mkv", ".m4v", ".avi", ".webm"}


def require(value, message):
    if not value:
        raise ValueError(message)


@contextmanager
def work_lock(work):
    work.mkdir(parents=True, exist_ok=True)
    # A stable inode avoids a new owner racing an old owner's unlink on exit.
    with (work / ".picture.lock").open("a+b") as handle:
        if handle.seek(0, 2) == 0:
            handle.write(b"0")
            handle.flush()
        handle.seek(0)
        if os.name == "nt":
            import msvcrt

            acquire = partial(msvcrt.locking, handle.fileno(), msvcrt.LK_NBLCK, 1)
            release = partial(msvcrt.locking, handle.fileno(), msvcrt.LK_UNLCK, 1)
        else:
            import fcntl

            acquire = partial(fcntl.flock, handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
            release = partial(fcntl.flock, handle, fcntl.LOCK_UN)
        try:
            acquire()
        except OSError as error:
            raise RuntimeError(f"Picture work directory is locked by another process: {work}") from error
        try:
            yield
        finally:
            handle.seek(0)
            release()


def video_files(source_dir):
    return sorted(p.resolve() for p in source_dir.iterdir() if p.is_file() and p.suffix.lower() in EXTENSIONS)


@lru_cache(maxsize=1)
def nvenc_available():
    return (
        subprocess.run(
            [
                "ffmpeg",
                "-nostdin",
                "-v",
                "error",
                "-f",
                "lavfi",
                "-i",
                "color=s=160x96",
                "-frames:v",
                "1",
                "-c:v",
                "h264_nvenc",
                "-f",
                "null",
                "-",
            ],
            capture_output=True,
        ).returncode
        == 0
    )


def encoder(quality, split=False):
    if nvenc_available():
        options = ["-c:v", "h264_nvenc", "-preset", "p4", "-cq", str(quality)]
        return options + (["-no-scenecut", "1"] if split else [])
    options = ["-c:v", "libx264", "-threads", "2", "-preset", "veryfast", "-crf", str(quality)]
    return options + (["-sc_threshold", "0"] if split else [])


def read(path):
    return json.loads(Path(path).read_text(encoding="utf-8-sig"))


def write(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    part = path.with_suffix(path.suffix + ".writing")
    part.write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding="utf-8")
    part.replace(path)


def sha(path):
    with Path(path).open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def run(args, log):
    p = subprocess.run(args, capture_output=True)
    log.write_bytes(p.stderr)
    if p.returncode:
        raise RuntimeError(f"{log.name}: {p.stderr.decode(errors='replace')[-1200:]}")
    return p.stdout


def probe(path):
    return json.loads(
        subprocess.check_output(["ffprobe", "-v", "error", "-show_streams", "-of", "json", str(path)])
    )["streams"]


def pick_groups(items, goal, seed, budget=None, max_size=90):
    # Three residual mosaics with exact output lengths. Try coherent, balanced
    # source counts first so consecutive short shots can come from different files.
    if len(items) == 0:
        return []
    if budget is None:
        budget = [150000]
    if len(goal) == 1:
        if sum(p["piece_frames"] for p in items) != sum(goal):
            raise ValueError("Unmatched residual capacity")
        return [items]
    if len(items) < len(goal):
        raise ValueError("Subdivide residual pieces to fill the requested durations")
    if len(items) > 28 or len(goal) > 5:
        raise OverflowError("Use the bounded partitioner for larger residual inventories")
    rng = random.Random(seed)
    items = list(items)
    rng.shuffle(items)
    slots = list(range(len(items)))
    rest_total = sum(goal[1:])
    lo = max(1, (goal[0] + max_size - 1) // max_size)
    midpoint = max(lo, round(len(items) / len(goal)))
    for k in sorted(range(lo, len(items)), key=lambda k: abs(k - midpoint)):
        for chosen in itertools.combinations(slots, k):
            budget[0] -= 1
            if budget[0] <= 0:
                raise OverflowError("Exact residual search exhausted its bounded budget")
            if sum(items[j]["piece_frames"] for j in chosen) != goal[0]:
                continue
            used = set(chosen)
            left = [v for j, v in enumerate(items) if j not in used]
            if sum(v["piece_frames"] for v in left) != rest_total:
                continue
            try:
                sub = pick_groups(left, goal[1:], seed + 1, budget, max_size)
            except ValueError:
                continue
            return [[items[j] for j in chosen], *sub]
    raise ValueError(f"Cannot allocate residuals into {goal}")


def divide_residuals(items, goals, sources, work, seed):
    """Exactly fill a reel by splitting a planned native interval only when necessary."""
    pool = list(items)
    random.Random(seed).shuffle(pool)
    groups = []
    for goal in goals:
        picked = []
        need = goal
        while need:
            require(pool, "Not enough residual frames")
            # An exact piece takes priority. Otherwise consume whole fitting pieces.
            at = next((i for i, p in enumerate(pool) if p["piece_frames"] == need), None)
            if at is None:
                at = next((i for i, p in enumerate(pool) if p["piece_frames"] < need), None)
            if at is not None:
                part = pool.pop(at)
                picked.append(part)
                need -= part["piece_frames"]
                continue
            # This boundary requires two distinct, nonempty native frame intervals.
            at = next((i for i, p in enumerate(pool) if p["native_end"] - p["native_start"] >= 2), None)
            require(at is not None, "Requested clip boundary cannot divide an individual native frame")
            p = pool.pop(at)
            length = p["piece_frames"]
            native = p["native_end"] - p["native_start"]
            offset = min(native - 1, max(1, round(Fraction(need * native, length))))
            boundary = p["native_start"] + offset
            normalized = p["out_start_normalized"] + need
            seconds = float(boundary / Fraction(p["native_fps"]))
            left = dict(
                p, native_end=boundary, out_end_normalized=normalized, source_end_s=seconds, piece_frames=need
            )
            right = dict(
                p,
                native_start=boundary,
                out_start_normalized=normalized,
                source_start_s=seconds,
                piece_frames=length - need,
            )
            key = p["parent_id"].rsplit("_", 1)[0]
            chunks = sources[key]["chunks"]
            index = next(i for i, v in enumerate(chunks) if v is p)
            chunks[index : index + 1] = [left, right]
            pool.append(right)
            picked.append(left)
            need = 0
        groups.append(picked)
    require(not pool, "Unconsumed residuals after allocation")
    # References to the same dictionaries also update the materialization and reel queues.
    for key, s in sources.items():
        for j, p in enumerate(s["chunks"]):
            p["parent_id"] = f"{key}_{j:03d}"
            p["path"] = str(work / "tmp" / key / f"part_{j:03d}.mp4")
    return groups


def ordered_parts(parts, rng):
    pool = list(parts)
    rng.shuffle(pool)
    out = []
    while pool:
        # Retain visible variety across camera sessions and within each 15 s cut.
        prev = out[-1] if out else {}
        order = sorted(
            range(len(pool)),
            key=lambda i: (
                pool[i]["source"] == prev.get("source"),
                pool[i]["source"][:5] == prev.get("source", "--")[:5],
            ),
        )
        out.append(pool.pop(order[0]))
    return out


def build_plan(source_dir, work, shot, clip, seed):
    paths = video_files(source_dir)
    if not paths:
        raise ValueError(f"No video files in {source_dir}")

    def inspect_file(path):
        v = next((s for s in probe(path) if s["codec_type"] == "video"), None)
        require(v, f"No video track: {path}")
        fps = Fraction(v["avg_frame_rate"])
        native = v.get("nb_frames")
        if not native or native == "N/A":
            native = subprocess.check_output(
                [
                    "ffprobe",
                    "-v",
                    "error",
                    "-select_streams",
                    "v:0",
                    "-count_frames",
                    "-show_entries",
                    "stream=nb_read_frames",
                    "-of",
                    "default=nw=1:nk=1",
                    str(path),
                ],
                text=True,
            ).strip()
        native = int(native)
        seconds = (
            Fraction(v["duration_ts"]) * Fraction(v["time_base"])
            if v.get("duration_ts") not in (None, "N/A")
            else native / fps
        )
        require(native > 0 and seconds * FPS >= 1, f"No full output frame: {path}")
        return dict(
            name=path.name,
            path=str(path),
            sha256=sha(path),
            bytes=path.stat().st_size,
            source_frames=native,
            source_fps=str(fps),
            duration=float(seconds),
            normalized_30fps_whole_frames=int(seconds * FPS),
            width=v["width"],
            height=v["height"],
        )

    with ThreadPoolExecutor(max_workers=3) as io:
        info = list(io.map(inspect_file, paths))
    rng = random.Random(seed)
    sources = {}
    queues = {}
    residual = []
    for number, s in enumerate(info, 1):
        key = f"src_{number:02d}"
        count = s["normalized_30fps_whole_frames"]
        native = s["source_frames"]
        fps = Fraction(s["source_fps"])
        q, tail = divmod(count, shot)
        lengths = [shot] * q
        if tail:
            # Choose a new phase for each source while keeping exactly one residual and no overlap.
            lengths.insert(rng.randrange(max(1, q // 3 + 1)), tail)
        chunks = []
        a = 0
        for j, length in enumerate(lengths):
            b = a + length
            na = round(Fraction(a * native, count))
            nb = round(Fraction(b * native, count))
            if nb <= na:
                raise ValueError(f"Cannot cover native frames with requested interval: {s['name']}")
            p = dict(
                parent_id=f"{key}_{j:03d}",
                source=s["name"],
                source_path=s["path"],
                native_start=na,
                native_end=nb,
                native_fps=s["source_fps"],
                out_start_normalized=a,
                out_end_normalized=b,
                piece_frames=length,
                source_start_s=float(na / fps),
                source_end_s=float(nb / fps),
                path=str(work / "tmp" / key / f"part_{j:03d}.mp4"),
            )
            chunks.append(p)
            a = b
        sources[key] = {**s, "chunks": chunks}
        queues[key] = [p for p in chunks if p["piece_frames"] == shot]
        rng.shuffle(queues[key])
        residual.extend(p for p in chunks if p["piece_frames"] < shot)
    each = clip // shot
    numfull, remainder = divmod(sum(len(v) for v in queues.values()), each)
    for _ in range(remainder):
        k = max(queues, key=lambda x: len(queues[x]))
        residual.append(queues[k].pop())
    full = []
    for _ in range(numfull):
        ranked = list(queues)
        rng.shuffle(ranked)
        ranked.sort(key=lambda k: -len(queues[k]))
        available = [k for k in ranked if queues[k]]
        chunks = [queues[k].pop() for k in available[:each]]
        while len(chunks) < each:
            k = max(queues, key=lambda x: len(queues[x]))
            chunks.append(queues[k].pop())
        full.append(ordered_parts(chunks, rng))
    res_total = sum(p["piece_frames"] for p in residual)
    more, tail = divmod(res_total, clip)
    durations = ([tail] if tail else []) + [clip] * more
    try:
        left = pick_groups(residual, durations, seed, max_size=shot) if durations else []
    except (ValueError, OverflowError):
        left = divide_residuals(residual, durations, sources, work, seed)
    last = ordered_parts(left.pop(0), rng) if tail else None
    for j, pieces in enumerate(left):
        pos = (j + 1) * (len(full) + 1) // (len(left) + 1)
        full.insert(pos, ordered_parts(pieces, rng))
    if last:
        full.append(last)
    groups = [
        dict(clip=i, frames=sum(p["piece_frames"] for p in parts), parts=parts)
        for i, parts in enumerate(full, 1)
    ]
    ids = [p["parent_id"] for g in groups for p in g["parts"]]
    require(
        len(ids) == len(set(ids)) == sum(len(s["chunks"]) for s in sources.values()),
        "Duplicate or unused piece in allocation",
    )
    require(all(g["frames"] == clip for g in groups[:-1]), "Incorrect planned clip duration")
    require(
        sum(g["frames"] for g in groups) == sum(s["normalized_30fps_whole_frames"] for s in sources.values()),
        "Output duration does not cover the source inventory",
    )
    plan = dict(
        schema="sj88.fresh-picture-single-use.v1",
        source_dir=str(source_dir),
        seed=seed,
        shot_frames=shot,
        clip_frames=clip,
        fps=FPS,
        width=FRAME_SIZE[0],
        height=FRAME_SIZE[1],
        sources=sources,
        groups=groups,
    )
    write(work / "plan_3s.json", plan)
    print(
        f"PLAN {len(groups)} pictures, {len(ids)} single-use pieces, {len(sources)} original files",
        flush=True,
    )
    return plan


def split_source(work, key, s):
    folder = work / "tmp" / key
    folder.mkdir(parents=True, exist_ok=True)
    require(folder.resolve() == work / "tmp" / key, f"Pool must be inside the work directory: {folder}")
    receipt = folder / "complete.json"
    chunks = s["chunks"]
    if receipt.is_file():
        return {r["parent_id"]: r for r in read(receipt)}
    existing = {p.name for p in folder.glob("*.mp4")}
    expected = {Path(p["path"]).name for p in chunks}
    if sha(s["path"]) != s["sha256"]:
        raise ValueError(f"Original file changed: {s['name']}")
    # Only a completed and verified split receipt can transfer ownership of pieces.
    # Interrupted pre-receipt encodes are entirely local to this source pool.
    require(existing <= expected, f"Unexpected material in incomplete pool {folder}")
    for name in existing:
        path = folder / name
        require(
            not path.is_symlink()
            and path.resolve().parent == (work / "tmp" / key).resolve()
            and folder.resolve().parent == (work / "tmp").resolve(),
            f"Untrusted partial path {path}",
        )
        path.unlink()
    cuts = [p["native_start"] for p in chunks[1:]]
    marks = "+".join(f"eq(n,{v})" for v in [0, *cuts])
    cmd = [
        "ffmpeg",
        "-nostdin",
        "-v",
        "error",
        "-xerror",
        "-n",
        "-threads",
        "3",
        "-i",
        s["path"],
        "-map",
        "0:v:0",
        "-an",
        "-filter_threads",
        "1",
        "-vf",
        "scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920,setsar=1",
        "-fps_mode",
        "passthrough",
        *encoder(19, split=True),
        "-g",
        "900",
        "-bf",
        "0",
        "-forced-idr",
        "1",
        "-force_key_frames",
        "expr:" + marks,
    ]
    if cuts:
        cmd += [
            "-f",
            "segment",
            "-segment_frames",
            ",".join(map(str, cuts)),
            "-reset_timestamps",
            "1",
            str(folder / "part_%03d.mp4"),
        ]
    else:
        cmd += [str(folder / "part_000.mp4")]
    run(cmd, work / "logs" / f"{key}_split.log")
    rows = []
    for p in chunks:
        path = Path(p["path"])
        track = probe(path)
        video = [stream for stream in track if stream["codec_type"] == "video"]
        if (
            len(video) != 1
            or any(stream["codec_type"] == "audio" for stream in track)
            or int(video[0]["nb_frames"]) != p["native_end"] - p["native_start"]
        ):
            raise ValueError(f"Native-frame split mismatch for {path}")
        rows.append(dict(parent_id=p["parent_id"], sha256=sha(path), frames=int(video[0]["nb_frames"])))
    write(receipt, rows)
    print("split", key, len(rows), flush=True)
    return {r["parent_id"]: r for r in rows}


def contact(work, name, picture, shots):
    thumbs = work / "frames" / name
    thumbs.mkdir(exist_ok=True)
    ticks = [
        (int(round(s["output_start_s"] * FPS)) + int(round(s["output_end_s"] * FPS)) - 1) // 2 for s in shots
    ]
    marks = "+".join(f"eq(n\\,{n})" for n in ticks)
    width, height = 180, 320
    raw = run(
        [
            "ffmpeg",
            "-nostdin",
            "-v",
            "error",
            "-xerror",
            "-threads",
            "2",
            "-i",
            str(picture),
            "-an",
            "-filter_threads",
            "1",
            "-vf",
            f"select={marks},scale={width}:{height}:flags=area,format=rgb24",
            "-fps_mode",
            "passthrough",
            "-threads",
            "1",
            "-f",
            "rawvideo",
            "-",
        ],
        work / "logs" / f"{name}_contact.log",
    )
    bw = width * height * 3
    require(len(raw) == len(shots) * bw, f"Incomplete contact sheet for {name}")
    columns = min(len(shots), 5)
    canvas = Image.new(
        "RGB", (columns * width, ((len(shots) + columns - 1) // columns) * (height + 33)), (15, 18, 20)
    )
    draw = ImageDraw.Draw(canvas)
    for j, s in enumerate(shots):
        frame = Image.frombytes("RGB", (width, height), raw[j * bw : (j + 1) * bw])
        frame.save(thumbs / f"shot_{j + 1:02}.jpg", quality=93)
        x = (j % columns) * width
        y = (j // columns) * (height + 33)
        canvas.paste(frame, (x, y + 33))
        draw.text(
            (x + 3, y + 1),
            f"{name} / {j + 1:02} / {s['output_start_s']:.2f}-{s['output_end_s']:.2f}s",
            fill="white",
        )
        draw.text((x + 3, y + 16), f"{s['source']}  {s['source_start_s']:.2f}s", fill="#fcd37d")
    out = work / "frames" / f"{name}.jpg"
    temp = out.with_suffix(".new.jpg")
    canvas.save(temp, quality=93)
    temp.replace(out)


def compose(work, g, pool):
    name = f"clip_{g['clip']:03d}"
    out = work / "picture" / f"{name}.mp4"
    ev = work / "ledger" / f"{name}.json"
    if ev.exists():
        row = read(ev)
        require(sha(out) == row["picture_sha256"], f"Locked picture was modified: {out}")
        require(
            [p["parent_id"] for p in row["shots"]] == [p["parent_id"] for p in g["parts"]],
            f"Locked ledger is inconsistent with the stored plan: {name}",
        )
        cursor = 0
        for shot, planned in zip(row["shots"], g["parts"]):
            end = cursor + planned["piece_frames"]
            require(
                all(shot.get(k) == v for k, v in planned.items())
                and shot["segment_sha256"] == pool[planned["parent_id"]]["sha256"]
                and shot["output_start_s"] == cursor / FPS
                and shot["output_end_s"] == end / FPS,
                f"Locked shot or pool receipt differs from its plan: {planned['parent_id']}",
            )
            cursor = end
        require(
            row["frames"] == cursor == g["frames"] and row["picture_path"] == str(out),
            f"Locked montage differs from its intended destination or duration: {name}",
        )
        if not (work / "frames" / f"{name}.jpg").is_file() or any(
            not (work / "frames" / name / f"shot_{j:02}.jpg").is_file()
            for j in range(1, len(row["shots"]) + 1)
        ):
            contact(work, name, out, row["shots"])
    else:
        input_args = []
        filters = []
        timeline = []
        cursor = 0
        for j, p in enumerate(g["parts"]):
            require(
                sha(p["path"]) == pool[p["parent_id"]]["sha256"], f"Changed temporary piece {p['parent_id']}"
            )
            input_args += ["-threads", "1", "-i", p["path"]]
            native = p["native_end"] - p["native_start"]
            frames = p["piece_frames"]
            factor = Fraction(frames, FPS) * Fraction(p["native_fps"]) / native
            filters.append(
                f"[{j}:v]setpts=(PTS-STARTPTS)*{float(factor):.12f},fps={FPS},tpad=stop_mode=clone:stop_duration=0.10,trim=end_frame={frames},setpts=PTS-STARTPTS[v{j}]"
            )
            timeline.append(
                {
                    **p,
                    "segment_sha256": pool[p["parent_id"]]["sha256"],
                    "output_start_s": cursor / FPS,
                    "output_end_s": (cursor + frames) / FPS,
                }
            )
            cursor += frames
        filters.append(
            "".join(f"[v{j}]" for j in range(len(timeline))) + f"concat=n={len(timeline)}:v=1:a=0[out]"
        )
        tmp = work / "picture" / f"{name}.building.mp4"
        run(
            [
                "ffmpeg",
                "-nostdin",
                "-v",
                "error",
                "-xerror",
                "-y",
                *input_args,
                "-filter_complex_threads",
                "1",
                "-filter_complex",
                ";".join(filters),
                "-map",
                "[out]",
                "-map_metadata",
                "-1",
                "-write_tmcd",
                "0",
                "-an",
                "-r",
                str(FPS),
                "-frames:v",
                str(cursor),
                *encoder(20),
                "-movflags",
                "+faststart",
                str(tmp),
            ],
            work / "logs" / f"{name}_picture.log",
        )
        stream = probe(tmp)
        require(
            len(stream) == 1 and stream[0]["codec_type"] == "video" and int(stream[0]["nb_frames"]) == cursor,
            f"Locked picture must contain exactly {cursor} video frames and no other track: {tmp}",
        )
        tmp.replace(out)
        row = dict(
            clip=g["clip"],
            picture_path=str(out),
            picture_sha256=sha(out),
            frames=cursor,
            duration=cursor / FPS,
            shots=timeline,
        )
        contact(work, name, out, timeline)
        write(ev, row)
    consumed = []
    for p in row["shots"]:
        path = Path(p["path"])
        root = work / "tmp" / p["parent_id"].rsplit("_", 1)[0]
        require(
            not path.is_symlink()
            and path.resolve().parent == root.resolve()
            and root.resolve().parent == (work / "tmp").resolve()
            and path.name == f"part_{int(p['parent_id'].rsplit('_', 1)[1]):03d}.mp4",
            f"Untrusted piece path: {path}",
        )
        if path.exists():
            require(sha(path) == p["segment_sha256"], f"Refusing to consume a changed piece: {path}")
            path.unlink()
        consumed.append(
            dict(
                piece_id=p["parent_id"],
                sha256=p["segment_sha256"],
                native_start=p["native_start"],
                native_end=p["native_end"],
                tmp_absent=not path.exists(),
            )
        )
    write(work / "ledger" / f"{name}_consumed.json", consumed)
    print(
        f"LOCKED {name} {row['duration']:.3f}s {len(row['shots'])} shots {row['picture_sha256'][:12]}",
        flush=True,
    )
    return row


def audit(plan, work, report):
    rows = [read(work / "ledger" / f"clip_{g['clip']:03d}.json") for g in plan["groups"]]
    parts = []
    seen = set()
    sources = defaultdict(list)
    for row in rows:
        require(sha(row["picture_path"]) == row["picture_sha256"], f"Picture changed: {row['clip']}")
        c = row["clip"]
        for j, p in enumerate(row["shots"], 1):
            pid = p["parent_id"]
            require(pid not in seen, f"Reused piece: {pid}")
            seen.add(pid)
            require(not Path(p["path"]).exists(), f"Unconsumed piece: {pid}")
            sources[p["source"]].append((p["native_start"], p["native_end"]))
            parts.append(
                dict(
                    clip=c,
                    shot=j,
                    piece_id=pid,
                    original=p["source"],
                    native_start=p["native_start"],
                    native_end_exclusive=p["native_end"],
                    source_start_s=p["source_start_s"],
                    source_end_s=p["source_end_s"],
                    out_start_s=p["output_start_s"],
                    out_end_s=p["output_end_s"],
                    output_frames=p["piece_frames"],
                    segment_sha256=p["segment_sha256"],
                )
            )
    for s in plan["sources"].values():
        cursor = 0
        for a, b in sorted(sources[s["name"]]):
            require(
                a == cursor and b > a, f"Gap or overlap in {s['name']}: expected {cursor}, got [{a}, {b})"
            )
            cursor = b
        require(cursor == s["source_frames"], f"Incomplete native coverage in {s['name']}")
    remaining = list((work / "tmp").rglob("*.mp4"))
    require(not remaining, f"Unconsumed video remains in the temporary pool: {remaining[:3]}")
    report.mkdir(parents=True, exist_ok=True)
    with (report / "picture_shots.csv").open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=list(parts[0]))
        writer.writeheader()
        writer.writerows(parts)
    write(
        work / "picture_manifest.json",
        dict(schema="sj88.nonrepeat.picture_manifest.v1", clips=rows, plan_sha256=sha(work / "plan_3s.json")),
    )
    write(
        report / "picture_gate.json",
        dict(
            status="PASS",
            sources=len(sources),
            clips=len(rows),
            segments=len(seen),
            frames=sum(r["frames"] for r in rows),
            reused_ids=0,
            overlap_native_frames=0,
            uncovered_native_frames=0,
            remaining_tmp_media=len(remaining),
            manifest_sha256=sha(work / "picture_manifest.json"),
            shots_sha256=sha(report / "picture_shots.csv"),
            seed=plan["seed"],
        ),
    )


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, required=True)
    parser.add_argument("--work", type=Path, required=True)
    parser.add_argument("--report", type=Path, required=True)
    parser.add_argument("--shot-seconds", type=int, default=3)
    parser.add_argument("--clip-seconds", type=int, default=15)
    parser.add_argument(
        "--seed",
        type=int,
        default=None,
        help="New work defaults to a random seed. Resume reuses the saved seed.",
    )
    a = parser.parse_args(argv)
    work = a.work.resolve()
    inputs = a.input.resolve()
    if work == inputs or inputs.is_relative_to(work) or work.is_relative_to(inputs):
        raise ValueError("Work and source folders must be separate")
    if a.shot_seconds <= 0 or a.clip_seconds <= 0 or a.clip_seconds % a.shot_seconds:
        raise ValueError("Clip duration must be a positive multiple of shot duration")
    if not inputs.is_dir():
        raise ValueError(f"Input folder does not exist: {inputs}")
    with work_lock(work):
        run_job(a, work, inputs)


def run_job(a, work, inputs):
    for sub in ("tmp", "logs", "picture", "ledger", "frames"):
        (work / sub).mkdir(parents=True, exist_ok=True)
        require((work / sub).resolve() == work / sub, f"Work subfolder is redirected: {sub}")
    plan_file = work / "plan_3s.json"
    if plan_file.exists():
        plan = read(plan_file)
        require(a.seed in (None, plan["seed"]), f"Requested seed differs from saved seed {plan['seed']}")
        require(
            (str(inputs), a.clip_seconds * FPS, a.shot_seconds * FPS)
            == (plan["source_dir"], plan["clip_frames"], plan["shot_frames"]),
            "Input or timing differs from saved plan",
        )
        expected = {Path(s["path"]): s["sha256"] for s in plan["sources"].values()}
        require(set(video_files(inputs)) == set(expected), "Input file list changed since picture planning")
        for path, digest in expected.items():
            require(sha(path) == digest, f"Original file changed: {path.name}")
    else:
        for sub in ("tmp", "picture", "ledger", "frames"):
            require(
                not any((work / sub).iterdir()),
                f"Managed directory is not empty and has no saved plan: {work / sub}",
            )
        seed = secrets.randbits(63) if a.seed is None else a.seed
        plan = build_plan(inputs, work, a.shot_seconds * FPS, a.clip_seconds * FPS, seed)
    groups = plan["groups"]
    pending = list(groups)
    split_order = list(dict.fromkeys(p["parent_id"].rsplit("_", 1)[0] for g in groups for p in g["parts"]))
    receipts = {}
    pictures = []
    with ThreadPoolExecutor(max_workers=2) as enc, ThreadPoolExecutor(max_workers=2) as compositor:
        jobs = {enc.submit(split_source, work, k, plan["sources"][k]): k for k in split_order}
        for job in as_completed(jobs):
            receipts.update(job.result())
            for g in pending[:]:
                if all(p["parent_id"] in receipts for p in g["parts"]):
                    pictures.append(
                        compositor.submit(
                            compose, work, g, {p["parent_id"]: receipts[p["parent_id"]] for p in g["parts"]}
                        )
                    )
                    pending.remove(g)
        for job in as_completed(pictures):
            job.result()
    require(not pending, "Pictures remain without all required source pieces")
    audit(plan, work, a.report.resolve())


if __name__ == "__main__":
    main()
