"""Synthesize a locked shot plan, bind provider bytes, and render voiced bilingual media."""

from __future__ import annotations
import argparse
import base64
from datetime import datetime, timezone
import io
import json
import os
from pathlib import Path
import re
import sys
import threading
import time
import wave
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "src"))
sys.path.insert(0, str(REPO))
from sj88_autocute import google_tts_38
from sj88_autocute.config import ApiKeyRing
from sj88_autocute.locked_voice import (
    provider_plan,
    read,
    save,
    sha_file,
    sha_bytes,
    body_hash,
)


def codec(data):
    with wave.open(io.BytesIO(data), "rb") as f:
        if (
            f.getsampwidth() != 2
            or f.getnchannels() != 1
            or f.getframerate() != 24000
            or f.getnframes() < 2400
        ):
            raise ValueError("Expected nonempty 24kHz mono PCM16 WAV.")
        return f.getnframes() / f.getframerate()


def serve_omni(work, port):
    os.environ["HF_HUB_OFFLINE"] = "1"
    os.environ["TRANSFORMERS_OFFLINE"] = "1"
    os.environ.setdefault("HF_DEACTIVATE_ASYNC_LOAD", "1")
    import importlib.metadata as metadata
    from huggingface_hub import snapshot_download
    import numpy as np
    import torch
    from omnivoice import OmniVoice

    model_id = "k2-fsa/OmniVoice"
    snapshot = Path(snapshot_download(model_id, local_files_only=True))
    device = os.environ.get(
        "AUTOCUTE_OMNI_DEVICE",
        "cuda"
        if torch.cuda.is_available() and torch.cuda.mem_get_info()[0] > 4.2 * 1024**3
        else "cpu",
    )
    # Real model and audio codec stay warm for the entire batch. No cloud call or voice reference is used.
    torch.set_num_threads(min(8, os.cpu_count() or 1))
    dtype_name = os.environ.get(
        "AUTOCUTE_OMNI_DTYPE",
        "bfloat16"
        if device.startswith("cuda") and torch.cuda.is_bf16_supported()
        else "float32",
    )
    dtype = {
        "bfloat16": torch.bfloat16,
        "float32": torch.float32,
        "float16": torch.float16,
    }[dtype_name]
    model = OmniVoice.from_pretrained(str(snapshot), device_map=device, dtype=dtype)
    runtime = dict(
        omnivoice=metadata.version("omnivoice"),
        torch=metadata.version("torch"),
        transformers=metadata.version("transformers"),
        dtype=dtype_name,
        device=device,
        revision=snapshot.name,
    )
    assert model.sampling_rate == 24000
    gate = threading.Lock()
    token = os.urandom(32).hex()

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *_):
            pass

        def do_GET(self):
            if self.path != "/health":
                self.send_error(404)
                return
            body = json.dumps(
                dict(
                    provider="omnivoice",
                    model=model_id,
                    ready=True,
                    device=device,
                    snapshot=snapshot.name,
                    runtime=runtime,
                    work=str(work),
                )
            ).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_POST(self):
            if self.path != "/infer":
                self.send_error(404)
                return
            if self.headers.get("Authorization") != "Bearer " + token:
                self.send_error(403)
                return
            try:
                clip = int(self.headers["X-Clip-Number"])
                pair = self.headers["X-Request-ID"]
                size = int(self.headers["Content-Length"])
                if size > 32000 or not re.fullmatch(r"[A-Za-z0-9_-]{3,96}", pair):
                    raise ValueError("Invalid request metadata")
                body = json.loads(self.rfile.read(size))
                if body != provider_plan(work, clip, "omnivoice", pair)["body"]:
                    raise ValueError(
                        "Request differs from its locked script and stock speaker settings"
                    )
                with gate:
                    from transformers import set_seed

                    set_seed(body["seed"])
                    with torch.inference_mode():
                        x = model.generate(
                            text=body["text"],
                            language=body["language"],
                            instruct=body["instruct"],
                            duration=body["duration"],
                            num_step=body["num_step"],
                            guidance_scale=body["guidance_scale"],
                        )[0]
                    if isinstance(x, torch.Tensor):
                        x = x.detach().cpu().numpy()
                    y = np.rint(
                        np.clip(np.asarray(x, dtype="float32").reshape(-1), -1, 1)
                        * 32767
                    ).astype("<i2")
                    dst = io.BytesIO()
                    with wave.open(dst, "wb") as h:
                        h.setparams((1, 2, 24000, 0, "NONE", "not compressed"))
                        h.writeframes(y.tobytes())
                    data = dst.getvalue()
                self.send_response(200)
                self.send_header("Content-Type", "audio/wav")
                self.send_header("Content-Length", str(len(data)))
                self.send_header("X-Request-ID", pair)
                self.send_header("X-Audio-SHA256", sha_bytes(data))
                self.end_headers()
                self.wfile.write(data)
            except Exception as e:
                data = json.dumps({"error": str(e)[:1000]}).encode()
                self.send_response(422)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

    http = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    # This short-lived loopback credential belongs to the local work directory only. External/output reports only contain the redacted header.
    state = work / "provider_state"
    state.mkdir(exist_ok=True, parents=True)
    (state / "omni.token").write_text(token, encoding="ascii")
    save(
        state / "omni.json",
        {
            "url": f"http://127.0.0.1:{http.server_port}",
            "pid": os.getpid(),
            "work": str(work),
            "device": device,
            "snapshot": snapshot.name,
            "runtime": runtime,
            "ready": True,
        },
    )
    print("OmniVoice ready on loopback", http.server_port, device, flush=True)
    http.serve_forever()


