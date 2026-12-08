"""Capture genuine paired browser and TTS evidence for a picture-first chat run.

The producer describes its provider input, then makes the real request when
Generate is clicked. This harness only serves loopback requests and never stores
the credential or sends a substitute request on the producer's behalf.
"""

from __future__ import annotations

import argparse
import asyncio
import hashlib
import hmac
import json
import os
import re
import secrets
import subprocess
import sys
import tempfile
import threading
import time
from datetime import UTC, datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from playwright.async_api import async_playwright

FIELDS = (
    "provider",
    "model",
    "voice",
    "style",
    "tagged_text",
    "spoken_text",
    "picture_sha256",
    "body",
)
STAGES = (
    "01_open_page",
    "02_input_ready",
    "03_click_generate",
    "04_result_state",
    "05_audio_ready_or_error",
)
SENSITIVE = re.compile(rb"AIza[A-Za-z0-9_-]{30,}")


def utc():
    return datetime.now(UTC).isoformat()


def read(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def save(path, obj):
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(
        mode="w", encoding="utf8", dir=path.parent, suffix=".partial", delete=False
    ) as tmp:
        pending = Path(tmp.name)
        try:
            json.dump(obj, tmp, indent=2, ensure_ascii=False)
            tmp.write("\n")
        except (TypeError, ValueError, OSError):
            tmp.close()
            pending.unlink(missing_ok=True)
            raise
    try:
        for attempt in range(7):
            try:
                pending.replace(path)
                break
            except PermissionError as exc:
                if getattr(exc, "winerror", None) not in {5, 32} or attempt == 6:
                    raise
                # A Windows reader can briefly hold the destination without delete sharing.
                time.sleep(0.025 * 2**attempt)
    finally:
        pending.unlink(missing_ok=True)


def file_sha(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def text_sha(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def body_sha(body):
    def normalize(value):
        if isinstance(value, dict):
            return {key: normalize(item) for key, item in value.items()}
        if isinstance(value, list):
            return [normalize(item) for item in value]
        if isinstance(value, float) and value.is_integer():
            return int(value)
        return value

    return text_sha(
        json.dumps(
            normalize(body),
            sort_keys=True,
            separators=(",", ":"),
            ensure_ascii=False,
        )
    )


def clean_error(msg):
    return re.sub(r"AIza[A-Za-z0-9_-]{25,}", "[redacted]", str(msg))[-1400:]


class Run:
    def __init__(self, args):
        self.work = args.work.resolve()
        self.report = args.report.resolve()
        self.runner = args.runner.resolve()
        self.provider = args.provider
        self.prefix = args.pair_prefix
        self.attempt = args.attempt
        self.picture_dir = (args.picture_dir or self.work / "picture").resolve()
        self.result_wav = args.result_wav
        self.speech_only = args.speech_only
        self.port_token = secrets.token_urlsafe(32)
        self.forms = {}
        self.jobs = {}
        self.lock = threading.Lock()
        self.hold = threading.Event()
        self.report.mkdir(parents=True, exist_ok=True)
        for name in ("api", "screenshots", "pairs", "logs"):
            (self.report / name).mkdir(exist_ok=True)

    def pair(self, clip):
        return f"{self.prefix}-{clip:03d}-{self.attempt}"

    def packet(self, pair):
        return self.report / "api" / pair

    def command(self, clip, *options):
        return [
            sys.executable,
            str(self.runner),
            "--work",
            str(self.work),
            "--clip",
            str(clip),
            "--provider",
            self.provider,
            *options,
        ]

    def prepare(self, clip):
        pair = self.pair(clip)
        if (self.packet(pair) / "ui_request.json").exists() or (
            self.work / "api" / pair / "request.json"
        ).exists():
            raise ValueError(f"Attempt already submitted: {pair}")
        res = subprocess.run(
            self.command(clip, "--describe", "--pair-id", pair),
            check=False,
            capture_output=True,
            encoding="utf8",
            errors="replace",
            env={**os.environ, "PYTHONIOENCODING": "utf-8"},
            timeout=100,
        )
        if res.returncode:
            raise ValueError(
                f"{pair} --describe: {clean_error(res.stderr or res.stdout)}"
            )
        d = json.loads(res.stdout)
        form = {k: d[k] for k in FIELDS}
        if form["provider"] != self.provider or not all(form.values()):
            raise ValueError(f"Invalid provider/form for {pair}")
        picture = self.picture_dir / f"clip_{clip:03d}.mp4"
        if not picture.is_file() or file_sha(picture) != form["picture_sha256"]:
            raise ValueError(
                f"{pair} referenced picture does not match the current run"
            )
        self.forms[clip] = form
        save(
            self.report / "logs" / f"{pair}_preflight.json",
            {
                "utc": utc(),
                "pair_id": pair,
                "fully_planned_form": form,
                "picture": str(picture),
                "body_sha256": body_sha(form["body"]),
            },
        )
        return form

    def launch(self, data):
        clip = data.get("clip")
        pair = data.get("pair_id", "")
        if clip not in self.forms or pair != self.pair(clip):
            raise ValueError("invalid case")
        if any(data.get(k) != v for k, v in self.forms[clip].items()):
            raise ValueError("visible form changed")
        with self.lock:
            folder = self.packet(pair)
            if pair in self.jobs or (folder / "ui_request.json").exists():
                raise ValueError("repeated attempt")
            event = {
                "state": "pending",
                "request_id": pair,
                "pair_id": pair,
                "clip": clip,
                "provider": self.provider,
                "utc_start": utc(),
            }
            self.jobs[pair] = event
            save(
                folder / "ui_request.json",
                {
                    "body": data,
                    "method": "POST",
                    "path": "/generate",
                    "utc": event["utc_start"],
                },
            )
        threading.Thread(target=self.execute, args=(clip, pair), daemon=True).start()
        return event.copy()

    def execute(self, clip, pair):
        folder = self.work / "api" / pair
        packet = self.packet(pair)
        try:
            command = self.command(clip, "--pair-id", pair)
            if self.speech_only:
                command.append("--speech-only")
            proc = subprocess.run(
                command,
                check=False,
                capture_output=True,
                encoding="utf8",
                errors="replace",
                env={**os.environ, "PYTHONIOENCODING": "utf-8"},
            )
            raw = folder / self.result_wav
            for file in (
                "request.json",
                "response.json",
                "timing.json",
                "attempts.json",
            ):
                source = folder / file
                if not source.is_file():
                    continue
                blob = source.read_bytes()
                if SENSITIVE.search(blob):
                    raise ValueError("Producer evidence contains credential")
                (packet / file).write_bytes(blob)
            response = (
                read(packet / "response.json")
                if (packet / "response.json").is_file()
                else {}
            )
            failure = (
                (
                    response.get("error")
                    or proc.stderr
                    or proc.stdout
                    or "producer failed"
                )
                if proc.returncode
                else ""
            )
            event = {
                "state": "complete" if proc.returncode == 0 else "error",
                "runner_exit": proc.returncode,
                "pair_id": pair,
                "request_id": pair,
                "clip": clip,
                "provider": self.provider,
                "status": response.get("status"),
                "provider_response_id": response.get("provider_response_id"),
                "wav": raw.exists(),
                "wav_sha256": file_sha(raw) if raw.exists() else None,
                "error": clean_error(failure),
                "utc_end": utc(),
            }
            if event["status"] in (401, 403, 404, 429):
                self.hold.set()
        except Exception as exc:  # noqa: BLE001 - Always publish a terminal state to the browser.
            event = {
                "state": "error",
                "pair_id": pair,
                "request_id": pair,
                "provider": self.provider,
                "error": clean_error(exc),
                "wav": False,
                "utc_end": utc(),
            }
            self.hold.set()
        save(packet / "runner_status.json", event)
        (self.report / "logs" / f"{pair}.log").write_text(
            f"{self.jobs[pair]['utc_start']} UI submit\n{event['utc_end']} {event['state']} {event.get('error', '')}\n",
            encoding="utf8",
        )
        with self.lock:
            self.jobs[pair].update(event)


def handler(run):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def reply(
            self, status, data, mime="application/json;charset=utf-8", cookie=False
        ):
            blob = (
                data
                if isinstance(data, bytes)
                else json.dumps(data, ensure_ascii=False).encode()
            )
            self.send_response(status)
            self.send_header("Content-Type", mime)
            self.send_header("Content-Length", str(len(blob)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            if cookie:
                self.send_header(
                    "Set-Cookie",
                    "driver=" + run.port_token + "; SameSite=Strict; HttpOnly; Path=/",
                )
            self.end_headers()
            try:
                self.wfile.write(blob)
            except (BrokenPipeError, ConnectionResetError):
                pass

        def authenticated(self):
            return hmac.compare_digest(
                self.headers.get("Cookie", ""), "driver=" + run.port_token
            )

        def do_GET(self):
            u = urlsplit(self.path)
            qs = parse_qs(u.query)
            one = lambda k: qs.get(k, [""])[0]
            if u.path == "/" and hmac.compare_digest(one("permit"), run.port_token):
                return self.reply(
                    200,
                    Path(__file__).with_name("qa_voice_page.html").read_bytes(),
                    "text/html;charset=utf-8",
                    True,
                )
            if not self.authenticated():
                return self.reply(403, {"error": "restricted"})
            if (
                u.path == "/input"
                and one("clip").isdecimal()
                and int(one("clip")) in run.forms
            ):
                return self.reply(200, run.forms[int(one("clip"))])
            pair = one("pair")
            with run.lock:
                current = run.jobs.get(pair, {}).copy()
            if current and u.path == "/result":
                return self.reply(200, current)
            if current and u.path == "/wav":
                path = run.work / "api" / pair / run.result_wav
                if path.exists():
                    return self.reply(200, path.read_bytes(), "audio/wav")
            return self.reply(404, {"error": "unavailable"})

        def do_POST(self):
            origin = f"http://127.0.0.1:{self.server.server_port}"
            if not self.authenticated() or self.headers.get("Origin") != origin:
                return self.reply(403, {"error": "restricted"})
            if self.path != "/generate":
                return self.reply(404, {"error": "unknown path"})
            length = int(self.headers.get("Content-Length", 0))
            if length < 1 or length > 140000:
                return self.reply(400, {"error": "invalid body"})
            try:
                started = run.launch(json.loads(self.rfile.read(length)))
            except (ValueError, OSError) as exc:
                return self.reply(422, {"error": clean_error(exc)})
            return self.reply(202, started)

    return Handler


async def run_case(run, browser, clip, port):
    pair = run.pair(clip)
    parent = run.packet(pair)
    context = await browser.new_context(viewport={"width": 1360, "height": 900})
    page = await context.new_page()
    shots = []

    async def snap(stage):
        p = run.report / "screenshots" / f"{pair}__{stage}.png"
        await page.screenshot(path=str(p), full_page=True, animations="disabled")
        shots.append(p.relative_to(run.report).as_posix())

    try:
        await page.goto(
            f"http://127.0.0.1:{port}/?clip={clip}&pair={pair}&permit={run.port_token}"
        )
        await snap(STAGES[0])
        await page.get_by_role("button", name="โหลดภาพล็อกและค่าพากย์").click()
        await page.wait_for_function("window.sj.stage==='input'")
        visible = await page.evaluate("window.sj.form")
        await snap(STAGES[1])
        async with page.expect_response(
            lambda x: urlsplit(x.url).path == "/generate"
        ) as pending:
            await page.get_by_role("button", name="Generate").click()
        start = await pending.value
        started = await start.json()
        save(
            parent / "browser_start.json",
            {
                "status": start.status,
                "request": start.request.post_data_json,
                "response": started,
            },
        )
        await page.wait_for_function("['pending','result'].includes(window.sj.stage)")
        await snap(STAGES[2])
        await page.wait_for_function(
            "window.sj.stage==='result'", timeout=60 * 60 * 1000
        )
        event = await page.evaluate("window.sj.result")
        await snap(STAGES[3])
        audible = {}
        if event.get("wav"):
            audible = await page.locator("#player").evaluate(
                """async v=>{const response=await fetch(v.src);const raw=await response.arrayBuffer();const bytes=raw.byteLength;const hash=Array.from(new Uint8Array(await crypto.subtle.digest('SHA-256',raw))).map(x=>x.toString(16).padStart(2,'0')).join('');await v.play();await new Promise((ok,no)=>{const stop=Date.now()+6500,i=setInterval(()=>{if(v.currentTime>.7){clearInterval(i);ok()}else if(Date.now()>stop){clearInterval(i);no(Error('stalled'))}},60)});v.pause();return {sha256:hash,size:bytes,playhead:v.currentTime,duration:v.duration,http_status:response.status,ready_state:v.readyState}}"""
            )
        await snap(STAGES[4])
        save(
            parent / "browser_result.json",
            {"visible_input": visible, "upstream": event, "wav": audible, "utc": utc()},
        )
        result = bind(run, clip, shots)
        print(f"{pair} {result['pair_verdict']}", flush=True)
        if result["pair_verdict"] != "PASS":
            failed = [key for key, passed in result["checks"].items() if not passed]
            raise RuntimeError(f"{pair} incomplete or failed: {', '.join(failed)}")
    finally:
        await context.close()


def bind(run, clip, shots):
    pair = run.pair(clip)
    packet = run.packet(pair)
    opt = lambda name: read(packet / name) if (packet / name).is_file() else {}
    req = opt("request.json")
    res = opt("response.json")
    timing = opt("timing.json")
    start = opt("browser_start.json")
    display = opt("browser_result.json")
    form = display["visible_input"]
    wav = display["wav"]
    plan = read(run.report / "logs" / f"{pair}_preflight.json")["fully_planned_form"]
    body = req.get("body")
    ui_body = dict(pair_id=pair, clip=clip, **form)
    observed = res.get("wav_sha256") or res.get("audio_sha256")
    if run.provider == "google":
        parts = [
            block
            for step in res.get("body", {}).get("steps", [])
            for block in step.get("content", [])
            if block.get("type") == "audio"
        ]
        transport_digest = (
            (parts[0].get("data", {}) or {}).get("sha256") if len(parts) == 1 else None
        )
    else:
        local_response = res.get("body") or {}
        transport_digest = (
            local_response.get("audio_sha256")
            if isinstance(local_response, dict)
            else None
        )
    request_ids = [
        start.get("response", {}).get("request_id"),
        req.get("request_id"),
        res.get("request_id"),
        timing.get("request_id"),
        display["upstream"].get("request_id"),
    ]
    checks = {
        "five_screens": len(shots) == 5
        and all((run.report / s).is_file() for s in shots),
        "browser_submit": start.get("status") == 202,
        "request_id_match": request_ids == [pair] * len(request_ids),
        "provider_body_matches": body_sha(body)
        == body_sha(form["body"])
        == body_sha(plan["body"]),
        "web_form_matches": opt("ui_request.json").get("body")
        == start.get("request")
        == ui_body,
        "picture_bound": file_sha(run.picture_dir / f"clip_{clip:03d}.mp4")
        == form["picture_sha256"]
        == plan["picture_sha256"],
        "text_mode_hashes_match": all(form[k] == plan[k] for k in FIELDS),
        "provider_identity_matches": form["provider"] == run.provider,
        "success_status": res.get("status") == 200,
        "transport_provider_matches": req.get("provider")
        == res.get("provider")
        == run.provider,
        "upstream_or_local_correlation": run.provider == "google"
        or res.get("provider_response_id") == pair,
        "upstream_response_file_hash": bool(transport_digest)
        and transport_digest
        == observed
        == wav.get("sha256")
        == display["upstream"].get("wav_sha256"),
        "downloaded_actual_wav": wav.get("http_status") == 200
        and wav.get("size", 0) > 44,
        "chrome_playback": wav.get("playhead", 0) > 0.7
        and wav.get("duration", 0) > 0.7,
        "timing_recorded": bool(timing),
        "runner_completed": display["upstream"].get("state") == "complete",
    }
    base = packet.relative_to(run.report).as_posix()
    binding = {
        "id": f"clip-{clip:03}-{run.attempt}",
        "pair_id": pair,
        "screenshots": shots,
        "request_file": base + "/request.json",
        "response_file": base + "/response.json",
        "timing_file": base + "/timing.json",
        "request_id_match": checks["request_id_match"],
        "mode_text_hash_match": checks["text_mode_hashes_match"]
        and checks["provider_body_matches"]
        and checks["web_form_matches"],
        "request_ids": request_ids,
        "picture_sha256": form["picture_sha256"],
        "provider": run.provider,
        "model": form["model"],
        "voice": form["voice"],
        "ui_spoken_sha256": text_sha(form["spoken_text"]),
        "actual_body_sha256": body_sha(body),
        "expected_body_sha256": body_sha(form["body"]),
        "body_hash_format": "canonical JSON; integral floats normalized to integers",
        "wav_sha256": wav.get("sha256"),
        "screenshot_sha256": {s: file_sha(run.report / s) for s in shots},
        "checks": checks,
        "pair_verdict": "PASS" if all(checks.values()) else "FAIL",
        "utc": utc(),
    }
    save(run.report / "pairs" / f"{pair}__binding.json", binding)
    return binding


async def run_all(args):
    run = Run(args)
    for n in args.clips:
        run.prepare(n)
    server = ThreadingHTTPServer(("127.0.0.1", 0), handler(run))
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        async with async_playwright() as p:
            browser = await p.chromium.launch(
                channel=args.browser_channel,
                args=["--autoplay-policy=no-user-gesture-required"],
            )
            semaphore = asyncio.Semaphore(args.concurrency)

            async def bounded(n):
                async with semaphore:
                    if run.hold.is_set():
                        return "Held after provider refused earlier request"
                    await run_case(run, browser, n, server.server_port)

            results = await asyncio.gather(
                *(bounded(n) for n in args.clips), return_exceptions=True
            )
            await browser.close()
            failures = [
                (n, clean_error(r))
                for n, r in zip(args.clips, results)
                if r is not None
            ]
            if failures:
                print("Incomplete cases", failures, file=sys.stderr)
                return 2
        return 0
    finally:
        server.shutdown()


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--work", type=Path, required=True)
    p.add_argument("--report", type=Path, required=True)
    p.add_argument("--runner", type=Path, required=True)
    p.add_argument("--clips", type=int, nargs="+", required=True)
    p.add_argument("--provider", required=True)
    p.add_argument("--attempt", required=True)
    p.add_argument("--pair-prefix", default="CHAT")
    p.add_argument("--result-wav", default="provider.wav")
    p.add_argument("--picture-dir", type=Path)
    p.add_argument("--browser-channel", default="chrome")
    p.add_argument("--concurrency", type=int, default=1)
    p.add_argument(
        "--speech-only",
        action="store_true",
        help="Produce provider audio now, then check the final MP4 once postprocessing is complete.",
    )
    args = p.parse_args()
    if (
        not (1 <= args.concurrency <= 3)
        or len(set(args.clips)) != len(args.clips)
        or min(args.clips) <= 0
    ):
        p.error("Unique positive clip ids and concurrency 1–3 required")
    if not re.fullmatch(r"[A-Z0-9_]+", args.pair_prefix) or not re.fullmatch(
        r"[A-Z0-9_]+", args.attempt
    ):
        p.error("Use a URL-safe uppercase pair prefix and attempt")
    if Path(args.result_wav).name != args.result_wav:
        p.error("WAV must be a basename")
    raise SystemExit(asyncio.run(run_all(args)))
