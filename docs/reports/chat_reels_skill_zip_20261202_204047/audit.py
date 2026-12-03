"""Re-run package and MP4 checks from a local browser and bind the actual network exchanges."""
import hashlib, html, json, os, shutil, subprocess, threading, time, uuid, zipfile
from datetime import datetime, timezone
from functools import partial
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit
from playwright.sync_api import sync_playwright
from exercise import report, repo, kit, python, batch, logs

mp4=None
sha=lambda b: hashlib.sha256(b).hexdigest()
def digest(p):
    with Path(p).open("rb") as f:return hashlib.file_digest(f,"sha256").hexdigest()
def load(p):return json.loads(Path(p).read_text(encoding="utf-8-sig"))
def save(p,data):
    p.parent.mkdir(parents=True,exist_ok=True)
    p.write_text(json.dumps(data,ensure_ascii=False,indent=2)+"\n",encoding="utf8")
def utc():return datetime.now(timezone.utc).isoformat()

pkg=load(logs/"package.json")
zfile=Path(pkg["zip"])
shipping=Path((logs/"shipping-root.txt").read_text(encoding="utf8").strip())
stem="cheese-dip"
stages=("01_open_page","02_input_ready","03_click_generate","04_result_state","05_audio_ready_or_error")
ids=("archive","invocation")
names={"archive":"ตรวจชุด ZIP และการติดตั้งออฟไลน์","invocation":"ตรวจการเรียกสกิลและเล่น Reel ที่ส่งมอบ"}
prompts={"archive":"ตรวจไฟล์ที่แตกจาก ZIP และเปิดคู่มือที่แนบ","invocation":(logs/"release-invocation-prompt.txt").read_text(encoding="utf8")}
runs={}
def check_package():
    with zipfile.ZipFile(zfile) as z:
        manifest=load(shipping/"BUNDLE-MANIFEST.json")
        files=manifest["files"]
        paths={i.filename for i in z.infolist()}
        archived_manifest=json.loads(z.read("sj88-chat-reels/BUNDLE-MANIFEST.json"))
        needed={"sj88-chat-reels/"+n for n in files}|{"sj88-chat-reels/BUNDLE-MANIFEST.json"}
        ziphash=digest(zfile)
        packaged_python=shipping/".venv/Scripts/python.exe"
        integrity=subprocess.run([str(packaged_python),str(shipping/"check_bundle.py")],cwd=shipping,capture_output=True,text=True,encoding="utf8")
        setup=(logs/"setup-shipping.log").read_bytes()
        if setup.startswith((b'\xff\xfe',b'\xfe\xff')): setup=setup.decode("utf-16").encode("utf8")
        import re
        from bs4 import BeautifulSoup
        from urllib.parse import unquote
        manual=shipping/"docs/CHAT_REELS_LUNA.html"
        doc=BeautifulSoup(manual.read_text(encoding="utf8"),"html.parser")
        links=[a["href"] for a in doc.select("a[href]")]
        broken=[l for l in links if (not doc.find(id=l[1:]) if l.startswith("#") else not (manual.parent/unquote(l)).is_file())]
        exposed=[n for n in files if Path(n).suffix.lower() in {".md",".py",".json",".ps1",".html",".example",".txt",".yaml"}
                 and re.search(rb"AIza[0-9A-Za-z_-]{35}|X-AI-Token:\s*[A-Za-z0-9_-]{20,}",(shipping/n).read_bytes())]
        tested=load(kit/"BUNDLE-MANIFEST.json")["files"]
        changed={n for n in set(tested)|set(files) if tested.get(n)!=files.get(n)}
        allowed={".agents/skills/sj88-chat-reels/references/installation.md","docs/CHAT_REELS_LUNA.html",
                 "example/finished/cheese-dip_reels.mp4","example/finished/cheese-dip_reels.srt","example/finished/receipt.json"}
        ship_job=load(logs/"codex-shipping.json")
        ship_log=(logs/ship_job["log"]).read_text(encoding="utf8")
        checks={"archive_digest":ziphash==pkg["sha256"],"archive_size":zfile.stat().st_size==pkg["bytes"],
                "exact_members":paths==needed and len(paths)==pkg["entries"]==len(z.infolist()),
                "manifest_identity":archived_manifest==manifest,"all_extracted_sha":integrity.returncode==0,
                "new_environment":packaged_python.is_file() and "include-system-site-packages = false" in (shipping/".venv/pyvenv.cfg").read_text().lower(),
                "offline_install_completed":b"Ready. Open this extracted folder" in setup and b"Looking in links:" in setup,
                "portable_model_and_tools":all((shipping/n).is_file() for n in ("runtime/whisper-large-v3-turbo/model.safetensors","runtime/ffmpeg/ffmpeg.exe","runtime/ffmpeg/ffprobe.exe","runtime/fonts/BaiJamjuree-Bold.ttf")),
                "no_user_credentials":not exposed and not any(Path(n).name.startswith(".env") and Path(n).name!=".env.example" for n in paths),
                "handbook_links_resolve":not broken and len(links)>0,
                "example_and_manual":all((shipping/n).is_file() for n in ("example/sj88-demo/cheese-dip.mp4","example/finished/receipt.json","example/finished/cheese-dip_reels.srt","example/review.json","example/storyboard.json","docs/CHAT_REELS_LUNA.html")),
                "bundled_final_mp4":digest(shipping/"example/finished/cheese-dip_reels.mp4")==digest(mp4)==load(shipping/"example/finished/receipt.json")["reel_sha256"],
                "tested_runtime_identical":changed==allowed,"fresh_machine_path":shipping.drive!=kit.drive,
                "final_archive_chat_invoked":ship_job["exit"]==0 and Path(ship_job["cwd"])==shipping and "try_chat_reels.py" in ship_log and "SCRIPT READY" in ship_log
                    and load(shipping/"output/luna-preview/evidence/scripts/cheese-dip.json")==load(kit/"output/luna-preview/evidence/scripts/cheese-dip.json"),
                "separate_checkout":not shipping.is_relative_to(repo) and not (shipping/".git").exists()}
        return checks,{"zip_sha256":ziphash,"archive_bytes":pkg["bytes"],"entries":len(paths),"installed_wheels":sum(n.endswith(".whl") for n in files),
                "manifest_check":integrity.stdout.strip(),"new_install":str(shipping),"additional_media_and_documentation":sorted(changed)}
