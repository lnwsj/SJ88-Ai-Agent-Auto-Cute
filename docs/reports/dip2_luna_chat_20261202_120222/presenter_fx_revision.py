"""Reposition sparkle from the white shirt to the lifted product pouch while retaining the previous archive."""
import argparse
import os
import secrets
import shutil
from pathlib import Path
from produce import batch, copy_checked, load, publish, ready_group, report, save, sha, work
stem="VID_20261201_103350"
job=work(stem)
evidence=job/"evidence"/"pouch-fx-revision"
previous="78cb0ace8fa1a7fe2a9282aec7e5d3c62d62404468b31948afda37189f1008b5"
def prepare_revision():
    evidence.mkdir(parents=True,exist_ok=True)
    if (evidence/"reason.json").exists():return
    data=load(job/"content.json");manifest=load(job/stem/"manifest.json");old=load(job/"evidence/saved"/(stem+".json"))
    assert old["reels_sha256"]==previous and sha(Path(old["canonical"]))==previous
    for name,obj in [("saved-before",old),("manifest-before",manifest),("content-before",data),("verify-before",load(job/"evidence/verify"/stem/"latest.json"))]:
        save(evidence/(name+".json"),obj)
    shutil.copy2(report/"visual"/(stem+".jpg"),evidence/"before.jpg")
    sku=next(c for c in data["clips"][stem]["fx"] if c["kind"]=="sparkle")
    sku.update(at="ให้พอติด",dur=.68,box=[.29,.54,.54,.69],size=.64,count=3)
    save(job/"content.json",data)
    save(evidence/"reason.json",{"old_time":10.48,"new_source":"actual final Reel at 16.68-16.97s","new_spoken_anchor":"ให้พอติด","old_wav_sha":old["wav_sha256"],"before_image":"presenter-sparkle-placement.jpg"})
def archive_old_copy(path,directory):
    p=path.resolve();d=directory.resolve();valid=(job.resolve(),batch.resolve(),report.resolve())
    assert any(p.is_relative_to(root) and d.is_relative_to(root) for root in valid) and sha(p)==previous
    d.mkdir(parents=True,exist_ok=True)
    dst=d/p.name
    if dst.exists():raise FileExistsError(dst)
    p.rename(dst)
def replace_reviewed(new):
    latest=load(job/"evidence/verify"/stem/"latest.json")
    assert latest["verified"] and latest["files"]["reels"]==new and new!=previous
    assert latest["files"]["wav"]==load(evidence/"reason.json")["old_wav_sha"]
    old=load(evidence/"saved-before.json");assert sha(Path(old["canonical"]))==previous
    orig_report=report/"clips"/stem; history=report/"preserved"/(stem+"-first")
    pair=load(job/"sources.json")["batch_id"]+"_"+stem
    history.mkdir(parents=True,exist_ok=True)
    for place in ("api","pairs","screenshots","zoom"):
        base=report/place;dst=history/place;dst.mkdir(exist_ok=True)
        pattern=stem+".json" if place=="zoom" else pair+"*"
        for file in base.glob(pattern):
            target=dst/file.name
            if target.exists():continue
            if file.is_dir():shutil.copytree(file,target)
            else:shutil.copy2(file,target)
    if orig_report.exists():
        dest=(history/"clip-report").resolve()
        assert orig_report.resolve().is_relative_to((report/"clips").resolve()) and dest.is_relative_to(history.resolve()) and not dest.exists()
        orig_report.rename(dest)
    name=Path(old["canonical"]).name
    archive_old_copy(job/"Reels"/name,evidence/"first-grouped")
    archive_old_copy(batch/"Reels"/name,batch/"previous"/(stem+"-first"))
    publish(stem,new)
if __name__=="__main__":
    ap=argparse.ArgumentParser();ap.add_argument("--reviewed-sha");args=ap.parse_args()
    if args.reviewed_sha:replace_reviewed(args.reviewed_sha)
    else:prepare_revision()
