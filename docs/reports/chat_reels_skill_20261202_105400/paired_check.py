"""Run skill acceptance cases through a loopback-only QA UI and API. Never calls a paid voice service."""
from pathlib import Path
import contextlib, datetime, hashlib, html, json, mimetypes, re, shutil, subprocess, sys, threading, time, urllib.parse, uuid
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
from playwright.sync_api import sync_playwright

REPORT=Path(__file__).resolve().parent
ROOT=REPORT.parents[2]
SCRIPTS=ROOT/'.agents/skills/sj88-chat-reels/scripts'
sys.path.insert(0,str(SCRIPTS))
from chat_batch import load, save, sha
from delivery import publish

WORK=Path(sys.argv[1]).resolve()
BATCH=WORK/'pipeline'
STEM='VID_20261130_203532'
READER=WORK/'reader2/batch'
latest=load(BATCH/'evidence/verify'/STEM/'latest.json')
saved=load(BATCH/'evidence/saved'/(STEM+'.json'))
VIDEO=Path(saved['grouped'])
CASES={
    'archive':('เก็บไฟล์เดิมซ้ำและเปิด Reels ที่ตรวจแล้ว','save','playable'),
    'wrong-source':('ตรวจต้นฉบับเมื่อ SHA ในบทผิด','check','error'),
    'no-take':('แก้ภาพเมื่อไม่มีเทกพากย์ของคลิป','reuse','error'),
    'reuse-http':('หยุดคำขอ HTTP ที่ชั้นส่งเมื่อแก้เฉพาะภาพ','reuse','error'),
    'stale-review':('เก็บไฟล์ด้วย SHA ที่ไม่ได้ตรวจ','save','error'),
    'repeated':('ตรวจบทที่คัดสามวลีมาวนซ้ำ','script','error'),
    'full-script':('อ่านบทจากผลงานของผู้ทดสอบ Luna','script','script-only'),
    'short-script':('ตรวจว่าฮุกสั้นยังใช้เป็นบทเต็มไม่ได้','script','error'),
    'split-cues':('แบ่งบทไทยเป็น cue และเก็บคำแปลไว้ให้ผู้เขียน','cues','script-only'),
    'unreviewed-text':('หยุดคำพากย์ที่ไม่ตรงบทก่อนส่งถึงบริการ','new','error'),
    'keep-batch':('รักษาบทเดิมเมื่อสั่งเริ่มทับ batch ที่มีอยู่','start','error'),
    'handbook':('เปิดสารบัญคู่มือออฟไลน์ทั้งจอเดสก์ท็อปและมือถือ','handbook','script-only'),
}
def h(v):return hashlib.sha256(v.encode()).hexdigest()
def native(command):
    p=subprocess.run([sys.executable,*map(str,command)],cwd=ROOT,capture_output=True,timeout=80)
    return p.returncode,(p.stdout+p.stderr).decode('utf8','replace')[-1300:]
def copy_draft(name):
    path=WORK/'qa-inputs'/name;path.mkdir(parents=True,exist_ok=True)
    for f in ['sources.json','content.json']:shutil.copy2(BATCH/f,path/f)
    return path
