"""Coordinate approved local Luna drafts and the project's real render/QA commands."""
import argparse
import contextlib
import hashlib
import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path
from filelock import FileLock, Timeout

report = Path(__file__).resolve().parent
root = report.parents[2]
batch = root / "output" / report.name
tools = root / ".agents/skills/sj88-chat-reels/scripts"
sys.path.insert(0, str(tools))
from chat_batch import save, load, sha, script_of
from voice_take import spoken
from delivery import copy_checked

def work(stem):
    return batch/"takes"/stem[-6:]

def ready_group(stem):
    for group in sorted((batch/"writing").iterdir()):
        if (group/"sources.json").is_file() and stem in load(group/"sources.json")["clips"]:
            return group
    raise ValueError(stem)

@contextlib.contextmanager
def gpu_slot(required):
    if not required:
        yield
        return
    folder=report/"logs"/"gpu"
    folder.mkdir(parents=True,exist_ok=True)
    while True:
        for index in range(1):
            lock=FileLock(str(folder/f"worker-{index}.lock"))
            try:
                lock.acquire(timeout=0)
            except Timeout:
                continue
            try:
                yield
            finally:
                lock.release()
            return
        time.sleep(3)

def invoke(stem, stage, script, *flags):
    logs=report/"logs"/stem
    logs.mkdir(parents=True,exist_ok=True)
    p=logs/(stage+"-"+str(time.time_ns())+".log")
    location=(report if script=="timed_take.py" else tools)/script
    command=[sys.executable, str(location), *map(str,flags)]
    print(f"{stem} {stage} -> {p.name}",flush=True)
    env={**os.environ,"PYTHONUTF8":"1","OMP_NUM_THREADS":"2","OPENBLAS_NUM_THREADS":"1","MKL_NUM_THREADS":"2","RAYON_NUM_THREADS":"2"}
    with gpu_slot(stage in {"new","reuse","visual-reuse","visual-correction","verify"}), p.open("wb") as out:
        rc=subprocess.run(command,cwd=root,env=env,stdout=out,stderr=subprocess.STDOUT).returncode
    # The stock driver redacts keys to a short suffix. The task receipt retains only the slot number.
    import re
    raw=p.read_bytes()
    redacted=re.sub(rb"\*{3}[A-Za-z0-9_-]{4,6}",b"[masked]",raw)
    if raw != redacted: p.write_bytes(redacted)
    if rc:
        raise RuntimeError(f"{stage} exited {rc}. Read {p}")
    return p

def prepare(stem):
    job=work(stem)
    if (job/"content.json").is_file(): return
    group=ready_group(stem)
    src=load(batch/"sources.json")
    original=src["clips"][stem]
    data=load(group/"content.json")
    clip=data["clips"][stem]
    if not original["source_sha256"]==clip["source_sha256"]==sha(original["input"]):
        raise ValueError("Source identity mismatch")
    preview=group/"evidence/scripts"/(stem+".json")
    last_check=group/"evidence"/("check-"+stem+".log")
    if not preview.exists() or not last_check.exists() or "hard problems=0 " not in last_check.read_text(encoding="utf8",errors="replace"):
        raise ValueError("Wait for the Luna script and whole-clip checks before preparing")
    delivered=load(preview)
    if not delivered["fits_window"] or delivered["phrases"]!=clip["phrases"]:
        raise ValueError("Preview no longer matches the complete clip")
    merged={k:v for k,v in data.items() if k!="clips"}
    merged["clips"]={stem:clip}
    job.mkdir(parents=True,exist_ok=True)
    save(job/"sources.json",{**src,"clips":{stem:original}})
    save(job/"content.json",merged)
    save(job/"authored.json",{"writer":"gpt-6-luna","group":group.name,"source_sha256":original["source_sha256"],
        "draft_text_sha256":hashlib.sha256(spoken(merged,stem).encode()).hexdigest(),"preview_chars":delivered["chars"],
        "approved_model":"gpt-6-luna","requested":"fresh TTS plus cuts, zoom and product effects"})
    invoke(stem,"checked-draft","chat_batch.py","script","--batch",job,"--stem",stem)

def render(stem):
    prepare(stem)
    job=work(stem)
    manifest=job/stem/"manifest.json"
    receipts=job/"evidence/api"/(load(job/"sources.json")["batch_id"]+"_"+stem)
    if not manifest.exists():
        mode="reuse" if (receipts/"response.json").exists() else "new"
        invoke(stem,mode,"timed_take.py","--batch",job,"--stem",stem,"--mode",mode)
    if not (job/"retimed.json").exists():
        before=sha(job/"content.json")
        invoke(stem,"retime","chat_batch.py","retime","--batch",job,"--stem",stem)
        authored=load(job/"content.json")["clips"][stem]["callouts"]
        wanted=[(c["text"],c["start"],c["end"]) for c in authored]
        manifests=load(manifest)["outputs"]
        already_burned=all([(c["text"],c["start"],c["end"]) for c in v["visual_callouts"]]==wanted for v in manifests)
        save(job/"retimed.json",{"needs_visual_render":before!=sha(job/"content.json") and not already_burned,
             "three_variants_match_actual_srt":already_burned})
    if load(job/"retimed.json")["needs_visual_render"]:
        invoke(stem,"visual-reuse","voice_take.py","--batch",job,"--stem",stem,"--mode","reuse")
        save(job/"retimed.json",{"needs_visual_render":False})
    invoke(stem,"verify","delivery.py","verify","--batch",job,"--stem",stem)
    latest=load(job/"evidence/verify"/stem/"latest.json")
    print(stem,"READY FOR VISUAL REVIEW",latest["files"]["reels"],flush=True)

def publish(stem,reviewed):
    job=work(stem)
    invoke(stem,"save","delivery.py","save","--batch",job,"--stem",stem,"--reviewed-sha",reviewed)
    saved=load(job/"evidence/saved"/(stem+".json"))
    target=batch/"Reels"/Path(saved["canonical"]).name
    target.parent.mkdir(exist_ok=True)
    if target.exists():
        if sha(target)!=reviewed: raise ValueError("A different Reel exists in this batch.")
    else:
        dest=target.with_suffix(".partial")
        copy_checked(Path(saved["canonical"]),dest,reviewed)
        dest.rename(target)
    pair=report/"clips"/stem
    if not (pair/"summary.json").exists():
        invoke(stem,"report","report.py","--batch",job,"--out",pair)
    print(stem,"PUBLISHED",target,flush=True)

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("action",choices=["prepare","render","publish","verify","visual"])
    parser.add_argument("stem");parser.add_argument("--sha")
    opt=parser.parse_args()
    logbase=report/"logs"/opt.stem
    logbase.mkdir(parents=True,exist_ok=True)
    with FileLock(str(logbase/"production.lock"),timeout=1):
        if opt.action=="prepare": prepare(opt.stem)
        if opt.action=="render": render(opt.stem)
        if opt.action=="verify":
            invoke(opt.stem,"verify","delivery.py","verify","--batch",work(opt.stem),"--stem",opt.stem)
        if opt.action=="visual":
            invoke(opt.stem,"visual-correction","voice_take.py","--batch",work(opt.stem),"--stem",opt.stem,"--mode","reuse")
        if opt.action=="publish":
            if not opt.sha: raise ValueError("--sha must identify the visually reviewed, verified video")
            publish(opt.stem,opt.sha)

if __name__=="__main__":
    main()
