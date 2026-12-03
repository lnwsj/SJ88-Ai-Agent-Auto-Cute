"""Capture and bind evidence as each approved final MP4 arrives."""
import os
import sys
import subprocess
import time
from pathlib import Path
from produce import batch, report, root, load, save, work, sha

def invoke(script, *arguments):
    return subprocess.run([sys.executable,str(report/script),*arguments],cwd=root,
        env={**os.environ,"OPENBLAS_NUM_THREADS":"1","OMP_NUM_THREADS":"2","PYTHONUTF8":"1"}).returncode

def collect():
    names=list(load(batch/"sources.json")["clips"])
    seen={}
    while len(seen)<len(names):
        changed=False
        for stem in names:
            job=work(stem)
            record=job/"evidence/saved"/(stem+".json")
            playback=report/"clips"/stem/"summary.json"
            if not record.is_file() or not playback.is_file():continue
            h=load(record)["reels_sha256"]
            if seen.get(stem)==h:continue
            local=load(playback)
            if local["media_evidence"]!="PASS":continue
            qfile=report/"zoom"/(stem+".json")
            if not qfile.is_file() or load(qfile)["reel_sha256"]!=h:
                if invoke("measure_zoom.py",stem):return 1
            pair=load(job/"sources.json")["batch_id"]+"_"+stem
            binding=report/"pairs"/(pair+"__binding.json")
            http=report/"api"/pair/"local-http.json"
            if (not binding.is_file() or load(binding)["pair_verdict"]!="PASS" or not http.is_file()
                    or load(http)["response"]["reel_sha256"]!=h):
                if invoke("paired_delivery.py",stem):return 1
            seen[stem]=h;changed=True
            print("evidence",len(seen),"/",len(names),stem,flush=True)
        if changed:
            if invoke("assemble.py"):return 1
        if len(seen)<len(names):time.sleep(12)
    return invoke("assemble.py","--final")
if __name__=="__main__":raise SystemExit(collect())
