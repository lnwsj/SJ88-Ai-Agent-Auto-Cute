"""Private, quota-bounded Thai narration with local subtitle alignment."""

from __future__ import annotations

from contextlib import closing
from difflib import SequenceMatcher
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import shutil
import sqlite3
import tempfile
import time
import unicodedata
import wave

import httpx

from sj88_autocute.audio_dsp import process_voice_audio
from sj88_autocute.compliance import audit_compliance
from sj88_autocute.google_tts_38 import INTERACTIONS_ENDPOINT, VIP_MODEL, _extract_verified_wav, resolve_style
from sj88_autocute.subtitles import build_lines
from sj88_autocute.subtitles.alignment import _TimeMap
from sj88_autocute.subtitles.chunker import MIN_WORD_CUE
from sj88_autocute.thai_normalizer import normalize_for_tts

from . import ROOT
from .media import MediaError, file_hash
from .settings import ASR_MODEL, DATA, job_dir
from .voice import whisper_model

MAX_SCRIPT_CHARS = 600
VOICE = "Kore"
TONE_PROFILE = "tiktok"
TAIL_PAD_SECONDS = 0.35
MAX_REQUESTS_PER_KEY = 10
QUOTA_WINDOW_SECONDS = 24 * 60 * 60


def _key_slots() -> list[str]:
    path = Path(os.environ.get("APP2_TTS_ENV_FILE") or ROOT / ".env")
    try:
        # The explicit private .env is read by the services, never sourced as executable code.
        lines = path.read_text(encoding="utf-8-sig").splitlines()
    except (OSError, UnicodeError):
        return []
    for line in lines:
        name, _, value = line.partition("=")
        if name.strip() == "GOOGLE_TTS_API_KEYS":
            return list(dict.fromkeys(
                key for part in re.split(r"[,;]", value.strip().strip("'\""))
                if (key := part.strip()).startswith("AIza") and not key.startswith("AIzaSy_YOUR_")
            ))
    return []


def narration_available() -> bool:
    """Return local configuration status without using the provider or loading the model."""
    return bool(ASR_MODEL and (ASR_MODEL / "model.bin").is_file() and _key_slots())


def validate_script(raw: str) -> str:
    text = unicodedata.normalize("NFC", raw.replace("\r\n", "\n")).strip()
    if not text or len(text) > MAX_SCRIPT_CHARS or not re.search(r"[ก-ฮ]", text):
        raise MediaError("NARRATION_SCRIPT", f"กรอกบทพากย์ภาษาไทยไม่เกิน {MAX_SCRIPT_CHARS} ตัวอักษร")
    if any(ch in "{}\\" or (ch not in "\n\t" and unicodedata.category(ch).startswith("C")) for ch in text):
        raise MediaError("NARRATION_SCRIPT", "บทพากย์มีอักขระที่ใช้กับซับไม่ได้")
    if not audit_compliance({"script": text}, profile="tiktok_shop")["passed"]:
        raise MediaError("NARRATION_CLAIM", "ตรวจบทพากย์และนำคำอ้างสรรพคุณหรือข้อความชวนออกนอกแอปออกก่อน")
    return text


def _reserve_slot(keys: list[str]) -> tuple[int, str]:
    if not keys:
        raise MediaError("NARRATION_OFFLINE", "ระบบพากย์ยังไม่ได้ตั้งค่า", 503)
    now = int(time.time())
    database = DATA / "narration-quota.sqlite3"
    DATA.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(database, timeout=10)) as conn, conn:
        conn.execute("CREATE TABLE IF NOT EXISTS calls (key_digest TEXT, called_at INTEGER)")
        conn.execute("BEGIN IMMEDIATE")
        conn.execute("DELETE FROM calls WHERE called_at <= ?", (now - QUOTA_WINDOW_SECONDS,))
        for index, key in enumerate(keys, 1):
            fingerprint = sha256(key.encode()).hexdigest()
            used, = conn.execute("SELECT count(*) FROM calls WHERE key_digest = ?", (fingerprint,)).fetchone()
            if used < MAX_REQUESTS_PER_KEY:
                conn.execute("INSERT INTO calls VALUES (?, ?)", (fingerprint, now))
                return index, key
    raise MediaError("NARRATION_QUOTA", "โควตาเสียงพากย์เต็ม กรุณาลองใหม่เมื่อพ้นรอบโควตา", 429)


