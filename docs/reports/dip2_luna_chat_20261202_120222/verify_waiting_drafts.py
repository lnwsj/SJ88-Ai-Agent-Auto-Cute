import hashlib
import subprocess
import sys
from produce import batch, load, ready_group, report, save, tools, work
from voice_take import spoken
records={}
for stem in load(batch/"sources.json")["clips"]:
    if stem[-6:] not in ("204423","205952","210041","102842","102953"):continue
    job=work(stem);data=load(job/"content.json");clip=data["clips"][stem];authored=load(job/"authored.json")
    expected=hashlib.sha256(spoken(data,stem).encode()).hexdigest()
    assert authored["draft_text_sha256"]==expected and authored["source_sha256"]==clip["source_sha256"]
    same_group=clip["phrases"]==load(ready_group(stem)/"content.json")["clips"][stem]["phrases"]
    assert same_group or (stem.endswith("204423") and authored.get("approved_snapshot")=="Luna corrected directly in take before any HTTP request")
    assert not list((job/"evidence/api").glob("*/response.json"))
    assert all(load(q)["text_sha256"]==expected for q in (job/"evidence/api").glob("*/attempts/*/request.json"))
    log=report/"logs"/stem/"authored-final-check.log"
    with log.open("w",encoding="utf8") as f:
        for cmd in ("script","check"):
            subprocess.run([sys.executable,str(tools/"chat_batch.py"),cmd,"--batch",str(job),"--stem",stem],stdout=f,stderr=subprocess.STDOUT,check=True)
    assert "hard problems=0" in log.read_text("utf8")
    records[stem]={"source_sha256":authored["source_sha256"],"script_sha256":expected,"board":str(report/"storyboards"/(stem+".jpg")),"cues":len(clip["phrases"]),"author_note":authored.get("approved_snapshot") or "Luna group draft"}
    print(stem, len(clip["phrases"]), expected[:12])
save(report/"logs"/"checked-pending-voices.json",records)
