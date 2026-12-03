"""Run one GPU job at a time as the three Luna writers finish their independent drafts."""
import json
import os
from pathlib import Path
import subprocess
import sys
import time
from filelock import FileLock, Timeout
from produce import batch, report, root, load, save, work, ready_group

def render_available(first):
    cases=list(load(batch/"sources.json")["clips"])
    state=report/"logs"/"queue.json"
    previous=load(state) if state.is_file() else {}
    while True:
        changed=False
        for stem in cases:
            if stem in previous: continue
            job=work(stem)
            verified=job/"evidence/verify"/stem/"latest.json"
            if verified.is_file() and load(verified).get("verified"):
                previous[stem]="verified";save(state,previous);changed=True;continue
            if stem==first:
                lockfile=report/"logs"/stem/"production.lock"
                if lockfile.exists():
                    try:
                        with FileLock(str(lockfile), timeout=0): pass
                    except Timeout:
                        time.sleep(4)
                        break
                    previous[stem]="needs-review";save(state,previous);changed=True;continue
            author=ready_group(stem)
            checked=author/"evidence"/("check-"+stem+".log")
            preview=author/"evidence/scripts"/(stem+".json")
            if not (checked.is_file() and preview.is_file()): continue
            if "hard problems=0 " not in checked.read_text(encoding="utf8",errors="replace"): continue
            try:
                ok=load(preview)
                if not ok["fits_window"] or ok["phrases"]!=load(author/"content.json")["clips"][stem].get("phrases"): continue
            except (OSError, KeyError, ValueError):
                continue
            print(stem, "checking and rendering",flush=True)
            result=subprocess.run([sys.executable,str(report/"produce.py"),"render",stem],cwd=root,
                 env={**os.environ,"PYTHONUTF8":"1"})
            previous[stem]="verified" if result.returncode==0 else "needs-review"
            save(state,previous);changed=True
            # If every provider approach was rejected, let the operator inspect the error first.
            path=job/"evidence/api"
            response_files=list(path.glob("*/attempts/*/response.json"))
            if len(response_files)>=7 and not list(path.glob("*/response.json")):
                print(stem,"all current TTS attempts failed, holding new calls for inspection",flush=True)
                return 2
            break
        if len(previous)==len(cases): return 0
        if not changed:time.sleep(5)
if __name__=="__main__":
    raise SystemExit(render_available(sys.argv[1]))