def check_media():
    inv=load(batch/"sources.json"); verified=load(batch/"evidence/verify"/stem/"latest.json")
    saved=load(batch/"evidence/saved"/(stem+".json"));manifest=load(batch/stem/"manifest.json")
    api=batch/"evidence/api"/(inv["batch_id"]+"_"+stem)
    req,res,timer=[load(api/(s+".json")) for s in ("request","response","timing")]
    model_preview=load(kit/"output/luna-preview/evidence/scripts"/(stem+".json"))
    render_preview=load(batch/"evidence/scripts"/(stem+".json"))
    for s in ("request","response","timing"):
        dest=report/"api/tts";dest.mkdir(parents=True,exist_ok=True);shutil.copyfile(api/(s+".json"),dest/(s+".json"))
    reel=next(o for o in manifest["outputs"] if o["platform"]=="reels")
    ff=kit/"runtime/ffmpeg/ffprobe.exe"
    probe=json.loads(subprocess.check_output([str(ff),"-v","error","-show_entries","stream=codec_type,codec_name,width,height:format=duration","-of","json",str(mp4)]))
    v=next(s for s in probe["streams"] if s["codec_type"]=="video")
    a=next(s for s in probe["streams"] if s["codec_type"]=="audio")
    cli=load(logs/"codex-release.json");clilog=(logs/cli["log"]).read_text(encoding="utf8")
    answer=(logs/"luna-release-answer.txt").read_text(encoding="utf8")
    visual=load(logs/"visual-input.json");view_job=load(logs/"codex-visual.json")
    visual_answer=(logs/"luna-visual-answer.txt").read_text(encoding="utf8")
    source=Path(inv["clips"][stem]["input"]);raw=batch/stem/".cache"/stem/"voice_raw.wav"
    keys=("pair_id","request_id","text_sha256","mode")
    details={"reel_sha256":digest(mp4),"canonical":str(mp4),"source_sha256":digest(source),
             "provider_http":res["http"],"tts_request_id":req["request_id"],"raw_audio_sha256":digest(raw),
             "asr_sync_max_seconds":verified["sync_max_s"],"audio_lufs":reel["qa"]["audio"]["integrated_lufs"],
             "duration_seconds":float(probe["format"]["duration"]),"width":v["width"],"height":v["height"],
             "cue_count":len(load(batch/"content.json")["clips"][stem]["phrases"]),
             "cuts":len(reel["cut_segments"]),"codec":v["codec_name"]+"/"+a["codec_name"]}
    checks={"codex_completed":cli["exit"]==0 and bool(answer.strip()) and "turn.completed" in clilog,
        "requested_skill_and_model":"$sj88-chat-reels" in prompts["invocation"] and "gpt-6-luna" in cli["command"],
        "actual_codex_tool_run":"try_chat_reels.py" in clilog and ("SCRIPT READY" in clilog or "CHECKED" in clilog),
        "direct_image_input":view_job["exit"]==0 and "-i" in view_job["command"] and visual["image"] in view_job["command"]
            and digest(visual["image"])==visual["sha256"] and "7.74" in visual_answer and "9.46" in visual_answer,
        "chat_script_matches_render":model_preview["source_sha256"]==render_preview["source_sha256"]==req["source_sha256"]
            and model_preview["phrases"]==render_preview["phrases"]==load(batch/"content.json")["clips"][stem]["phrases"],
        "demo_identity":digest(source)==req["source_sha256"]==saved["source_sha256"]==load(kit/"example/review.json")["source_sha256"],
        "provider_receipt":res["http"]==200 and req["model"]=="gemini-3.8-flash-tts" and req["mode"]=="tts",
        "provider_pair":all(all(t[k]==req[k] for k in keys) for t in (res,timer)),
        "provider_text":sha(req["text"].encode())==req["text_sha256"],"voice_identity":details["raw_audio_sha256"]==res["audio_sha256"]==saved["wav_sha256"],
        "media_checks":verified["verified"] and not reel["qa"]["errors"] and reel["qa"]["passed"],
        "audio_and_dimensions":(v["width"],v["height"],v["codec_name"],a["codec_name"])==(1080,1920,"h264","aac"),
        "cut_and_effects":len(reel["cut_segments"])>=2 and bool(reel["branding"]["product_fx"]),
        "final_mix_sync":verified["sync_max_s"]<=.5,"for_bot_copy":Path(saved["canonical"]).parent==Path.home()/"Videos/For bot"/source.parent.name,
        "delivered_hashes":details["reel_sha256"]==digest(Path(saved["grouped"]))==digest(Path(verified["path"]))==saved["reels_sha256"]==verified["files"]["reels"]}
    return checks,details

