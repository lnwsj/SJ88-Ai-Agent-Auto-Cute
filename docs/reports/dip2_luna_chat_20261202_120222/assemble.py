"""Assemble real evidence, the local gallery, and a hash-checked ZIP of the finished chat Reels."""
import argparse
import collections
import datetime
import hashlib
import html
import json
import os
import re
import zipfile
from pathlib import Path
from urllib.parse import quote
from produce import report,batch,root,work,load,save,sha
catalog=load(batch/"sources.json")["clips"]
prior=load(report/"logs/prior-hashes.json")

def rel(path, start):
    return quote(Path(os.path.relpath(path,start)).as_posix(),safe="/")
def row_for(stem):
    job=work(stem)
    saved=load(job/"evidence/saved"/(stem+".json"))
    check=load(job/"evidence/verify"/stem/"latest.json")
    p=Path(check["attempt"]); rawlog=(p/"verify.log").read_text(encoding="utf8",errors="replace")
    before=prior[stem];m=load(job/stem/"manifest.json")
    out=next(o for o in m["outputs"] if o["platform"]=="reels")
    canonical=Path(saved["canonical"]);mp4=batch/"Reels"/canonical.name;voice=job/stem/".cache"/stem/"voice_raw.wav"
    parent=next((job/"evidence/api").glob("*_"+stem))
    req,res,timing=(load(parent/(name+".json")) for name in ("request","response","timing"))
    authored=load(job/"authored.json")
    qr_text=(p/"qr.log").read_text(encoding="utf8",errors="replace")
    current=load(job/"content.json")["clips"][stem];display=" ".join(c[0] for c in current["phrases"])
    new_words=hashlib.sha256("".join(display.split()).encode()).hexdigest()
    zoom=load(report/"zoom"/(stem+".json"))
    pair=load(report/"pairs"/(parent.name+"__binding.json"))
    req_hash_ok=all(req[k]==res[k]==timing[k] for k in ("request_id","pair_id","mode","text_sha256"))
    shot_count=len(out["cut_segments"]); fx_count=len(out["branding"]["product_fx"])
    heard=re.search(r"raw take:.*?([\d.]+) chars/s\s+similarity ([\d.]+)",rawlog)
    sync=re.search(r"final-mix sync: compared (\d+) cues.*?max ([\d.]+)s",rawlog)
    lu=out["qa"]["audio"]["integrated_lufs"];vhash=sha(mp4)
    audit_dir=Path("\\\\?\\"+str(parent.resolve())) if os.name=="nt" else parent
    audios=[load(x) for x in audit_dir.rglob("attempts/*/response.json")]
    checks={
      "source_matches":sha(catalog[stem]["input"])==saved["source_sha256"]==req["source_sha256"],
      "writer_model":authored["writer"]=="gpt-6-luna",
      "new_script":new_words!=before["script_compact"] and authored["draft_text_sha256"]==req["text_sha256"],
      "new_google_voice":res["http"]==200 and req["model"]=="gemini-3.8-flash-tts" and sha(voice)==res["audio_sha256"]!=before["raw_wav"],
      "real_tts_pair":req_hash_ok and not (parent/"fixture-only.json").exists(),
      "saved_reel_hash":vhash==sha(canonical)==check["files"]["reels"]==out["final_sha256"]!=before["reel"],
      "transcoded_and_verified":check["verified"] and all(o["qa"]["passed"] and not o["qa"]["errors"] for o in m["outputs"]) and "RESULT: PASS" in rawlog,
      "portrait_h264_aac":out["final_probe"]["width"]==1080 and out["final_probe"]["height"]==1920 and out["final_probe"].get("codec")=="h264" and out["final_probe"].get("audio_codec")=="aac",
      "cuts":shot_count>=2,"fx":fx_count>=1 and len(out["visual_callouts"])>=3,
      "zoom_measured":zoom["reel_sha256"]==vhash and zoom["matched_samples"]>=3 and zoom["scale_max"]>=1.06,
      "volume":-16.5<=lu<=-13 and not out["qa"]["audio"]["clipping_risk"],
      "asr":bool(heard and float(heard[1])<=12.5 and float(heard[2])>=.6),
      "sync":bool(sync and int(sync[1])>0 and float(sync[2])<=.5),
      "qr_audit":"RESULT: PASS" in qr_text,
      "local_inspection_pair":pair["pair_verdict"]=="PASS",
      "visually_reviewed":(report/"visual"/(stem+".jpg")).is_file(),
    }
    all_checks={**checks,**{"browser_"+k:v for k,v in pair["checks"].items()}}
    logs=sorted((report/"logs"/stem).glob("*.log"))
    failed_attempts=[]
    for key in (job/"evidence"/"verify"/stem).glob("*/verify.log"):
        s=key.read_text(encoding="utf8",errors="replace")
        bad=[x.strip() for x in s.splitlines() if "FAIL:" in x]
        if bad:failed_attempts.append({"log":rel(key,report),"reasons":bad})
    return dict(stem=stem,archive=canonical.parent.name,file=mp4.name,source_sha256=req["source_sha256"],sha256=vhash,
        audio_sha256=res["audio_sha256"],request_id=req["request_id"],duration=float(out["final_probe"]["duration"]),
        voice=req["voice"][0]["voice"],provider_http=res["http"],provider_attempts=dict(collections.Counter(str(x.get("http","transport")) for x in audios)),
        script=display,cover=current["cover_lines"],notes=current["shot_notes"],cues=len(current["phrases"]),shots=shot_count,
        fx=fx_count,matched_zoom_samples=zoom["matched_samples"],scale_min=zoom["scale_min"],scale_max=zoom["scale_max"],
        sync_max=float(sync[2]) if sync else None,aligned_cues=int(sync[1]) if sync else 0,asr_similarity=float(heard[2]) if heard else None,
        lufs=lu,warnings=[(o["platform"],o["qa"]["warnings"]) for o in m["outputs"] if o["qa"]["warnings"]],
        verify_warnings=[x.strip()[6:] for x in rawlog.splitlines() if x.strip().startswith("warn: ")],
        failures_before_final=failed_attempts,checks=all_checks,pair=parent.name,video=rel(mp4,report),
        packet=rel(canonical,report),visual=rel(report/"visual"/(stem+".jpg"),report),verify=rel(p/"verify.log",report),
        thumbnail=rel(Path(out["thumbnail_jpg"]),report),cue_count=len(current["phrases"]),screenshots=pair["screenshots"],
        production_content=rel(job/"content.json",report),author_receipt=rel(job/"authored.json",report))
