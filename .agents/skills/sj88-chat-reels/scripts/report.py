"""Pair saved Reels and voice receipts with real, network-disabled local player screenshots."""
import argparse
import html
import json
import os
import re
import shutil
from pathlib import Path
from chat_batch import load, save, sha
from voice_take import folder
from delivery import inventory

STAGES = ["01_open_page", "02_input_ready", "03_click_generate", "04_result_state", "05_audio_ready_or_error"]


def url(path, start):
    from urllib.parse import quote
    try:
        return quote(Path(os.path.relpath(path, start)).as_posix(), safe="/")
    except ValueError:  # a second Windows drive
        return Path(path).resolve().as_uri()


def viewer(root, batch, stem, inv, browser):
    data, assets, _, _ = inventory(batch, stem)
    saved = load(batch / "evidence/saved" / (stem + ".json"))
    verified = load(batch / "evidence/verify" / stem / "latest.json")
    if not verified.get("verified") or verified["files"] != assets:
        raise ValueError("Verification is stale.")
    reel = Path(saved["grouped"])
    if not (sha(reel) == sha(saved["canonical"]) == assets["reels"] == saved["reels_sha256"]):
        raise ValueError("The published Reel differs from the verified video.")
    source = folder(batch, stem, inv)
    pair = source.name
    dest = root / "api" / pair
    dest.mkdir(parents=True)
    for key in ["request", "response", "timing"]:
        shutil.copyfile(source / (key + ".json"), dest / (key + ".json"))
    req, res, timing = (load(dest / (key + ".json")) for key in ["request", "response", "timing"])
    meta = {"pair": pair, "rid": req["request_id"], "mode": req["mode"], "text": req["text_sha256"],
            "source": assets["source"], "wav": res["audio_sha256"], "video": assets["reels"]}
    clip = data["clips"][stem]
    esc = html.escape
    pagefile = root / "review" / (stem + ".html")
    pagefile.parent.mkdir(exist_ok=True)
    outpath = url(reel, pagefile.parent)
    attr = " ".join(f'data-{k}="{esc(v,quote=True)}"' for k,v in meta.items())
    pagefile.write_text(f'''<!doctype html><html lang="th"><meta charset="utf-8"><title>{esc(stem)}</title>
<style>body{{background:#f6f2e8;color:#272a23;font:17px Tahoma,sans-serif;margin:28px}}h1{{font-size:25px}}button{{padding:10px 15px;cursor:pointer}}video{{height:58vh}}.mono{{font:13px Consolas,monospace;overflow-wrap:anywhere}}[hidden]{{display:none}}</style>
<main {attr}><h1>{esc(clip['product'])}</h1><p>{esc(stem)}</p><section id="p0">เปิดงานตรวจไฟล์ในเครื่อง</section>
<section id="p1" hidden><h2>ต้นฉบับและบทพากย์</h2><p>{esc(clip['shot_notes'])}</p><p>{esc(req['text'])}</p><p class="mono">{esc(assets['source'])}</p></section>
<section id="p2" hidden><h2>ใบรับคำขอเสียงที่บันทึกไว้</h2><p>เริ่มการสร้างคลิปจากแชท</p><p class="mono">{esc(req['model'])} · HTTP {res['http']} · {timing['ms']} ms<br>{esc(req['request_id'])}<br>{esc(res['audio_sha256'])}</p></section>
<section id="p3" hidden><h2>ไฟล์ส่งมอบ</h2><video controls preload="metadata" src="{esc(outpath,quote=True)}"></video><p class="mono">{esc(assets['reels'])}</p></section>
<p id="status"></p><button id="next">ดูต้นฉบับและบท</button></main>
<script>let step=0;const main=document.querySelector('main'),button=document.querySelector('button'),v=document.querySelector('video');
button.onclick=async()=>{{step++;main.dataset.step=String(step);if(step<=3){{document.querySelector('#p'+(step-1)).hidden=true;document.querySelector('#p'+step).hidden=false;}}
button.textContent=['','เปิดใบรับ TTS','ดูไฟล์ส่งมอบ','เล่นคลิปพร้อมเสียง','กำลังเล่น'][step];
if(step===4){{v.muted=false;await v.play();document.querySelector('#status').textContent='กำลังเล่นคลิปพร้อมเสียง';button.disabled=true;}}}};</script></html>''',encoding="utf8")
    page = browser.new_page(viewport={"width": 1040, "height": 770})
    page.route(re.compile(r"^https?://"), lambda route: route.abort())
    images, decoded = [], {}
    try:
        page.goto(pagefile.as_uri(), wait_until="load")
        for index, stage in enumerate(STAGES):
            if index:
                page.locator("#next").click()
                page.wait_for_function("n=>document.querySelector('main').dataset.step===String(n)", arg=index)
            if index == 3:
                page.wait_for_function("document.querySelector('video').readyState>=1")
            if index == 4:
                page.wait_for_function("()=>{const v=document.querySelector('video');return !v.paused && !v.muted && v.currentTime>.5 && v.webkitAudioDecodedByteCount>0}")
                decoded = page.locator("video").evaluate("v=>({audio_bytes:v.webkitAudioDecodedByteCount,frames:v.getVideoPlaybackQuality().totalVideoFrames,played:v.currentTime,width:v.videoWidth,height:v.videoHeight})")
            actual = page.locator("main").evaluate("e=>({...e.dataset})")
            if any(actual[k] != v for k, v in meta.items()):
                raise ValueError("Viewer and API binding differ.")
            path = root / "screenshots" / (pair + "__" + stage + ".png")
            page.screenshot(path=str(path))
            images.append({"file": path.relative_to(root).as_posix(), "sha256": sha(path)})
    finally:
        page.close()
    if decoded.get("frames", 0) == 0 or (decoded["width"],decoded["height"])!=(1080,1920):
        raise ValueError("The player did not decode the expected video.")
    return {"stem": stem, "pair_id": pair, "screenshots": images, "player": decoded, "sha256": assets,
            "request": f"api/{pair}/request.json", "response": f"api/{pair}/response.json", "timing": f"api/{pair}/timing.json",
            "request_id": req["request_id"], "request_id_match": req["request_id"]==res["request_id"]==timing["request_id"],
            "mode_text_hash_match": len({(v["mode"],v["text_sha256"]) for v in (req,res,timing)})==1,
            "offline_playback_pair": "PASS", "media": "PASS", "pair_verdict": "FAIL",
            "strict_web_generate": "MISSING; stage 03 shows the recorded request; chat initiated rendering.",
            "review": url(pagefile,root), "saved": url(reel,root), "canonical": url(Path(saved["canonical"]),root),
            "verification_log":url(Path(verified["attempt"])/"verify.log",root)}