def _request_voice(text: str, key: str) -> tuple[bytes, float, int]:
    # Each take uses one call to the fixed audio model. A timeout or error can also consume quota.
    body = {
        "model": VIP_MODEL,
        "store": False,
        "input": [{"type": "user_input", "content": [{
            "type": "text", "text": text,
            "annotations": [{"type": "speech_metadata", "style": resolve_style(TONE_PROFILE, target_lang="th")}],
        }]}],
        "response_format": {"type": "audio", "mime_type": "audio/wav", "sample_rate": 24000},
        "generation_config": {"speech_config": [{"voice": VOICE}]},
    }
    try:
        with httpx.Client(timeout=httpx.Timeout(90, connect=12), follow_redirects=False, trust_env=False) as client:
            response = client.post(INTERACTIONS_ENDPOINT, headers={"x-goog-api-key": key}, json=body)
    except httpx.RequestError:
        raise MediaError("NARRATION_PROVIDER", "ติดต่อระบบเสียงพากย์ไม่สำเร็จ กรุณาลองใหม่", 502) from None
    if not response.is_success:
        raise MediaError("NARRATION_PROVIDER", f"ระบบเสียงพากย์ตอบ HTTP {response.status_code}", 502)
    try:
        audio, length = _extract_verified_wav(response.json())
    except (AttributeError, TypeError, ValueError, RuntimeError):
        raise MediaError("NARRATION_AUDIO_INVALID", "ระบบพากย์ส่งไฟล์เสียงที่ใช้งานไม่ได้", 502) from None
    return audio, length, response.status_code


def _take_identity(script: str, tts_text: str) -> tuple[str, str, str]:
    script_digest = sha256(script.encode()).hexdigest()
    tts_digest = sha256(tts_text.encode()).hexdigest()
    take_id = sha256(f"{VIP_MODEL}\n{VOICE}\n{TONE_PROFILE}\n{script_digest}\n{tts_digest}".encode()).hexdigest()
    return take_id, script_digest, tts_digest


def _prepare_take(cache_dir: Path, script: str, tts_text: str) -> tuple[Path, dict, bool]:
    take_id, script_digest, tts_digest = _take_identity(script, tts_text)
    take_dir = cache_dir / take_id
    audio_file = take_dir / "voice_raw.wav"
    manifest = take_dir / "tts_take.json"
    if take_dir.exists():
        try:
            receipt = json.loads(manifest.read_text(encoding="utf-8"))
            valid = receipt["model"] == VIP_MODEL and receipt["script_sha256"] == script_digest
            valid = valid and receipt["tts_text_sha256"] == tts_digest and file_hash(audio_file) == receipt["audio_sha256"]
        except (OSError, ValueError, KeyError, TypeError):
            valid = False
        if not valid:
            raise MediaError("NARRATION_CACHE_INVALID", "ไฟล์เสียงพากย์ที่บันทึกไว้อ่านไม่ได้")
        return audio_file, receipt, True

    slot, key = _reserve_slot(_key_slots())
    audio, length, status = _request_voice(tts_text, key)
    receipt = {
        "provider": "gemini_38", "model": VIP_MODEL, "voice": VOICE, "http": status, "api_key_slot": slot,
        "raw_duration_seconds": length, "script_sha256": script_digest, "tts_text_sha256": tts_digest,
        "audio_sha256": sha256(audio).hexdigest(), "raw_bytes": len(audio),
    }
    cache_dir.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="take-", dir=cache_dir) as temporary:
        pending = Path(temporary)
        (pending / audio_file.name).write_bytes(audio)
        (pending / manifest.name).write_text(json.dumps(receipt), encoding="utf-8")
        pending.replace(take_dir)
    return audio_file, receipt, False


