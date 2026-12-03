"""The actual chat generates the media. This loopback-only browser tests the final-file inspection API."""
from pathlib import Path
import datetime
import hashlib
import html
import http.server
import json
import mimetypes
import os
import shutil
import threading
import time
import urllib.parse
import uuid
from playwright.sync_api import sync_playwright
from produce import report, batch, work, load, save, sha

stages=("01_open_page","02_input_ready","03_click_generate","04_result_state","05_audio_ready_or_error")
catalog=load(batch/"sources.json")["clips"]
sessions={}
def packet(stem):
    job=work(stem); saved=load(job/"evidence/saved"/(stem+".json"))
    reel=batch/"Reels"/Path(saved["grouped"]).name
    verified=load(job/"evidence/verify"/stem/"latest.json")
    if not verified["verified"]:raise ValueError("Final-file verification missing")
    pair=load(job/"sources.json")["batch_id"]+"_"+stem
    source=job/"evidence/api"/pair
    req,res,timing=(load(source/(f+".json")) for f in ("request","response","timing"))
    fields=("pair_id","request_id","mode","text_sha256")
    assert all(tuple(o[k] for k in fields)==tuple(req[k] for k in fields) for o in (res,timing))
    assert req["mode"]=="tts" and req["model"]=="gemini-3.8-flash-tts" and res["http"]==200
    assert hashlib.sha256(req["text"].encode()).hexdigest()==req["text_sha256"]
    assert sha(reel)==sha(saved["canonical"])==verified["files"]["reels"]==saved["reels_sha256"]
    assert sha(catalog[stem]["input"])==req["source_sha256"]==saved["source_sha256"]
    assert sha(job/stem/".cache"/stem/"voice_raw.wav")==res["audio_sha256"]==saved["wav_sha256"]
    return dict(stem=stem,pair=pair,request=req,response=res,timing=timing,reel=reel,verified=verified,
        inputs=load(job/"content.json")["clips"][stem],original=source)
def write_json(handler, code, data):
    body=json.dumps(data,ensure_ascii=False).encode()
    handler.send_response(code);handler.send_header("Content-Type","application/json; charset=utf-8")
    handler.send_header("Content-Length",str(len(body)));handler.end_headers();handler.wfile.write(body)