def synth(work, clip, pair, provider):
    import httpx

    planned = provider_plan(work, clip, provider, pair)
    body = planned["body"]
    folder = work / "api" / pair
    wav = folder / "provider.wav"
    if wav.is_file():
        old = read(folder / "response.json")
        actual = read(folder / "request.json")
        if sha_file(wav) == old["wav_sha256"] and actual["body"] == body:
            return wav
        raise ValueError(
            "Existing provider audio cannot be reconciled with current body"
        )
    if (folder / "request.json").exists():
        raise RuntimeError(
            "This request already ran. Inspect its receipt before another attempt."
        )
    folder.mkdir(exist_ok=True, parents=True)
    save(folder / "input.json", planned)
    if provider == "google":
        # One request on the configured owner credential. Never cycle keys after a quota refusal.
        keys = ApiKeyRing().keys
        if not keys:
            raise ValueError("Google TTS credentials missing")
        url = google_tts_38.INTERACTIONS_ENDPOINT
        headers = {"x-goog-api-key": keys[0]}
        safe_headers = {"x-goog-api-key": "[REDACTED]"}
    else:
        state = read(work / "provider_state" / "omni.json")
        if state["work"] != str(work) or not re.fullmatch(
            r"http://127\.0\.0\.1:\d+", state["url"]
        ):
            raise ValueError("Invalid local synthesis adapter")
        url = state["url"] + "/infer"
        headers = {
            "Authorization": "Bearer "
            + (work / "provider_state" / "omni.token").read_text(encoding="ascii"),
            "X-Clip-Number": str(clip),
        }
        safe_headers = {"Authorization": "[REDACTED]", "X-Clip-Number": str(clip)}
    start = datetime.now(timezone.utc).isoformat()
    t = time.monotonic()
    with httpx.Client(timeout=httpx.Timeout(180, connect=15)) as client:
        req = client.build_request(
            "POST", url, headers={**headers, "X-Request-ID": pair}, json=body
        )
        actual = json.loads(req.content)
        assert actual == body
        # A second worker must never send the same paid request during a retry or a crash.
        with (folder / "dispatch.lock").open("x", encoding="utf-8") as lock:
            lock.write(pair)
        save(
            folder / "request.json",
            {
                "pair_id": pair,
                "request_id": pair,
                "clip": clip,
                "provider": provider,
                "mode": planned["mode"],
                "method": "POST",
                "url": url,
                "headers": {**safe_headers, "X-Request-ID": pair},
                "body": actual,
                "spoken_text": planned["spoken_text"],
                "picture_sha256": planned["picture_sha256"],
                "tagged_text_sha256": sha_bytes(planned["tagged_text"].encode()),
                "body_sha256": body_hash(actual),
                "wire_sha256": sha_bytes(req.content),
            },
        )
        try:
            res = client.send(req)
            details = None
            data = None
            provider_id = None
            if provider == "google":
                val = res.json()
                provider_id = val.get("id")
                if res.is_success:
                    data, _ = google_tts_38._extract_verified_wav(val)

                def redact(o):
                    if isinstance(o, list):
                        return [redact(v) for v in o]
                    if isinstance(o, dict):
                        return {
                            k: (
                                {
                                    "omitted": "audio",
                                    "sha256": sha_bytes(base64.b64decode(v)),
                                    "bytes": len(base64.b64decode(v)),
                                }
                                if k == "data" and isinstance(v, str) and len(v) > 128
                                else redact(v)
                            )
                            for k, v in o.items()
                        }
                    return o

                details = redact(val)
            elif res.is_success:
                data = res.content
                provider_id = res.headers.get("X-Request-ID")
                if provider_id != pair or res.headers.get(
                    "X-Audio-SHA256"
                ) != sha_bytes(data):
                    raise ValueError(
                        "Local adapter did not bind its WAV to the request"
                    )
                details = {
                    "content_type": res.headers.get("Content-Type"),
                    "audio_sha256": sha_bytes(data),
                    "bytes": len(data),
                    "backend": "OmniVoice local stock speaker",
                    "runtime": state.get("runtime"),
                }
            else:
                details = res.text[:1500]
            reply = dict(
                pair_id=pair,
                request_id=pair,
                provider=provider,
                provider_response_id=provider_id,
                status=res.status_code,
                http_status=res.status_code,
                body=details,
                body_sha256=body_hash(actual),
            )
            if data is not None:
                seconds = codec(data)
                tmp = wav.with_suffix(".pending")
                tmp.write_bytes(data)
                tmp.replace(wav)
                reply.update(
                    wav_sha256=sha_file(wav), wav_bytes=len(data), seconds=seconds
                )
            save(folder / "response.json", reply)
            if not res.is_success:
                reason = (
                    details.get("error", {}).get("message", "")
                    if isinstance(details, dict)
                    else str(details)
                )
                raise RuntimeError(f"{provider} HTTP {res.status_code}: {reason[:700]}")
        except Exception as exc:
            if not (folder / "response.json").exists():
                seen = locals().get("res")
                save(
                    folder / "response.json",
                    dict(
                        pair_id=pair,
                        request_id=pair,
                        provider=provider,
                        provider_response_id=None,
                        status=seen.status_code if seen is not None else None,
                        http_status=seen.status_code if seen is not None else None,
                        body_sha256=body_hash(actual),
                        error_type=type(exc).__name__,
                        error=str(exc)[:500],
                    ),
                )
            raise
        finally:
            save(
                folder / "timing.json",
                dict(
                    pair_id=pair,
                    request_id=pair,
                    started_at_utc=start,
                    completed_at_utc=datetime.now(timezone.utc).isoformat(),
                    elapsed_seconds=round(time.monotonic() - t, 3),
                ),
            )
    return wav


