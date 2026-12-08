"""Master one continuous take, align bilingual subtitles and mix screened on-location audio."""

from __future__ import annotations
from difflib import SequenceMatcher
from fractions import Fraction
from functools import lru_cache
from pathlib import Path
from tempfile import TemporaryDirectory
import os, re, shutil, subprocess, wave
import numpy as np
from .config import detect_thai_font
from .locked_voice import (
    CTA,
    load_lock,
    provider_plan,
    read,
    save,
    sha_file,
    workspace_file,
)
from .subtitles import _TimeMap, write_srt
from .locked_captions import write_ass

RATE = 24000


def pcm(path, rate=RATE):
    path = Path(path)
    if path.suffix.lower() == ".wav":
        try:
            with wave.open(str(path), "rb") as source:
                if (
                    source.getnchannels(),
                    source.getsampwidth(),
                    source.getframerate(),
                ) == (1, 2, rate):
                    data = source.readframes(source.getnframes())
                    return np.frombuffer(data, dtype="<i2").astype(np.float32) / 32768
        except (EOFError, wave.Error):
            pass
    return np.frombuffer(
        subprocess.check_output(
            [
                "ffmpeg",
                "-v",
                "error",
                "-threads",
                "1",
                "-i",
                str(path),
                "-map",
                "0:a:0",
                "-ar",
                str(rate),
                "-ac",
                "1",
                "-f",
                "f32le",
                "pipe:1",
            ]
        ),
        dtype="<f4",
    ).copy()


def write_wav(path, samples):
    path.parent.mkdir(parents=True, exist_ok=True)
    dest = path.with_suffix(".pending.wav")
    with wave.open(str(dest), "wb") as out:
        out.setparams((1, 2, RATE, 0, "NONE", "not compressed"))
        out.writeframes(
            np.rint(np.clip(samples, -0.999, 0.999) * 32767).astype("<i2").tobytes()
        )
    dest.replace(path)


def linear_db(value):
    return float(20 * np.log10(max(1e-9, float(value))))


def clean(text):
    return "".join(ch for ch in text if ch.isalnum() or "\u0e01" <= ch <= "\u0e4e")


def score(text, words):
    a, z = clean(text), clean(words)
    tail = clean(CTA)
    sim = SequenceMatcher(None, a, z, autojunk=False).ratio()
    last = max(
        SequenceMatcher(None, tail, z[-k:], autojunk=False).ratio()
        for k in range(len(tail) - 5, len(tail) + 6)
    )
    return sim, last


@lru_cache(maxsize=1)
def _small_recognizer():
    from huggingface_hub import snapshot_download
    from faster_whisper import WhisperModel

    return WhisperModel(
        snapshot_download("Systran/faster-whisper-small", local_files_only=True),
        device="cpu",
        compute_type="int8",
        cpu_threads=4,
    )


@lru_cache(maxsize=1)
def _turbo_recognizer():
    from huggingface_hub import snapshot_download
    from transformers import pipeline
    import torch

    device = (
        0
        if torch.cuda.is_available() and torch.cuda.mem_get_info()[0] > 2.6 * 1024**3
        else -1
    )
    torch.set_num_threads(min(6, os.cpu_count() or 1))
    return pipeline(
        "automatic-speech-recognition",
        model=snapshot_download("openai/whisper-large-v3-turbo", local_files_only=True),
        device=device,
        dtype=torch.float16 if device == 0 else torch.float32,
        model_kwargs={"attn_implementation": "eager"},
    )


