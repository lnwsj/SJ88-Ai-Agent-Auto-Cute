"""Find the final basket invitation and verify two variants of one MP4."""

from __future__ import annotations

from bisect import bisect_left, bisect_right
from difflib import SequenceMatcher
from fractions import Fraction
from pathlib import Path
from tempfile import TemporaryDirectory
import json
import math
import os
import re
import shutil
import subprocess

import numpy as np
from PIL import Image, ImageDraw

from scripts.autocute_workflow import atomic_json
from scripts.verify_cta_delivery import timed_srt
from sj88_autocute.locked_voice import CTA, read, sha_file
from sj88_autocute.locked_voice_media import (
    RATE,
    clean,
    pcm,
    _small_recognizer,
    _turbo_recognizer,
)
from sj88_autocute.single_take_media import _rms_silences, ffmpeg, timeline
from sj88_autocute.subtitles import _TimeMap, _ass_time

BASKET = re.compile(
    r"ใครสนใจ|กดต[ะั]ก[รล]|ตะกร้าด้านล่าง|tapthebasket|basketbelow|clickthebasket", re.I
)
OCR_HELPER = Path(__file__).with_name("cta_windows_ocr.ps1")


def similarity(a, b):
    return SequenceMatcher(None, a, b, autojunk=False).ratio()


def reference_index(files, digests):
    """Index only previously accepted results. The input MP4 bytes are the lookup key."""
    found = {}
    missing = set(digests)
    for path in files:
        try:
            doc = read(path)
        except (OSError, ValueError):
            continue
        if not isinstance(doc, dict):
            continue
        if doc.get("status", doc.get("verdict")) != "PASS":
            continue
        rows = doc.get("outputs", [])
        if not isinstance(rows, list):
            continue
        for row in rows:
            if not isinstance(row, dict):
                continue
            digest = row.get("video_sha256") or row.get("sha256")
            cta = row.get("cta")
            if (
                digest not in missing
                or not isinstance(cta, dict)
                or cta.get("passed") is not True
            ):
                continue
            if row.get("delivery_sha256", digest) != digest:
                continue
            try:
                item = read_reference(row, path)
            except (OSError, ValueError, TypeError, KeyError):
                # Without a complete prior receipt, inspect the actual MP4 instead.
                continue
            if item:
                found[digest] = item
                missing.remove(digest)
        if not missing:
            break
    return found


def read_reference(row, manifest):
    final = Path(row.get("final") or row["video_path"])
    assets = final.parent
    picture = row.get("picture")
    cues = row.get("captions")
    if cues is not None:
        cache = final.parent.parent
        stem = f"clip_{int(row['clip']):03d}"
        assets = cache / "assets" / stem
        receipt = cache / "ledger" / f"{stem}.json"
        if receipt.is_file():
            picture = read(receipt).get("picture_path")
    else:
        srt = assets / "subtitles.srt"
        if not srt.is_file() or sha_file(srt) != row["srt_sha256"]:
            return None
        cues = []
        for start, end, text in timed_srt(srt.read_text("utf-8-sig")):
            th, en = text.strip().splitlines()
            cues.append(dict(start=start, end=end, text=th, secondary_text=en))
    if len(cues) < 2:
        return None
    cta = cues[-1]
    start, end = float(cta["start"]), float(cta["end"])
    if (
        not 0 < start < end
        or not math.isfinite(end)
        or clean(cta["text"]) != clean(CTA)
    ):
        return None
    if any(BASKET.search(clean(c["text"] + c["secondary_text"])) for c in cues[:-1]):
        raise ValueError("Earlier basket invitation in source captions")
    if not BASKET.search(clean(cta["secondary_text"])):
        return None
    return {
        "start": start,
        "end": end,
        "last_product": cues[-2]["text"],
        "cta_caption": cta["text"] + "\n" + cta["secondary_text"],
        "manifest": str(manifest),
        "provenance": "hash_matched_autocute_receipt",
        "picture": picture,
        "picture_sha256": row.get("picture_sha256"),
        "ass": str(assets / "subtitles.ass"),
        "ass_sha256": row.get("ass_sha256") or row.get("subtitle_ass_sha256"),
    }