def build(batch, root, blocked):
    if (batch/"sources.json").is_file():
        inv=load(batch/"sources.json")
    elif blocked:
        inv={"batch_id":batch.name,"clips":{}}
    else:
        raise ValueError("Missing sources.json. Supply the batch made by start, or --blocked with the cause.")
    root.mkdir(parents=True, exist_ok=False)
    for subdir in ["api", "pairs", "screenshots", "logs"]:
        (root / subdir).mkdir()
    cases = []
    def failure(stem, reason):
        return {"stem": stem, "pair_id": inv["batch_id"]+"_"+stem, "media": "UNVERIFIED",
                "offline_playback_pair":"FAIL", "pair_verdict":"FAIL", "reason":reason}
    try:
        from playwright.sync_api import Error as PlaywrightError, sync_playwright
        with sync_playwright() as pw:
            options = {"headless": True, "args": ["--disable-background-networking", "--disable-sync"]}
            try:
                browser = pw.chromium.launch(channel="chrome", **options)
            except PlaywrightError:
                browser = pw.chromium.launch(channel="msedge", **options)
            for stem in inv["clips"]:
                try:
                    row = viewer(root,batch,stem,inv,browser)
                except Exception as exc:
                    row = failure(stem, str(exc))
                cases.append(row)
            browser.close()
    except Exception as exc:
        seen = {r["stem"] for r in cases}
        cases.extend(failure(stem,str(exc)) for stem in inv["clips"] if stem not in seen)
    for row in cases:
        save(root/"pairs"/(row["pair_id"]+"__binding.json"),row)
    total = len(cases)
    passed = sum(c.get("offline_playback_pair")=="PASS" and c["request_id_match"] and c["mode_text_hash_match"] for c in cases)
    fixture = (batch/"fixture-only.json").is_file()
    summary = {"project":ROOT_NAME,"batch":str(batch),"batch_id":inv["batch_id"],"scope":"local file playback with voice exchange",
               "transport_test_fixture":fixture,"case_count":total,"checks_total":total,"checks_passed":passed,
               "critical_errors":total-passed,"offline_pair_completeness":passed/total if total else 0,"offline_pair_consistency":passed/total if total else 0,
               "media_evidence":"BLOCKED" if blocked and (not total or passed<total) else "PASS" if total and passed==total else "FAIL",
               "blocker":blocked,"strict_web_generate":"FAIL","strict_web_complete":0,"cases":cases}
    save(root/"summary.json",summary)
    save(root/"test_matrix.json",{"scope":summary["scope"],"cases":cases})
    lines = [f"หลักฐานไฟล์ที่เปิดเล่นพร้อมเสียง {passed}/{total} คลิป", "ภาพที่สามแสดงใบรับคำขอเสียงของงานจากแชท เกณฑ์คลิกสร้างคลิปบนเว็บได้ FAIL"]
    if fixture: lines.append("รอบทดสอบใช้เสียงเดิมจำลองการตอบกลับของ TTS ในเครื่อง ไม่มีคำขอถึง Google")
    if blocked: lines.append("อุปสรรคและขั้นต่อไป "+blocked)
    md = ["# ผลตัดต่อจากแชท", "", *lines, ""]
    cards = []
    for c in cases:
        if c["offline_playback_pair"]=="PASS":
            md.append(f"- [{c['stem']}]({c['saved']}) · [เปิดหลักฐาน]({c['review']})")
            cards.append(f'<li><a href="{html.escape(c["saved"])}">{html.escape(c["stem"])}</a> · <a href="{html.escape(c["review"])}">ดูบท ใบรับ และเล่นเสียง</a></li>')
        else:
            md.append(f"- {c['stem']} — {c['reason']}")
            cards.append(f'<li>{html.escape(c["stem"])} · {html.escape(c["reason"])}</li>')
    (root/"report.md").write_text("\n".join(md)+"\n",encoding="utf8")
    (root/"report.html").write_text('<!doctype html><html lang="th"><meta charset="utf-8"><title>ผลตัดต่อจากแชท</title><main style="font:18px Tahoma,sans-serif;line-height:1.6;margin:2em"><h1>ผลตัดต่อจากแชท</h1>'+''.join('<p>'+html.escape(line)+'</p>' for line in lines)+'<ul>'+''.join(cards)+'</ul></main></html>',encoding="utf8")
    (root/"logs"/"review.log").write_text("\n".join(lines)+"\n",encoding="utf8")
    print(f"{summary['media_evidence']} {passed}/{total}: {root/'report.html'}")
    return 0 if summary["media_evidence"]=="PASS" else 1


ROOT_NAME="SJ88-Ai-Agent-Auto-Cute"
if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--batch",required=True,type=Path)
    p.add_argument("--out",required=True,type=Path,help="New report directory; earlier runs stay intact")
    p.add_argument("--blocked",default="",help="Exact blocker and recovery for an incomplete batch")
    args=p.parse_args()
    try: raise SystemExit(build(args.batch.resolve(),args.out.resolve(),args.blocked))
    except (OSError,ValueError,KeyError) as exc: raise SystemExit(f"STOP: {exc}")
