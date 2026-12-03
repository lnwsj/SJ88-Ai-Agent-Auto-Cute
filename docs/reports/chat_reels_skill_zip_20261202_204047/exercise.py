"""Run Codex in the extracted workspace. Each stage records only sanitized process evidence."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import time

report = Path(__file__).resolve().parent
repo = report.parents[2]
kit = Path(os.environ.get("SJ88_EVIDENCE_TRIAL_ROOT") or (report / "logs/extracted-root.txt").read_text(encoding="utf-8-sig").strip())
python = kit / ".venv/Scripts/python.exe"
batch = kit / "output/demo"
skill = kit / ".agents/skills/sj88-chat-reels/scripts"
logs = report / "logs"
env = {**os.environ, "PYTHONUTF8":"1", "OMP_NUM_THREADS":"2", "OPENBLAS_NUM_THREADS":"1",
       "MKL_NUM_THREADS":"2", "RAYON_NUM_THREADS":"2", "HF_HUB_OFFLINE":"1",
       "HF_HOME":str(kit/"isolated-hf-cache"), "PYTHONNOUSERSITE":"1"}
env.pop("PYTHONPATH",None)
for key in ("GOOGLE_TTS_API_KEYS","GOOGLE_API_KEY","GEMINI_API_KEYS","GEMINI_API_KEY","VOICE8_VIP_TTS_API_KEY"):
    env.pop(key,None)

def run(name, argv, *, prompt=None, secrets=False):
    actual={**env}
    values=[]
    if secrets:
        rows=(repo/".env").read_text(encoding="utf-8-sig").splitlines()
        value=next(s.split("=",1)[1].strip().strip("'\"") for s in rows if s.startswith("GOOGLE_TTS_API_KEYS="))
        values=value.split(",")
        if not values or not value:raise ValueError("TTS configuration is empty")
        actual["GOOGLE_TTS_API_KEYS"]=value
    p=logs / (name+"-"+str(time.time_ns())+".log")
    with p.open("w",encoding="utf8") as log, subprocess.Popen(list(map(str,argv)),cwd=kit,env=actual,
        stdin=subprocess.PIPE if prompt else subprocess.DEVNULL,stdout=subprocess.PIPE,stderr=subprocess.STDOUT) as child:
        if prompt:
            child.stdin.write(prompt.encode("utf8"));child.stdin.close()
        for raw in child.stdout:
            line=raw.decode("utf8",errors="replace")
            for value in values:
                if value:line=line.replace(value,"[redacted]")
            line=re.sub(r"AIza[A-Za-z0-9_-]{35}|\*{3}[A-Za-z0-9_-]{4,6}", "[redacted]", line)
            line=re.sub(r"(X-AI-Token[:=]\\?\s*)[A-Za-z0-9_-]{16,}",r"\1[redacted]",line,flags=re.I)
            log.write(line);log.flush()
        rc=child.wait()
    result={"command":[str(a) for a in argv],"cwd":str(kit),"log":p.name,"exit":rc}
    (logs/(name+".json")).write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding="utf8")
    print(name,"exit",rc,"log",p.name,flush=True)
    if rc:raise SystemExit(rc)
    return p.read_text(encoding="utf8")

def cli(tag="dev"):
    prompt=('ใช้ $sj88-chat-reels ใน workspace ที่แตกจาก ZIP นี้ ทดลองกับ example/sj88-demo/cheese-dip.mp4 '
        'เปิด .agents/skills/sj88-chat-reels/SKILL.md และคู่มือการติดตั้งที่สกิลอ้างถึง '
        'ใช้เครื่องมือรันคำสั่ง .\\.venv\\Scripts\\python.exe scripts/try_chat_reels.py --batch output/luna-preview '
        'หนึ่งครั้งจริง จากนั้นเปิดดูภาพ sheet_1.jpg ที่สร้างด้วยเครื่องมือภาพ '
        'ตอบภาษาไทยสั้น ๆ ว่าภาพแสดงอะไร ยกวลีชวนกินจากบทและจำนวนวลีหรือผลตรวจที่ได้จริง นี่คือการขอดูบทก่อน '
        'ไม่ต้องทำ TTS ไม่แก้โปรแกรม ไม่ต้องอ่าน .env และไม่ส่งข้อความให้บุคคลอื่น '
        'เป็นการทดลองในชุด ZIP ของโปรเจกต์ SJ88-Ai-Agent-Auto-Cute งานแม่ได้บันทึก AI Full Dev ตาม AGENTS ก่อนเริ่มและกำลังบันทึกผลรวมแล้ว')
    (logs/(tag+"-invocation-prompt.txt")).write_text(prompt,encoding="utf8")
    cmd=[shutil.which("codex"),"exec","--skip-git-repo-check","--ephemeral","--json","-m","gpt-6-luna",
        "-s","danger-full-access","-c",'model_reasoning_effort="low"',"-C",str(kit),
        "--output-last-message",str(logs/("luna-"+tag+"-answer.txt")),"-"]
    run("codex-"+tag,cmd,prompt=prompt)

def produce(action):
    stem="cheese-dip"
    flags=["--batch",batch,"--stem",stem]
    if action=="prepare":
        run(action,[python,kit/"scripts/try_chat_reels.py","--batch",batch]);return
    if action in ("new","reuse"):
        run(action,[python,skill/"voice_take.py",*flags,"--mode",action],secrets=action=="new");return
    if action=="retime":
        run(action,[python,skill/"chat_batch.py","retime",*flags]);return
    if action=="verify":
        run(action,[python,skill/"delivery.py","verify",*flags]);return
    if action=="save":
        checked=json.loads((batch/"evidence/verify"/stem/"latest.json").read_text(encoding="utf8"))
        run(action,[python,skill/"delivery.py","save",*flags,"--reviewed-sha",checked["files"]["reels"]]);return
    if action=="health":
        run(action,[python,"-c","import torch,transformers,cv2;from transformers import pipeline;import sys; print(sys.executable,torch.__version__,torch.cuda.is_available(),transformers.__version__,cv2.__version__)"])
    if action=="stock-report":
        run(action,[python,skill/"report.py","--batch",batch,"--out",batch/"report"])

def review_image():
    sheet=kit/"output/luna-preview/frames/cheese-dip/sheet_1.jpg"
    with sheet.open("rb") as fh:
        image_hash=hashlib.file_digest(fh,"sha256").hexdigest()
    prompt="ใช้ $sj88-chat-reels อ่านภาพชีตที่แนบในแชทนี้จากการทดลองรอบนี้ ดูภาพโดยตรงแล้วบอกสีถาดกับลายบนจานรอง และระบุเวลาที่เห็นซอสห้อยจากปลายเฟรนช์ฟรายส์ ตอบภาษาไทยสั้น ๆ ตามภาพเท่านั้น"
    args=[shutil.which("codex"),"exec","--skip-git-repo-check","--ephemeral","--json","-m","gpt-6-luna","-s","read-only",
          "-C",kit,"-i",sheet,"--output-last-message",logs/"luna-visual-answer.txt","-"]
    (logs/"visual-input.json").write_text(json.dumps({"image":str(sheet),"sha256":image_hash,"prompt":prompt},ensure_ascii=False),encoding="utf8")
    run("codex-visual",args,prompt=prompt)
if __name__=="__main__":
    a=argparse.ArgumentParser();a.add_argument("action");args=a.parse_args()
    if args.action in ("cli","final-cli","ship-cli"):cli({"cli":"dev","final-cli":"release","ship-cli":"shipping"}[args.action])
    elif args.action=="visual":review_image()
    else:produce(args.action)
