"""Play actual Shopee exports in a loopback browser QA page and write paired proof."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from html import escape
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Event, Thread
from urllib.parse import urlsplit
from uuid import uuid4
import csv
import json
import re
import time

from playwright.sync_api import sync_playwright

from scripts.autocute_workflow import atomic_json, canonical_hash
from scripts.qa_picture_first_voice import STAGES
from sj88_autocute.locked_voice import sha_file

MODE = "shopee_text_only"
VIEW = "3:4_center"
CSS = """*{box-sizing:border-box}body{margin:0;color:#183140;background:#f3f5f5;font:16px/1.55 Tahoma,sans-serif}
header{background:#173b49;color:#fff;padding:22px 30px}header div,main{max-width:1170px;margin:auto}
main{padding:22px}h1,h2,h3,p{margin:0 0 10px}a{color:#175a69}button{font:inherit;cursor:pointer;padding:7px 14px;
background:white;color:#173b49;border:1px solid #c7d6db;border-radius:5px}
button.on{background:#215467;color:white}video{display:block;width:100%;aspect-ratio:3/4;object-fit:cover;background:#16292e}
video.full{aspect-ratio:9/16;object-fit:contain}.flex{display:flex;align-items:flex-start;gap:22px}
.player{width:430px;max-width:47vw}.card,article{background:white;border:1px solid #dde6e6;border-radius:9px;padding:16px;min-width:0}
.card{max-width:560px}.nav{display:flex;gap:12px;flex-wrap:wrap;margin:9px 0}
.grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(230px,1fr));gap:16px;margin:14px 0}
table{border-collapse:collapse;background:white;width:100%}td,th{border-bottom:1px solid #dae3e4;text-align:left;padding:8px;white-space:nowrap}
td a{margin-right:8px}.scroll{overflow:auto}.muted{color:#516b76}pre{font:14px/1.5 Consolas,monospace;white-space:pre-wrap}"""


class PairVerificationError(RuntimeError):
    """A browser/API pair did not complete or could not be reconciled."""


def html_page(title, subtitle, contents, js=""):
    return f"""<!doctype html><html lang="th"><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1"><title>{escape(title)}</title>
<style>{CSS}</style><header><div><h1>{escape(title)}</h1><p>{escape(subtitle)}</p></div></header>
{contents}<script>{js}</script></html>"""


def timestamp():
    return datetime.now(timezone(timedelta(hours=7))).isoformat(timespec="milliseconds")


def expected_request(pair, row):
    return {
        "pair_id": pair,
        "mode": MODE,
        "viewport": VIEW,
        "render_sha256": row["sha256"],
        "text_sha256": row["text_sha256"],
    }


def audit_row(pair, row, posted):
    expected = expected_request(pair, row)
    if posted != expected:
        raise ValueError("Incorrect pair ID, mode, crop or text hash")
    width, height = row["geometry"]["width"], row["geometry"]["height"]
    l, t, r, b = row["geometry"]["safe"]
    actual = sha_file(Path(row["file"]))
    checks = {
        "actual_mp4_sha256": actual == row["sha256"],
        "frame_timeline": row["source_frames"] == row["output_frames"]
        and row["pts_error_s"] == 0,
        "audio_stream_bytes_and_timing": row["audio_stream_copy_verified"] is True,
        "safe_box": all(
            l <= x["bbox"][0] < x["bbox"][2] <= r
            and t <= x["bbox"][1] < x["bbox"][3] <= b
            for x in row["cues"]
        ),
        "text_visible": len(row["cues"]) == len(row["previews"]) and bool(row["cues"]),
    }
    return {
        "pair_id": pair,
        "request_id": pair,
        "mode": MODE,
        "viewport": VIEW,
        "text_sha256": row["text_sha256"],
        "request_sha256": canonical_hash(posted),
        "mp4_sha256": actual,
        "width": width,
        "height": height,
        "frames": row["output_frames"],
        "original_audio_tracks": row["audio_tracks"],
        "original_audio_packets": row["audio_packets"],
        "checks": checks,
        "passed": all(checks.values()),
    }


def review_page(pair, row):
    labels = "".join(
        f'<li>{c["start"]:.2f}–{c["end"]:.2f} วิ · {escape(" / ".join(c["lines"]))}</li>'
        for c in row["cues"]
    )
    data = json.dumps(expected_request(pair, row))
    contents = f"""<main class="flex">
<div class="player"><video src="/video/{pair}" class="full" controls preload="metadata"></video></div>
<div class="card"><h2>{escape(row['source_name'])}</h2><p>{escape(pair)}</p>
<div class="nav"><button id="crop">จำลอง 3:4</button><button id="full">เฟรมเต็ม</button></div>
<p id="view">เฟรมเต็ม</p><ul>{labels}</ul>
<button id="verify">ตรวจไฟล์ MP4</button><p id="state">พร้อมตรวจ</p><pre id="result"></pre></div></main>"""
    js = f"""
const v=document.querySelector('video'), get=id=>document.getElementById(id);
get('crop').onclick=()=>{{v.classList.remove('full');get('view').textContent='กรอบ 3:4 ตรงกลาง';}};
get('full').onclick=()=>{{v.classList.add('full');get('view').textContent='เฟรมเต็ม';}};
get('verify').onclick=async()=>{{
 get('state').textContent='กำลังตรวจไฟล์';
 try {{
  const r=await fetch('/api/verify',{{method:'POST',headers:{{'Content-Type':'application/json'}},body:JSON.stringify({data})}});
  window.audit=await r.json();
  get('state').textContent=window.audit.passed?'ตรวจไฟล์แล้ว · PASS':'ตรวจไฟล์แล้ว · FAIL';
  get('result').textContent='เฟรมภาพ '+window.audit.frames+' เฟรม\\nแพ็กเก็ตเสียงเดิม '+window.audit.original_audio_packets;
 }} catch(e) {{get('state').textContent=String(e);}}
}};
"""
    return html_page("ตรวจข้อความ Shopee", "ภาพจริงและแทร็กเสียงจากไฟล์ MP4", contents, js)


def handler_for(rows, gates):
    """Only serve explicit output assets and verification routes on loopback."""

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *_):
            pass

        def response(self, status, content_type, data):
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(data)

        def do_GET(self):
            parts = urlsplit(self.path).path.strip("/").split("/")
            if len(parts) != 2 or parts[1] not in rows:
                self.send_error(404)
                return
            action, pair = parts
            row = rows[pair]
            if action == "case":
                self.response(
                    200,
                    "text/html; charset=utf-8",
                    review_page(pair, row).encode("utf8"),
                )
            elif action == "video":
                self.video(Path(row["file"]))
            else:
                self.send_error(404)

        def video(self, path):
            total = path.stat().st_size
            start, end = 0, total - 1
            header = self.headers.get("Range")
            if header:
                m = re.fullmatch(r"bytes=(\d+)-(\d*)", header)
                if not m:
                    self.send_error(416)
                    return
                start, end = int(m[1]), min(end, int(m[2])) if m[2] else end
                if not 0 <= start <= end < total:
                    self.send_error(416)
                    return
            self.send_response(206 if header else 200)
            self.send_header("Content-Type", "video/mp4")
            self.send_header("Accept-Ranges", "bytes")
            self.send_header("Content-Length", str(end - start + 1))
            if header:
                self.send_header("Content-Range", f"bytes {start}-{end}/{total}")
            self.end_headers()
            try:
                with path.open("rb") as stream:
                    stream.seek(start)
                    remain = end - start + 1
                    while remain:
                        data = stream.read(min(remain, 256 * 1024))
                        if not data:
                            break
                        self.wfile.write(data)
                        remain -= len(data)
            except (BrokenPipeError, ConnectionAbortedError, ConnectionResetError):
                pass

        def do_POST(self):
            if self.path != "/api/verify":
                self.send_error(404)
                return
            try:
                count = int(self.headers["Content-Length"])
                if not 0 < count <= 4096:
                    raise ValueError("Incorrect audit request length")
                posted = json.loads(self.rfile.read(count))
                pair = posted["pair_id"]
                row = rows[pair]
                gates[pair].wait(8)
                body = audit_row(pair, row, posted)
                status = 200 if body["passed"] else 409
            except (ValueError, KeyError, TypeError, OSError) as exc:
                status = 400
                body = {"passed": False, "error": str(exc)}
            self.response(
                status,
                "application/json",
                json.dumps(body, ensure_ascii=False).encode("utf8"),
            )

    return Handler


def capture(browser, url, pair, row, report, gate):
    page = browser.new_page(viewport={"width": 1230, "height": 980})
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    screenshots = []
    started = timestamp()
    start = time.perf_counter()
    folder = report / "api" / pair
    binding = report / "pairs" / f"{pair}__binding.json"
    log = report / "logs" / f"{pair}.log"

    def snap(n):
        rel = f"screenshots/{pair}__{STAGES[n]}.png"
        page.screenshot(path=str(report / rel))
        screenshots.append(rel)

    def capture_request(req):
        if req.url == url + "/api/verify" and req.method == "POST":
            atomic_json(
                folder / "request.json",
                {
                    "pair_id": pair,
                    "request_id": pair,
                    "method": req.method,
                    "path": "/api/verify",
                    "body": req.post_data_json,
                },
            )

    page.on("request", capture_request)
    try:
        page.goto(f"{url}/case/{pair}", wait_until="load")
        v = page.locator("video")
        preview = row["previews"][0]["at_s"]
        page.wait_for_function(
            "()=>document.querySelector('video').readyState>=1", timeout=12000
        )
        v.evaluate("(v,t)=>v.currentTime=t", preview)
        page.wait_for_function(
            "()=>{const v=document.querySelector('video');return v.readyState>=2&&!v.seeking}"
        )
        snap(0)
        page.locator("#crop").click()
        crop = v.evaluate(
            """v=>({ratio:v.clientWidth/v.clientHeight,fit:getComputedStyle(v).objectFit,
                                width:v.videoWidth,height:v.videoHeight})"""
        )
        snap(1)
        with page.expect_response(
            lambda res: res.url == url + "/api/verify", timeout=22000
        ) as pending:
            page.locator("#verify").click()
            snap(2)
            gate.set()
        response = pending.value
        req = response.request.post_data_json
        body = response.json()
        atomic_json(
            folder / "response.json",
            {
                "pair_id": pair,
                "request_id": body.get("request_id"),
                "http_status": response.status,
                "body": body,
            },
        )
        page.wait_for_function("()=>window.audit!==undefined")
        visible = page.evaluate("()=>window.audit")
        snap(3)
        v.evaluate("async v=>{v.currentTime=Math.max(0,v.duration-.65);await v.play()}")
        page.wait_for_function(
            "()=>document.querySelector('video').ended", timeout=14000
        )
        playback = v.evaluate(
            """v=>({duration:v.duration,ended:v.ended,frames:v.getVideoPlaybackQuality().totalVideoFrames,
            audioBytes:v.webkitAudioDecodedByteCount||0,error:v.error?.message||''})"""
        )
        v.evaluate("(v,t)=>v.currentTime=t", row["previews"][-1]["at_s"])
        page.wait_for_function("()=>!document.querySelector('video').seeking")
        page.locator("#state").evaluate("(el)=>el.textContent='เล่นถึงท้ายคลิปแล้ว'")
        snap(4)
        geometry = row["geometry"]
        checks = {
            "five_screenshots": len(screenshots) == 5,
            "request_id_match": req["pair_id"]
            == body.get("pair_id")
            == body.get("request_id")
            == pair,
            "mode_text_hash_match": req == expected_request(pair, row)
            and body.get("request_sha256") == canonical_hash(req)
            and body.get("mode") == MODE
            and body.get("text_sha256") == row["text_sha256"]
            and body.get("viewport") == VIEW,
            "verified_hash": body.get("mp4_sha256") == row["sha256"],
            "browser_api_agree": visible == body
            and response.status == 200
            and body.get("passed") is True,
            "center_crop": abs(crop["ratio"] - 0.75) < 0.007
            and crop["fit"] == "cover"
            and (crop["width"], crop["height"])
            == (geometry["width"], geometry["height"]),
            "browser_playback": playback["ended"]
            and playback["frames"] > 0
            and not playback["error"]
            and not errors,
            "audio_playback": (
                playback["audioBytes"] > 0
                if row["audio_tracks"]
                else playback["audioBytes"] == 0
            ),
        }
        proof = {
            "id": f"clip-{row['clip']:03d}",
            "pair_id": pair,
            "screenshots": screenshots,
            "request_file": f"api/{pair}/request.json",
            "response_file": f"api/{pair}/response.json",
            "timing_file": f"api/{pair}/timing.json",
            "request_id_match": checks["request_id_match"],
            "mode_text_hash_match": checks["mode_text_hash_match"],
            "pair_verdict": "PASS" if all(checks.values()) else "FAIL",
            "mp4_sha256": row["sha256"],
            "checks": checks,
            "playback": playback,
            "screenshot_sha256": {f: sha_file(report / f) for f in screenshots},
        }
        if proof["pair_verdict"] != "PASS":
            raise ValueError(f"{pair}: failed browser/API checks {checks}")
        log.write_text(
            f"{started} open\n{timestamp()} PASS\n{checks}\n", encoding="utf8"
        )
        atomic_json(binding, proof)
        return proof
    except Exception as exc:
        if len(screenshots) < 5:
            try:
                snap(4)
            except Exception:
                pass
        atomic_json(
            binding,
            {
                "id": f"clip-{row['clip']:03d}",
                "pair_id": pair,
                "pair_verdict": "FAIL",
                "request_id_match": False,
                "mode_text_hash_match": False,
                "screenshots": screenshots,
                "reason": str(exc),
                "next_step": "ตรวจเบราว์เซอร์ คำขอและไฟล์จริง แล้วเรียก run อีกครั้ง",
            },
        )
        log.write_text(f"{started} open\n{timestamp()} FAIL\n{exc}\n", encoding="utf8")
        raise PairVerificationError(
            f"Browser verification {pair} failed. See {log}"
        ) from exc
    finally:
        gate.set()
        atomic_json(
            folder / "timing.json",
            {
                "pair_id": pair,
                "request_id": pair,
                "started": started,
                "finished": timestamp(),
                "elapsed_seconds": round(time.perf_counter() - start, 5),
            },
        )
        page.close()


def verify_all(report, rendered, channel):
    invocation = uuid4().hex[:8].upper()
    rows = {f"SHOPEE_{invocation}-{r['clip']:03d}-A": r for r in rendered}
    gates = {pid: Event() for pid in rows}
    server = ThreadingHTTPServer(("127.0.0.1", 0), handler_for(rows, gates))
    worker = Thread(target=server.serve_forever, daemon=True)
    worker.start()
    try:
        with sync_playwright() as pw:
            session = pw.chromium.launch(
                channel=channel,
                headless=True,
                args=["--autoplay-policy=no-user-gesture-required", "--mute-audio"],
            )
            try:
                url = f"http://127.0.0.1:{server.server_port}"
                return [
                    capture(session, url, pid, r, report, gates[pid])
                    for pid, r in rows.items()
                ]
            finally:
                session.close()
    finally:
        server.shutdown()
        server.server_close()
        worker.join()


def make_report(report, source, rendered, pairs, *, delivered=None, state, error=None):
    for sub in ("logs", "pairs", "screenshots", "api", "media"):
        (report / sub).mkdir(parents=True, exist_ok=True)
    picked = {p["pair_id"] for p in pairs}
    others = [
        f"pairs/{p.name}"
        for p in sorted((report / "pairs").glob("*__binding.json"))
        if p.name.removesuffix("__binding.json") not in picked
    ]
    checks = {f'{p["pair_id"]}:{k}': v for p in pairs for k, v in p["checks"].items()}
    mandatory = ("request_file", "response_file", "timing_file")
    for p in pairs:
        checks[p["pair_id"] + ":artifacts"] = (
            all((report / p[k]).is_file() for k in mandatory)
            and (report / "pairs" / f'{p["pair_id"]}__binding.json').is_file()
            and len(p["screenshots"]) == 5
            and all(
                sha_file(report / f) == p["screenshot_sha256"][f]
                for f in p["screenshots"]
            )
        )
    if delivered is not None:
        for item, r in zip(delivered, rendered):
            checks[f'{r["key"]}:export_sha256'] = (
                sha_file(Path(item["path"])) == item["sha256"] == r["sha256"]
            )
    count = len(rendered)
    complete = (
        len(pairs) == count
        and all(checks.values())
        and count > 0
        and all(
            p["pair_verdict"] == "PASS"
            and p["request_id_match"]
            and p["mode_text_hash_match"]
            and p["mp4_sha256"] == r["sha256"]
            for p, r in zip(pairs, rendered)
        )
    )
    if state == "PASS" and (
        not complete or delivered is None or len(delivered) != count
    ):
        raise ValueError("Evidence, export or clip list is incomplete")
    summary = {
        "mode": MODE,
        "verdict": state,
        "timestamp": timestamp(),
        "input": str(source),
        "clips": count,
        "outputs": len(delivered or []),
        "frames": sum(r["output_frames"] for r in rendered),
        "audio_packets": sum(r["audio_packets"] for r in rendered),
        "cues": sum(len(r["cues"]) for r in rendered),
        "checks_passed": sum(checks.values()),
        "checks_total": len(checks),
        "critical_errors": (1 if error else 0) + sum(not x for x in checks.values()),
        "pair_completeness": 100 if complete else 0,
        "pair_consistency": 100 if complete else 0,
        "error": error,
        "destination": str(Path(delivered[0]["path"]).parent) if delivered else None,
    }
    if error:
        atomic_json(
            report / "logs" / f"stop_{uuid4().hex[:8]}.json",
            {
                "at": summary["timestamp"],
                "reason": error,
                "classification": "input, configuration or runtime",
                "next_step": "แก้สาเหตุที่ระบุและเรียกคำสั่งเดิม ชุดหลักฐานก่อนหน้าอยู่ใน pairs",
            },
        )
    matrix = {"testcases": pairs, "earlier_bindings": others}
    atomic_json(report / "test_matrix.json", matrix)
    if delivered:
        atomic_json(report / "delivery.json", {"mp4_only": True, "files": delivered})
    with (report / "shot_table.csv").open("w", newline="", encoding="utf-8-sig") as f:
        writer = csv.writer(f)
        writer.writerow(
            [
                "source",
                "video_seconds",
                "frames",
                "start_s",
                "end_s",
                "text",
                "left",
                "top",
                "right",
                "bottom",
                "sha256",
            ]
        )
        for r in rendered:
            for cue in r["cues"]:
                writer.writerow(
                    [
                        r["source_name"],
                        r["duration_s"],
                        r["output_frames"],
                        cue["start"],
                        cue["end"],
                        " / ".join(cue["lines"]),
                        *cue["bbox"],
                        r["sha256"],
                    ]
                )
    cards = []
    evidence = []
    texts = [
        "# Shopee · เติมข้อความในกรอบ 3:4",
        "",
        f"**{state}** · {count} คลิป · {summary['timestamp']}",
        "",
    ]
    if error:
        texts += [error, ""]
    for i, r in enumerate(rendered):
        path = Path(delivered[i]["path"] if delivered else r["file"])
        links = " · ".join(
            f'<a href="{x["crop"]}">{x["cue"]}</a>' for x in r["previews"]
        )
        cards.append(
            f"""<article><video controls playsinline preload="metadata" poster="{r['poster']}" src="{path.as_uri()}"></video>
<h3>{escape(r['source_name'])}</h3><p>{r['duration_s']:.2f} วินาที · {r['output_frames']} เฟรม</p>
<div class="nav"><a href="{path.as_uri()}">MP4</a><span>ภาพ 3:4 {links}</span></div></article>"""
        )
        texts.append(
            f"- {r['source_name']} · {r['output_frames']} เฟรม · {len(r['cues'])} ข้อความ · {r['audio_packets']} แพ็กเก็ตเสียง"
        )
    for case in pairs:
        snaps = " ".join(
            f'<a href="{f}">{n+1}</a>' for n, f in enumerate(case["screenshots"])
        )
        api = " ".join(
            f'<a href="{case[k]}">{label}</a>'
            for k, label in zip(mandatory, ["คำขอ", "ผล", "เวลา"])
        )
        evidence.append(
            f"<tr><td>{case['pair_id']}</td><td>{snaps}</td><td>{api}</td><td>{case['pair_verdict']}</td></tr>"
        )
    earlier = " · ".join(f'<a href="{x}">{Path(x).stem}</a>' for x in others)
    contents = f"""<main><h2>ผลตรวจ {escape(state)}</h2>
<p>{count} คลิป · {summary['frames']:,} เฟรม · {summary['audio_packets']:,} แพ็กเก็ตเสียงเดิม</p>
<p>{escape(error or '')}</p>
<div class="nav"><button id="crop" class="on">จำลอง 3:4</button><button id="full">เฟรมเต็ม</button>
<a href="shot_table.csv">ตารางเวลาและตำแหน่งข้อความ</a><a href="summary.json">ผลตรวจ</a><a href="test_matrix.json">คู่หลักฐาน</a></div>
<div class="grid">{''.join(cards)}</div>
<h2>Browser กับ API ตรวจไฟล์บนเครื่อง</h2>
<div class="scroll"><table><thead><tr><th>รหัสคู่</th><th>ภาพ UI</th><th>API</th><th>ผล</th></tr></thead>
<tbody>{''.join(evidence)}</tbody></table></div><p>{earlier}</p></main>"""
    js = """const all=[...document.querySelectorAll('video')];
document.getElementById('crop').onclick=()=>all.forEach(v=>v.classList.remove('full'));
document.getElementById('full').onclick=()=>all.forEach(v=>v.classList.add('full'));
all.forEach(v=>v.onplay=()=>all.filter(p=>p!==v).forEach(p=>p.pause()));"""
    (report / "report.html").write_text(
        html_page(
            "Shopee · เติมข้อความ", "กรอบ 3:4 จำลองจากกึ่งกลางของไฟล์จริง", contents, js
        ),
        encoding="utf8",
    )
    texts += [
        "",
        "[ดูคลิปและภาพ 3:4](report.html) · [ตารางช็อต](shot_table.csv) · [คู่หลักฐาน](test_matrix.json)",
    ]
    (report / "report.md").write_text("\n".join(texts) + "\n", encoding="utf8")
    atomic_json(report / "summary.json", summary)
    return summary
