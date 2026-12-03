"""Tile real output QA and transition frames for visual inspection without re-encoding the Reel."""
from pathlib import Path
import json, math, os, sys
from PIL import Image, ImageDraw, ImageFont, ImageOps
from produce import batch, work, load, report
font=ImageFont.truetype("arialbd.ttf",17)
names=sys.argv[1:] or list(load(batch/"sources.json")["clips"])
def thumbnails(paths, dest):
    cols=2; width=720; height=440
    canvas=Image.new("RGB",(cols*width,math.ceil(len(paths)/cols)*height),"#faf9f5")
    draw=ImageDraw.Draw(canvas)
    for idx,(label,img) in enumerate(paths):
        with Image.open(img) as original: tile=ImageOps.contain(original,(width-6,height-29),method=Image.Resampling.LANCZOS)
        x=idx%cols*width;y=idx//cols*height
        canvas.paste(tile,(x+(width-tile.width)//2,y+26))
        draw.text((x+6,y+3),label,fill="black",font=font)
    canvas.save(dest,quality=92)
for name in names:
    job=work(name)
    latest=load(job/"evidence/verify"/name/"latest.json")
    result=Path(latest["attempt"])/"frames"
    manifest=load(job/name/"manifest.json")
    reels=next(o for o in manifest["outputs"] if o["platform"]=="reels")
    sheet=next((job/name).glob("*_reels_qa_sheet.jpg"),None) or next((job/name).glob("*_qa_sheet.jpg"))
    images=[("Reel QA",sheet)]
    for typ in ("moments","fx","sub_sync","censor"):
        matches=list(result.glob("*_"+typ+".jpg"))
        if matches: images.append((typ,matches[0]))
    out=report/"visual";out.mkdir(exist_ok=True)
    thumbnails(images,out/(name+".jpg"))
    print(name,latest["verified"],latest["files"]["reels"],len(reels.get("cut_segments") or []),reels["qa"]["audio"].get("integrated_lufs"),latest.get("sync_max_s"),flush=True)