def transcribe(audio, origin=0.0, *, small=False):
    """Measure actual decoded Thai speech. No proportional or text-only fallback."""
    if not small:
        try:
            output = _turbo_recognizer()(
                {"array": audio, "sampling_rate": 16000},
                return_timestamps="word",
                generate_kwargs={"language": "Thai", "task": "transcribe"},
            )
            anchors = [
                (
                    origin + float(w["timestamp"][0] or 0),
                    origin + float(w["timestamp"][1] or len(audio) / 16000),
                    clean(w["text"]),
                )
                for w in output["chunks"]
                if clean(w["text"])
            ]
            if anchors:
                return "whisper-large-v3-turbo", output["text"], anchors
        except (
            OSError,
            ImportError,
            RuntimeError,
            ValueError,
            subprocess.SubprocessError,
        ):
            pass
    segments, _ = _small_recognizer().transcribe(
        audio,
        language="th",
        beam_size=4,
        word_timestamps=True,
        vad_filter=False,
        condition_on_previous_text=False,
    )
    anchors = [
        (origin + w.start, origin + w.end, clean(w.word))
        for seg in segments
        for w in seg.words or []
        if clean(w.word)
    ]
    return "faster-whisper-small", " ".join(x[2] for x in anchors), anchors


def spoken_basket(anchors):
    """Find the terminal complete invitation in the recognized text, then map it to audio."""
    observed = "".join(x[2] for x in anchors)
    target = clean(CTA)
    options = []
    for end in range(max(1, len(observed) - 4), len(observed) + 1):
        for size in range(len(target) - 8, len(target) + 8):
            first = end - size
            if first < 8:
                continue
            phrase = observed[first:end]
            candidate = similarity(phrase, target)
            if candidate >= 0.72 and similarity(phrase[:7], target[:7]) >= 0.65:
                options.append((candidate - 0.006 * (len(observed) - end), first, end))
    if not options:
        raise ValueError(
            "The decoded audio does not contain a verified basket invitation at the end"
        )
    score, first, end = max(options)
    previous = observed[:first]
    if BASKET.search(previous):
        raise ValueError("An earlier basket invitation appears before the final CTA")
    mapping = _TimeMap(anchors, len(observed), display_clean=observed)
    return mapping.t(first), observed[first:end], previous, score


def cut_candidates(video, waveform, onset):
    """Choose actual frame boundaries safely inside pauses near the spoken CTA onset."""
    result = {}
    for threshold in (0.007, 0.012, 0.018):
        for a, b in _rms_silences(waveform, threshold):
            start, stop = a / RATE, b / RATE
            if stop - start < 0.057 or not onset - 0.65 <= stop <= onset + 0.72:
                continue
            proposed = min(start + 0.23, stop - 0.023)
            frame = bisect_right(video.pts, Fraction(str(proposed))) - 1
            if frame <= 1:
                continue
            seconds = float(video.pts[frame])
            if seconds - start < 0.012:
                continue
            merit = abs(stop - onset) - min(0.80, stop - start) * 0.20 + threshold
            if frame not in result or merit < result[frame]["merit"]:
                result[frame] = dict(
                    frame=frame,
                    seconds=seconds,
                    gap=[start, stop],
                    rms_threshold=threshold,
                    merit=merit,
                )
    return sorted(result.values(), key=lambda c: c["merit"])


def ocr_hit(text):
    text = clean(text.lower())
    return bool(BASKET.search(text) or "tapthebasketbelow" in text)