def _verified_voice_copy(previous: Path, pending: Path, narration: dict, identity: dict) -> dict:
    receipt = json.loads((previous / "tts_take.json").read_text(encoding="utf-8"))
    fields = {**identity, "provider": "gemini_38"}
    if any(receipt.get(key) != expected or narration.get(key) != expected for key, expected in fields.items()):
        raise ValueError("Prior voice parameters or source script differ")
    if receipt.get("tone_profile", TONE_PROFILE) != TONE_PROFILE:
        raise ValueError("Prior voice tone differs")
    for key in ("audio_sha256", "raw_bytes", "raw_duration_seconds", "http"):
        if receipt[key] != narration[key]:
            raise ValueError("Prior voice receipt and manifest differ")
        fields[key] = receipt[key]
    source = previous / "voice_raw.wav"
    if not 200 <= fields["http"] < 300 or not 0 < fields["raw_bytes"] <= 32_000_000:
        raise ValueError("Prior voice response is invalid")
    if source.stat().st_size != fields["raw_bytes"]:
        raise ValueError("Prior voice file size differs")
    copied = pending / source.name
    shutil.copyfile(source, copied)
    if copied.stat().st_size != fields["raw_bytes"] or file_hash(copied) != fields["audio_sha256"]:
        raise ValueError("Prior voice bytes differ")
    with wave.open(str(copied), "rb") as stream:
        frames = stream.getnframes()
        if ((stream.getframerate(), stream.getnchannels(), stream.getsampwidth()) != (24000, 1, 2)
                or not frames or len(stream.readframes(frames)) != frames * 2
                or round(frames / 24000, 3) != fields["raw_duration_seconds"]):
            raise ValueError("Prior voice WAV cannot be verified")
    return {**fields, "tone_profile": TONE_PROFILE, "reused": True, "cache_origin": "verified_auto_review"}


def reuse_verified_auto_take(cache_dir: Path, script: str, *, owner: str, source_sha256: str) -> bool:
    """Seed a job's normal cache using only an eligible verified take with identical inputs."""
    from . import store

    clean = validate_script(script)
    take_id, script_digest, tts_digest = _take_identity(clean, normalize_for_tts(clean).tts_text)
    destination = cache_dir / take_id
    if destination.exists():
        return False
    approved = {value.strip().lower() for value in os.environ.get("APP2_REUSABLE_SOURCES", "").split(",")}
    shared = bool(re.fullmatch(r"[a-f0-9]{64}", source_sha256) and source_sha256 in approved)
    candidates = store.ready_auto_voice_jobs(owner, source_sha256, script_digest, shared=shared)
    identity = {"model": VIP_MODEL, "voice": VOICE, "script_sha256": script_digest, "tts_text_sha256": tts_digest}
    for row in candidates:
        try:
            if json.loads(row["settings"]).get("narration_text") != clean:
                continue
            previous = job_dir(row["id"]) / "narration" / take_id
            narration = json.loads(row["receipt"])["narration"]
            cache_dir.mkdir(parents=True, exist_ok=True)
            with tempfile.TemporaryDirectory(prefix="reuse-", dir=cache_dir) as temporary:
                pending = Path(temporary)
                copied = _verified_voice_copy(previous, pending, narration, identity)
                if row["expires"] <= time.time():
                    continue
                (pending / "tts_take.json").write_text(json.dumps(copied), encoding="utf-8")
                pending.rename(destination)
                return True
        except (AttributeError, EOFError, KeyError, OSError, TypeError, ValueError, wave.Error):
            if destination.exists():
                return False
    return False


def _compact(text: str) -> str:
    return "".join(ch for ch in text.casefold() if not ch.isspace() and not unicodedata.category(ch).startswith("P"))


def _cue_groups(script: str) -> list:
    groups = build_lines(script, 15, wordsub=True)
    token_text = "".join(word for group in groups for word, _, _, _ in group)
    if not groups or re.sub(r"\s+", "", token_text) != re.sub(r"\s+", "", script):
        raise MediaError("NARRATION_SCRIPT", "จัดซับจากบทพากย์ไม่ได้ โปรดตรวจอักขระในบท")
    return groups


