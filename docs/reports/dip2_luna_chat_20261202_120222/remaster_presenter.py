from produce import load,save,work,sha
stem="VID_20261201_103350"; job=work(stem); dest=job/"evidence"/"audio-peak-revision"
if not (dest/"before.json").is_file():
    data=load(job/"content.json");clip=data["clips"][stem];manifest=load(job/stem/"manifest.json")
    pre={o["platform"]:o["qa"]["audio"] for o in manifest["outputs"]}
    assert all(v["clipping_risk"] and v["true_peak_dbfs"]>0 for v in pre.values())
    save(dest/"before.json",{"levels":pre,"manifest_sha":sha(job/stem/"manifest.json"),"content":data})
    save(dest/"before-manifest.json",manifest)
    clip["args"].extend(["--audio-master","broadcast","--sfx-volume","0.08"])
    save(job/"content.json",data)
    print(stem,"speech preserved; broadcast master and conservative SFX headroom")
