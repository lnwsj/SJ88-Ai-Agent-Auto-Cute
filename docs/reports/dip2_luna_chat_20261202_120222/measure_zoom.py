"""Measure source-to-saved-frame scale by matching local image features inside rendered shots."""
import argparse
import json
import math
import os
import subprocess
from pathlib import Path
import cv2
import numpy as np
from produce import work, report, load, save, sha

FPS=3
WIDTH,HEIGHT=360,640
cv2.setNumThreads(1)
sift=cv2.SIFT_create(nfeatures=820, contrastThreshold=.025)

def frames(path):
    bits=subprocess.check_output(["ffmpeg","-nostdin","-v","error","-threads","2","-i",str(path),"-an","-sn","-filter_threads","1",
        "-vf",f"fps={FPS},scale={WIDTH}:{HEIGHT},format=gray","-f","rawvideo","-pix_fmt","gray","-"])
    return np.frombuffer(bits,np.uint8).reshape(-1,HEIGHT,WIDTH)

def features(frame, output):
    mask=None
    if output:
        mask=np.full_like(frame,255)
        mask[:30,:]=0
        mask[400:515,:]=0
        mask[555:,:]=0
    pts, desc=sift.detectAndCompute(frame,mask)
    return np.float32([p.pt for p in pts]),desc

def fit(original, rendered):
    p,a=original
    q,b=rendered
    if a is None or b is None or len(a)<8 or len(b)<8:return None
    matches=cv2.BFMatcher().knnMatch(a,b,k=2)
    good=[m[0] for m in matches if len(m)==2 and m[0].distance<.72*m[1].distance]
    if len(good)<9:return None
    src=np.float32([p[m.queryIdx] for m in good])
    out=np.float32([q[m.trainIdx] for m in good])
    transform,inliers=cv2.estimateAffinePartial2D(src,out,method=cv2.RANSAC,ransacReprojThreshold=3.2)
    if transform is None or inliers is None:return None
    count=int(inliers.sum())
    scale=math.hypot(transform[0,0],transform[0,1])
    if count<8 or count/len(good)<.39 or not .83<=scale<=2.17:return None
    return {"scale":round(scale,3),"inliers":count,"match_fraction":round(count/len(good),3)}

def audit(stem):
    job=work(stem)
    src=load(job/"sources.json")["clips"][stem]["input"]
    m=load(job/stem/"manifest.json")
    reel=next(o for o in m["outputs"] if o["platform"]=="reels")
    reel_path=Path(reel["final_mp4"])
    if sha(reel_path)!=reel["final_sha256"]:raise ValueError("Reel changed")
    raw=frames(src);out=frames(reel_path)
    ref_cache={}
    spans=reel["cut_segments"]
    length=sum(s["len"] for s in spans)
    cached_base=job/stem/".cache"/stem/"cut_base.mp4"
    output_time=float(subprocess.check_output(["ffprobe","-v","error","-show_entries","format=duration","-of","csv=p=0",str(cached_base)]).decode().strip())
    offset=0.0
    samples=[]
    for index,shot in enumerate(spans):
        for part in (.21,.73):
            t=min(output_time-.09,(offset+part*shot["len"])*output_time/length)
            o=min(len(out)-1,max(0,round(t*FPS-.5)))
            a=max(0,(shot["start"]+part*shot["len"])*FPS-.5)
            outputf=features(out[o],True)
            candidates=[]
            for idx in range(max(0,int(round(a))-3),min(len(raw),int(round(a))+4)):
                if idx not in ref_cache:ref_cache[idx]=features(raw[idx],False)
                model=fit(ref_cache[idx],outputf)
                if model: candidates.append(dict(**model,source_seconds=round((idx+.5)/FPS,3)))
            if candidates:
                best=max(candidates,key=lambda item:item["inliers"])
                samples.append(dict(**best,shot=index+1,position=part,output_seconds=round((o+.5)/FPS,3)))
        offset+=shot["len"]
    grouped={}
    for s in samples:grouped.setdefault(s["shot"],[]).append(s["scale"])
    spreads=[round(max(v)-min(v),3) for v in grouped.values() if len(v)>1]
    vals=[s["scale"] for s in samples]
    summary={"method":"SIFT and RANSAC similarity fit from original frames to the saved Reel. Unity is source framing at equal display resolution.",
        "stem":stem,"source_sha256":sha(src),"reel_sha256":reel["final_sha256"],"shot_count":len(spans),"matched_samples":len(samples),
        "scale_min":min(vals,default=None),"scale_max":max(vals,default=None),"max_within_shot_change":max(spreads,default=None),"samples":samples}
    save(report/"zoom"/(stem+".json"),summary)
    print(stem, len(samples),summary["scale_min"],summary["scale_max"],summary["max_within_shot_change"],flush=True)
if __name__=="__main__":
    import sys
    for stem in sys.argv[1:]:audit(stem)
