"""Export hash-checked bilingual MP4s, an offline gallery and complete chapter previews."""

from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
import tempfile
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZIP_STORED, ZipFile

import numpy as np


def read(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def write(path, data):
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")


def pcm(path, rate):
    result = subprocess.run(
        [
            "ffmpeg",
            "-v",
            "error",
            "-i",
            str(path),
            "-map",
            "0:a:0",
            "-ar",
            str(rate),
            "-ac",
            "1",
            "-f",
            "s16le",
            "pipe:1",
        ],
        capture_output=True,
        check=True,
    )
    return np.frombuffer(result.stdout, dtype="<i2")


def confirmed_rows(work, report):
    summary = read(report / "summary.json")
    plan = read(work / "picture_manifest.json")["clips"]
    if summary["verdict"] != "PASS" or summary["playback_confirmed"] != len(plan):
        raise ValueError(
            "Final paired playback evidence is incomplete. Run the report with --play."
        )
    gate = read(report / "evidence" / "picture_gate.json")
    if gate["status"] != "PASS" or any(
        gate[key]
        for key in (
            "reused_ids",
            "overlap_native_frames",
            "uncovered_native_frames",
            "remaining_tmp_media",
        )
    ):
        raise ValueError("Input-frame allocation gate failed")
    rows = []
    for lock in plan:
        n = lock["clip"]
        name = f"clip_{n:03d}"
        verify = read(work / "verify" / f"{name}.json")
        player = read(report / "logs" / f"{name}_playback.json")
        movie = work / "final" / f"{name}.mp4"
        sub = work / "subs" / f"{name}_th_en.srt"
        sha = digest(movie)
        cover = read(work / "covers" / f"{name}.json")
        if not (
            sha == player["sha256"] == verify["sha256"]
            and player["verdict"] == "PASS"
            and lock["picture_sha256"]
            == verify["picture_sha256"]
            == cover["picture_sha256"]
            and verify["cover_sha256"] == cover["cover_sha256"]
            and player["pair_id"] == verify["pair_id"]
            and digest(sub) == player["bilingual_subtitle_sha256"]
        ):
            raise ValueError(f"Delivery evidence differs for {name}")
        rows.append(
            {
                "clip": n,
                "mp4": movie.relative_to(work).as_posix(),
                "srt": sub.relative_to(work).as_posix(),
                "seconds": lock["duration"],
                "frames": lock["frames"],
                "video_sha256": sha,
                "subtitle_sha256": digest(sub),
                "cover_art_sha256": cover["art_sha256"],
                "picture_sha256": lock["picture_sha256"],
                "pair_id": verify["pair_id"],
                "model": verify["model"],
                "cue_count": verify["bilingual_cues"],
                "provider": verify["provider"],
            }
        )
    if len({r["cover_art_sha256"] for r in rows}) != len(rows):
        raise ValueError("Two selected clips share generated cover art")
    return rows


def gallery(rows):
    data = json.dumps(rows, ensure_ascii=False).replace("<", "\\u003c")
    return """<!doctype html><html lang="th"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>ดูคลิปที่ตัดต่อแล้ว</title>
<style>*{box-sizing:border-box}body{font:16px/1.5 system-ui,sans-serif;margin:0;color:#172b26;background:#f5f6f2}main{max-width:960px;margin:24px auto;padding:0 15px}section{display:grid;grid-template-columns:minmax(230px,395px) 1fr;gap:16px}video{width:100%;height:min(70vh,700px);background:#17231f;border-radius:8px}nav{display:grid;align-content:start;grid-template-columns:repeat(auto-fit,minmax(88px,1fr));gap:6px}button{padding:8px;background:white;border:1px solid #72847d;color:#19362d;border-radius:6px;cursor:pointer}button[aria-pressed=true]{background:#1e4738;color:white}a{color:#0a5b40}@media(max-width:680px){section{display:block}nav{margin-top:14px;grid-template-columns:repeat(4,1fr)}video{height:55vh}}</style>
<main><h1>ดูคลิปที่ตัดต่อแล้ว</h1><section><div><video id="player" playsinline controls preload="metadata"></video><p id="details"></p><a id="file">เปิด MP4</a> · <a id="caption">ซับไทย–อังกฤษ</a></div><nav id="clips" aria-label="เลือกคลิป"></nav></section></main><script>
const rows=DATA,list=document.getElementById('clips'),video=document.getElementById('player');
function choose(i){const r=rows[i];video.src=r.mp4;document.getElementById('details').textContent='คลิป '+r.clip+' · '+r.seconds+' วินาที · '+r.model;document.getElementById('file').href=r.mp4;document.getElementById('caption').href=r.srt;Array.from(list.children).forEach((b,k)=>b.setAttribute('aria-pressed',String(k===i)));history.replaceState(null,'','#'+r.clip)}
rows.forEach((r,i)=>{const b=document.createElement('button');b.textContent='คลิป '+String(r.clip).padStart(2,'0');b.onclick=()=>choose(i);list.appendChild(b)});choose(Math.max(0,rows.findIndex(r=>r.clip===Number(location.hash.slice(1)))));
</script></html>""".replace("DATA", data)


def chapter(group, work, out, scratch):
    name = f"clips_{group[0]['clip']:02d}-{group[-1]['clip']:02d}.mp4"
    dest = out / name
    sidecar = dest.with_suffix(".proof.json")
    source_hashes = [r["video_sha256"] for r in group]
    if sidecar.is_file() and dest.is_file():
        cached = read(sidecar)
        if (
            cached["source_sha256"] == source_hashes
            and digest(dest) == cached["preview_sha256"]
            and cached["seconds"] == sum(r["frames"] for r in group) / 30
            and len(cached["source_audio_correlations"]) == len(group)
            and all(x >= 0.985 for x in cached["source_audio_correlations"])
        ):
            return cached
    inputs = [work / row["mp4"] for row in group]
    rate = 24000
    audio = [
        pcm(p, rate)[: round(row["seconds"] * rate)] for row, p in zip(group, inputs)
    ]
    if any(len(a) != round(r["seconds"] * rate) for a, r in zip(audio, group)):
        raise ValueError("Short source AAC stream")
    listing = scratch / "pictures.ffconcat"

    def ffquote(path):
        return "'" + path.as_posix().replace("'", "'\\''") + "'"

    listing.write_text(
        "ffconcat version 1.0\n" + "".join("file " + ffquote(p) + "\n" for p in inputs),
        encoding="utf-8",
    )
    temp = scratch / name
    subprocess.run(
        [
            "ffmpeg",
            "-y",
            "-nostdin",
            "-v",
            "error",
            "-f",
            "concat",
            "-safe",
            "0",
            "-i",
            str(listing),
            "-f",
            "s16le",
            "-ar",
            str(rate),
            "-ac",
            "1",
            "-i",
            "pipe:0",
            "-map",
            "0:v:0",
            "-map",
            "1:a:0",
            "-vf",
            "scale=540:960:flags=lanczos,setpts=N/(30*TB)",
            "-r",
            "30",
            "-c:v",
            "libx264",
            "-threads",
            "4",
            "-preset",
            "veryfast",
            "-crf",
            "24",
            "-c:a",
            "aac",
            "-b:a",
            "96k",
            "-movflags",
            "+faststart",
            str(temp),
        ],
        input=np.concatenate(audio).tobytes(),
        check=True,
    )
    meta = json.loads(
        subprocess.check_output(
            [
                "ffprobe",
                "-v",
                "error",
                "-show_entries",
                "stream=codec_type,nb_frames:format=duration",
                "-of",
                "json",
                str(temp),
            ]
        )
    )
    total_frames = sum(r["frames"] for r in group)
    if (
        int(meta["streams"][0]["nb_frames"]) != total_frames
        or abs(float(meta["format"]["duration"]) - total_frames / 30) > 0.041
    ):
        raise ValueError(f"Preview video duration differs for {name}")
    decoded = pcm(temp, rate)
    offset = 0
    correlations = []
    for samples in audio:
        end = offset + len(samples)
        correlations.append(
            float(
                np.corrcoef(samples.astype(float), decoded[offset:end].astype(float))[
                    0, 1
                ]
            )
        )
        offset = end
    if not all(np.isfinite(x) and x >= 0.985 for x in correlations):
        raise ValueError(f"Preview audio differs from source in {name}")
    temp.replace(dest)
    result = {
        "path": str(dest),
        "seconds": total_frames / 30,
        "source_sha256": source_hashes,
        "source_audio_correlations": correlations,
        "preview_sha256": digest(dest),
    }
    write(scratch / sidecar.name, result)
    (scratch / sidecar.name).replace(sidecar)
    return result


def export(work, report):
    work, report = work.resolve(), report.resolve()
    rows = confirmed_rows(work, report)
    if not rows:
        raise ValueError("Nothing to export")
    # Prepare the portable delivery only from the current final selection.
    manifest = work / "delivery_manifest.json"
    write(
        manifest,
        {"clips": rows, "total_seconds": round(sum(r["seconds"] for r in rows), 4)},
    )
    index = work / "index.html"
    index.write_text(gallery(rows), encoding="utf-8")
    files = [work / row[key] for row in rows for key in ("mp4", "srt")] + [
        index,
        manifest,
    ]
    target = work / f"AutoCute-{len(rows)}-MP4-TH-EN.zip"
    preview = work / "chat"
    preview.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=work) as folder:
        scratch = Path(folder)
        packed = scratch / target.name
        with ZipFile(packed, "w") as archive:
            for path in files:
                archive.write(
                    path,
                    path.relative_to(work).as_posix(),
                    ZIP_STORED if path.suffix == ".mp4" else ZIP_DEFLATED,
                )
        with ZipFile(packed) as archive:
            if archive.testzip() is not None or len(archive.namelist()) != len(files):
                raise ValueError("ZIP validation failed")
            for p in files:
                with archive.open(p.relative_to(work).as_posix()) as item:
                    if hashlib.file_digest(item, "sha256").hexdigest() != digest(p):
                        raise ValueError(f"ZIP member differs: {p.name}")
        chapters = [
            chapter(rows[i : i + 10], work, preview, scratch)
            for i in range(0, len(rows), 10)
        ]
        packed.replace(target)
    evidence = {
        "clips": len(rows),
        "archive_bytes": target.stat().st_size,
        "archive_sha256": digest(target),
        "member_count": len(files),
        "verified_member_sha256": True,
        "previews": chapters,
    }
    write(report / "evidence" / "delivery_package.json", evidence)
    from analyze_picture_first import analyze

    analyze(work, report, rows)
    print(target)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--work", type=Path, required=True)
    parser.add_argument("--report", type=Path, required=True)
    args = parser.parse_args()
    export(args.work, args.report)
