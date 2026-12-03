"""Frame-picked visual timelines for the five clips awaiting voice. This script makes no network request."""
import argparse
import io
import shutil
import subprocess
from pathlib import Path
from PIL import Image, ImageDraw
from produce import batch, load, report, save, sha, work

# Starts, lengths, zoom and horizontal framing in source time.
plans = {
    "204423": [(0.08,2.50,1.06,.45),(2.45,1.75,1.13,.46),(4.75,2.50,1.03,.50),
               (12.04,2.75,1.14,.51),(0.72,2.18,1.12,.46),(7.12,2.64,1.03,.48),(11.26,3.03,1.09,.47)],
    "205952": [(.42,2.65,1.04,.58),(2.98,2.42,1.15,.58),(7.79,2.74,1.04,.45),
               (10.71,2.87,1.11,.62),(13.45,2.43,1.06,.58),(4.62,2.22,1.11,.53),
               (15.78,2.50,1.04,.50),(18.18,2.18,1.08,.52)],
    "210041": [(.62,2.68,1.09,.60),(13.42,2.76,1.11,.63),(3.13,2.67,1.02,.46),
               (8.31,2.65,1.14,.62),(15.63,2.44,1.11,.61),(5.94,2.53,1.05,.58),
               (10.84,2.54,1.02,.48),(18.39,2.40,1.07,.53)],
    "102842": [(8.63,2.78,1.08,.63),(2.67,2.40,1.04,.61),(14.31,2.52,1.02,.46),
               (5.29,2.67,1.12,.60),(10.27,2.51,1.06,.60),(.16,2.62,1.07,.54),
               (7.37,2.30,1.11,.61),(12.50,2.91,1.03,.55)],
    "102953": [(.48,2.63,1.02,.57),(3.14,2.73,1.09,.61),(9.46,2.36,1.12,.61),
               (12.65,2.64,1.04,.57),(6.17,2.37,1.10,.60),(15.68,2.81,1.06,.56),
               (2.31,2.45,1.10,.58),(12.14,2.48,1.03,.57)]
}

def run(apply):
    catalog=load(batch/"sources.json")["clips"]
    dest=report/"storyboards";dest.mkdir(exist_ok=True)
    for item, cuts in plans.items():
        stem=next(k for k in catalog if k.endswith(item));job=work(stem);data=load(job/"content.json")
        clip=data["clips"][stem];src=Path(clip["input"])
        if sha(src)!=catalog[stem]["source_sha256"]:raise ValueError(stem)
        target=dest/(stem+".json")
        sheet=dest/(stem+".jpg")
        board={"source_sha256":catalog[stem]["source_sha256"],"video_track":[{"src":0,"start":s,"len":d,"zoom":z,"cx":x,"cy":.51} for s,d,z,x in cuts]}
        revised=target.is_file() and load(target)!=board
        if revised:
            shutil.copyfile(target,target.with_suffix(".first.json"))
            if sheet.exists():shutil.copyfile(sheet,sheet.with_suffix(".first.jpg"))
        if revised or not target.exists():
            assert all(s>=0 and s+d<=clip["duration"] for s,d,z,x in cuts)
            save(target,board)
        if revised or not sheet.exists():
            grid=Image.new("RGB",(len(cuts)*132,255),"#fff");draw=ImageDraw.Draw(grid)
            for i,(s,d,z,x) in enumerate(cuts):
                midpoint=s+d*.48
                buf=subprocess.check_output(["ffmpeg","-nostdin","-loglevel","error","-threads","2","-ss",str(midpoint),
                    "-i",str(src),"-vf","scale=-2:220","-filter_threads","1","-vframes","1","-threads:v","1",
                    "-f","image2pipe","-c:v","mjpeg","pipe:1"])
                with Image.open(io.BytesIO(buf)) as im:grid.paste(im,(i*132+(132-im.width)//2,24))
                draw.text((i*132+4,4),f"Shot {i+1}  {midpoint:.1f}s",fill="black")
            grid.save(sheet,quality=92)
        if apply:
            if any((job/"evidence/api").glob("*/response.json")):raise RuntimeError("Prior successful voice; use a visual edit instead")
            flags=clip["args"]
            if "--from-timeline" not in flags:
                save(dest/(stem+"-before.json"),data)
                flags[flags.index("--cut-mode")+1]="beat"
                flags.extend(["--from-timeline",str(target.resolve())])
                if item=="204423":
                    flags.extend(["--cover-scale","0.54","--cover-duration-mode","custom","--cover-duration","1.9"])
                save(job/"content.json",data)
        print(stem,len(cuts),sheet.name, "applied" if apply else "preview",flush=True)

if __name__=="__main__":
    parser=argparse.ArgumentParser();parser.add_argument("--apply",action="store_true");run(parser.parse_args().apply)
