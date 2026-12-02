"""Render one reviewed clip through the stock TTS-only driver. Reuse mode never sends an HTTP request."""
import argparse
import hashlib
import json
import sys
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch

import httpx
from chat_batch import check, current, flag_value, clip_args, compact, load, save, script_of, sha
from sj88_autocute.google_tts_38 import INTERACTIONS_ENDPOINT, _extract_verified_wav
from sj88_autocute.thai_normalizer import normalize_for_tts
import tts_only_render as renderer

MODEL = "gemini-3.8-flash-tts"


def text_hash(value):
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def folder(batch, stem, inventory):
    return batch / "evidence" / "api" / (inventory["batch_id"] + "_" + stem)


def spoken(data, stem):
    text = script_of(data["clips"][stem])
    return normalize_for_tts(text, pronunciation_map=data.get("pronunciation") or None).tts_text


def confirmed_take(batch, stem, inventory, data):
    directory = folder(batch, stem, inventory)
    if not all((directory / name).is_file() for name in ("request.json", "response.json", "timing.json")):
        raise ValueError(f"No complete voice receipt for {stem} in this batch. Inspect the original attempt.")
    req, res, timing = (load(directory / name) for name in ("request.json", "response.json", "timing.json"))
    if not req["request_id"] or len({v["request_id"] for v in (req, res, timing)}) != 1:
        raise ValueError("Take request IDs differ")
    parent = batch / stem / ".cache" / stem
    take = load(parent / "tts_take.json")
    clip = data["clips"][stem]
    voice = flag_value(list(data.get("common_args") or []) + clip_args(clip), "--voice", "Zephyr")
    if (req["source_sha256"] != inventory["clips"][stem]["source_sha256"] or
            any(v.get("pair_id") != directory.name or v.get("mode") != "tts" for v in (req, res, timing)) or
            res["http"] != 200 or req["model"] != MODEL or req["voice"] != [{"voice": voice}] or
            res["audio_sha256"] != sha(parent / "voice_raw.wav") or res["audio_bytes"] != (parent / "voice_raw.wav").stat().st_size or
            take["receipt"]["audio_sha256"] != res["audio_sha256"] or take["receipt"]["model"] != MODEL or
            compact(take["tts_text"]) != compact(spoken(data, stem)) or take["voice"] != voice or
            take["delivery_style"] != clip.get("tts_style", "") or
            not (text_hash(req["text"]) == req["text_sha256"] == res["text_sha256"] == timing["text_sha256"] == take["receipt"]["script_sha256"])):
        raise ValueError("Cached take does not match this source, text, voice, style or WAV. No reuse.")
    return res


def transport(mode, directory, source_hash, expected, actual_send):
    def send(client, request, *args, **kwargs):
        if mode == "reuse":
            raise RuntimeError("Offline reuse: HTTP is disabled.")
        if request.method != "POST" or str(request.url) != INTERACTIONS_ENDPOINT:
            raise RuntimeError("This workflow allows only the Google TTS interaction.")
        body = json.loads(request.content)
        parts = [part for inp in body["input"] for part in inp["content"]]
        if (body["model"] != MODEL or body.get("store") is not False or body["response_format"]["type"] != "audio"
                or len(parts) != 1 or parts[0]["type"] != "text" or compact(parts[0]["text"]) != compact(expected)):
            raise RuntimeError("Stopped before sending: request differs from this clip's reviewed TTS text or model.")
        if (directory / "response.json").exists():
            raise RuntimeError("A successful take is already recorded.")
        rid = uuid.uuid4().hex
        request.headers["X-Client-Request-Id"] = rid
        attempt = directory / "attempts" / rid
        shared = dict(pair_id=directory.name, request_id=rid, mode="tts", text_sha256=text_hash(parts[0]["text"]))
        req = dict(**shared, source_sha256=source_hash, endpoint=INTERACTIONS_ENDPOINT, method="POST",
                   text=parts[0]["text"], model=MODEL, response_format=body["response_format"],
                   voice=body["generation_config"]["speech_config"])
        save(attempt / "request.json", req)
        clock = time.monotonic()
        begin = datetime.now(timezone.utc).isoformat()
        res = dict(shared)
        try:
            response = actual_send(client, request, *args, **kwargs)
            res.update(http=response.status_code, request_id=response.request.headers.get("X-Client-Request-Id"),
                       provider_request_id=response.headers.get("x-request-id"))
            if response.is_success:
                wav, duration = _extract_verified_wav(response.json())
                res.update(audio_sha256=hashlib.sha256(wav).hexdigest(), audio_bytes=len(wav), seconds=duration)
            return response
        except Exception as exc:
            res["error_type"] = type(exc).__name__
            raise
        finally:
            timing = dict(**shared, started_utc=begin, finished_utc=datetime.now(timezone.utc).isoformat(),
                          ms=round(1000 * (time.monotonic() - clock), 2))
            for name, value in (("request", req), ("response", res), ("timing", timing)):
                save(attempt / (name + ".json"), value)
                if res.get("audio_sha256"):
                    save(directory / (name + ".json"), value)
    return send


def run(batch, stem, mode):
    snapshot = check(batch, stem)
    inv, _ = current(batch, stem)
    data = load(snapshot)
    receipts = folder(batch, stem, inv)
    receipts.mkdir(parents=True, exist_ok=True)
    # The OS releases this lock when the process exits, including after a crash.
    from filelock import FileLock
    with FileLock(str(receipts / "render.lock"), timeout=0):
        if mode == "reuse":
            confirmed_take(batch, stem, inv, data)
        elif ((batch / stem / "manifest.json").exists() or (batch / stem / ".cache" / stem / "voice_raw.wav").exists()
              or (receipts / "attempts").exists()):
            raise ValueError("Prior render or TTS attempt exists. Inspect receipts. Use reuse for the same successful take.")
        argv = ["tts_only_render.py", "--content", str(snapshot), "--out", str(batch), stem]
        if mode == "reuse":
            argv += ["--reuse-voice", "--force"]
        capture = transport(mode, receipts, inv["clips"][stem]["source_sha256"], spoken(data, stem), httpx.Client.send)
        with patch.object(sys, "argv", argv), patch.object(httpx.Client, "send", capture):
            code = renderer.main()
        if code:
            raise ValueError(f"Renderer exited {code}. Inspect this clip before retrying.")
        confirmed_take(batch, stem, inv, data)
        print(f"RENDERED {stem} mode={mode} receipt={receipts}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--batch", required=True, type=Path)
    parser.add_argument("--stem", required=True)
    parser.add_argument("--mode", required=True, choices=["new", "reuse"])
    a = parser.parse_args()
    try:
        run(a.batch.resolve(), a.stem, a.mode)
    except (OSError, ValueError, KeyError, TimeoutError, RuntimeError) as exc:
        raise SystemExit(f"STOP: {exc}")
