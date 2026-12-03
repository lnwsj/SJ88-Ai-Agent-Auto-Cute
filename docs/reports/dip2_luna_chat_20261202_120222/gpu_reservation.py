"""Limit the already-running two-slot workers to one heavy job on the shared RTX 4060."""
from filelock import FileLock
from pathlib import Path
import json
import time
root=Path(__file__).resolve().parent
with FileLock(str(root/"logs/gpu/worker-1.lock"),timeout=1800):
    print("One shared GPU execution slot active.",flush=True)
    while not (root/"logs/release-gpu-guard").exists():
        p=root/"summary.json"
        if p.is_file():
            try:
                if json.loads(p.read_text(encoding="utf8")).get("status") in ("PASS","BLOCKED"):break
            except ValueError:pass
        time.sleep(6)