def ocr_frames(video, numbers, scratch, language):
    """Read crops of actual frames using the Windows OCR language pack."""
    exe = shutil.which("powershell.exe") if os.name == "nt" else None
    if not exe:
        raise ValueError(
            "MP4-only detection needs Windows OCR or an accepted AutoCute reference"
        )
    if not numbers:
        return {}
    with TemporaryDirectory(dir=scratch, prefix="ocr-") as temp:
        folder = Path(temp)
        if (
            len(numbers) > 1
            and len(set(b - a for a, b in zip(numbers, numbers[1:]))) == 1
        ):
            step = numbers[1] - numbers[0]
            choose = f"between(n\\,{numbers[0]}\\,{numbers[-1]})*not(mod(n-{numbers[0]}\\,{step}))"
        else:
            choose = "+".join(f"eq(n\\,{n})" for n in numbers)
        ffmpeg(
            [
                "-y",
                "-threads",
                "2",
                "-i",
                str(video),
                "-vf",
                f"select='{choose}',crop=iw:trunc(ih*0.66/2)*2:0:ih-oh,scale='min(iw,1350)':-2",
                "-fps_mode:v",
                "passthrough",
                "-frames:v",
                str(len(numbers)),
                "-q:v",
                "2",
                "-threads:v",
                "1",
                str(folder / "%06d.jpg"),
            ]
        )
        images = sorted(folder.glob("*.jpg"))
        if len(images) != len(numbers):
            raise ValueError("OCR did not receive the requested presentation frames")
        index = folder / "images.json"
        atomic_json(index, [str(x) for x in images])
        proc = subprocess.run(
            [
                exe,
                "-NoProfile",
                "-ExecutionPolicy",
                "Bypass",
                "-File",
                str(OCR_HELPER),
                "-ImageList",
                str(index),
                "-Language",
                language,
            ],
            capture_output=True,
            encoding="utf-8",
            errors="replace",
            timeout=180,
        )
        if proc.returncode:
            raise ValueError(
                f"Windows OCR could not read the caption: {proc.stderr.strip()[-400:]}"
            )
        rows = json.loads(proc.stdout)
        if [r["path"] for r in rows] != [str(x) for x in images]:
            raise ValueError("OCR response did not match the requested frames")
        return {n: r["text"] for n, r in zip(numbers, rows)}


def find_visual_cta(path, video, onset, scratch, language):
    stride = max(1, round(video.frames / float(video.duration) / 4))
    coarse = ocr_frames(path, list(range(0, video.frames, stride)), scratch, language)
    hits = [n for n, value in coarse.items() if ocr_hit(value)]
    if len(hits) < 2 or any(float(video.pts[n]) < onset - 2 for n in hits):
        raise ValueError(
            "OCR could not verify a single final basket caption close to the spoken invitation"
        )
    if any(b - a > stride * 3 for a, b in zip(hits, hits[1:])):
        raise ValueError(
            "OCR found separated basket captions. Review the source before trimming"
        )
    first = hits[0]
    fine = ocr_frames(
        path, list(range(max(0, first - stride), first + 1)), scratch, language
    )
    first = min(n for n, text in fine.items() if ocr_hit(text))
    # The immediately preceding clean frame becomes the last possible visible source frame.
    if first <= 1 or abs(float(video.pts[first]) - onset) > 2:
        raise ValueError(
            "The detected spoken and visible CTA are not in the same closing beat"
        )
    return {
        "start": float(video.pts[first]),
        "sample": float(video.pts[hits[-2]]),
        "first_frame": first,
        "cta_caption": fine[first],
        "provenance": "windows_ocr",
        "ocr_language": language,
        "detected_frames": hits,
        "boundary_frames": fine,
    }


def reference_caption(reference, video, onset):
    start, end = reference["start"], reference["end"]
    first = bisect_left(video.pts, Fraction(str(round(start, 2))))
    if (
        not 1 < first < video.frames
        or abs(onset - start) > 2
        or end > float(video.duration) + 0.03
    ):
        raise ValueError(
            "Source receipt and real CTA audio disagree on the closing beat"
        )
    return {**reference, "first_frame": first, "sample": (start + end) / 2}


