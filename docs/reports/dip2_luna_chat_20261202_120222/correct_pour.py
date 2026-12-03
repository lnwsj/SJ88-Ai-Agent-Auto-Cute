"""Let the stream of sauce land in the opening and free the bowl previously covered by the full card."""
from produce import work, load, save, report, sha
from pathlib import Path
import shutil

stem="VID_20261130_203532"
job=work(stem)
data=load(job/"content.json")
clip=data["clips"][stem]
notes=job/"evidence"/"pour-visual-revision"
notes.mkdir(parents=True,exist_ok=True)
original=job/stem/"manifest.json"
if not (notes/"before.json").is_file():
    save(notes/"before.json",load(original))
    save(notes/"original-content.json",data)
    shutil.copyfile(report/"visual"/(stem+".jpg"),notes/"before.jpg")
    timeline=load(job/stem/(stem+"_timeline.json"))
    timeline["video_track"]=[{"src":0,"start":a,"len":d,"zoom":z,"cx":.51,"cy":.51} for a,d,z in
        [(.20,2.80,1.03),(5.08,2.42,1.09),(14.12,2.72,1.09),(2.18,2.56,1.04),(9.16,2.80,1.05),(12.14,2.60,1.04),(15.82,2.70,1.08)]]
    for k in ("cover","visual_callouts","branding"):timeline.pop(k,None)
    path=notes/"pour-timeline.json";save(path,timeline)
    flags=clip["args"]
    flags[flags.index("--cut-mode")+1]="beat"
    flags.extend(["--from-timeline",str(path),"--cover-position","bottom","--cover-scale","0.57","--cover-duration-mode","custom","--cover-duration","1.65"])
    save(job/"content.json",data)
    print("Saved prior visual review and new timeline. Spoken script and take preserved.")