def asr(raw, spoken, out, *, allow_second_model=True):
    rawhash = sha_file(raw)
    if out.is_file():
        cached = read(out)
        if (
            cached.get("raw_sha256") == rawhash
            and cached.get("similarity", 0) >= 0.72
            and cached.get("cta_similarity", 0) >= 0.65
        ):
            return cached
    model = _small_recognizer()
    signal = pcm(raw, 16000)
    padded = np.pad(signal, (5600, 8000))
    seq, _ = model.transcribe(
        padded,
        language="th",
        beam_size=5,
        vad_filter=False,
        word_timestamps=True,
        condition_on_previous_text=False,
    )
    items = [
        (max(0.0, w.start - 0.35), max(0.0, w.end - 0.35), w.word.strip())
        for seg in seq
        for w in seg.words or []
        if w.word.strip() and w.end > w.start
    ]
    output = "".join(z for _, _, z in items)
    sim, cta = score(spoken, output)
    which = "Systran/faster-whisper-small"
    checks = [
        {"model": which, "text": output, "similarity": sim, "cta_similarity": cta}
    ]
    if allow_second_model and (sim < 0.86 or cta < 0.80):
        # Independent second recognizer from available cached weights. No script prompt.
        name = "openai/whisper-large-v3-turbo"
        candidate = _turbo_recognizer()
        decoded = candidate(
            {"array": signal, "sampling_rate": 16000},
            return_timestamps="word",
            generate_kwargs={"language": "Thai", "task": "transcribe"},
        )
        ss, cc = score(spoken, decoded["text"])
        checks.append(
            dict(model=name, text=decoded["text"], similarity=ss, cta_similarity=cc)
        )
        other = [
            (
                float(x["timestamp"][0] or 0.0),
                float(x["timestamp"][1] or len(signal) / 16000),
                x["text"].strip(),
            )
            for x in decoded["chunks"]
            if x["text"].strip()
        ]
        if other and ss + cc > sim + cta:
            items, output, sim, cta, which = other, decoded["text"], ss, cc, name
    entry = {
        "model": which,
        "raw_sha256": rawhash,
        "asr_text": output,
        "anchors": items,
        "similarity": sim,
        "cta_similarity": cta,
        "recognition_attempts": checks,
    }
    save(out, entry)
    if not items or sim < 0.72 or cta < 0.65:
        raise ValueError(
            f"Verify recorded speech before delivery: ASR {sim:.3f}, CTA {cta:.3f}. See {out}"
        )
    if re.search(
        r"short pause|long pause|surprise-oh|gasp|ลาฟเตอร์|ชอร์ตพอส", output, re.I
    ):
        raise ValueError("ASR detected a spoken direction")
    return entry


