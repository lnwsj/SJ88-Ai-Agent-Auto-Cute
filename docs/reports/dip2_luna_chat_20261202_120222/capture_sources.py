from pathlib import Path
import json, os, sys
from PIL import Image, ImageDraw, ImageFont

dest = Path(__file__).resolve().parent
batch=Path(sys.argv[1]).resolve()
assets=dest/"sources"
assets.mkdir(exist_ok=True)
inventory=json.loads((batch/"sources.json").read_text(encoding="utf8"))
font=ImageFont.truetype("arialbd.ttf",20)
names=list(inventory["clips"])
for first in range(0,len(names),4):
    subset=names[first:first+4]
    # Four frames from each source retain their burned timestamp from the 8-frame source sheet.
    canvas=Image.new("RGB",(760,len(subset)*350),"#f5f4ef")
    dr=ImageDraw.Draw(canvas)
    for row,stem in enumerate(subset):
        source=Image.open(batch/"frames"/stem/"sheet_1.jpg")
        dr.text((5,row*350+2),f"{stem}   {inventory['clips'][stem]['duration']:.2f} s",font=font,fill="#121717")
        for col,idx in enumerate((0,2,4,7)):
            x=idx%4*291; y=idx//4*513
            frame=source.crop((x,y,x+285,y+507))
            frame.thumbnail((186,320),Image.Resampling.LANCZOS)
            canvas.paste(frame,(col*190,row*350+28))
    canvas.save(assets/f"sources-{first+1:02d}.jpg",quality=92)
print("Real contact sheets prepared for", len(names),"sources")
