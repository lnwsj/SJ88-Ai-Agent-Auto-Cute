"""Apply the verified example from the chat invocation to one fresh TTS request, then check timing."""
from pathlib import Path
import json
import sys
from exercise import logs, batch, run, python, skill

stem="cheese-dip"
if not (batch/"evidence/scripts"/(stem+".json")).is_file():
    sys.exit("Complete the offline preview before making a fresh TTS request.")
flags=["--batch",batch,"--stem",stem]
run("new",[python,skill/"voice_take.py",*flags,"--mode","new"],secrets=True)
retimed=run("retime",[python,skill/"chat_batch.py","retime",*flags])
if "RETIMED " in retimed:run("reuse",[python,skill/"voice_take.py",*flags,"--mode","reuse"])
run("verify",[python,skill/"delivery.py","verify",*flags])
