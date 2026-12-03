"""Reopen the delivered ZIP, individual Reels, original clips, archive copies and browser screenshots."""
import argparse
import hashlib
import json
import zipfile
from pathlib import Path
from urllib.parse import unquote

def digest(path):
    with path.open("rb") as stream:return hashlib.file_digest(stream,"sha256").hexdigest()
def read(path):
    return json.loads(path.read_text(encoding="utf8"))
def main(expected):
    here=Path(__file__).resolve().parent;root=here.parents[2]
    summary=read(here/"summary.json");rows=summary["rows"];assert len(rows)==summary["reels_passed"]==expected
    archive=summary["zip"] if expected==14 else summary["first_9_zip"]
    path=Path(archive["path"]); assert path.exists() and digest(path)==archive["sha256"]
    source=root/"input"/"nntv"/"dip2"; voice_hashes=set(); images=0
    with zipfile.ZipFile(path) as packed:
        assert {i.filename for i in packed.infolist()}=={x["file"] for x in rows} and len(packed.infolist())==expected
        for row in rows:
            mp4=(here/unquote(row["video"])).resolve();saved=(here/unquote(row["packet"])).resolve()
            assert digest(mp4)==digest(saved)==row["sha256"] and saved.is_relative_to((root/"output"/"Real").resolve())
            with packed.open(row["file"]) as inp:assert hashlib.file_digest(inp,"sha256").hexdigest()==row["sha256"]
            assert digest(source/(row["stem"]+".mp4"))==row["source_sha256"]
            pair=read(here/"pairs"/(row["pair"]+"__binding.json"))
            assert pair["pair_verdict"]=="PASS" and all(pair["checks"].values()) and all(row["checks"].values())
            for s in pair["screenshots"]:
                assert digest(here/s["file"])==s["sha256"]
                images+=1
            req,res=(read(here/"api"/row["pair"]/(f+".json")) for f in ("request","response"))
            assert req["request_id"]==res["request_id"]==row["request_id"] and res["http"]==200
            assert res["audio_sha256"]==row["audio_sha256"] and row["provider_attempts"]["200"]==1
            voice_hashes.add(res["audio_sha256"])
    assert images==5*expected and len(voice_hashes)==expected
    if expected==14:
        assert summary["status"]=="PASS" and summary["critical_errors"]==0 and summary["checks_passed"]==summary["checks_total"]
        assert summary["pair_consistency_percent"]==summary["pair_completeness_percent"]==100
    output={"files":expected,"zip":str(path),"zip_sha256":archive["sha256"],"zip_mb":round(path.stat().st_size/1e6,2),
            "distinct_voice_hashes":len(voice_hashes),"screenshots_rehashed":images,"checks":summary["checks_passed"],
            "durations_s":[min(r["duration"] for r in rows),max(r["duration"] for r in rows)],
            "seconds_total":round(sum(r["duration"] for r in rows),2),"shots_range":[min(r["shots"] for r in rows),max(r["shots"] for r in rows)],
            "shots":sum(r["shots"] for r in rows),"product_fx":sum(r["fx"] for r in rows),
            "worst_matched_subtitle_seconds":max(r["sync_max"] for r in rows),"cues":sum(r["cues"] for r in rows),
            "min_maximum_zoom":min(r["scale_max"] for r in rows),"maximum_zoom_measured":max(r["scale_max"] for r in rows),
            "loudness_lufs":[min(r["lufs"] for r in rows),max(r["lufs"] for r in rows)]}
    (here/"logs"/f"archive-audit-{expected}.json").write_text(json.dumps(output,ensure_ascii=False,indent=2),encoding="utf8")
    print(json.dumps(output,ensure_ascii=False),flush=True)
if __name__=="__main__":
    parser=argparse.ArgumentParser();parser.add_argument("n",type=int,choices=(9,14));main(parser.parse_args().n)