def master_and_cues(raw, script, seconds, recognized):
    wave_in = pcm(raw)
    k = round(0.01 * RATE)
    q = wave_in[: len(wave_in) // k * k].reshape(-1, k).astype(float)
    power = np.sqrt(np.mean(q * q, axis=1))
    active = np.flatnonzero(power >= max(0.002, np.percentile(power, 90) * 0.028))
    if not len(active):
        raise ValueError("Provider WAV contains no usable voice")
    begin = max(0, int(active[0]) * k - round(0.045 * RATE))
    end = min(len(wave_in), (int(active[-1]) + 1) * k + round(0.065 * RATE))
    intended = max(0.5, seconds - (0.34 if seconds > 8 else 0.26))
    initial = (end - begin) / RATE
    speed = max(0.83, min(1.24, initial / intended))
    segment = wave_in[begin:end].copy()
    # Moderate loudness, with a true waveform peak margin for the location bed.
    rms = float(np.sqrt(np.mean(segment.astype(float) ** 2)))
    gain = min(
        10 ** (-18.5 / 20) / max(rms, 0.0001),
        0.84 / max(float(np.max(np.abs(segment))), 0.0001),
    )
    segment = segment * gain
    blocks = segment[: len(segment) // k * k].reshape(-1, k)
    gate = np.sqrt(np.mean(blocks.astype(float) ** 2, axis=1)) <= 10 ** (-46 / 20)
    runs = np.flatnonzero(np.diff(np.r_[False, gate, False])).reshape(-1, 2)
    trims = []
    for x, y in runs:
        # Retain an audible rhetorical pause and never remove a voiced or breathed interval.
        if x and y < len(gate) and (y - x) * 0.01 / speed > 1.15:
            keep = round(0.48 * RATE * speed * 0.5)
            a, b = x * k + keep, y * k - keep
            if b > a:
                trims.append((int(a), int(b)))
    for a, b in reversed(trims):
        segment = np.concatenate((segment[:a], segment[b:]))
    speed = max(0.83, min(1.24, len(segment) / RATE / intended))
    if len(segment) / RATE / speed > seconds - 0.06:
        raise ValueError(
            "Recorded take exceeds locked picture at permissible pitch-preserving tempo"
        )
    voice_bytes = subprocess.check_output(
        [
            "ffmpeg",
            "-v",
            "error",
            "-f",
            "f32le",
            "-ar",
            str(RATE),
            "-ac",
            "1",
            "-i",
            "pipe:0",
            "-af",
            f"atempo={speed:.8f}",
            "-f",
            "f32le",
            "pipe:1",
        ],
        input=segment.astype("<f4").tobytes(),
    )
    performance = np.frombuffer(voice_bytes, dtype="<f4")
    lead = round(RATE * 0.08)
    length = round(seconds * RATE)
    if lead + len(performance) > length:
        raise ValueError("Fully decoded voice overruns locked picture")
    voice = np.zeros(length, dtype=np.float32)
    voice[lead : lead + len(performance)] = performance
    finish = (lead + len(performance)) / RATE

    def translate(t):
        s = t * RATE - begin
        dropped = sum(max(0.0, min(s, b) - a) for a, b in trims if s > a)
        return max(0.08, min(finish, 0.08 + (s - dropped) / RATE / speed))

    cues = script["cues"]
    tclean = "".join(clean(c["th"]) for c in cues)
    anchors = recognized["anchors"]
    mapped = _TimeMap(anchors, len(tclean), display_clean=tclean)

    # Use local acoustic silence endings when an ASR starting time falls inside a quiet gap.
    def onset(t):
        pos = int(t / 0.01)
        if 0 <= pos < len(power) and power[pos] < max(
            0.002, np.percentile(power, 90) * 0.035
        ):
            limit = min(len(power), pos + 52)
            for z in range(pos, limit):
                if power[z] >= max(0.002, np.percentile(power, 90) * 0.035):
                    return max(t, z * 0.01 - 0.035)
        return t

    n = 0
    edges = [0.08]
    for cue in cues[:-1]:
        n += len(clean(cue["th"]))
        edges.append(translate(onset(mapped.t(n))))
    edges.append(finish)
    if any(b - a < 0.29 for a, b in zip(edges, edges[1:])):
        raise ValueError(f"Unreliable phrase alignment {edges}")
    subs = []
    timings = []
    for cue, a, b in zip(cues, edges, edges[1:]):
        timings.append(dict(thai=cue["th"], voiced_s=[a, b]))
        if cue["th"] == CTA and b - a > 1.0:
            mid = max(
                a + 0.31,
                min(b - 0.53, translate(onset(mapped.t(n + len(clean("ใครสนใจ")))))),
            )
            subs.extend(
                [
                    dict(
                        text="ใครสนใจ",
                        secondary_text="Interested?",
                        start=a,
                        end=mid,
                        words=[],
                    ),
                    dict(
                        text="กดตะกร้าด้านล่างได้เลยนะ",
                        secondary_text="Tap the basket below",
                        start=mid,
                        end=b,
                        words=[],
                    ),
                ]
            )
        else:
            subs.append(
                dict(text=cue["th"], secondary_text=cue["en"], start=a, end=b, words=[])
            )
    return (
        voice,
        subs,
        timings,
        dict(
            tempo=speed,
            original_active_s=initial,
            raw_trim_start_s=begin / RATE,
            raw_trim_end_s=end / RATE,
            removed_stationary_quiet_s=[
                [(begin + a) / RATE, (begin + b) / RATE] for a, b in trims
            ],
            inserted_internal_pauses=0,
            voice_end_s=finish,
            closing_s=seconds - finish,
        ),
    )


def location_bed(work, ledger, voice):
    report = work / "audio_plan/source_audio.json"
    bed = np.zeros_like(voice)
    if not report.is_file():
        return bed, {
            "mode": "voice_only",
            "reason": "originals not screened",
            "shots": [],
        }
    records = {os.path.normcase(x["path"]): x for x in read(report)["sources"]}
    checks = []
    for shot in ledger["shots"]:
        path = Path(shot["source_path"])
        rec = records.get(os.path.normcase(str(path)))
        a, b = shot["source_start_s"], shot["source_end_s"]
        f, g = round(shot["output_start_s"] * RATE), round(shot["output_end_s"] * RATE)
        item = dict(
            source=path.name, take_source_s=[a, b], timeline_s=[f / RATE, g / RATE]
        )
        if not rec or rec["silent"] or not rec["audio_stream"]:
            item.update(used=False, reason="silent source or no reviewed audio")
        elif any(x < b and y > a for x, y in rec["speech_windows_s"]):
            item.update(used=False, reason="possible source speech overlaps this shot")
        else:
            if sha_file(path) != rec["source_sha256"]:
                raise ValueError(
                    "Original location audio file changed after inspection"
                )
            buf = subprocess.check_output(
                [
                    "ffmpeg",
                    "-v",
                    "error",
                    "-threads",
                    "1",
                    "-ss",
                    str(a),
                    "-i",
                    str(path),
                    "-map",
                    "0:a:0",
                    "-t",
                    str(b - a),
                    "-ac",
                    "1",
                    "-ar",
                    str(RATE),
                    "-af",
                    "highpass=f=90,lowpass=f=6500",
                    "-f",
                    "f32le",
                    "pipe:1",
                ]
            )
            orig = np.frombuffer(buf, dtype="<f4")
            size = min(len(orig), g - f, len(bed) - f)
            if size < 64:
                item.update(used=False, reason="no decodable samples")
            else:
                source = orig[:size].copy()
                mag = float(np.sqrt(np.mean(source.astype(float) ** 2)))
                gain = min(
                    0.7,
                    10 ** (-34.5 / 20) / max(0.000001, mag),
                    0.14 / max(0.00001, float(np.max(np.abs(source)))),
                )
                fade = min(round(0.035 * RATE), size // 2)
                ramp = np.linspace(0, 1, fade)
                source[:fade] *= ramp
                source[-fade:] *= ramp[::-1]
                bed[f : f + size] = source * gain
                item.update(
                    used=True,
                    unducked_rms_dbfs=round(linear_db(mag * gain), 2),
                    source_sha256=rec["source_sha256"],
                )
        checks.append(item)
    # Fast attack and gentle recovery. Original voices were excluded prior to ducking.
    from scipy.ndimage import maximum_filter1d, uniform_filter1d

    env = uniform_filter1d(
        maximum_filter1d(np.abs(voice), size=round(0.10 * RATE)),
        size=round(0.11 * RATE),
    )
    duck = 1.0 - 0.69 * np.clip(env / 0.12, 0.0, 1.0)
    bed *= duck
    return bed, {
        "mode": "screened on-location audio ducked under narration",
        "shots": checks,
        "duck_at_full_voice_db": round(linear_db(0.31), 2),
        "post_duck_bed_rms_dbfs": round(
            linear_db(np.sqrt(np.mean(bed.astype(float) ** 2))), 2
        ),
    }


def finish_voice(work, clip, pair, provider):
    from scripts.fresh_picture_pool import work_lock

    with work_lock(work / "finish_locks" / f"clip_{clip:03d}"):
        return _finish_selected_voice(work, clip, pair, provider)


def _finish_selected_voice(work, clip, pair, provider):
    from scripts import nonrepeat_workflow as core

    name = f"clip_{clip:03d}"
    ledger, script = load_lock(work, clip)
    planned = provider_plan(work, clip, provider, pair)
    bundle = work / "api" / pair
    raw = bundle / "provider.wav"
    receipt = read(bundle / "response.json")
    req = read(bundle / "request.json")
    if (
        req["body"] != planned["body"]
        or receipt["wav_sha256"] != sha_file(raw)
        or req["picture_sha256"] != ledger["picture_sha256"]
    ):
        raise ValueError(
            "Recorded request, actual response audio, script and lock must match"
        )
    for sub in (
        "verify",
        "voice_evidence",
        "audio",
        "narration",
        "subs",
        "staging",
        "final",
        "assets",
        "logs",
        "finished_receipts",
    ):
        (work / sub).mkdir(exist_ok=True)
    final = work / "final" / f"{name}.mp4"
    proof = work / "verify" / f"{name}.json"
    if final.is_file() and proof.is_file():
        before = read(proof)
        if (
            before.get("pair_id") == pair
            and sha_file(final) == before["sha256"]
            and before.get("raw_wav_sha256") == receipt["wav_sha256"]
        ):
            return before
        raise ValueError(
            "Clip already has a different selected take; use a separate work folder to compare it"
        )
    recog = asr(raw, planned["spoken_text"], bundle / "asr.json")
    voice, cues, timings, fit = master_and_cues(raw, script, ledger["duration"], recog)
    dry = work / "narration" / f"{name}.wav"
    write_wav(dry, voice)
    bed, policy = location_bed(work, ledger, voice)
    mixed = voice + bed
    gain = min(1.0, 0.94 / max(0.00001, float(np.max(np.abs(mixed)))))
    mixed *= gain
    audio = work / "audio" / f"{name}.wav"
    write_wav(audio, mixed)
    info = core.probe(ledger["picture_path"])
    vid = next(s for s in info["streams"] if s["codec_type"] == "video")
    width, height = vid["width"], vid["height"]
    fps = Fraction(vid["avg_frame_rate"])
    font, _, font_file = detect_thai_font()
    ass = work / "subs" / f"{name}.ass"
    srt = work / "subs" / f"{name}_th_en.srt"
    style = write_ass(
        cues,
        ass,
        width=width,
        height=height,
        style_id="yellow_pop",
        position_percent=75,
        font_size=140,
        font_family=font,
        font_ttf=font_file,
        animate=False,
        platform="tiktok",
    )
    write_srt(cues, srt)
    cover = workspace_file(
        work, script.get("cover_path", f"covers/{name}.png")
    ).resolve(strict=True)
    from PIL import Image

    with Image.open(cover) as im:
        alpha_min, alpha_max = im.getchannel("A").getextrema()
        if im.mode != "RGBA" or alpha_min > 32 or alpha_max < 128:
            raise ValueError("Expected separately generated, transparent PNG badge")
    manifest = work / "assets" / f"{name}_inputs.json"
    save(
        manifest,
        {
            str(clip): dict(
                cover=str(cover),
                audio=str(audio),
                subtitle_ass=str(ass),
                picture_sha256=ledger["picture_sha256"],
            )
        },
    )
    assets = core.read_assets(manifest, {"clips": [ledger]})
    plan = {
        "width": width,
        "height": height,
        "fps": int(fps) if fps.denominator == 1 else float(fps),
        "encoder": os.environ.get("AUTOCUTE_VIDEO_ENCODER", "h264_nvenc"),
        "pieces": [{"clip": clip, "frames": ledger["frames"]}],
    }
    stage = work / "staging" / f"{name}.mp4"
    stage_receipt = work / "finished_receipts" / f"{name}.json"
    if not stage.exists() or not stage_receipt.is_file():
        with TemporaryDirectory(dir=stage.parent) as scratch:
            candidate = Path(scratch) / stage.name
            rendered = core.finish_clip(work, plan, ledger, assets[clip], candidate)
            candidate.replace(stage)
            save(stage_receipt, rendered)
    result = read(stage_receipt)
    if (
        result["output_sha256"] != sha_file(stage)
        or result["asset_sha256"] != assets[clip]["asset_sha256"]
    ):
        raise ValueError("Stage not bound to selected assets")
    actual = pcm(stage)
    compare = pcm(audio)
    i, j = [round(s * RATE) for s in timings[-1]["voiced_s"]]
    if min(len(actual), len(compare)) < j:
        raise ValueError("Actual encoded voice cut off before CTA")
    corr = float(np.corrcoef(actual[i:j], compare[i:j])[0, 1])
    if not np.isfinite(corr) or corr < 0.975:
        raise ValueError(f"CTA audio mapping failed: {corr}")
    pending = final.with_suffix(".pending.mp4")
    shutil.copyfile(stage, pending)
    pending.replace(final)
    evidence = {
        "clip": clip,
        "picture_sha256": ledger["picture_sha256"],
        "pair_id": pair,
        "raw_sha256": receipt["wav_sha256"],
        "master_sha256": sha_file(audio),
        "narration_sha256": sha_file(dry),
        "asr": recog,
        "similarity": recog["similarity"],
        "style": style,
        "cues": cues,
        "timings": timings,
        "performance": fit,
        "mix": policy,
        "mix_peak_gain": gain,
    }
    save(work / "voice_evidence" / f"{name}.json", evidence)
    output = {
        "clip": clip,
        "final": str(final),
        "sha256": sha_file(final),
        "pair_id": pair,
        "provider": provider,
        "model": planned["model"],
        "voice": planned["voice"],
        "mode": planned["mode"],
        "picture_sha256": ledger["picture_sha256"],
        "cover_sha256": sha_file(cover),
        "subtitle_ass_sha256": sha_file(ass),
        "subtitle_srt_sha256": sha_file(srt),
        "raw_wav_sha256": receipt["wav_sha256"],
        "master_sha256": sha_file(audio),
        "narration_sha256": sha_file(dry),
        "seconds": ledger["duration"],
        "video_frames": ledger["frames"],
        "shot_count": len(ledger["shots"]),
        "cta_start": i / RATE,
        "cta_end": j / RATE,
        "cta_waveform_corr": round(corr, 6),
        "visual_closing_s": round(fit["closing_s"], 3),
        "asr_script_similarity": recog["similarity"],
        "cta_asr_similarity": recog["cta_similarity"],
        "bilingual_cues": len(cues),
        "original_ambience_shots": sum(
            x.get("used", False) for x in policy.get("shots", [])
        ),
        "dry_voice_peak_dbfs": round(linear_db(np.max(np.abs(voice))), 2),
        "subtitle_size_px": 140,
    }
    if output["sha256"] != result["output_sha256"]:
        raise ValueError("Final copy differs")
    save(proof, output)
    return output