page="""<!doctype html><html lang=th><meta charset=utf-8><style>body{font:20px/1.6 'Leelawadee UI',sans-serif;background:#f5f5ee;color:#203528;margin:26px auto;max-width:980px}h1{font-size:32px}button{font:inherit;padding:6px 14px}pre{white-space:pre-wrap;font:14px/1.45 Consolas,'Leelawadee UI';overflow-wrap:anywhere}video{height:42vh}iframe{width:100%;height:36vh;border:1px solid #888}</style><h1></h1><p id=s></p><button id=b></button><pre id=d></pre><div id=media></div><script>
const data=DATA,b=document.querySelector('#b'),s=document.querySelector('#s'),d=document.querySelector('#d'),media=document.querySelector('#media');
document.querySelector('h1').textContent=data.title;s.textContent='เปิดงานตรวจหลักฐานในเครื่อง';b.textContent='เปิดข้อมูลที่จะตรวจ';let step=0;
b.onclick=async()=>{if(step===0){step++;s.textContent=data.prompt;d.textContent=data.identity;b.textContent='สร้างผลตรวจจากไฟล์จริง';return}
if(step===1){step++;b.disabled=true;s.textContent='กำลังตรวจไฟล์และลายนิ้วมือ';document.body.dataset.state='sent';const r=await fetch('/api/check/'+data.mode,{method:'POST',headers:{'Content-Type':'application/json','X-Request-ID':data.body.request_id},body:JSON.stringify(data.body)});const x=await r.json();d.textContent=JSON.stringify(x.details,null,2);s.textContent=r.ok?'ตรวจผ่านและเปิดผลได้':'ตรวจพบข้อผิดพลาด';b.disabled=false;b.textContent=data.mode==='archive'?'เปิดคู่มือที่แตกจาก ZIP':'เล่น Reel พร้อมเสียง';document.body.dataset.state='result';return}
b.disabled=true;const v=document.createElement('video');v.controls=true;if(data.mode==='archive'){const f=document.createElement('iframe');f.src='/manual';f.style.width='67%';media.append(f);v.src='/example';v.style.height='32vh';v.muted=false;media.append(v);await v.play();s.textContent='เปิดคู่มือและเล่น Reel พร้อมเสียงจากไฟล์ใน ZIP'}else{v.src='/media';media.append(v);v.muted=false;await v.play();s.textContent='กำลังเล่นไฟล์ที่คัดลอกเข้า For bot'}document.body.dataset.state='ready'};
</script></html>"""
class Http(BaseHTTPRequestHandler):
    def log_message(self,*args):pass
    def reply(self,code,mime,body):
        self.send_response(code);self.send_header("Content-Type",mime);self.send_header("Content-Length",str(len(body)));self.end_headers()
        try:self.wfile.write(body)
        except (BrokenPipeError,ConnectionResetError):pass
    def do_GET(self):
        if self.path=="/manual":return self.reply(200,"text/html;charset=utf-8",(shipping/"docs/CHAT_REELS_LUNA.html").read_bytes())
        if self.path in ("/media","/example"):
            media=mp4 if self.path=="/media" else shipping/"example/finished/cheese-dip_reels.mp4"
            total=media.stat().st_size; header=self.headers.get("Range","")
            left,right=0,total-1
            if header.startswith("bytes="):
                first,_,last=header[6:].split(",")[0].partition("-")
                if first:left=int(first);right=min(int(last),right) if last else right
                else:left=max(0,total-int(last))
            self.send_response(206 if header else 200);self.send_header("Content-Type","video/mp4")
            self.send_header("Content-Length",str(right-left+1));self.send_header("Accept-Ranges","bytes")
            if header:self.send_header("Content-Range",f"bytes {left}-{right}/{total}")
            self.end_headers()
            try:
                with media.open("rb") as f:
                    f.seek(left);count=right-left+1
                    while count>0:
                        chunk=f.read(min(count,262144));self.wfile.write(chunk);count-=len(chunk)
            except (BrokenPipeError,ConnectionResetError):pass
            return
        mode=self.path.rsplit("/",1)[-1]
        if mode not in runs:return self.send_error(404)
        ui={"title":names[mode],"prompt":prompts[mode],"mode":mode,"body":runs[mode]["request"],
            "identity":str(zfile if mode=="archive" else mp4)}
        self.reply(200,"text/html;charset=utf-8",page.replace("DATA",json.dumps(ui,ensure_ascii=False).replace("<","\\u003c")).encode())
    def do_POST(self):
        mode=self.path.rsplit("/",1)[-1]
        if self.path!="/api/check/"+mode or mode not in runs:return self.send_error(404)
        body=json.loads(self.rfile.read(int(self.headers["Content-Length"])));row=runs[mode]
        start=time.monotonic();begin=utc()
        try:
            assert row["request"]==body and self.headers["X-Request-ID"]==body["request_id"]
            tests,details=(check_package if mode=="archive" else check_media)()
            code=200 if all(tests.values()) else 422
        except Exception as exc:tests={"execution":False};details={"error":str(exc)};code=500
        out={**body,"checks":tests,"details":details}
        row["response"]=out;row["status"]=code;row["timing"]={**body,"begin":begin,"end":utc(),"ms":round(1000*(time.monotonic()-start),2)}
        self.reply(code,"application/json",json.dumps(out,ensure_ascii=False).encode())

