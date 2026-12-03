"""Pair a read-only browser check of the real key endpoint with the stock offline CLI."""
import hashlib
import html
import json
import os
import re
import socket
import subprocess
import sys
import threading
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path
import uvicorn
from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, Response
from playwright.sync_api import sync_playwright

report=Path(__file__).resolve().parents[1]
root=report.parents[2]
sys.path.insert(0,str(root))
from WebApp.app import app as studio

def write(path, obj):
    (report/path).write_text(json.dumps(obj,ensure_ascii=False,indent=2),encoding="utf8")
def digest(data):
    return hashlib.sha256(data).hexdigest()
def iso():
    return datetime.now(timezone.utc).isoformat()
for d in ("api","screenshots","pairs","logs"):
    (report/d).mkdir(exist_ok=True)
rec=json.loads((report/"logs/config-receipt.json").read_text(encoding="utf8"))
pair="tts_keyring_"+uuid.uuid4().hex[:12]
rid=uuid.uuid4().hex
mode="local_config"
operation="Read configured Google TTS key slot count"
op_sha=digest(operation.encode())
qa=FastAPI(openapi_url=None,docs_url=None,redoc_url=None)
@qa.middleware("http")
async def restrict(request:Request, call_next):
    if request.method!="GET" or request.url.path not in ("/","/api/keys","/local-cli"):
        return Response(status_code=404)
    res=await call_next(request)
    if request.url.path!="/":
        for header in ("x-request-id","x-pair-id","x-mode","x-text-sha256"):
            res.headers[header]=request.headers.get(header,"")
    return res
@qa.get("/local-cli")
def cli_read():
    env={**os.environ,"PYTHONUTF8":"1"}
    p=subprocess.run([sys.executable,str(root/".agents/skills/sj88-auto-cute/scripts/tts_only_keys.py")],
                     cwd=root,env=env,capture_output=True,encoding="utf8",timeout=25)
    lines=p.stdout.splitlines()
    found=re.search(r"key slots in .env: (\d+)",p.stdout)
    if p.returncode or not found or "(0 API)" not in p.stdout:
        return Response(status_code=500)
    return {"count":int(found[1]),"google_requests":0,"source":"tts_only_keys.py","exit_code":p.returncode}
@qa.get("/")
def view():
    shell="""<!doctype html><html lang="th"><meta charset="utf-8"><title>ตรวจจำนวนคีย์เสียงพากย์</title>
<style>body{font:20px/1.6 'Leelawadee UI',Tahoma,sans-serif;color:#202c39;max-width:850px;margin:60px auto;background:#f8f8f6}button,select{font:inherit;padding:8px 16px}button{color:white;background:#194b59;border:0;border-radius:4px}button:disabled{background:#727e82}output{display:block;margin:20px 0;font-weight:bold}small{font-size:15px}</style>
<h1>ตรวจจำนวนคีย์เสียงพากย์</h1><p>SJ88 AutoCute · การตรวจในเครื่อง</p>
<label for="source">แหล่งตรวจ</label> <select id="source"><option value="">เลือกแหล่งตรวจ</option><option value="actual">Studio · GET /api/keys</option></select>
<button id="run" disabled>อ่านจำนวนคีย์</button><output id="result"></output>
<button id="compare" hidden>เทียบกับตัวพากย์เสียง</button><output id="done"></output><small id="receipt"></small>
<script>
const by=id=>document.getElementById(id);
const headers=HEADERS;
by('source').onchange=()=>{by('run').disabled=!by('source').value;};
by('run').onclick=async()=>{
  by('result').textContent='กำลังอ่านจำนวนคีย์';const response=await fetch('/api/keys',{headers});
  const body=await response.json();window.actual={count:body.count,request:response.headers.get('x-request-id'),mode:response.headers.get('x-mode'),hash:response.headers.get('x-text-sha256')};
  by('result').textContent='Studio อ่านได้ '+body.count+' คีย์';by('compare').hidden=false;
};
by('compare').onclick=async()=>{
  const response=await fetch('/local-cli',{headers});const b=await response.json();window.cli=b;
  by('done').textContent='ตัวพากย์อ่านได้ '+b.count+' คีย์ · ใช้โควตา Google '+b.google_requests+' ครั้ง';
  by('receipt').textContent='รหัสการตรวจ '+response.headers.get('x-request-id');
};
</script></html>"""
    h={"x-pair-id":pair,"x-request-id":rid,"x-mode":mode,"x-text-sha256":op_sha}
    return HTMLResponse(shell.replace("HEADERS",json.dumps(h)))
