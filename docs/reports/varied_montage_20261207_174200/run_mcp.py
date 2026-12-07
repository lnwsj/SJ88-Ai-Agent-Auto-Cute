"""Run the real MCP renderer and retain the raw JSON-RPC receipt."""
from __future__ import annotations

from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parents[3]
REPORT = Path(__file__).resolve().parent
SOURCE = Path(r"C:\Users\sj88888888\Videos\000000")


def write_json(path: Path, value: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def main() -> int:
    mode = sys.argv[1] if len(sys.argv) > 1 else "pilot"
    if mode not in {"pilot", "final", "verify"}:
        raise ValueError("mode must be pilot, final or verify")
    count = 6 if mode == "final" else 1
    request_id = {"pilot": 301, "final": 302, "verify": 303}[mode]
    target = REPORT / "output" / mode
    covers = [str(REPORT / "covers" / f"badge_{i:02d}.png") for i in range(1, count + 1)]
    args = {
        "input_path": str(SOURCE),
        "output_dir": str(target),
        "outputs": count,
        "cut_mode": "autocute",
        "target_sec": 12.0,
        "seg_min": 1.2,
        "seg_max": 1.8,
        "seed": 42,
        "audio_mode": "original",
        "trim_silence": False,
        "reduce_noise": False,
        "enable_subtitles": False,
        "platform": "clean",
        "cover_text_hash": hashlib.sha256("ไฟประดับ\nตกแต่ง\nคริสต์มาสปีใหม่".encode("utf-8")).hexdigest(),
    }
    if count == 1:
        args["cover_art_path"] = covers[0]
    else:
        args["cover_art_paths"] = covers
    request = {"jsonrpc": "2.0", "id": request_id, "method": "tools/call", "params": {"name": "autocute_render", "arguments": args}}
    evidence = REPORT / "api" / mode
    write_json(evidence / "request.json", request)
    env = dict(os.environ, AUTOCUTE_SKIP_WHISPER_WARM="1", PYTHONIOENCODING="utf-8")
    start_utc = datetime.now(timezone.utc)
    start = time.monotonic()
    result = subprocess.run(
        [sys.executable, str(ROOT / "scripts" / "mcp_server.py")],
        input=json.dumps(request, ensure_ascii=False) + "\n", text=True,
        capture_output=True, encoding="utf-8", errors="replace", cwd=ROOT, env=env, timeout=1800,
    )
    end_utc = datetime.now(timezone.utc)
    (REPORT / "logs" / f"{mode}_mcp_stderr.log").write_text(result.stderr, encoding="utf-8")
    (REPORT / "logs" / f"{mode}_mcp_stdout.jsonl").write_text(result.stdout, encoding="utf-8")
    timing = {"started_utc": start_utc.isoformat(), "finished_utc": end_utc.isoformat(), "elapsed_ms": round((time.monotonic() - start) * 1000), "process_exit_code": result.returncode}
    write_json(evidence / "timing.json", timing)
    if result.returncode != 0 or not result.stdout.strip():
        print(json.dumps({"ok": False, "mode": mode, "error": "process failed or response was empty", **timing}, ensure_ascii=False))
        return 1
    response = json.loads(result.stdout.splitlines()[-1])
    write_json(evidence / "response.json", response)
    is_error = response.get("result", {}).get("isError", True)
    payload = json.loads(response.get("result", {}).get("content", [{}])[0].get("text", "{}"))
    print(json.dumps({"ok": payload.get("ok", False) and not is_error, "mode": mode, "request_id": request_id, "output_count": len(payload.get("outputs", [])), "error": payload.get("error"), **timing}, ensure_ascii=False))
    return 1 if is_error or not payload.get("ok") else 0


if __name__ == "__main__":
    raise SystemExit(main())