def _align(script: str, tts_text: str, wav_file: Path, duration: float, groups: list) -> tuple[list[dict], float]:
    segments, _ = whisper_model().transcribe(
        str(wav_file), language="th", beam_size=3, word_timestamps=True, vad_filter=True,
        condition_on_previous_text=False, temperature=0,
    )
    anchors = []
    heard = []
    for segment in segments:
        heard.append(segment.text)
        for word in segment.words or []:
            fragment = re.sub(r"\s+", "", word.word)
            if fragment:
                anchors.append((word.start, word.end, fragment))
    score = round(SequenceMatcher(None, _compact(tts_text), _compact("".join(heard)), autojunk=False).ratio(), 3)
    if not anchors or score < 0.6:
        raise MediaError("NARRATION_ALIGNMENT", "เสียงพากย์เทียบบทได้ไม่ครบ โปรดตรวจคำอ่านและบทพากย์")

    display = re.sub(r"\s+", "", script)
    spoken = re.sub(r"\s+", "", tts_text)
    mapping = _TimeMap(anchors, len(display), display_clean=display, tts_clean=spoken)
    mapping.set_tokens([(word, start, end) for group in groups for word, start, end, _ in group])
    # Keep every script character. Dense phrases borrow only the time needed to stay readable.
    cap = int(duration * 1000)
    minimum = round(MIN_WORD_CUE * 1000)
    if len(groups) * minimum > cap:
        raise MediaError("NARRATION_ALIGNMENT", "บทพากย์แน่นเกินไปสำหรับเวลาที่อ่านซับได้")

    boundaries = []
    for index, group in enumerate(groups):
        lower = boundaries[-1] + minimum if boundaries else 0
        upper = cap - (len(groups) - index) * minimum
        boundaries.append(max(lower, min(upper, round(mapping.t(group[0][1]) * 1000))))
    cues = []
    for index, group in enumerate(groups):
        start = boundaries[index]
        limit = boundaries[index + 1] if index + 1 < len(boundaries) else cap
        end = max(start + minimum, min(limit, round(mapping.t(group[-1][2], closing=True) * 1000) + 120))
        text = "".join((" " if pos and phrase else "") + word for pos, (word, _, _, phrase) in enumerate(group))
        cues.append({"start": start / 1000, "end": end / 1000, "text": text})
    return cues, score


def synthesize(script: str, folder: Path, *, cache_dir: Path) -> tuple[Path, list[dict], dict]:
    """Generate or recover the exact take, master its audio, and align authored Thai cues."""
    clean = validate_script(script)
    if not ASR_MODEL or not (ASR_MODEL / "model.bin").is_file():
        raise MediaError("NARRATION_OFFLINE", "ระบบจัดเวลาซับเสียงพากย์ยังไม่ได้ตั้งค่า", 503)
    groups = _cue_groups(clean)
    tts_text = normalize_for_tts(clean).tts_text
    raw, take, cached = _prepare_take(cache_dir, clean, tts_text)
    mixed = folder / "voice-narration.wav"
    master = process_voice_audio(raw, mixed, master_preset="tiktok_punch", tail_pad_sec=TAIL_PAD_SECONDS)
    with wave.open(str(mixed), "rb") as stream:
        if (stream.getframerate(), stream.getnchannels(), stream.getsampwidth()) != (48000, 2, 2):
            raise MediaError("NARRATION_MASTER", "ปรับระดับเสียงพากย์ไม่สำเร็จ")
        duration = round(stream.getnframes() / stream.getframerate(), 3)

    cues, score = _align(clean, tts_text, mixed, duration, groups)
    receipt = {
        **take, "duration_seconds": duration, "tts_requests": int(not cached), "cache_hit": cached,
        "voice_mix_sha256": file_hash(mixed), "alignment": "local_whisper_words", "script_similarity": score,
        "cue_text_matches_script": True, "master_preset": master["master_preset"], "target_lufs": master["target_lufs"],
    }
    return mixed, cues, receipt

