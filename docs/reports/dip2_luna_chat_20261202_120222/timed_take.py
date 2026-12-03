"""Place the authored callouts against the SRT the stock engine just wrote, before burning each actual variant."""
import argparse
from pathlib import Path
from unittest.mock import patch
from produce import tools, load
from chat_batch import parse_srt, matching_cue
from sj88_autocute.pipeline import burn
from voice_take import run

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--batch",required=True,type=Path);p.add_argument("--stem",required=True);p.add_argument("--mode",required=True)
    args=p.parse_args();job=args.batch.resolve()
    clip=load(job/"content.json")["clips"][args.stem]
    original=burn.append_visual_callouts_ass
    def apply(ass_path, **kwargs):
        cues=parse_srt(Path(ass_path).with_suffix(".srt"))
        if not cues or [c["text"] for c in cues]!=[c[0] for c in clip["phrases"]]:
            return original(ass_path,**kwargs)
        times={}
        for cue in cues:
            times.setdefault(cue["text"],[]).append(cue["start"])
        calls=clip["callouts"]
        starts=[round(max(3.30,matching_cue(times,c)-.15),2) for c in calls]
        timed=[]
        for i,(c,at) in enumerate(zip(calls,starts)):
            end=min(at+1.6,cues[-1]["end"]-.20,clip["duration"]-.26)
            if i+1<len(starts):end=min(end,starts[i+1]-.31)
            if end-at<.85:
                return original(ass_path,**kwargs)
            timed.append(dict(start=at,end=round(end,2),text=c["text"]))
        kwargs["callouts"]=timed
        return original(ass_path,**kwargs)
    with patch.object(burn,"append_visual_callouts_ass",apply):
        run(job,args.stem,args.mode)
if __name__=="__main__":
    main()
