"""Preserve two prior visual receipts, then change only cover size or product sparkle timing."""
from produce import load,save,work,report
import shutil
changes={
"VID_20261130_203532":"Put the compact cover above the bowl; keep the liquid stream visible.",
"VID_20261130_203814":"Sparkle on the bag illustration when the spoken cue names cheese dip at 7.38s."
}
for stem,note in changes.items():
    job=work(stem)
    evidence=job/"evidence"/"overlay-final"
    if (evidence/"reason.json").exists():
        continue
    evidence.mkdir(parents=True,exist_ok=True)
    source=load(job/"content.json")
    save(evidence/"before.json",source)
    save(evidence/"manifest-before.json",load(job/stem/"manifest.json"))
    shutil.copyfile(report/"visual"/(stem+".jpg"),evidence/"before.jpg")
    clip=source["clips"][stem]
    if stem.endswith("203532"):
        flags=clip["args"]
        flags[flags.index("--cover-position")+1]="top"
        flags[flags.index("--cover-scale")+1]="0.50"
        flags[flags.index("--cover-duration")+1]="1.65"
    else:
        event=next(c for c in clip["fx"] if c["kind"]=="sparkle")
        event.update(at="ชีส ซองชีสดิป",box=[.40,.43,.77,.62],count=3,size=.72)
    save(job/"content.json",source)
    save(evidence/"reason.json",{"reason":note,"voice_changes":0})
