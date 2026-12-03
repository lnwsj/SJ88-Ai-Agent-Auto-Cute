"""Compact read-only progress without displaying secrets."""
from pathlib import Path
from produce import report,batch,load,work
for stem in load(batch/"sources.json")["clips"]:
    group=next(g for g in (batch/"writing").iterdir() if stem in load(g/"sources.json")["clips"])
    job=work(stem)
    cs=group/"evidence"/("check-"+stem+".log")
    status="writing"
    if cs.is_file() and 'hard problems=0 ' in cs.read_text(encoding='utf8',errors='ignore'):status="script OK"
    if (job/"authored.json").is_file():status="new take"
    journal=job/stem/".cache"/stem/"tts_take.json"
    cached=load(journal) if journal.is_file() else {}
    if cached: status="voiced"
    if (job/"retimed.json").exists():status="retime"
    vf=job/"evidence/verify"/stem/"latest.json"
    if vf.is_file():status="verified" if load(vf).get("verified") else "verifying"
    if (job/"evidence/saved"/(stem+".json")).exists():status="SAVED"
    logs=sorted((report/"logs"/stem).glob("*.log"),key=lambda p:p.stat().st_mtime)
    p=next(iter(job.glob("evidence/api/*/response.json")),None)
    http=load(p).get("http") if p else "-"
    print(stem[-6:],group.name,status,"slot",cached.get("receipt",{}).get("api_key_slot","-"),"HTTP",http,
          logs[-1].name.split("-")[0] if logs else "")