def omit_final_ass(ass, destination, start, end):
    """Remove both final cue events and keep the preceding product text over the trim."""
    lines = ass.read_text("utf-8-sig").splitlines()
    rows = [line.split(",", 9) for line in lines if line.startswith("Dialogue:")]
    if len(rows) < 4:
        raise ValueError("Source ASS does not have a separate bilingual CTA")
    mark = _ass_time(start)

    def plain(line):
        return clean(re.sub(r"\{[^}]*\}|\\[Nn]", "", line))

    tail = [x for x in rows if x[1] == mark]
    if (
        len(tail) != 2
        or tail != rows[-2:]
        or plain(tail[0][9]) != clean(CTA)
        or not BASKET.search(plain(tail[1][9]))
    ):
        raise ValueError(
            "Source ASS changed or its CTA does not match the delivered MP4 receipt"
        )
    last = rows[-3][1]
    out = []
    for line in lines:
        if line.startswith("Dialogue:"):
            fields = line.split(",", 9)
            if fields[1] == mark:
                continue
            if BASKET.search(plain(fields[-1])):
                raise ValueError("A second basket caption remains in the source ASS")
            if fields[1] == last:
                fields[2] = _ass_time(end)
                line = ",".join(fields)
        out.append(line)
    destination.write_text("\n".join(out) + "\n", encoding="utf-8")


def verified_clean_picture(cap, video, scratch, end):
    if not cap.get("picture") or not cap.get("ass"):
        return None
    picture, ass = Path(cap["picture"]), Path(cap["ass"])
    if not picture.is_file() or not ass.is_file():
        return None
    if sha_file(picture) != cap["picture_sha256"] or sha_file(ass) != cap["ass_sha256"]:
        raise ValueError("Original caption or clean picture hash changed")
    cached = timeline(picture)
    if cached.pts != video.pts or cached.origin != video.origin:
        raise ValueError("Clean picture timeline differs from the published video")
    omit_final_ass(ass, scratch / "product.ass", cap["start"], end)
    return picture


def render_trim(path, video, cap, cut, out, scratch, encoder):
    keep = cut["frame"]
    last_safe = cap["first_frame"] - 1
    trim = f"trim=end_frame={keep}"
    decoder = ["-threads", "3", "-i", str(path)]
    if keep <= cap["first_frame"]:
        filt = f"[0:v:0]{trim}[v]"
        tail_mode = "trim"
    else:
        picture = verified_clean_picture(cap, video, scratch, cut["seconds"])
        if picture is not None:
            decoder += ["-threads", "3", "-i", str(picture)]
            cue_start = float(video.pts[cap["first_frame"]])
            filt = (
                f"[1:v:0]ass=product.ass[clean];[0:v:0][clean]"
                f"overlay=shortest=1:enable='gte(t,{cue_start:.9f})',{trim}[v]"
            )
            tail_mode = "restore_product_tail_from_verified_picture"
        else:
            filt = (
                f"[0:v:0]split[main][still];[main][still]freezeframes="
                f"first={last_safe + 1}:last={keep - 1}:replace={last_safe},{trim}[v]"
            )
            tail_mode = "hold_last_clean_frame"
    scale = video.time_base.denominator
    args = [
        *decoder,
        "-filter_complex_threads",
        "2",
        "-filter_complex",
        filt,
        "-map",
        "[v]",
        "-map",
        "0:a:0",
        "-af",
        f"atrim=duration={cut['seconds']:.9f},afade=t=out:st={cut['seconds'] - 0.024:.9f}:d=0.024",
        "-fps_mode:v",
        "passthrough",
        "-enc_time_base:v",
        f"1:{scale}",
        "-video_track_timescale",
        str(scale),
        "-c:a",
        "aac",
        "-b:a",
        "192k",
        "-movflags",
        "+faststart",
        "-pix_fmt",
        "yuv420p",
    ]
    encode = ["-c:v", "libx264", "-preset", "fast", "-crf", "16", "-threads:v", "4"]
    if encoder == "nvenc":
        encode = [
            "-c:v",
            "h264_nvenc",
            "-preset",
            "p5",
            "-tune",
            "hq",
            "-rc",
            "vbr",
            "-b:v",
            "0",
            "-cq",
            "16",
        ]
    ffmpeg(["-y", *args, *encode, str(out)], cwd=scratch)
    return tail_mode


