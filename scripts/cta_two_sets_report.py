"""Pair the two candidate MP4s with browser playback and loopback audit evidence."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from html import escape
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Event, Thread
from uuid import uuid4
import csv
import json
import re
import time

from scripts.autocute_workflow import atomic_json, canonical_hash
from scripts.qa_picture_first_voice import STAGES
from sj88_autocute.locked_voice import sha_file

MODE = "cta_two_sets"
ICT = timezone(timedelta(hours=7))
CSS = """*{box-sizing:border-box}body{margin:0;background:#15231d;color:#f8f7ed;font:16px/1.55 system-ui,sans-serif}
main,header{max-width:1250px;margin:auto;padding:20px}h1,h2,h3,p{margin:0 0 9px}button{cursor:pointer;font:inherit;padding:7px 12px}
a{color:#c4e7b3}nav{display:flex;gap:12px;flex-wrap:wrap}.pairs{display:grid;gap:18px;margin-top:18px}
article{background:#22372a;border-radius:8px;padding:14px}.videos{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:13px}
video{display:block;width:100%;height:min(62vh,580px);background:#101813}small{display:block;overflow-wrap:anywhere}
.results{max-width:720px}.qa video{height:min(65vh,520px)}.qa .videos{max-width:710px;margin-top:13px}"""


def document(title, body, javascript=""):
    return f"""<!doctype html><html lang="th"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>{escape(title)}</title><style>{CSS}</style>{body}<script>{javascript}</script></html>"""


def audit_request(pair, row):
    return {
        "pair_id": pair,
        "request_id": pair,
        "mode": MODE,
        "text_sha256": canonical_hash(
            {
                "caption": row["caption"]["cta_caption"],
                "spoken": row["spoken"]["recognized_cta"],
            }
        ),
        "timeline_sha256": canonical_hash(row["cut"]),
        "with_cta_sha256": row["a_hash"],
        "no_cta_sha256": row["b_hash"],
    }


def audit_media(pair, row, request, report):
    a_hash, b_hash = (sha_file(Path(row[key])) for key in ("a_path", "b_path"))
    checks = dict(row["checks"])
    checks.update(
        {
            "request_matches_planned_pair": request == audit_request(pair, row),
            "actual_staged_mp4_hashes": a_hash == row["a_hash"]
            and b_hash == row["b_hash"],
            "actual_comparison_image": sha_file(report / row["frame_comparison"])
            == row["comparison_sha256"],
            "different_lengths": 0 < row["b_seconds"] < row["a_seconds"],
            "verified_output_audio_and_timing": row["audit"]["picture_timing_exact"]
            and row["audit"]["tail_asr"]["passed"]
            and row["audit"]["audio_prefix_pearson"] >= 0.988,
        }
    )
    return {
        **audit_request(pair, row),
        "with_cta_sha256": a_hash,
        "no_cta_sha256": b_hash,
        "request_sha256": canonical_hash(request),
        "a_seconds": row["a_seconds"],
        "b_seconds": row["b_seconds"],
        "tail_mode": row["tail_mode"],
        "checks": checks,
        "passed": all(checks.values()),
    }


def review_page(pair, row):
    body = f"""<main class="qa"><h1>{escape(row["name"])}</h1><p>{escape(pair)}</p>
<nav><button id="load">โหลดทั้งสองไฟล์</button><button id="verify" disabled>ตรวจคู่ MP4</button></nav>
<p id="state">เปิดหน้าตรวจแล้ว</p><div class="videos">
<section><h3>01 ชวนกดตะกร้า</h3><video id="a" controls preload="none"></video></section>
<section><h3>02 ตัดคำชวนกดตะกร้า</h3><video id="b" controls preload="none"></video></section></div>
<p class="results" id="result"></p></main>"""
    data = json.dumps(audit_request(pair, row), ensure_ascii=True)
    javascript = """
const by=id=>document.getElementById(id), a=by('a'), b=by('b'), state=by('state'), request=__PAYLOAD__;
const waitVideo=v=>new Promise((resolve,reject)=>{
  if(v.readyState>=2)return resolve();
  v.addEventListener('loadeddata',resolve,{once:true});v.addEventListener('error',reject,{once:true});
});
by('load').onclick=async()=>{
  a.src='/a/'+request.pair_id;b.src='/b/'+request.pair_id;a.preload='auto';b.preload='auto';a.load();b.load();
  await Promise.all([waitVideo(a),waitVideo(b)]);
  state.textContent='พร้อมตรวจทั้งสองไฟล์';by('verify').disabled=false;
};
by('verify').onclick=async()=>{
  state.textContent='กำลังตรวจ SHA-256 เสียง ซับ และเวลาตัด';by('verify').disabled=true;
  const r=await fetch('/api/verify',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(request)});
  window.audit=await r.json();
  state.textContent=(window.audit.passed?'ผลตรวจผ่าน ':'ผลตรวจไม่ผ่าน ')+request.pair_id;
  by('result').textContent=window.audit.passed?window.audit.a_seconds.toFixed(3)+' วิ / '+window.audit.b_seconds.toFixed(3)+' วิ':window.audit.error;
};
"""
    return document("ตรวจคลิปสองชุด", body, javascript.replace("__PAYLOAD__", data))


def handler_for(rows, gates, report):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *_):
            pass

        def send_data(self, status, mime, data):
            self.send_response(status)
            self.send_header("Content-Type", mime)
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(data)

        def do_GET(self):
            parts = self.path.strip("/").split("/")
            if (
                len(parts) != 2
                or parts[1] not in rows
                or parts[0] not in {"case", "a", "b"}
            ):
                self.send_error(404)
                return
            action, pair = parts
            row = rows[pair]
            if action == "case":
                self.send_data(
                    200,
                    "text/html; charset=utf-8",
                    review_page(pair, row).encode("utf-8"),
                )
                return
            self.video(Path(row[f"{action}_path"]))

        def video(self, path):
            size = path.stat().st_size
            header = self.headers.get("Range")
            start, end = 0, size - 1
            if header:
                requested = re.fullmatch(r"bytes=(\d+)-(\d*)", header)
                if requested:
                    start = int(requested[1])
                    end = min(size - 1, int(requested[2])) if requested[2] else end
                if not requested or not 0 <= start <= end < size:
                    self.send_error(416)
                    return
            self.send_response(206 if header else 200)
            self.send_header("Content-Type", "video/mp4")
            self.send_header("Content-Length", str(end - start + 1))
            self.send_header("Accept-Ranges", "bytes")
            if header:
                self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
            self.end_headers()
            try:
                with path.open("rb") as stream:
                    stream.seek(start)
                    remaining = end - start + 1
                    while remaining:
                        data = stream.read(min(remaining, 256 * 1024))
                        if not data:
                            break
                        self.wfile.write(data)
                        remaining -= len(data)
            except (BrokenPipeError, ConnectionAbortedError, ConnectionResetError):
                pass

        def do_POST(self):
            if self.path != "/api/verify":
                self.send_error(404)
                return
            started = time.perf_counter()
            try:
                n = int(self.headers["Content-Length"])
                if not 0 < n < 4096:
                    raise ValueError("Invalid audit payload size")
                request = json.loads(self.rfile.read(n))
                pair = request["pair_id"]
                gates[pair].wait(7)
                body = audit_media(pair, rows[pair], request, report)
                status = 200 if body["passed"] else 409
            except (ValueError, KeyError, OSError, TypeError) as error:
                body, status = {"passed": False, "error": str(error)}, 400
            body["elapsed_seconds"] = round(time.perf_counter() - started, 5)
            self.send_data(
                status,
                "application/json",
                json.dumps(body, ensure_ascii=False).encode("utf-8"),
            )

    return Handler


PLAY_TO_END = """async ({ta,tb})=>{
 const a=document.querySelector('#a'), b=document.querySelector('#b');
 async function seek(v,t,step) {
   const ready=()=>!v.seeking && v.readyState>=2 && Math.abs(v.currentTime-t)<0.035;
   if(ready())return;
   v.currentTime=t;
   const deadline=performance.now()+8000;
   while(!ready()) {
     if(v.error || performance.now()>deadline)
       throw Error('Seek timeout at '+step+' ('+v.id+' '+v.currentTime+'/'+t+', ready '+v.readyState+')');
     await new Promise(resolve=>setTimeout(resolve,40));
   }
 }
 async function end(v) {
   await seek(v,Math.max(.01,v.duration-.35),'before playback');await v.play();
   await new Promise((r,j)=>{if(v.ended)return r();const timer=setTimeout(()=>j(Error('End timeout')),4000);
     v.addEventListener('ended',()=>{clearTimeout(timer);r();},{once:true});});
   return {ended:v.ended,duration:v.duration,width:v.videoWidth,height:v.videoHeight,
           audio:v.webkitAudioDecodedByteCount||0,frames:v.getVideoPlaybackQuality().totalVideoFrames,error:v.error?.message};
 }
 const full=await end(a), trimmed=await end(b);
 await seek(a,ta,'CTA preview');await seek(b,tb,'trim preview');
 document.querySelector('#result').textContent+=' · เล่นถึงจบทั้งภาพและเสียงของสองไฟล์แล้ว';
 return {full,trimmed,frame_a:a.currentTime,frame_b:b.currentTime};
}"""


def capture(browser, url, pair, row, gate, report):
    folder = report / "api" / pair
    browser_page = browser.new_page(viewport={"width": 920, "height": 770})
    screenshots = []
    began = time.perf_counter()
    timestamp = datetime.now(ICT).isoformat()
    errors = []
    browser_page.on("pageerror", lambda error: errors.append(str(error)))

    def snapshot(i):
        rel = f"screenshots/{pair}__{STAGES[i]}.png"
        browser_page.screenshot(path=str(report / rel), animations="disabled")
        screenshots.append(rel)

    path = report / "pairs" / f"{pair}__binding.json"
    binding = {
        "id": row["name"],
        "pair_id": pair,
        **{
            f"{x}_file": f"api/{pair}/{x}.json"
            for x in ("request", "response", "timing")
        },
    }
    try:
        browser_page.goto(f"{url}/case/{pair}", wait_until="domcontentloaded")
        snapshot(0)
        browser_page.locator("#load").click()
        browser_page.wait_for_function(
            "!document.querySelector('#verify').disabled", timeout=9000
        )
        snapshot(1)
        start_api = time.perf_counter()
        with browser_page.expect_response(
            lambda response: response.url == url + "/api/verify", timeout=16000
        ) as pending:
            browser_page.locator("#verify").click()
            snapshot(2)
            gate.set()
        response = pending.value
        request = response.request.post_data_json
        body = response.json()
        atomic_json(
            folder / "request.json",
            {
                "pair_id": pair,
                "request_id": request["request_id"],
                "method": response.request.method,
                "url": response.url,
                "body": request,
            },
        )
        atomic_json(
            folder / "response.json",
            {
                "pair_id": pair,
                "request_id": body.get("request_id"),
                "http_status": response.status,
                "body": body,
            },
        )
        browser_page.wait_for_function("window.audit !== undefined", timeout=6500)
        visible = browser_page.evaluate("window.audit")
        snapshot(3)
        playback = browser_page.evaluate(
            PLAY_TO_END, {"ta": row["a_preview_s"], "tb": row["b_preview_s"]}
        )
        atomic_json(folder / "playback.json", playback)
        snapshot(4)
        ids = (
            request.get("request_id")
            == body.get("request_id")
            == body.get("pair_id")
            == pair
        )
        match = (
            request == audit_request(pair, row)
            and all(
                request[k] == body.get(k)
                for k in ("mode", "text_sha256", "timeline_sha256")
            )
            and body.get("request_sha256") == canonical_hash(request)
        )
        audio_video = all(
            v["ended"]
            and v["audio"] > 0
            and v["frames"] > 0
            and not v.get("error")
            and (v["width"], v["height"]) == (row["width"], row["height"])
            and abs(v["duration"] - row[key]) < 0.050
            for v, key in (
                (playback["full"], "a_seconds"),
                (playback["trimmed"], "b_seconds"),
            )
        )
        checks = {
            **body.get("checks", {}),
            "request_id_match": ids,
            "mode_text_hash_match": match,
            "both_mp4s_played_to_end": audio_video and not errors,
            "browser_result_matches_api": visible == body
            and response.status == 200
            and body["passed"],
            "five_screenshots": len(screenshots) == len(STAGES),
            "matching_two_files": body.get("with_cta_sha256") == row["a_hash"]
            and body.get("no_cta_sha256") == row["b_hash"],
        }
        binding.update(
            {
                "request_id_match": ids,
                "mode_text_hash_match": match,
                "checks": checks,
                "pair_verdict": "PASS" if all(checks.values()) else "FAIL",
                "api_browser_elapsed_seconds": round(
                    time.perf_counter() - start_api, 5
                ),
            }
        )
    except Exception as error:
        if len(screenshots) < 5:
            try:
                snapshot(4)
            except Exception:
                pass
        binding.update(
            {
                "request_id_match": False,
                "mode_text_hash_match": False,
                "pair_verdict": "FAIL",
                "checks": {},
                "error": str(error),
            }
        )
    finally:
        gate.set()
        atomic_json(
            folder / "timing.json",
            {
                "pair_id": pair,
                "request_id": pair,
                "started": timestamp,
                "finished": datetime.now(ICT).isoformat(),
                "wall_seconds": round(time.perf_counter() - began, 5),
            },
        )
        browser_page.close()
    binding["screenshots"] = screenshots
    binding["screenshot_sha256"] = {x: sha_file(report / x) for x in screenshots}
    atomic_json(path, binding)
    (report / "logs" / f"{pair}.log").write_text(
        f"{timestamp} {binding['pair_verdict']}\n{binding.get('error', binding['checks'])}\n",
        encoding="utf8",
    )
    return binding


def verify_pairs(rows, report, channel):
    from playwright.sync_api import sync_playwright

    tag = uuid4().hex[:8].upper()
    named = {f"CTA2-{tag}-{i:03d}": row for i, row in enumerate(rows, 1)}
    indexed = {
        f"{stem}-{attempt}": row
        for stem, row in named.items()
        for attempt in ("A", "B")
    }
    gates = {k: Event() for k in indexed}
    server = ThreadingHTTPServer(("127.0.0.1", 0), handler_for(indexed, gates, report))
    Thread(target=server.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{server.server_port}"
    pairs = []
    try:
        with sync_playwright() as pw:
            opts = {"channel": channel} if channel else {}
            browser = pw.chromium.launch(
                headless=True,
                args=["--autoplay-policy=no-user-gesture-required"],
                **opts,
            )
            try:
                for stem, row in named.items():
                    pair = f"{stem}-A"
                    result = capture(browser, url, pair, row, gates[pair], report)
                    if (
                        result["pair_verdict"] == "FAIL"
                        and "timeout" in result.get("error", "").lower()
                    ):
                        first = {
                            "pair_id": pair,
                            "error": result["error"],
                            "binding": f"pairs/{pair}__binding.json",
                        }
                        pair = f"{stem}-B"
                        result = capture(browser, url, pair, row, gates[pair], report)
                        result["previous_attempt"] = first
                        atomic_json(report / "pairs" / f"{pair}__binding.json", result)
                    row["pair_id"] = pair
                    pairs.append(result)
                    print(f"{pair} {result['pair_verdict']} {row['name']}", flush=True)
            finally:
                browser.close()
    finally:
        server.shutdown()
        server.server_close()
    return pairs


def report_bundle(report, source, output, count, rows, pairs, errors, published):
    title = "คลิปสองชุด ชวนกดตะกร้าและตัดคำชวน"
    passed = sum(p["pair_verdict"] == "PASS" for p in pairs)
    status = (
        "PASS"
        if published and not errors and passed == count and count > 0
        else "BLOCKED"
    )
    checks = [v for p in pairs for v in p.get("checks", {}).values()]
    summary = {
        "schema": "sj88.autocute.cta_two_sets.v1",
        "status": status,
        "timestamp_ict": datetime.now(ICT).isoformat(),
        "source": str(source),
        "output": str(output),
        "source_count": count,
        "verified_pairs": passed,
        "released_mp4s": 2 * count if status == "PASS" else 0,
        "pair_completeness": round(100 * passed / max(1, count), 2),
        "pair_consistency": round(100 * passed / max(1, count), 2),
        "checks_passed": sum(checks),
        "checks_total": len(checks),
        "critical_errors": len(errors),
        "errors": errors,
        "clips": rows,
    }
    atomic_json(report / "summary.json", summary)
    atomic_json(
        report / "test_matrix.json",
        {
            "testcases": pairs,
            "required_pairs": count,
            "blocked": errors,
            "browser_retry_history": [
                p["previous_attempt"] for p in pairs if "previous_attempt" in p
            ],
        },
    )
    atomic_json(
        report / "manifest.json",
        {
            "schema": summary["schema"],
            "qa": {"passed": status == "PASS", "errors": errors},
            "pairs": [
                {
                    "input": row["name"],
                    "pair_id": row.get("pair_id"),
                    "a": row["a_path"],
                    "b": row["b_path"],
                    "a_sha256": row["a_hash"],
                    "b_sha256": row["b_hash"],
                }
                for row in rows
            ],
        },
    )
    with (report / "shot_table.csv").open(
        "w", encoding="utf-8-sig", newline=""
    ) as stream:
        table = csv.writer(stream)
        table.writerow(
            [
                "ไฟล์",
                "เวลาชุด CTA",
                "เวลาตัดชุดสอง",
                "CTA เสียง (ประมาณ)",
                "เริ่มซับ CTA",
                "แก้ภาพท้ายคลิป",
                "หลักฐานซับ",
                "pair_id",
                "SHA-256 ชุดหนึ่ง",
                "SHA-256 ชุดสอง",
            ]
        )
        for row in rows:
            table.writerow(
                [
                    row["name"],
                    row["a_seconds"],
                    row["b_seconds"],
                    row["spoken"]["onset_seconds"],
                    row["caption"]["start"],
                    row["tail_mode"],
                    row["caption"]["provenance"],
                    row.get("pair_id"),
                    row["a_hash"],
                    row["b_hash"],
                ]
            )
    line = (
        f"{status} · ตรวจผ่าน {passed}/{count} คู่ · ส่งออก {summary['released_mp4s']} MP4"
    )
    cards = []
    for row in rows if status == "PASS" else []:
        a, b = (Path(row[k]).as_uri() for k in ("a_path", "b_path"))
        pair = row["pair_id"]
        cards.append(f"""<article><h2>{escape(row["name"])}</h2><div class="videos">
<section><h3>01 ชวนกดตะกร้า</h3><video controls playsinline preload="none" src="{escape(a)}"></video>{row["a_seconds"]:.3f} วิ</section>
<section><h3>02 ตัดคำชวนกดตะกร้า</h3><video controls playsinline preload="none" src="{escape(b)}"></video>{row["b_seconds"]:.3f} วิ</section></div>
<p><a href="{escape(row["frame_comparison"])}">เทียบภาพท้ายคลิป</a> · <a href="screenshots/{pair}__{STAGES[-1]}.png">ภาพทดสอบเปิดเล่น</a>
· <a href="pairs/{pair}__binding.json">หลักฐาน Browser และ API</a></p></article>""")
    issues = "".join(f"<li>{escape(e)}</li>" for e in errors)
    (report / "report.html").write_text(
        document(
            title,
            f"""<header><h1>{title}</h1><p>{line}</p>
<nav><a href="shot_table.csv">ตารางจุดตัด</a><a href="summary.json">สรุปผล</a><a href="test_matrix.json">คู่หลักฐาน</a></nav></header>
<main>{f"<ul>{issues}</ul>" if issues else ""}<div class="pairs">{"".join(cards)}</div></main>""",
        ),
        encoding="utf-8",
    )
    md = [
        f"# {title}",
        "",
        f"**{line}**",
        "",
        f"โฟลเดอร์ต้นฉบับ {source}",
        f"ปลายทาง {output}",
        "",
        "ชุด 01 เก็บเสียงและซับ CTA จาก MP4 ต้นฉบับ ชุด 02 ตัดท้ายหลังประโยคขายและตรวจเสียง AAC ช่วงท้าย",
        "ทดสอบ Browser และ API ตรวจไฟล์บนเครื่องในคู่เดียวกัน เชื่อมด้วย pair_id, ค่าแฮชข้อความและไฟล์จริง",
        "",
        "[ดูเทียบทั้งสองชุด](report.html) · [ตารางจุดตัด](shot_table.csv) · [Test matrix](test_matrix.json)",
        "",
    ]
    if errors:
        md += [
            "## สาเหตุและทางแก้",
            "",
            *[f"- {e}" for e in errors],
            "",
            "ตรวจไฟล์หรือหลักฐานที่ระบุ แก้สาเหตุแล้วเรียกคำสั่งเดิมด้วยโฟลเดอร์รายงานใหม่ ไม่มีการส่งออกบางส่วน",
        ]
    (report / "report.md").write_text("\n".join(md) + "\n", encoding="utf-8")
    return summary