def finished_zip(rows, filename):
    base=batch/"Reels";path=batch/filename
    tmp=path.with_suffix(".partial")
    if not path.exists():
        with zipfile.ZipFile(tmp,"w",compression=zipfile.ZIP_STORED,allowZip64=True) as zipped:
            for row in rows:zipped.write(base/row["file"],row["file"])
        tmp.replace(path)
    with zipfile.ZipFile(path) as zipped:
        if len(zipped.infolist())!=len(rows):raise ValueError("ZIP file count differs")
        for row in rows:
            with zipped.open(row["file"]) as f:
                if hashlib.file_digest(f,"sha256").hexdigest()!=row["sha256"]:raise ValueError("ZIP entry differs")
    return {"path":str(path),"sha256":sha(path),"bytes":path.stat().st_size,"entries":len(rows)}
def main():
    parser=argparse.ArgumentParser();parser.add_argument("--final",action="store_true");opt=parser.parse_args()
    rows=[];pending={}
    for stem in catalog:
        try:rows.append(row_for(stem))
        except Exception as exc:pending[stem]=str(exc)
    pairs=[x for row in rows for x in (load(report/"pairs"/(row["pair"]+"__binding.json")),)]
    open_cases=[{"pair_id":load(batch/"sources.json")["batch_id"]+"_"+stem,"stem":stem,
                 "pair_verdict":"FAIL","status":"awaiting final paired evidence","reason":reason} for stem,reason in pending.items()]
    save(report/"test_matrix.json",{"scope":"actual local final-file QA paired with new Google voice receipts","cases":pairs+open_cases})
    total=sum(len(r["checks"]) for r in rows); passed=sum(sum(r["checks"].values()) for r in rows)
    failed={r["stem"]:[name for name,done in r["checks"].items() if not done] for r in rows if not all(r["checks"].values())}
    good=len(rows)-len(failed)
    status="PASS" if good==len(catalog) and not pending and total==passed else ("BLOCKED" if opt.final else "IN_PROGRESS")
    zipinfo=finished_zip(rows,"dip2_Luna_Reels_14_MP4.zip") if status=="PASS" and opt.final else None
    interim_id=hashlib.sha256("".join(r["sha256"] for r in rows).encode()).hexdigest()[:8]
    first_pack=finished_zip(rows,f"dip2_Luna_Reels_first_9_{interim_id}.zip") if good==9 and len(rows)==9 else None
    quota=report/"logs/quota-window.json"
    pending_voices=[s for s in catalog if not list((work(s)/"evidence/api").glob("*/response.json"))]
    retry_at=load(quota)["resume_local"] if quota.is_file() and pending_voices else None
    window_open=bool(retry_at and datetime.datetime.now(datetime.timezone.utc)>=datetime.datetime.fromisoformat(retry_at))
    summary={"project":"SJ88-Ai-Agent-Auto-Cute","writer":"gpt-6-luna","user_approved_alias_change":True,"status":status,
       "inputs":len(catalog),"reels_passed":good,"checks_total":total,"checks_passed":passed,"failed":failed,"pending":pending,
       "critical_errors":len(failed)+len(pending),"pair_completeness_percent":100*sum(len(p["screenshots"])==5 for p in pairs)/len(catalog),
       "pair_consistency_percent":100*sum(p["request_id_match"] and p["mode_text_hash_match"] for p in pairs)/len(catalog),
       "new_voices":len({r["audio_sha256"] for r in rows}),"cuts_ts_total":sum(r["shots"] for r in rows),"fx_total":sum(r["fx"] for r in rows),
       "total_cues":sum(r["cues"] for r in rows),"zip":zipinfo,"first_9_zip":first_pack,
       "voices_received":len(catalog)-len(pending_voices),"awaiting_voice":pending_voices,"provider_retry_local":retry_at,
       "scope":"CLI/chat production and real TTS. Each browser inspection button tests and plays the already-saved file.",
       "literal_web_editing_generate":"not performed; marked FAIL by the individual stock reports",
       "rows":rows}
    save(report/"summary.json",summary)
    E=html.escape
    doc=[f"# ผลผลิต Reels ผ่านแชทด้วย GPT-6-Luna","",f"**{status}** · {good}/{len(catalog)} MP4 · {passed}/{total} ข้อ · เทกพากย์ใหม่ที่ตรวจแล้ว {summary['new_voices']} เทก","",
         "ผู้ใช้ยืนยัน GPT-6-Luna หลัง Codex ปฏิเสธ GPT 6.1 Luna สำหรับบัญชีนี้ เอเจนต์ Luna ดูเฟรมจริง เขียนบทไทยและภาษาอังกฤษตามคลิป Google Gemini 3.8 Flash TTS สร้างเสียงจากบทจริง คู่ UI/API ในตารางเป็นการกดตรวจและเล่นไฟล์ที่ตัดผ่านแชท บริการตรวจฟังที่ 127.0.0.1 เฉพาะระหว่างการทดสอบ ส่วนช่อง Generate ของเว็บตัดต่อในรายงานสกิลเดิมมีสถานะ FAIL เพราะงานนี้เริ่มจากแชท","",
         "[ผลรวม JSON](summary.json) · [ทุกคู่ UI/API](test_matrix.json) · [ผลเรียกรุ่นที่ร้องขอ](logs/model-check.json) · [ภาพฟุตเทจต้นฉบับชุดแรก](sources/sources-01.jpg)",""]
    if zipinfo: doc.extend([f"[ดาวน์โหลด ZIP รวม MP4 ทั้ง 14 ไฟล์]({rel(Path(zipinfo['path']),report)}) · [ตรวจ ZIP เทียบกับไฟล์ต้นฉบับ คลังและภาพหลักฐาน](logs/archive-audit-14.json)",""])
    if first_pack: doc.extend([f"[ดาวน์โหลด MP4 ทั้ง 9 คลิปที่ตรวจเสร็จก่อน]({rel(Path(first_pack['path']),report)})",""])
    if window_open:doc.extend([f"รับเสียงใหม่แล้ว {len(catalog)-len(pending_voices)}/{len(catalog)} เทก เปิดคิวพากย์ต่อหลังโควตาคืนแล้ว [บันทึกคิว](logs/quota-resume.log)",""])
    elif retry_at:doc.extend([f"รับเสียงใหม่แล้ว {len(catalog)-len(pending_voices)}/{len(catalog)} เทก ผู้ให้บริการแจ้งโควตาสำหรับเสียงที่เหลือ รอบถัดไป {retry_at[:19].replace('T',' ')} น. เวลาไทย [เวลาและผลตอบกลับ](logs/quota-window.json)",""])
    cards=[]
    for idx,r in enumerate(rows,1):
        doc.append(f"{idx}. [{r['stem']} — MP4]({r['video']}) · คลัง {r['archive']} · {r['duration']:.1f} วินาที · {r['shots']} ช็อต · {r['fx']} FX · {r['cues']} ซับ · {r['lufs']} LUFS · ASR ตรง {r['aligned_cues']} ช่วง คลาดสูงสุด {r['sync_max']:.3f} วินาที · [ภาพตรวจ]({r['visual']}) · [ภาพและ API](pairs/{r['pair']}__binding.json) · [ผล ASR]({r['verify']})")
        comment="".join("<p>"+E(str(w))+"</p>" for w in r["verify_warnings"])
        photo_links=" · ".join(f'<a href="{i["file"]}">{k}</a>' for k,i in enumerate(r["screenshots"],1))
        cards.append(f'<article><div><h2>{idx}. {E(" ".join(r["cover"]))}</h2><p>{E(r["stem"])} · คลัง {r["archive"]}</p><a href="{r["video"]}">เปิด MP4</a> · <a href="{r["visual"]}">ภาพตรวจ</a><p>{r["duration"]:.1f} วินาที · {r["shots"]} ช็อต · {r["fx"]} เอฟเฟกต์ · {r["cue_count"]} ซับ · {r["lufs"]} LUFS</p><details><summary>บทและหลักฐาน</summary><p>{E(r["script"])}</p><p>{E(r["notes"])}</p><p>เทียบเฟรมกับต้นฉบับด้วย SIFT ได้ {r["matched_zoom_samples"]} จุดวัด ซูม {r["scale_min"]}–{r["scale_max"]} เท่า</p><p>{photo_links} · <a href="api/{r["pair"]}/request.json">คำขอเสียง</a> · <a href="api/{r["pair"]}/response.json">ใบรับเสียง</a> · <a href="api/{r["pair"]}/browser-exchange.json">UI/API เครื่องเล่น</a> · <a href="{r["verify"]}">ผล ASR</a></p><p class="hash">MP4 {r["sha256"]}</p>{comment}</details></div><video controls playsinline preload="none" poster="{r["thumbnail"]}" src="{r["video"]}"></video></article>')
    history=[(r["stem"],fail) for r in rows for fail in r["failures_before_final"]]
    doc.extend(["","## การตรวจและแก้ก่อนส่ง","",
        "เทียบแฮชต้นฉบับ เสียง และ MP4 กับคลังก่อนหน้า วัดซูมโดยจับลักษณะจุดภาพระหว่างต้นฉบับและไฟล์ส่งมอบ ตรวจคำบรรยายกับเสียงด้วย Whisper และเปิดภาพซับ ปกและเอฟเฟกต์จาก Reel จริง การถอดเสียงอัตโนมัติยังต้องใช้คนฟังหากต้องยืนยันการออกเสียงชื่อสินค้า",
        "",f"มี {len(history)} ผลตรวจที่เคยล้มแล้วตรวจใหม่ ดูหลักฐานรุ่นก่อนแก้และใบรับการใช้เสียงเดิมใน logs กับ work ของคลิป",""])
    for name,f in history:doc.append(f"- {name} {' / '.join(f['reasons'])} [บันทึกก่อนแก้]({f['log']})")
    doc.extend(["","บันทึกที่เก็บไว้ระหว่างทำงาน","",
       "- คลิปบีบชีสรอบแรกใช้ปกใหญ่ทับถ้วย จึงจัดช็อตเปิดให้เห็นสายชีส ลดขนาดและเวลาแสดงปก แล้วเรนเดอร์ด้วยเทกเดิม [ก่อนแก้](../../../output/"+batch.name+"/takes/203532/evidence/pour-visual-revision/before.jpg)",
       "- คลิปทอดมันฝรั่งมีประกายบนซองขณะที่เสียงยังพูดถึงกระทะ จึงเลือกวลีที่เอ่ยถึงซองและผูกประกายกับภาพซอง [เฟรมที่พบ](visual/pan-4.46.jpg) · [เฟรมของวลีใหม่](visual/pan-7.63.jpg)",
       "- พจนานุกรมไทยที่ใช้เขียนบทเปลี่ยนได้ขณะทำหลายคลิป จึงเก็บบทที่ส่งเสียงจริงพร้อมพจนานุกรมเฉพาะต้นฉบับ และตรวจการแบ่งวลีอีกครั้งก่อนส่งข้อความให้ Google",
       "- โปรแกรมตรวจเสียงเคยแบ่งคำต่างจากตัวเรนเดอร์จนจับคำว่าฟรายส์ซ้ำผิดตำแหน่ง แก้ให้ใช้พจนานุกรมเดียวกันแล้วยืนยันกับเสียงที่บันทึกจริง ค่าเกณฑ์ sync คงไว้ที่ 0.50 วินาที",
       "- เมื่อ FFmpeg เปิด encoder JPEG สำหรับภาพปกพร้อมกันหลายงานแล้วผิดพลาด ให้ภาพพรีวิวใช้ encoder thread เดียว และจัดคิว GPU สำหรับงานพากย์และตรวจ ASR",
       "- เสียงคลิปคนชิม 103350 เคยมี true peak +0.3 dBFS จึงใช้เทกเดิม ปรับมาสเตอร์เสียงเป็น Broadcast และลดเอฟเฟกต์เสียง [ระดับก่อนแก้](../../../output/"+batch.name+"/takes/103350/evidence/audio-peak-revision/before.json)",
       "- ในคลิปคนชิม 103350 ประกายเดิมปรากฏบนเสื้อขาว จึงย้ายมาช่วงผู้ชิมยกซองขึ้นให้เห็นและวางประกายบนภาพซอสที่หน้าซอง [เทียบเฟรมตำแหน่งจริง](visual/presenter-sparkle-placement.jpg)",
       "- ในคลิป 102953 เทียบประกายสามเฟรมกับตำแหน่งปลายเฟรนช์ฟรายส์ เลื่อนประกายจากขอบถาดลงไปที่ชีสและให้จบก่อนตัดเปลี่ยนมุมกล้อง [ภาพก่อนแก้](visual/last-dip-sparkle-before.jpg)",
       "- สำหรับห้าคลิปที่รอโควตา เลือกช็อตจากตำแหน่งในไฟล์ต้นฉบับ เปิดด้วยภาพอาหารและตรวจเฟรมกลางช็อต นำผลไปใช้กับไทม์ไลน์จริง [บทและภาพที่เตรียม](logs/checked-pending-voices.json) · [เวลาที่ผู้ให้บริการแจ้ง](logs/quota-window.json)",
       "- คลิป 205952 ได้เทกเสียง 20.63 วินาทีแล้ว แต่ GPU ขัดข้องช่วง Whisper จับเวลา จึงอ่าน WAV เทกเดิมและเรนเดอร์ซ้ำจนตรวจผ่าน [ความผิดพลาดครั้งแรก](logs/VID_20261130_205952/new-1796198661392003200.log) · [ประวัติคิวและการคืนโควตา](logs/quota-resume.log)",
       "- โค้ดแก้การแบ่งคำไทยขณะตรวจเสียง การอ่านโมเดล Whisper ที่ติดตั้งแล้ว และการสร้างรูปปกผ่านการทดสอบจากชุดไฟล์เดียวกับที่ commit [ผลทดสอบ](logs/exact-index-test.log) · [commit และ SHA บนรีโมต](logs/git-delivery.json)",
       "- รายละเอียดคำสั่ง การพยายามติดต่อบริการ และเหตุที่ต้องตรวจซ้ำอยู่ในหลักฐานของแต่ละคลิป [ผลทดสอบเครื่องมือ](logs/workflow-test.log)"])
    if failed or pending:doc.append("\n"+json.dumps({"failed":failed,"pending":pending},ensure_ascii=False))
    (report/"report.md").write_text("\n".join(doc)+"\n",encoding="utf8")
    intro=(f'<h1>Reels ชีสดิป · GPT-6-Luna</h1><p>{status} · พร้อม {good}/{len(catalog)} คลิป · {passed}/{total} ข้อตรวจสอบ</p>')
    ziplink=f'<p><a href="{rel(Path(zipinfo["path"]),report)}">เปิด ZIP รวม MP4 ทั้ง 14 ไฟล์</a> · <a href="logs/archive-audit-14.json">ผลตรวจไฟล์ภายใน ZIP</a></p>' if zipinfo else ""
    if first_pack:ziplink+=f'<p><a href="{rel(Path(first_pack["path"]),report)}">ดาวน์โหลด 9 คลิปที่พร้อมแล้ว</a></p>'
    if window_open:ziplink+=f'<p>ได้เสียง AI ใหม่แล้ว {len(catalog)-len(pending_voices)}/{len(catalog)} เทก คิวพากย์กลับมาทำงานแล้ว <a href="logs/quota-resume.log">ดูบันทึกคิว</a></p>'
    elif retry_at:ziplink+=f'<p>ได้เสียง AI ใหม่แล้ว {len(catalog)-len(pending_voices)}/{len(catalog)} เทก เหลือ {len(pending_voices)} เทกที่รอโควตา Google เปิดอีกรอบราว {retry_at[11:16]} น. เวลาไทย <a href="logs/quota-window.json">ดูเวลาจากบริการ</a></p>'
    css="body{max-width:1150px;margin:auto;padding:24px;background:#fbf9f4;color:#30261d;font:17px/1.6 'Leelawadee UI',Tahoma,sans-serif}a{color:#66460e}h1,h2{line-height:1.35}h2{font-size:21px}article{border-top:1px solid #d9cebd;display:grid;grid-template-columns:minmax(0,1fr) 190px;gap:20px;padding:16px 0}video{width:190px;max-height:310px;background:#171818}.hash{overflow-wrap:anywhere;font:12px monospace}@media(max-width:630px){article{display:block}video{width:100%;margin-top:12px}body{padding:14px}}"
    scope='<p>สร้างผ่านแชทจาก input/nntv/dip2 โดยใช้เทก Google TTS ใหม่ หลักฐาน UI/API มาจากการตรวจและเล่น MP4 ที่เก็บแล้ว อัตราคลาดเคลื่อนอ้างอิงเฉพาะวลีที่ Whisper จับคู่ได้</p>'
    (report/"report.html").write_text('<!doctype html><html lang="th"><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><title>Reels ชีสดิป · GPT-6-Luna</title><style>'+css+"</style><main>"+intro+ziplink+scope+'<p><a href="report.md">รายงานละเอียด</a> · <a href="summary.json">ผลรวม</a> · <a href="test_matrix.json">คู่หลักฐาน</a></p>'+"".join(cards)+"</main></html>",encoding="utf8")
    print(status,good,"/",len(catalog),passed,"/",total,"pending",list(pending),"failed",failed,flush=True)
    if opt.final and status!="PASS":return 1
    return 0
if __name__=="__main__": raise SystemExit(main())