def still(path, stamp):
    data = ffmpeg(
        [
            "-ss",
            f"{stamp:.8f}",
            "-threads",
            "2",
            "-i",
            str(path),
            "-vf",
            "scale=320:568:force_original_aspect_ratio=decrease,pad=320:568:(ow-iw)/2:(oh-ih)/2",
            "-frames:v",
            "1",
            "-threads:v",
            "1",
            "-pix_fmt",
            "rgb24",
            "-f",
            "rawvideo",
            "pipe:1",
        ]
    )
    return np.frombuffer(data, dtype=np.uint8).reshape(568, 320, 3)


def audible_tail(out, anchor, expected, original_seconds):
    audio = pcm(out, 16000)
    origin = max(0, min(anchor, original_seconds - 3.5))
    chunk = audio[round(origin * 16000) :]
    model, transcript, words = transcribe(chunk, origin)
    observed = "".join(w[2] for w in words)
    length = len(expected)
    match = max(
        (
            similarity(expected, observed[-n:])
            for n in range(max(1, length - 6), length + 7)
        ),
        default=0,
    )
    return {
        "model": model,
        "text": transcript,
        "expected_product": expected,
        "ending_match": round(match, 5),
        "invitation_matches": BASKET.findall(observed),
        "passed": match >= 0.67 and not BASKET.search(observed),
    }