page_html="""<!doctype html><html lang="th"><meta charset="utf-8"><title>ตรวจ MP4 ที่สร้างจากแชท</title><style>*{box-sizing:border-box}body{margin:20px 40px;background:#fcfaf5;color:#263b30;font:19px/1.5 'Leelawadee UI',Tahoma,sans-serif}h1{font-size:28px}button{background:#205c42;color:white;padding:9px 15px;border:0;border-radius:5px;font:inherit;cursor:pointer}video{max-height:400px;margin-top:6px}label{display:block}#info{font:12px Consolas;overflow-wrap:anywhere}small{color:#456}</style>
<h1>ตรวจไฟล์ Reels ที่ตัดต่อจากแชท</h1><div id="name"></div><p id="brief"></p><small id="info"></small><p><button id="act">เปิดข้อมูลต้นฉบับและบทพากย์</button></p><strong id="state">พร้อมเปิดไฟล์รอบนี้</strong><br><video controls playsinline hidden></video>
<script>
const data=DATA;const act=document.querySelector('#act'), msg=document.querySelector('#state'), v=document.querySelector('video');
document.querySelector('#name').textContent=data.stem;let current=0;
act.onclick=async()=>{if(current===0){current=1;document.querySelector('#brief').textContent=data.preview;
document.querySelector('#info').textContent='ต้นฉบับ SHA-256 '+data.source+' · pair '+data.pair;
act.textContent='ตรวจใบรับเสียงและสร้างผลตรวจ MP4';msg.textContent='พร้อมตรวจไฟล์ส่งมอบ';return;}
if(current===1){current=2;act.disabled=true;msg.textContent='กำลังตรวจใบรับจาก Google และไฟล์ MP4';document.body.dataset.step='sent';
const q=await fetch('/api/verify',{method:'POST',headers:{'content-type':'application/json'},body:JSON.stringify(data.payload)});
const out=await q.json();if(!q.ok){msg.textContent=out.error;document.body.dataset.step='error';return;}
msg.textContent='ตรวจ SHA-256 ตรงทั้งไฟล์คลังและเสียงพากย์ใหม่';document.querySelector('#info').textContent='MP4 '+out.reel_sha256+' · Google '+out.provider_http+' · request '+out.request_id;
v.src='/media/'+data.stem;v.hidden=false;v.load();act.textContent='เล่น MP4 พร้อมเสียง';act.disabled=false;document.body.dataset.step='result';return;}
act.disabled=true;v.muted=false;await v.play();msg.textContent='กำลังเล่นไฟล์พร้อมเสียง';document.body.dataset.step='playing';};
</script></html>"""
class Handler(http.server.BaseHTTPRequestHandler):
    def log_message(self,*args):pass
    def do_GET(self):
        stem=urllib.parse.unquote(self.path.rsplit("/",1)[-1])
        if stem not in sessions:self.send_error(404);return
        ctx=sessions[stem];p=ctx["p"]
        if self.path.startswith("/media/"):
            size=p["reel"].stat().st_size
            start,end=0,size-1
            header=self.headers.get("Range","")
            if header.startswith("bytes="):
                first,_,last=header[6:].split(",")[0].partition("-")
                if first:start=int(first);end=min(int(last),end) if last else end
                else:start=max(0,size-int(last))
            if start>end or end>=size or start<0:self.send_error(416);return
            self.send_response(206 if header else 200)
            self.send_header("Content-Type","video/mp4");self.send_header("Accept-Ranges","bytes")
            if header:self.send_header("Content-Range",f"bytes {start}-{end}/{size}")
            self.send_header("Content-Length",str(end-start+1));self.end_headers()
            with p["reel"].open("rb") as stream:
                stream.seek(start);n=end-start+1
                try:
                    while n:
                        chunk=stream.read(min(n,262144))
                        if not chunk:break
                        self.wfile.write(chunk);n-=len(chunk)
                except (BrokenPipeError,ConnectionResetError,ConnectionAbortedError):pass
            return
        if not self.path.startswith("/check/"):self.send_error(404);return
        public=dict(stem=stem,pair=p["pair"],preview=p["request"]["text"],source=p["request"]["source_sha256"],payload=ctx["payload"])
        body=page_html.replace("DATA",json.dumps(public,ensure_ascii=False).replace("<","\\u003c")).encode()
        self.send_response(200);self.send_header("Content-Type","text/html; charset=utf-8")
        self.send_header("Content-Length",str(len(body)));self.end_headers();self.wfile.write(body)
    def do_POST(self):
        data=json.loads(self.rfile.read(int(self.headers.get("content-length",0))))
        stem=data.get("stem")
        if self.path!="/api/verify" or stem not in sessions:self.send_error(404);return
        ctx=sessions[stem];start=time.monotonic();begin=datetime.datetime.now(datetime.timezone.utc).isoformat()
        try:
            if data!=ctx["payload"]:raise ValueError("Input and voice identity differ")
            p=packet(stem);req=p["request"];res=p["response"]
            reply={**data,"state":"ready","provider_http":res["http"],"audio_sha256":res["audio_sha256"],"reel_sha256":p["verified"]["files"]["reels"]}
            status=200
        except Exception as ex:
            reply={**data,"state":"error","error":str(ex)};status=422
        ctx["exchange"]={"request":data,"response":reply,"status":status,"timing":{"started_utc":begin,
            "finished_utc":datetime.datetime.now(datetime.timezone.utc).isoformat(),"ms":round((time.monotonic()-start)*1000,2)}}
        write_json(self,status,reply)