def assess(case,phrase):
    if case=='handbook':
        rc,msg=native([REPORT/'check_handbook.py'])
        obj=load(REPORT/'logs/handbook.json')
        assert rc==0 and len(obj['cases'])==2 and all(v['width']==v['scroll'] for v in obj['cases'])
        return 200,msg,{'skill':obj['parsed_skill'],'sizes':[v['width'] for v in obj['cases']]}
    if case=='keep-batch':
        orig=sha(BATCH/'content.json'); path=load(BATCH/'sources.json')['source']
        rc,msg=native([SCRIPTS/'chat_batch.py','start','--batch',BATCH,'--input',path])
        assert rc!=0 and 'already exists' in msg and sha(BATCH/'content.json')==orig
        return 422,msg,{'content_unchanged':True}
    if case=='unreviewed-text':
        import httpx
        from voice_take import transport, INTERACTIONS_ENDPOINT, MODEL
        sent=[];callback=transport('new',WORK/'wire-fixture','source','บทที่ตรวจ',lambda *a,**kw:sent.append(True))
        req=httpx.Request('POST',INTERACTIONS_ENDPOINT,json={'model':MODEL,'store':False,'response_format':{'type':'audio'},'input':[{'content':[{'type':'text','text':'บทอื่น'}]}]})
        try:callback(None,req)
        except RuntimeError as exc:
            assert not sent and 'differs' in str(exc)
            return 422,str(exc),{'outbound_calls':0}
        raise AssertionError('Unreviewed text went through')
    if case in ('split-cues','short-script'):
        from chat_batch import compact,script_of
        path=copy_draft(case);cfg=load(path/'content.json')
        if case=='short-script':
            cfg['clips'][STEM]['phrases']=cfg['clips'][STEM]['phrases'][:3];save(path/'content.json',cfg)
            args=[SCRIPTS/'chat_batch.py','script','--batch',path,'--stem',STEM]
            rc,msg=native(args);short,hook=native([*args,'--short-preview'])
            assert rc!=0 and 'Full script is' in msg and short==0 and 'SHORT PREVIEW' in hook
            return 422,msg,{'full_exit':rc,'explicit_short_exit':short}
        paragraph=path/'draft.txt';paragraph.write_text(script_of(cfg['clips'][STEM]),encoding='utf8')
        rc,msg=native([SCRIPTS/'chat_batch.py','cues','--batch',path,'--stem',STEM,'--text-file',paragraph])
        splits=load(path/'evidence/scripts'/(STEM+'.suggested.json'))
        assert rc==0 and compact(script_of(splits))==compact(paragraph.read_text(encoding='utf8')) and all(not en for th,en in splits['phrases'])
        return 200,msg,{'thai_preserved':True,'pending_english_cues':len(splits['phrases'])}
    if case=='reuse-http':
        import httpx
        from voice_take import transport, INTERACTIONS_ENDPOINT
        sent=[]
        def receiver(*args,**kwargs):
            sent.append(True)
            raise AssertionError('Offline boundary was crossed')
        guarded=transport('reuse',WORK/'wire-fixture','source','reviewed Thai script',receiver)
        try:guarded(None,httpx.Request('POST',INTERACTIONS_ENDPOINT))
        except RuntimeError as exc:
            assert not sent and 'HTTP is disabled' in str(exc)
            return 422,str(exc),{'outbound_calls':len(sent),'layer':'httpx.Client.send'}
        raise AssertionError('Reuse request did not stop')
    if case=='archive':
        publish(BATCH,STEM,latest['files']['reels'],WORK/'test-archive')
        nums=[p for p in (WORK/'test-archive').iterdir() if p.is_dir() and p.name.isdigit()]
        assert len(nums)==1 and sha(VIDEO)==sha(saved['canonical'])==latest['files']['reels']
        nested=load(WORK/'saved-report-final/summary.json')
        assert nested['transport_test_fixture'] and nested['checks_passed']==1 and nested['strict_web_generate']=='FAIL'
        return 200,'SAVED; SHA and idempotent copy verified',{'sha256':sha(VIDEO),'numbered_folders':len(nums)}
    if case=='full-script':
        rc,msg=native([SCRIPTS/'chat_batch.py','script','--batch',READER,'--stem','take_a'])
        obj=load(READER/'evidence/scripts/take_a.json')
        assert rc==0 and obj['fits_window'] and not (READER/'take_a/.cache').exists()
        return 200,msg,{'cues':len(obj['phrases']),'chars':obj['chars'],'range':obj['natural_fit_window'],'voice_files':0,'draft_hash':h(obj['thai'])}
    if case=='stale-review':
        rc,msg=native([SCRIPTS/'delivery.py','save','--batch',BATCH,'--stem',STEM,'--reviewed-sha','0'*64,'--archive',WORK/'test-archive'])
        needle='differ from the verified version'
    else:
        path=copy_draft(case)
        cfg=load(path/'content.json')
        if case=='wrong-source':
            cfg['clips'][STEM]['source_sha256']='0'*64
            save(path/'content.json',cfg)
            rc,msg=native([SCRIPTS/'chat_batch.py','check','--batch',path,'--stem',STEM])
            needle='source path, SHA-256 or duration changed'
        elif case=='repeated':
            cfg['clips'][STEM]['phrases']=cfg['clips'][STEM]['phrases'][:3]*3
            save(path/'content.json',cfg)
            rc,msg=native([SCRIPTS/'chat_batch.py','script','--batch',path,'--stem',STEM])
            needle='Repeated passage'
        else:
            rc,msg=native([SCRIPTS/'voice_take.py','--batch',path,'--stem',STEM,'--mode','reuse'])
            assert not list(path.rglob('timing.json')) and not list(path.rglob('voice_raw.wav'))
            needle='STOP:'
    assert rc!=0 and needle in msg,(case,rc,msg)
    return 422,msg,{'exit':rc,'observed_rejection':needle}