def main():
    global mp4
    mp4=Path(load(batch/"evidence/saved"/(stem+".json"))["canonical"])
    for d in ("screenshots","pairs","api","logs"):(report/d).mkdir(exist_ok=True)
    rows=[]
    with ThreadingHTTPServer(("127.0.0.1",0),Http) as srv, sync_playwright() as pw:
        threading.Thread(target=srv.serve_forever,daemon=True).start()
        browser=pw.chromium.launch(channel="chrome",headless=True)
        for mode in ids:
            pair=mode+"-"+uuid.uuid4().hex[:12]
            body={"pair_id":pair,"request_id":uuid.uuid4().hex,"mode":mode,"text_sha256":sha(prompts[mode].encode())}
            runs[mode]={"request":body}
            tab=browser.new_page(viewport={"width":1060,"height":880})
            shots=[]; extra={};error=""
            def shot(i):
                path=report/"screenshots"/(pair+"__"+stages[i]+".png");tab.screenshot(path=str(path))
                shots.append({"path":str(path.relative_to(report).as_posix()),"sha256":digest(path)})
            try:
                tab.goto(f"http://127.0.0.1:{srv.server_port}/check/{mode}");shot(0);tab.locator("#b").click();shot(1)
                def observe(route):
                    shot(2);extra["browser_request"]=route.request.post_data_json;route.continue_()
                tab.route("**/api/check/*",observe)
                with tab.expect_response(lambda r:"/api/check/" in r.url,timeout=300000) as received:
                    tab.locator("#b").click()
                tab.wait_for_function("document.body.dataset.state==='result'",timeout=300000)
                extra["browser_response"]=received.value.json();shot(3);tab.locator("#b").click()
                if mode=="archive":
                    tab.frame_locator("iframe").locator("#install").wait_for()
                    extra["manual_sections"]=tab.frame_locator("iframe").locator("main section").count()
                    tab.wait_for_function("()=>{let v=document.querySelector('video');return v && !v.muted && v.currentTime>.4 && v.getVideoPlaybackQuality().totalVideoFrames>0 && v.webkitAudioDecodedByteCount>0}")
                    extra["demo_preview_seconds"]=tab.locator("video").evaluate("v=>v.currentTime")
                else:
                    tab.wait_for_function("()=>{let v=document.querySelector('video');return v && !v.muted && !v.paused && v.currentTime>.55 && v.webkitAudioDecodedByteCount>0}",timeout=30000)
                    extra["played"]=tab.locator("video").evaluate("v=>({audio_bytes:v.webkitAudioDecodedByteCount,frames:v.getVideoPlaybackQuality().totalVideoFrames,seconds:v.currentTime})")
                shot(4)
            except Exception as exc:error=str(exc)
            finally:tab.close()
            row=runs[mode];folder=report/"api"/pair
            for key in ("request","response","timing"):
                if key in row:save(folder/(key+".json"),row[key])
            checks=dict(row.get("response",{}).get("checks",{}))
            checks.update(bound_request=extra.get("browser_request")==body,
                bound_response=extra.get("browser_response")==row.get("response") and bool(row.get("response")),
                request_id_match=all(row.get(k,{}).get("request_id")==body["request_id"] for k in ("response","timing")),
                mode_text_hash_match=all(all(row.get(k,{}).get(n)==body[n] for n in ("mode","text_sha256","pair_id")) for k in ("response","timing")),
                actual_output=bool(extra.get("manual_sections",0)>=6 if mode=="archive" else extra.get("played",{}).get("audio_bytes",0)>0),
                five_screens=len(shots)==5,api_success=row.get("status")==200)
            passed=all(checks.values()) and not error
            binding={**body,"name":names[mode],"checks":checks,"screenshots":shots,"api":{k:f"api/{pair}/{k}.json" for k in ("request","response","timing")},
                     "request_id_match":checks["request_id_match"],"mode_text_hash_match":checks["mode_text_hash_match"],
                     "details":row.get("response",{}).get("details",{}),"browser":{k:v for k,v in extra.items() if k not in ("browser_request","browser_response")},
                     "error":error,"pair_verdict":"PASS" if passed else "FAIL"}
            save(report/"pairs"/(pair+"__binding.json"),binding);rows.append(binding)
        browser.close();srv.shutdown()
    save(report/"test_matrix.json",rows)
    counts=[x for r in rows for x in r["checks"].values()]
    s={"verdict":"PASS" if all(r["pair_verdict"]=="PASS" for r in rows) else "FAIL","pairs":len(rows),
       "complete_pairs":sum(len(r["screenshots"])==5 and all((report/f).is_file() for f in r["api"].values()) for r in rows),
       "consistent_pairs":sum(r["mode_text_hash_match"] and r["request_id_match"] and r["checks"]["bound_response"] and r["checks"]["bound_request"] for r in rows),
       "checks_passed":sum(counts),"checks_total":len(counts),"critical_errors":sum(r["pair_verdict"]!="PASS" for r in rows),
       "zip":pkg,"demo":rows[-1]["details"]}
    s["attempts"]=[
        {"stage":"initial_install","verdict":"FAIL","cause":"code","root_cause":"Windows PowerShell 5 stripped quotes inside the native CPython version probe, producing NameError before installation.",
         "corrective_action":"Remove nested quotes from the Python architecture probe and repeat setup from a newly extracted ZIP.",
         "evidence":"logs/setup-attempt-1.log","archive_sha256":load(logs/"package-attempt-1.json")["sha256"]},
        {"stage":"second_install","verdict":"FAIL","cause":"code","root_cause":"All offline wheels installed but doctor returned exit 1 for a new user's empty .env. This prevented the intended zero-TTS preview from being marked ready.",
         "corrective_action":"Accept only no_google_api_keys_configured during setup, retain errors for all other doctor issues, and repeat offline installation in another empty directory.",
         "evidence":"logs/setup-attempt-2.log","archive_sha256":load(logs/"package-attempt-2.json")["sha256"]},
        {"stage":"initial_dev_chat","verdict":"FAIL","cause":"runtime","root_cause":"The preliminary child session ended before it ran the requested demo; reading the workspace through its shell took too long.",
         "corrective_action":"Invoke the release kit in a separate local chat with the correct project context. Check the actual executed command, exit status, script artifact and attached JPEG.",
         "evidence":"logs/luna-answer.txt"},
        {"stage":"first_fresh_render","verdict":"FAIL","cause":"runtime","root_cause":"The Python process ended with Windows native exit 0xC0000005 during local alignment after saving the fresh TTS WAV. The responsible native module was not identified.",
         "corrective_action":"Keep the confirmed WAV and rerun with HTTP-disabled reuse. Retime and verify the actual output.","evidence":"logs/new.json"},
        {"stage":"working_engine_and_demo","verdict":"PASS","archive_sha256":load(logs/"package-engine-trial.json")["sha256"],"evidence":"attempts/engine-trial/summary.json"},
        {"stage":"shipping_on_second_drive","verdict":s["verdict"],"archive_sha256":pkg["sha256"],"evidence":"logs/setup-shipping.log"}]
    save(report/"summary.json",s)
    lines=["# ตรวจชุดสกิลตัด Reels ผ่านแชท","",f"{s['verdict']} · {s['checks_passed']}/{s['checks_total']} ข้อ · {s['consistent_pairs']}/{s['pairs']} คู่ UI/API","",
           "การเรียกสกิล การตัดต่อและพากย์เกิดใน workspace ที่แตก ZIP ผ่านแชทและ CLI ปุ่มบนหน้าตรวจเรียก HTTP บนเครื่องเพื่ออ่านผลจากไฟล์ที่ส่งมอบ",
           "",f"ZIP มี {pkg['entries']} รายการ {pkg['bytes']:,} ไบต์ SHA-256 \x60{pkg['sha256']}\x60","",
           "[ดาวน์โหลด ZIP รุ่นส่งมอบ](../../../output/skill-distribution/sj88-chat-reels-windows-x64.zip) · [คู่มือภาษาไทย](../../CHAT_REELS_LUNA.html) · [เปิด MP4 ตัวอย่าง](../../../distribution/chat-reels/example/finished/cheese-dip_reels.mp4)","",
           f"คลิปชีสดิปยาว {s['demo']['duration_seconds']} วินาที ที่ {s['demo']['width']} × {s['demo']['height']} มี {s['demo']['cuts']} ช็อต ซับ {s['demo']['cue_count']} วลี ความคลาดสูงสุด {s['demo']['asr_sync_max_seconds']} วินาที ระดับเสียง {s['demo']['audio_lufs']} LUFS","",
           "ทดสอบติดตั้ง Python wheels ใน virtual environment ใหม่จาก ZIP บน Windows เครื่องเดียวกันสองไดรฟ์ เทียบแฮชโปรแกรมตัดต่อกับรอบที่เรนเดอร์จริงทุกไฟล์ และเปิดคลิปพร้อมเสียงจากภายในชุดที่แตกแล้ว","",]
    for r in rows:
        lines.extend([f"## {r['name']}","",f"{r['pair_verdict']} · [{r['pair_id']}](pairs/{r['pair_id']}__binding.json)",""])
        lines.extend(f"- {'✓' if v else '✗'} {k}" for k,v in r["checks"].items())
        lines.extend([""]+[f"[{Path(t['path']).stem.split('__')[-1]}]({t['path']})" for t in r["screenshots"]]+[""])
    lines+=["## ปัญหาที่พบและผลหลังแก้","","รอบแรกหยุดก่อนติดตั้งเพราะ Windows PowerShell 5 ตัดเครื่องหมายคำพูดในคำสั่งตรวจ Python จึงปรับคำสั่งตรวจสถาปัตยกรรม แล้วสร้าง ZIP และทดสอบจากโฟลเดอร์ว่างอีกครั้ง [หลักฐานรอบแรก](logs/setup-attempt-1.log) · [บันทึกติดตั้งรอบแก้](logs/setup-release.log)",
            "","รอบสองติดตั้ง wheels สำเร็จ แต่ doctor รายงานว่ายังไม่ตั้งคีย์ ทำให้ตัวติดตั้งจบด้วยข้อผิดพลาดทั้งที่งานดูบทใช้ 0 TTS ปรับตัวติดตั้งให้ยอมรับสถานะนี้โดยเฉพาะ แล้วทดสอบอีกครั้งจากโฟลเดอร์ว่าง [หลักฐานรอบสอง](logs/setup-attempt-2.log)",
            "","แชททดลองแรกสิ้นสุดก่อนรันตัวอย่าง จึงเปิดแชทใหม่กับรุ่นแจก ตรวจว่าคำสั่งรันสำเร็จ และส่งภาพที่มี SHA ตรงเข้าโมเดลโดยตรง ช่วงจัดเวลาเสียงของการเรนเดอร์ครั้งแรกโปรเซสจบด้วย 0xC0000005 หลังบันทึก WAV แล้ว จึงใช้เทกเดิมในโหมด reuse และตรวจใหม่ [สถานะโปรเซส](logs/new.json) · [ผลรอบกู้](logs/reuse.json)",
            "","## หลักฐานจากการใช้งาน","","[คำตอบจาก ZIP รุ่นส่งมอบ](logs/luna-shipping-answer.txt) · [การเปิดภาพจริง](logs/visual-input.json) · [ใบรับเสียง](api/tts/response.json) · [บันทึกติดตั้งรุ่นส่งมอบ](logs/setup-shipping.log) · [ผลตรวจละเอียด](summary.json)","",
            "รายงานมาตรฐานของตัวตัดต่อให้ media_evidence เป็น PASS และ strict_web_generate เป็น FAIL เพราะงานนี้สร้างวิดีโอผ่านแชท การทดสอบสองกรณีในรายงานนี้ใช้หน้าเบราว์เซอร์สร้างผลตรวจบนเครื่อง พร้อมบันทึกคำขอและผลตอบจริง",
            "","ตรวจคำอ่านและน้ำเสียงด้วย Whisper และข้อมูลเสียงที่ถอดรหัส การรับรองความไพเราะและการออกเสียงชื่อการค้าเป็นการฟังของผู้ใช้"]
    (report/"report.md").write_text("\n".join(lines)+"\n",encoding="utf8")
    import markdown
    text=markdown.markdown("\n".join(lines))
    for r in rows:
        text+="<h2>"+html.escape(r["name"])+"</h2>"+''.join('<a href="'+t["path"]+'"><img loading=lazy src="'+t["path"]+'" width=275></a>' for t in r["screenshots"])
    (report/"report.html").write_text("<!doctype html><html lang=th><meta charset=utf-8><title>ตรวจ ZIP และการเรียกสกิล</title><style>body{max-width:1050px;margin:35px auto;padding:0 20px;font:17px/1.65 'Leelawadee UI',sans-serif;color:#203428}img{border:1px solid #bbc8ba;margin:4px}a{color:#19553c}code{overflow-wrap:anywhere}</style>"+text+"</html>",encoding="utf8")
    print(json.dumps({k:s[k] for k in ('verdict','pairs','checks_passed','checks_total','critical_errors')}))
    if s["verdict"]!="PASS":raise SystemExit(1)

if __name__=="__main__":main()