def run_case(browser,base,stem):
    p=packet(stem);pair=p["pair"];req=p["request"]
    payload={k:req[k] for k in ("pair_id","request_id","mode","text_sha256")}
    payload.update(stem=stem,inspection_id=uuid.uuid4().hex)
    ctx={"p":p,"payload":payload};sessions[stem]=ctx
    urls=report/"api"/pair;urls.mkdir(parents=True,exist_ok=True)
    for field in ("request","response","timing"):shutil.copyfile(p["original"]/(field+".json"),urls/(field+".json"))
    images=[]; checks={};error=""
    screen=browser.new_page(viewport={"width":1060,"height":800})
    received=[]; posts=[]
    def fetched(resp):
        if resp.url.endswith("/api/verify"):received.append(resp)
    screen.on("response",fetched)
    screen.on("request",lambda q: posts.append(q.post_data_json) if q.url.endswith("/api/verify") else None)
    def shot(idx):
        f=report/"screenshots"/f"{pair}__{stages[idx]}.png";f.parent.mkdir(exist_ok=True)
        screen.screenshot(path=str(f));images.append({"file":f.relative_to(report).as_posix(),"sha256":sha(f)})
    try:
        screen.goto(base+"/check/"+stem);shot(0)
        screen.locator("#act").click();shot(1)
        # Capture the user's inspection action at the real pending request.
        def intercept(route):
            shot(2);route.continue_()
        screen.route("**/api/verify",intercept)
        screen.locator("#act").click();screen.wait_for_function("document.body.dataset.step==='result'")
        screen.wait_for_function("document.querySelector('video').readyState>=1");shot(3)
        screen.locator("#act").click()
        screen.wait_for_function("()=>{const v=document.querySelector('video');return !v.paused&&!v.muted&&v.currentTime>.5&&v.webkitAudioDecodedByteCount>0}")
        shot(4);decoded=screen.locator("video").evaluate("v=>({width:v.videoWidth,height:v.videoHeight,seconds:v.currentTime,frames:v.getVideoPlaybackQuality().totalVideoFrames,audio_bytes:v.webkitAudioDecodedByteCount})")
        wire={"request":posts[0],"response":received[0].json(),"http":received[0].status}
        exchange=ctx["exchange"]
        save(urls/"local-http.json",exchange);save(urls/"browser-exchange.json",wire);save(urls/"player.json",decoded)
        checks={"five_browser_stages":len(images)==5,"png_bytes_match":all(sha(report/i["file"])==i["sha256"] for i in images),
                "real_browser_exchange":len(posts)==len(received)==1 and wire["request"]==exchange["request"] and wire["response"]==exchange["response"],
                "paired_identity":all(wire["response"][k]==req[k]==p["response"][k]==p["timing"][k] for k in ("pair_id","request_id","mode","text_sha256")),
                "provider_delivered_voice":p["response"]["http"]==200 and wire["response"]["audio_sha256"]==p["response"]["audio_sha256"],
                "reel_sha_matches":wire["response"]["reel_sha256"]==sha(p["reel"]),
                "request_times":exchange["timing"]["ms"]>=0 and p["timing"]["ms"]>=0,
                "reel_decoded":decoded["width"]==1080 and decoded["height"]==1920 and decoded["frames"]>0 and decoded["audio_bytes"]>0}
    except Exception as exc:error=str(exc)
    finally:screen.close()
    result={"pair_id":pair,"stem":stem,"case":"inspect and play chat-produced Reel via loopback QA API","screenshots":images,
        "request":f"api/{pair}/request.json","response":f"api/{pair}/response.json","timing":f"api/{pair}/timing.json",
        "request_id_match":checks.get("paired_identity",False),"mode_text_hash_match":checks.get("paired_identity",False),
        "checks":checks,"error":error,"pair_verdict":"PASS" if len(checks)==8 and all(checks.values()) and not error else "FAIL"}
    save(report/"pairs"/(pair+"__binding.json"),result)
    print(stem,result["pair_verdict"],error[:100],flush=True)
    return result
def main(names):
    httpd=http.server.ThreadingHTTPServer(("127.0.0.1",0),Handler)
    threading.Thread(target=httpd.serve_forever,daemon=True).start();out=[]
    try:
        with sync_playwright() as pw:
            browser=pw.chromium.launch(channel="chrome",headless=True,args=["--disable-background-networking","--disable-sync"])
            for stem in names:out.append(run_case(browser,f"http://127.0.0.1:{httpd.server_port}",stem))
            browser.close()
    finally:httpd.shutdown();httpd.server_close()
    return all(x["pair_verdict"]=="PASS" for x in out)
if __name__=="__main__":
    import sys
    raise SystemExit(0 if main(sys.argv[1:] or list(catalog)) else 1)