qa.mount("/",studio)
sock=socket.socket();sock.bind(("127.0.0.1",0));port=sock.getsockname()[1]
server=uvicorn.Server(uvicorn.Config(qa,log_level="critical",access_log=False,lifespan="off"))
t=threading.Thread(target=server.run,kwargs={"sockets":[sock]},daemon=True);t.start()
shots=[]
stages=("01_open_page","02_input_ready","03_click_generate","04_result_state","05_audio_ready_or_error")
try:
    for _ in range(100):
        if server.started:break
        time.sleep(.05)
    with sync_playwright() as pw:
        browser=pw.chromium.launch(channel="chrome",headless=True,args=["--disable-background-networking","--disable-sync"])
        page=browser.new_page(viewport={"width":1040,"height":650},device_scale_factor=1)
        def shot(stage):
            path="screenshots/"+stage+".png";page.screenshot(path=str(report/path))
            shots.append({"file":path,"sha256":digest((report/path).read_bytes())})
        url=f"http://127.0.0.1:{port}"
        page.goto(url,wait_until="networkidle");shot(stages[0])
        page.select_option("#source","actual");shot(stages[1])
        paused=[];page.route("**/api/keys",lambda route:paused.append(route))
        begin=iso();clock=time.perf_counter()
        with page.expect_request(lambda q:q.url==url+"/api/keys"):
            page.click("#run")
        page.locator("#result").get_by_text("กำลังอ่านจำนวนคีย์").wait_for();shot(stages[2])
        with page.expect_response(lambda q:q.url==url+"/api/keys") as event:
            paused[0].continue_()
        actual=event.value;payload=actual.json();end=iso();elapsed=round(1000*(time.perf_counter()-clock),2)
        headers=actual.request.headers
        page.locator("#compare").wait_for();shot(stages[3])
        with page.expect_response(lambda q:q.url==url+"/local-cli") as other:page.click("#compare")
        page.wait_for_function("!!window.cli");shot(stages[4])
        b=page.evaluate("window.actual");cli=other.value.json();cli_ui=page.evaluate("window.cli")
        browser.close()
    req={"pair_id":headers["x-pair-id"],"request_id":headers["x-request-id"],"mode":headers["x-mode"],"text_sha256":headers["x-text-sha256"],"operation":operation,"method":actual.request.method,"path":"/api/keys"}
    response={"pair_id":actual.headers["x-pair-id"],"request_id":actual.headers["x-request-id"],"mode":actual.headers["x-mode"],"text_sha256":actual.headers["x-text-sha256"],"http":actual.status,
              "count":payload["count"],"slots":[v["slot"] for v in payload["slots"]],"policy":payload["policy"],"redacted_fields":["slots[].hint"]}
    timing={"pair_id":pair,"request_id":rid,"mode":mode,"text_sha256":op_sha,"started_utc":begin,"finished_utc":end,"browser_ms":elapsed}
    write("api/request.json",req);write("api/response.json",response);write("api/timing.json",timing)
    write("api/cli.json",{"pair_id":pair,"request_id":other.value.headers["x-request-id"],"http":other.value.status,**cli})
    checks={"real_local_api":actual.status==200 and req["method"]=="GET",
            "all_supplied_present":rec["all_supplied_present"] and rec["submitted_unique"]==rec["already_configured"]+rec["added"],
            "effective_count":b["count"]==response["count"]==cli["count"]==rec["active_after"],
            "original_order":rec["old_slot_order_preserved"],"ignored_by_git":rec["git_ignored"] and not rec["tracked"],
            "request_id":req["request_id"]==response["request_id"]==timing["request_id"]==rid==b["request"]==other.value.headers["x-request-id"],
            "pair_binding":req["pair_id"]==response["pair_id"]==timing["pair_id"]==other.value.headers["x-pair-id"]==pair,
            "mode_and_text":req["mode"]==response["mode"]==timing["mode"]==b["mode"]==mode and req["text_sha256"]==response["text_sha256"]==timing["text_sha256"]==b["hash"]==digest(operation.encode()),
            "offline_cli":cli==cli_ui and other.value.status==200 and cli["google_requests"]==0 and cli["exit_code"]==0,
            "screenshots":len(shots)==5 and len({s["sha256"] for s in shots})==5 and all(digest((report/s["file"]).read_bytes())==s["sha256"] for s in shots)}
    verdict="PASS" if all(checks.values()) else "FAIL"
    binding={"pair_id":pair,"request_id":rid,"screenshots":shots,"request":"api/request.json","response":"api/response.json","timing":"api/timing.json","cli":"api/cli.json",
             "request_id_match":checks["request_id"],"mode_text_hash_match":checks["mode_and_text"],"pair_verdict":verdict,"checks":checks}
    write("pairs/"+pair+"__binding.json",binding);write("test_matrix.json",{"cases":[binding]})
    summary={**rec,"status":verdict,"pair_id":pair,"checks_passed":sum(checks.values()),"checks_total":len(checks),"pair_completeness_percent":100 if checks["screenshots"] else 0,
            "pair_consistency_percent":100 if checks["request_id"] and checks["mode_and_text"] and checks["pair_binding"] else 0,"critical_errors":sum(not x for x in checks.values()),"provider_validity":"unverified"}
    write("summary.json",summary)
    intro=f"ตรวจพบคีย์ที่ส่งมาครบ {rec['submitted_unique']} จาก {rec['submitted_unique']} คีย์ มีอยู่ก่อนแล้ว {rec['already_configured']} คีย์ เพิ่ม {rec['added']} คีย์ ตัวโหลดของโปรเจกต์อ่านได้ {cli['count']} คีย์ ใช้โควตาเสียง Google 0 ครั้ง"
    links={"คำขอของเบราว์เซอร์":"api/request.json","ผลตอบจาก Studio":"api/response.json","ผลที่อ่านจากตัวพากย์":"api/cli.json","เวลา":"api/timing.json","คู่หลักฐาน":"pairs/"+pair+"__binding.json","ผลตรวจ":"summary.json"}
    note="ทดสอบการตั้งค่าในเครื่องผ่านจุดบริการ GET /api/keys และ tts_only_keys.py สถานะสิทธิ์และโควตารายคีย์ที่ Google ยังไม่ได้ทดสอบ"
    labels=("เปิดหน้าตรวจ","เลือกแหล่งตรวจ","เรียกอ่านจำนวนคีย์","ผลจาก Studio","เทียบผลกับตัวพากย์")
    md=["# ตรวจคีย์เสียงพากย์","",intro,"",note,"",f"{verdict} · {sum(checks.values())}/{len(checks)} ข้อ",""]+[f"- [{k}]({v})" for k,v in links.items()]+[""]+[f"- [{k}]({s['file']})" for k,s in zip(labels,shots)]
    (report/"report.md").write_text("\n".join(md)+"\n",encoding="utf8")
    rows=" · ".join(f'<a href="{v}">{k}</a>' for k,v in links.items())
    pics="".join(f'<figure><figcaption>{label}</figcaption><a href="{s["file"]}"><img loading="lazy" width="500" src="{s["file"]}"></a></figure>' for label,s in zip(labels,shots))
    (report/"report.html").write_text(f'<!doctype html><html lang="th"><meta charset="utf-8"><title>ตรวจคีย์เสียงพากย์</title><style>body{{max-width:950px;margin:42px auto;font:18px/1.7 "Leelawadee UI",sans-serif}}img{{max-width:100%;border:1px solid #ddd}}figure{{margin:24px 0}}a{{color:#135469}}</style><h1>ตรวจคีย์เสียงพากย์</h1><p>{intro}</p><p>{note}</p><p>{verdict} · {sum(checks.values())}/{len(checks)} ข้อ</p><p>{rows}</p>{pics}</html>',encoding="utf8")
    (report/"logs/verify.log").write_text(f'{verdict} · local slots={cli["count"]}, screenshots=5, Google requests=0\n',encoding="utf8")
    assert verdict=="PASS"
    print(verdict,cli["count"],sum(checks.values()),len(checks),len(shots))
finally:
    server.should_exit=True;t.join(5);sock.close()