PAGE='''<!doctype html><html lang="th"><meta charset="utf-8"><title>ตรวจสกิลในเครื่อง</title><style>body{background:#f4f1e9;color:#28342b;font:18px Tahoma,sans-serif;margin:42px}main{max-width:930px}button{border:0;border-radius:6px;background:#2a5637;color:white;padding:12px 16px;font:inherit;cursor:pointer}pre{font:14px Consolas,monospace;white-space:pre-wrap;overflow-wrap:anywhere;background:#fff;padding:15px;border-radius:6px}video{height:380px}h1{font-size:32px}</style><main><h1>ตรวจสกิลตัด Reels ในเครื่อง</h1><h2 id="name"></h2><p id="status">เปิดกรณีทดสอบ</p><pre id="info"></pre><button id="btn">เตรียมข้อมูล</button><div id="player"></div></main>
<script>const spec=SPEC;let stage=0,body,res,sha;const out=document.querySelector('#info'),btn=document.querySelector('#btn'),stat=document.querySelector('#status'),m=document.querySelector('main');document.querySelector('#name').textContent=spec.title;
btn.onclick=async()=>{stage++;m.dataset.stage=stage;if(stage===1){const rid=crypto.randomUUID();body={case:spec.id,pair_id:spec.pair,request_id:rid,mode:spec.mode,text:spec.title};const a=await crypto.subtle.digest('SHA-256',new TextEncoder().encode(body.text));sha=Array.from(new Uint8Array(a),x=>x.toString(16).padStart(2,'0')).join('');Object.assign(m.dataset,{rid,mode:spec.mode,sha,pair:spec.pair});out.textContent=JSON.stringify(body,null,2);stat.textContent='ข้อมูลพร้อม';btn.textContent='สร้างผลตรวจ';}
if(stage===2){stat.textContent='ส่งคำขอไปยังตัวตรวจในเครื่อง';btn.disabled=true;const r=await fetch('/api/check',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)});res=await r.json();m.dataset.response=res.request_id;out.textContent='POST /api/check   HTTP '+r.status+'\\n'+body.request_id+'\\nSHA-256 '+sha;btn.disabled=false;btn.textContent='ดูผลคำขอ';}
if(stage===3){stat.textContent='ผลจากเครื่องมือของสกิล';out.textContent=res.message+'\\n'+JSON.stringify(res.detail,null,2);btn.textContent=res.state==='playable'?'เล่นไฟล์ที่ตรวจแล้ว':'ตรวจสถานะเสียง';}
if(stage===4){btn.hidden=true;if(res.state==='playable'){const v=document.createElement('video');document.querySelector('#player').append(v);v.src='/video';v.controls=true;v.muted=false;await v.play();stat.textContent='กำลังเล่น Reels จากคลังทดสอบ';}else if(res.state==='script-only'){const probe=await fetch('/draft-audio');m.dataset.audioStatus=String(probe.status);stat.textContent='ตรวจบทก่อนพากย์ · ไม่มีไฟล์เสียง HTTP '+probe.status;}else{stat.textContent='หยุดตามเงื่อนไข · ไม่สร้างเสียง';}}};</script></html>'''
class Handler(BaseHTTPRequestHandler):
    def log_message(self,*a):pass
    def send(self,code,ctype,body):
        self.send_response(code);self.send_header('Content-Type',ctype);self.send_header('Content-Length',str(len(body)));self.end_headers();self.wfile.write(body)
    def do_GET(self):
        raw=urllib.parse.urlsplit(self.path)
        if raw.path=='/':
            q=urllib.parse.parse_qs(raw.query);case=q.get('case',[''])[0]
            if case not in CASES:self.send(404,'text/plain',b'unknown');return
            title,mode,_=CASES[case];spec=dict(id=case,title=title,pair='skill_'+case,mode=mode)
            self.send(200,'text/html; charset=utf-8',PAGE.replace('SPEC',json.dumps(spec,ensure_ascii=False)).encode());return
        if raw.path=='/video':
            size=VIDEO.stat().st_size
            rg=self.headers.get('Range');m=re.fullmatch(r'bytes=(\d+)-(\d*)',rg or '')
            start,end=(int(m[1]),int(m[2]) if m[2] else size-1) if m else (0,size-1)
            if not 0<=start<=end<size:self.send(416,'text/plain',b'wrong range');return
            self.send_response(206 if m else 200);self.send_header('Content-Type','video/mp4');self.send_header('Accept-Ranges','bytes')
            if m:self.send_header('Content-Range',f'bytes {start}-{end}/{size}')
            self.send_header('Content-Length',str(end-start+1));self.end_headers()
            with VIDEO.open('rb') as f:
                f.seek(start);left=end-start+1
                with contextlib.suppress(ConnectionAbortedError,BrokenPipeError,ConnectionResetError):
                    while left:
                        chunk=f.read(min(131072,left));self.wfile.write(chunk);left-=len(chunk)
            return
        self.send(404,'text/plain',b'No audio for this document-only draft.')
    def do_POST(self):
        if self.path!='/api/check':self.send(404,'text/plain',b'unknown');return
        req=json.loads(self.rfile.read(int(self.headers['Content-Length'])));case=req['case']
        title,mode,state=CASES[case];assert req['text']==title and req['mode']==mode and req['pair_id']=='skill_'+case
        start=time.perf_counter();now=datetime.datetime.now(datetime.timezone.utc).isoformat()
        base=dict(pair_id=req['pair_id'],request_id=req['request_id'],mode=mode,text_sha256=h(req['text']))
        target=REPORT/'api'/req['pair_id'];save(target/'request.json',dict(**base,method='POST',path=self.path,body=req))
        try:
            code,message,detail=assess(case,title)
        except Exception as exc:
            code,message,detail,state=500,str(exc),{},'harness_error'
        reply=dict(**base,http=code,state=state,message=message,detail=detail)
        save(target/'response.json',reply);save(target/'timing.json',dict(**base,ms=round((time.perf_counter()-start)*1000,2),started_utc=now,finished_utc=datetime.datetime.now(datetime.timezone.utc).isoformat()))
        self.send(code,'application/json; charset=utf-8',json.dumps(reply,ensure_ascii=False).encode())

