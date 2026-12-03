"""Stage only this run's source changes, and test the staged tree in a temporary directory."""
from pathlib import Path
import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
report = Path(__file__).resolve().parent
root = report.parents[2]
paths = [".agents/skills/sj88-auto-cute/scripts/tts_only_asr.py", ".agents/skills/sj88-auto-cute/scripts/tts_only_verify.py", "src/sj88_autocute/cover/cover_ass.py"]
def git(*args, data=None):
    return subprocess.check_output(["git", *args], cwd=root, input=data)
if git("diff","--cached","--name-only").strip():
    raise ValueError("Git index already contains changes")
diff=git("diff","--no-ext-diff","--no-color","--",paths[1])
parts=re.split(rb"(?m)(?=^@@ )",diff)
selected=[h for h in parts[1:] if b"install_tokenizer" in h]
if len(selected)!=2 or any(b"end_card" in h for h in selected):
    raise ValueError("Verifier hunks changed")
git("apply","--cached","--whitespace=nowarn","-",data=parts[0]+b"".join(selected))
git("add","--",paths[0],paths[2])
stored=git("diff","--cached","--name-only").decode().splitlines()
if sorted(stored)!=sorted(paths):raise ValueError(stored)
git("diff","--cached","--check")
evidence=report/"logs"
patch=git("diff","--cached","--binary");(evidence/"tested-source.patch").write_bytes(patch)
version=git("rev-parse","HEAD").decode().strip()
with tempfile.TemporaryDirectory(prefix="sj88_dip2_index_") as tmp:
    git("checkout-index","--all","--prefix="+Path(tmp).as_posix()+"/")
    checks=["tests/test_tts_only_workflow.py","tests/test_chat_reels_skill.py","tests/test_product_fx.py","tests/test_file_size_budget.py"]
    with (evidence/"exact-index-test.log").open("wb") as log:
        run=subprocess.run([sys.executable,"-m","pytest","-q",*checks],cwd=tmp,stdout=log,stderr=subprocess.STDOUT,
            env={**os.environ,"PYTHONPATH":str(Path(tmp)/"src"),"PYTHONUTF8":"1","OMP_NUM_THREADS":"2"})
(evidence/"tested-index.json").write_text(json.dumps({"old_head":version,"files":stored,"diff_sha256":hashlib.sha256(patch).hexdigest(),"tests":checks,"exit":run.returncode},indent=2),encoding="utf8")
print((evidence/"exact-index-test.log").read_text(encoding="utf8",errors="replace")[-850:],flush=True)
raise SystemExit(run.returncode)