def review_trim(source, out, video, sound, spoken, cap, cut, scratch):
    trimmed = timeline(out)
    old_display = dimensions(video)
    if (
        trimmed.pts != video.pts[: cut["frame"]]
        or dimensions(trimmed) != old_display
        or abs(float(trimmed.duration) - cut["seconds"]) > 0.002
    ):
        raise ValueError("Cut changed the frame timestamps, picture size, or end time")
    y = pcm(out)
    n = round((cut["seconds"] - 0.04) * RATE)
    if len(y) < n or n < 1:
        raise ValueError("Output audio ends too early")
    corr = float(np.corrcoef(sound[:n], y[:n])[0, 1])
    rms = float(np.sqrt(np.mean(y[-min(len(y), RATE // 40) :] ** 2)))
    if not (
        0.988 <= corr <= 1.000001
        and rms <= cut["rms_threshold"] * 1.6
        and abs(len(y) / RATE - cut["seconds"]) <= 0.035
    ):
        raise ValueError(
            f"Trimmed audio does not match the source prefix and quiet end ({corr:.4f}, RMS {rms:.4f})"
        )
    tail = audible_tail(
        out, spoken["analysis_from"], spoken["product_expected"], cut["seconds"]
    )
    if not tail["passed"]:
        raise ValueError(
            f"Could not verify the product ending without the invitation: {tail}"
        )
    at = min(1.0, cut["seconds"] * 0.5)
    intro_error = float(np.abs(still(out, at).astype(float) - still(source, at)).mean())
    if intro_error > 4.1:
        raise ValueError(f"Opening picture changed unexpectedly ({intro_error:.2f})")
    if cap["provenance"] == "windows_ocr":
        last = trimmed.frames - 1
        sample = list(range(max(0, last - 6), last + 1))
        text = ocr_frames(out, sample, scratch, cap["ocr_language"])
        if any(ocr_hit(value) for value in text.values()):
            raise ValueError("Basket caption still visible in the final output frames")
    else:
        text = {}
    return {
        "picture_timing_exact": True,
        "audio_prefix_pearson": round(corr, 8),
        "audio_end_rms": round(rms, 7),
        "kept_duration": float(trimmed.duration),
        "kept_frames": trimmed.frames,
        "original_frames": video.frames,
        "intro_picture_mae": round(intro_error, 5),
        "tail_asr": tail,
        "tail_ocr": text,
    }


def dimensions(video):
    w, h = video.stream["width"], video.stream["height"]
    rotate = video.stream.get("side_data_list", [])
    if any(abs(int(x.get("rotation", 0))) % 180 == 90 for x in rotate):
        return h, w
    return w, h


def make_comparison(a, b, ta, tb, target):
    image = Image.new("RGB", (650, 598), "#172322")
    image.paste(Image.fromarray(still(a, ta)), (0, 29))
    image.paste(Image.fromarray(still(b, tb)), (330, 29))
    draw = ImageDraw.Draw(image)
    draw.text((8, 8), f"01 With CTA  {ta:.2f}s", fill="white")
    draw.text((338, 8), f"02 CTA removed  {tb:.2f}s", fill="white")
    image.save(target)


def split_clip(source, a, b, scratch, report, reference, language, encoder):
    source_digest = sha_file(source)
    original = timeline(source)
    seconds = float(original.duration)
    voice = pcm(source)
    recognition = pcm(source, 16000)
    origin = max(0.0, seconds - 14.0)
    clip_speech = recognition[round(origin * 16000) :]
    for small in (False, True):
        model, transcript, anchors = transcribe(clip_speech, origin, small=small)
        try:
            onset, phrase, preceding, match = spoken_basket(anchors)
            break
        except ValueError:
            if small:
                raise
    cap = (
        reference_caption(reference, original, onset)
        if reference
        else find_visual_cta(source, original, onset, scratch, language)
    )
    expected = (
        clean(cap["last_product"]) if cap.get("last_product") else preceding[-32:]
    )
    spoken = {
        "onset_seconds": onset,
        "model": model,
        "text": transcript,
        "recognized_cta": phrase,
        "cta_match": round(match, 5),
        "analysis_from": origin,
        "product_expected": expected,
    }
    failed = []
    candidates = cut_candidates(original, voice, onset)
    if not candidates:
        raise ValueError("No quiet frame boundary near the spoken invitation")
    for cut in candidates[:3]:
        try:
            tail_mode = render_trim(source, original, cap, cut, b, scratch, encoder)
            media = review_trim(source, b, original, voice, spoken, cap, cut, scratch)
            break
        except (OSError, ValueError, subprocess.SubprocessError) as error:
            message = (
                error.stderr
                if isinstance(error, subprocess.CalledProcessError)
                else str(error)
            )
            if isinstance(message, bytes):
                message = message.decode("utf-8", "replace")
            failed.append(
                {
                    "cut": cut["seconds"],
                    "cause": message,
                    "next": "Try the next measured quiet boundary",
                }
            )
            atomic_json(report / "logs" / f"{scratch.name}_attempts.json", failed)
    else:
        raise ValueError(
            f"Every measured ending failed media verification: {failed[-1]['cause']}"
        )
    shutil.copyfile(source, a)
    if sha_file(a) != source_digest or sha_file(source) != source_digest:
        raise ValueError("Source MP4 changed during export")
    ta, tb = cap["sample"], max(0.0, media["kept_duration"] - 0.11)
    compare = report / "media" / f"{scratch.name}_compare.png"
    make_comparison(a, b, ta, tb, compare)
    return {
        "name": source.name,
        "source": str(source),
        "a_path": str(a),
        "b_path": str(b),
        "a_seconds": seconds,
        "b_seconds": media["kept_duration"],
        "width": dimensions(original)[0],
        "height": dimensions(original)[1],
        "a_hash": source_digest,
        "b_hash": sha_file(b),
        "caption": cap,
        "spoken": spoken,
        "cut": cut,
        "tail_mode": tail_mode,
        "audit": media,
        "frame_comparison": compare.relative_to(report).as_posix(),
        "comparison_sha256": sha_file(compare),
        "a_preview_s": ta,
        "b_preview_s": tb,
        "attempts": failed,
        "checks": {
            "complete_spoken_cta_in_a": True,
            "actual_visible_cta_in_a": True,
            "b_ends_without_spoken_cta": True,
            "b_subtitles_end_without_cta": True,
            "product_ending_kept": True,
            "source_picture_timing_preserved": True,
            "original_audio_prefix_preserved": True,
            "a_is_bit_exact": True,
        },
    }
