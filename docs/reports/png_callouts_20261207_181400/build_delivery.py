"""Package final videos and their PNG lettering; verify every archive member."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
from zipfile import ZIP_STORED, ZipFile

REPORT = Path(__file__).resolve().parent
media = json.loads((REPORT / "media_validation.json").read_text(encoding="utf-8"))
if len(media) != 6 or not all(all(item["checks"].values()) for item in media):
    raise RuntimeError("Six verified outputs are required before packaging")
archive = REPORT / "output/SJ88_PNG_Callouts_6videos.zip"
manifest = []
with ZipFile(archive, "w", compression=ZIP_STORED, allowZip64=True) as bundle:
    for item in media:
        video = Path(item["video"])
        video_member = f"videos/{video.name}"
        bundle.write(video, video_member)
        manifest.append({"path": video_member, "sha256": item["output_sha256"], "kind": "video"})
        for callout in item["callouts"]:
            art = Path(callout["art_path"])
            member = f"png/{art.name}"
            bundle.write(art, member)
            manifest.append({"path": member, "sha256": callout["art_sha256"], "kind": "png",
                             "text": callout["text"], "start": callout["start"], "end": callout["end"]})
    bundle.write(REPORT / "frames/all_callouts_overview.jpg", "preview/all_callouts_overview.jpg")
    bundle.writestr("manifest.json", json.dumps({"items": manifest}, ensure_ascii=False, indent=2) + "\n")

with ZipFile(archive) as bundle:
    bad = bundle.testzip()
    verified = []
    for item in manifest:
        digest = hashlib.sha256()
        with bundle.open(item["path"]) as stream:
            for data in iter(lambda: stream.read(1024 * 1024), b""):
                digest.update(data)
        actual = digest.hexdigest()
        verified.append({**item, "archive_sha256": actual, "match": actual == item["sha256"]})
if bad or not all(item["match"] for item in verified):
    raise RuntimeError(f"ZIP verification failed: {bad}")
digest = hashlib.sha256()
with archive.open("rb") as stream:
    for data in iter(lambda: stream.read(1024 * 1024), b""):
        digest.update(data)
receipt = {"archive": str(archive), "bytes": archive.stat().st_size, "sha256": digest.hexdigest(),
           "crc_bad_member": bad, "verified": verified}
(REPORT / "delivery_manifest.json").write_text(json.dumps(receipt, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
print(json.dumps({"archive": str(archive), "bytes": receipt["bytes"], "sha256": receipt["sha256"],
                  "verified_videos": sum(i["kind"] == "video" and i["match"] for i in verified),
                  "verified_pngs": sum(i["kind"] == "png" and i["match"] for i in verified)}, ensure_ascii=False))