def finish_batch(work, wait_seconds):
    """Finish new successful takes locally without sending another synthesis request."""
    from sj88_autocute.locked_voice_media import finish_voice

    ledgers = sorted(
        path
        for path in (work / "ledger").glob("clip_*.json")
        if re.fullmatch(r"clip_\d+\.json", path.name)
    )
    if not ledgers:
        raise ValueError("No committed picture locks")
    expected = {read(path)["clip"] for path in ledgers}
    seen = set()
    until = time.monotonic() + wait_seconds
    while True:
        done = set()
        for idx in expected:
            proof = work / "verify" / f"clip_{idx:03d}.json"
            if proof.is_file():
                item = read(proof)
                if (
                    Path(item["final"]).is_file()
                    and sha_file(Path(item["final"])) == item["sha256"]
                ):
                    done.add(idx)
        for reply_path in sorted((work / "api").glob("*/response.json")):
            pair = reply_path.parent.name
            if pair in seen:
                continue
            response = read(reply_path)
            if response.get("status") != 200:
                seen.add(pair)
                continue
            request = read(reply_path.parent / "request.json")
            idx = request["clip"]
            if idx in done or not (reply_path.parent / "provider.wav").is_file():
                continue
            if not (work / "covers" / f"clip_{idx:03d}.png").is_file():
                continue
            seen.add(pair)
            try:
                result = finish_voice(work, idx, pair, request["provider"])
                done.add(idx)
                print(
                    json.dumps(
                        {
                            "pair_id": pair,
                            "clip": idx,
                            "sha256": result["sha256"],
                            "status": "finished",
                        },
                        ensure_ascii=False,
                    ),
                    flush=True,
                )
            except Exception as exc:
                error = dict(
                    clip=idx,
                    pair_id=pair,
                    status="failed_local_finish",
                    error_type=type(exc).__name__,
                    error=str(exc),
                )
                save(reply_path.parent / "postprocess_attempt.json", error)
                print(json.dumps(error, ensure_ascii=False), flush=True)
        if done == expected or time.monotonic() >= until:
            return dict(
                expected=len(expected),
                finished=len(done),
                pending=sorted(expected - done),
            )
        time.sleep(2)


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    p = argparse.ArgumentParser()
    p.add_argument("--work", required=True, type=Path)
    p.add_argument("--clip", type=int)
    p.add_argument("--pair-id")
    p.add_argument("--provider", choices=["google", "omnivoice"], default="google")
    p.add_argument("--describe", action="store_true")
    p.add_argument("--postprocess", action="store_true")
    p.add_argument(
        "--finish-batch",
        action="store_true",
        help="Finish successful pairs from this workspace without synthesis.",
    )
    p.add_argument(
        "--wait-seconds",
        type=int,
        default=0,
        help="Watch for new successful pairs for this many seconds.",
    )
    p.add_argument("--serve-omni", action="store_true")
    p.add_argument("--port", type=int, default=0)
    p.add_argument("--speech-only", action="store_true")
    a = p.parse_args()
    work = a.work.resolve()
    if a.serve_omni:
        serve_omni(work, a.port)
        return
    if a.finish_batch:
        if a.wait_seconds < 0:
            p.error("--wait-seconds must be nonnegative")
        result = finish_batch(work, a.wait_seconds)
        print(json.dumps(result))
        sys.exit(1 if result["pending"] else 0)
    if not a.clip or a.clip < 1:
        p.error("positive --clip required")
    if a.describe:
        print(
            json.dumps(
                provider_plan(work, a.clip, a.provider, a.pair_id), ensure_ascii=False
            )
        )
        return
    if not a.pair_id or not re.fullmatch(r"[A-Za-z0-9_-]{3,96}", a.pair_id):
        p.error("safe distinct --pair-id required")
    try:
        if not a.postprocess:
            synth(work, a.clip, a.pair_id, a.provider)
        if a.speech_only:
            print(
                json.dumps(
                    read(work / "api" / a.pair_id / "response.json"), ensure_ascii=False
                )
            )
            return
        from sj88_autocute.locked_voice_media import finish_voice

        result = finish_voice(work, a.clip, a.pair_id, a.provider)
    except Exception as exc:
        result = {
            "pair_id": a.pair_id,
            "clip": a.clip,
            "provider": a.provider,
            "error": str(exc)[:1500],
        }
        save(work / "api" / a.pair_id / "runner_error.json", result)
        print(json.dumps(result, ensure_ascii=False))
        sys.exit(1)
    print(json.dumps(result, ensure_ascii=False))


if __name__ == "__main__":
    main()