def main():
    httpd=ThreadingHTTPServer(('127.0.0.1',0),Handler)
    threading.Thread(target=httpd.serve_forever,daemon=True).start()
    endpoint='http://127.0.0.1:'+str(httpd.server_port);rows=[]
    try:
        with sync_playwright() as pw:
            browser=pw.chromium.launch(channel='chrome',headless=True,args=['--disable-background-networking','--disable-sync'])
            for case,(title,mode,state) in CASES.items():
                pair='skill_'+case;page=browser.new_page(viewport={'width':1000,'height':780});images=[];checks={};err=''
                page.route(re.compile(r'^https?://'),lambda route:route.continue_() if route.request.url.startswith(endpoint+'/') else route.abort())
                try:
                    page.goto(endpoint+'/?case='+case)
                    for idx,stage in enumerate(['01_open_page','02_input_ready','03_click_generate','04_result_state','05_audio_ready_or_error']):
                        if idx==2:
                            with page.expect_response(lambda r:r.url.endswith('/api/check')) as hit:page.locator('#btn').click()
                            response=hit.value;observed=response.json();actual_request=response.request.post_data_json
                            page.wait_for_function("document.querySelector('main').dataset.response")
                            save(REPORT/'api'/pair/'browser_exchange.json',{'request':actual_request,'response':observed,'status':response.status})
                        elif idx:
                            page.locator('#btn').click()
                            if idx==1:page.wait_for_function("document.querySelector('main').dataset.sha")
                        if idx==4 and state=='playable':
                            page.wait_for_function("()=>{const v=document.querySelector('video');return v && v.currentTime>.5 && !v.muted && !v.paused && v.webkitAudioDecodedByteCount>0}")
                            checks['decoded_audio_and_frames']=page.locator('video').evaluate('v=>v.getVideoPlaybackQuality().totalVideoFrames>0')
                        if idx==4 and state=='script-only':
                            page.wait_for_function("document.querySelector('main').dataset.audioStatus==='404'")
                        snap=REPORT/'screenshots'/(pair+'__'+stage+'.png');snap.parent.mkdir(exist_ok=True)
                        page.screenshot(path=str(snap));images.append({'file':snap.relative_to(REPORT).as_posix(),'sha256':sha(snap)})
                    dom=page.locator('main').evaluate('e=>({...e.dataset})')
                    collection=[load(REPORT/'api'/pair/(n+'.json')) for n in ['request','response','timing']]
                    checks.update(files=len(images)==5 and all(sha(REPORT/x['file'])==x['sha256'] for x in images),
                        pair_id=all(v['pair_id']==dom['pair']==pair for v in collection),request_id=all(v['request_id']==dom['rid']==actual_request['request_id'] for v in collection),
                        mode_text_hash=all(v['mode']==dom['mode']==mode and v['text_sha256']==dom['sha']==h(actual_request['text']) for v in collection),
                        genuine_browser_exchange=observed==collection[1] and actual_request==collection[0]['body'],
                        expected_http=observed['http']==(422 if state=='error' else 200),effect=observed['state']==state,
                        timing=collection[2]['ms']>0)
                except Exception as exc:err=str(exc);checks['completed']=False
                finally:page.close()
                record=dict(pair_id=pair,case=title,mode=mode,checks=checks,error=err,screenshots=images,
                            request=f'api/{pair}/request.json',response=f'api/{pair}/response.json',timing=f'api/{pair}/timing.json',
                            request_id_match=checks.get('request_id',False),mode_text_hash_match=checks.get('mode_text_hash',False),
                            pair_verdict='PASS' if all(checks.values()) and len(images)==5 else 'FAIL')
                save(REPORT/'pairs'/(pair+'__binding.json'),record);rows.append(record);print(case,record['pair_verdict'],err[:120],flush=True)
            browser.close()
    finally:httpd.shutdown();httpd.server_close()
    save(REPORT/'test_matrix.json',{'scope':'loopback documentation/skill acceptance, no live TTS','cases':rows})
    return int(any(r['pair_verdict']!='PASS' for r in rows))
if __name__=='__main__':raise SystemExit(main())
