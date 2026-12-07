"""Package the six final videos and verify the archive against the originals."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
from zipfile import ZIP_STORED, ZipFile

REPORT = Path(__file__).resolve().parent
response = json.loads((REPORT / "api/final/response.json").read_text(encoding="utf-8"))
payload = json.loads(response["result"]["content"][0]["text"])
outputs = payload["outputs"]
if len(outputs) != 6:
    raise RuntimeError("Expected six outputs")
archive = REPORT / "output/SJ88_10shots_6videos.zip"
manifest = []
with ZipFile(archive, "w", compression=ZIP_STORED, allowZip64=True) as bundle:
    for i, output in enumerate(outputs, 1):
        video = Path(output["final_mp4"])
        member = f"videos/{video.name}"
        bundle.write(video, member)
        sheet = REPORT / "frames" / f"final_{i:02d}_shots.jpg"
        bundle.write(sheet, f"frames/{sheet.name}")
        manifest.append({"video": member, "sha256": output["final_sha256"], "shot_count": len(output["cut_segments"]), "source_count": len({s["src"] for s in output["cut_segments"]}), "duration_seconds": output["final_probe"]["duration"]})
    bundle.writestr("manifest.json", json.dumps({"videos": manifest}, ensure_ascii=False, indent=2) + "\n")

with ZipFile(archive) as bundle:
    bad_member = bundle.testzip()
    checks = []
    for entry in manifest:
        digest = hashlib.sha256()
        with bundle.open(entry["video"]) as file:
            for block in iter(lambda: file.read(1024 * 1024), b""):
                digest.update(block)
        checks.append({"video": entry["video"], "expected_sha256": entry["sha256"], "archive_sha256": digest.hexdigest(), "match": digest.hexdigest() == entry["sha256"]})
if bad_member or not all(entry["match"] for entry in checks):
    raise RuntimeError(f"Archive verification failed: {bad_member} {checks}")
digest = hashlib.sha256()
with archive.open("rb") as file:
    for block in iter(lambda: file.read(1024 * 1024), b""):
        digest.update(block)
receipt = {"archive": str(archive), "archive_bytes": archive.stat().st_size, "archive_sha256": digest.hexdigest(), "crc_bad_member": bad_member, "videos": checks}
(REPORT / "delivery_manifest.json").write_text(json.dumps(receipt, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
print(json.dumps({"archive": str(archive), "bytes": receipt["archive_bytes"], "sha256": receipt["archive_sha256"], "verified_members": len(checks)}, ensure_ascii=False))
