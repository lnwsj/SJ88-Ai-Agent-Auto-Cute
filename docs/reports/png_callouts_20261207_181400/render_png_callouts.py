"""Patch each existing montage through MCP with its own generated PNG callouts."""
from __future__ import annotations

from datetime import datetime, timezone
import json
import os
from pathlib import Path
import subprocess
import sys
import time

REPORT = Path(__file__).resolve().parent
ROOT = REPORT.parents[2]
PREVIOUS = ROOT / "docs/reports/varied_montage_20261207_174200"
TEXTS = ("ไฟหลายสีใกล้ ๆ", "ประดับตามกิ่งไม้")


def write_json(path: Path, value: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def run_one(index: int, *, pilot: bool = False) -> bool:
    stem = f"VID_20261202_193846_cut{index:02d}"
    cache = PREVIOUS / "output/final/.cache" / stem
    request_id = 400 if pilot else 400 + index
    case_dir = REPORT / "api" / ("pilot" if pilot else f"clip_{index:02d}")
    output_dir = REPORT / "output" / ("pilot" if pilot else "final")
    callouts = [
        {"start": 3.15, "end": 6.0, "text": TEXTS[0], "art_path": str(REPORT / "art" / f"clip_{index:02d}_callout_1.png")},
        {"start": 9.1, "end": 11.75, "text": TEXTS[1], "art_path": str(REPORT / "art" / f"clip_{index:02d}_callout_2.png")},
    ]
    request = {"jsonrpc": "2.0", "id": request_id, "method": "tools/call", "params": {"name": "autocute_patch", "arguments": {
        "cache_dir": str(cache), "output_dir": str(output_dir), "callouts": callouts,
        "enable_subtitles": False, "suffix": "png_larger",
    }}}
    write_json(case_dir / "request.json", request)
    env = dict(os.environ, AUTOCUTE_SKIP_WHISPER_WARM="1", PYTHONIOENCODING="utf-8")
    start_utc = datetime.now(timezone.utc)
    start = time.monotonic()
    result = subprocess.run([sys.executable, str(ROOT / "scripts/mcp_server.py")], cwd=ROOT,
        input=json.dumps(request, ensure_ascii=False) + "\n", text=True, capture_output=True,
        encoding="utf-8", errors="replace", env=env, timeout=600)
    timing = {"started_utc": start_utc.isoformat(), "finished_utc": datetime.now(timezone.utc).isoformat(),
              "elapsed_ms": round((time.monotonic() - start) * 1000), "process_exit_code": result.returncode}
    write_json(case_dir / "timing.json", timing)
    name = "pilot" if pilot else f"clip_{index:02d}"
    (REPORT / "logs" / f"{name}_stderr.log").write_text(result.stderr, encoding="utf-8")
    if result.returncode != 0 or not result.stdout.strip():
        print(json.dumps({"case": name, "ok": False, "error": "empty response or process failure"}), flush=True)
        return False
    response = json.loads(result.stdout.splitlines()[-1])
    write_json(case_dir / "response.json", response)
    payload = json.loads(response.get("result", {}).get("content", [{}])[0].get("text", "{}"))
    ok = response.get("id") == request_id and not response["result"].get("isError") and payload.get("ok")
    print(json.dumps({"case": name, "id": request_id, "ok": bool(ok), "error": payload.get("error"),
                      "png_callouts": len(payload.get("visual_callouts") or []), "elapsed_ms": timing["elapsed_ms"]}, ensure_ascii=False), flush=True)
    return bool(ok)


if __name__ == "__main__":
    mode = sys.argv[1] if len(sys.argv) > 1 else "pilot"
    if mode == "pilot":
        raise SystemExit(0 if run_one(1, pilot=True) else 1)
    if mode == "final":
        raise SystemExit(0 if all(run_one(i) for i in range(1, 7)) else 1)
    raise SystemExit("mode must be pilot or final")
