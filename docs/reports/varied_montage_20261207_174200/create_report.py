"""Produce an honest report from the captured MCP and media evidence."""
from __future__ import annotations

from datetime import datetime, timezone
import hashlib
import html
import json
from pathlib import Path
import re
import shutil
import sys

from PIL import Image

REPORT = Path(__file__).resolve().parent
ROOT = REPORT.parents[2]
sys.path.insert(0, str(ROOT / "src"))
from sj88_autocute.media import probe_video  # noqa: E402


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def dump(path: Path, value: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def main() -> None:
    request = json.loads((REPORT / "api/final/request.json").read_text(encoding="utf-8"))
    response = json.loads((REPORT / "api/final/response.json").read_text(encoding="utf-8"))
    payload = json.loads(response["result"]["content"][0]["text"])
    verify_response = json.loads((REPORT / "api/verify/response.json").read_text(encoding="utf-8"))
    verify_payload = json.loads(verify_response["result"]["content"][0]["text"])
    verify_output = verify_payload["outputs"][0]
    verify_shots = len(verify_output["cut_segments"])
    verify_sources = len({segment["src"] for segment in verify_output["cut_segments"]})
    verify_duration = verify_output["final_probe"]["duration"]
    pytest_text = (REPORT / "logs/pytest.log").read_text(encoding="utf-8")
    pytest_match = re.search(r"(\d+) passed", pytest_text)
    pytest_passed = int(pytest_match.group(1)) if pytest_match else None
    previous = json.loads((ROOT / "docs/reports/cover_art_refresh_20261207_160908/source_inventory.json").read_text(encoding="utf-8"))
    baseline = {item["filename"]: item["sha256"].lower() for item in previous}
    inputs = payload["inputs"]
    source_hashes = []
    for source in inputs:
        path = Path(source["path"])
        observed = sha256(path)
        source_hashes.append({"path": str(path), "before_sha256": baseline[path.name], "after_sha256": observed, "unchanged": observed == baseline[path.name]})
    frame_results = json.loads((REPORT / "frames/final_frame_comparison.json").read_text(encoding="utf-8"))
    stages = ["01_open_page", "02_input_ready", "03_click_generate", "04_result_state", "05_audio_ready_or_error"]
    cases = []
    checks = []
    for i, (out, frames) in enumerate(zip(payload["outputs"], frame_results), start=1):
        pair_id = f"varied-montage-{i:02d}-302"
        video = Path(out["final_mp4"])
        art = Path(out["cover"]["art_path"])
        with Image.open(art) as im:
            transparent = im.mode == "RGBA" and im.getchannel("A").getextrema()[0] == 0
        shots = out["cut_segments"]
        probe = probe_video(video)
        no_overlap = True
        for source in inputs:
            intervals = sorted((float(s["start"]), float(s["start"]) + float(s["len"])) for s in shots if s["src"] == source["index"])
            no_overlap &= all(a[1] <= b[0] + 0.002 for a, b in zip(intervals, intervals[1:]))
        actual_hash = sha256(video)
        api_valid = (request["id"] == response["id"] == 302 and not response["result"]["isError"] and payload["ok"] is True)
        media_checks = {
            "exists_nonzero": video.is_file() and video.stat().st_size > 0,
            "video_sha256_matches_response": actual_hash == out["final_sha256"],
            "portrait_1080x1920": (probe["width"], probe["height"]) == (1080, 1920),
            "duration_12s": abs(probe["duration"] - 12.0) <= 0.05,
            "audio_aac_present": probe["has_audio"] and probe["audio_codec"] == "aac",
            "shots_10": len(shots) == 10,
            "distinct_sources_6": len({s["src"] for s in shots}) == 6,
            "no_consecutive_same_source": all(a["src"] != b["src"] for a, b in zip(shots, shots[1:])),
            "no_overlapping_windows_within_output": no_overlap,
            "cover_hash_matches": sha256(art) == out["cover"]["art_sha256"],
            "cover_transparent": transparent,
            "cover_is_top_overlay": out["cover"]["mode"] == "top_overlay_image_art",
            "qa_passed": out["qa"]["passed"] is True,
            "decoded_sample_count_10": len(frames["shots"]) == 10,
        }
        screenshots = [f"screenshots/{pair_id}__{stage}.png" for stage in stages]
        paths = {}
        for kind in ("request", "response", "timing"):
            path = f"api/{pair_id}__{kind}.json"
            shutil.copyfile(REPORT / f"api/final/{kind}.json", REPORT / path)
            paths[kind] = path
        binding = {
            "pair_id": pair_id, "testcase_id": f"output_{i:02d}",
            "screenshots": screenshots, "captured_screenshots": [], "missing_screenshots": screenshots,
            "api_request_file": paths["request"], "api_response_file": paths["response"], "api_timing_file": paths["timing"],
            "ui_request_id": None, "api_request_id": request["id"], "response_id": response["id"],
            "request_id_match": False, "api_request_response_id_match": request["id"] == response["id"],
            "ui_mode": None, "api_mode": "autocute/original", "ui_text_hash": None,
            "api_text_hash": request["params"]["arguments"]["cover_text_hash"],
            "response_text_hash": out["cover"].get("text_sha256"), "mode_text_hash_match": False,
            "api_text_hash_match": request["params"]["arguments"]["cover_text_hash"] == out["cover"].get("text_sha256"),
            "api_output_index": i, "media_sha256": actual_hash, "pair_verdict": "FAIL",
            "reason": "No actual browser UI screenshots or UI-side request ID/mode/text hash were captured.",
        }
        dump(REPORT / "pairs" / f"{pair_id}__binding.json", binding)
        case = {
            "id": f"output_{i:02d}", "pair_id": pair_id, "screenshots": screenshots,
            "request_file": paths["request"], "response_file": paths["response"], "timing_file": paths["timing"],
            "api_valid": api_valid, "media_valid": all(media_checks.values()), "media_checks": media_checks,
            "output": str(video), "output_sha256": actual_hash, "cover": str(art),
            "shot_count": len(shots), "source_count": len({s["src"] for s in shots}),
            "frame_contact_sheet": str(REPORT / "frames" / f"final_{i:02d}_shots.jpg"),
            "minimum_sample_correlation": min(s["pixel_correlation"] for s in frames["shots"]),
            "qa_warnings": out["qa"]["warnings"], "integrated_lufs": out["qa"]["audio"]["integrated_lufs"],
            "pair_verdict": "FAIL",
        }
        cases.append(case)
        checks.append({"output_index": i, "checks": media_checks})
    dump(REPORT / "source_hash_validation.json", source_hashes)
    dump(REPORT / "media_validation.json", checks)
    dump(REPORT / "test_matrix.json", {"schema_version": 1, "testcases": cases})
    (REPORT / "screenshots/README.md").write_text("No Browser UI screenshots were captured. The required PNG files are missing; this file is not a screenshot.\n", encoding="utf-8")
    (REPORT / "logs/browser_blocker.log").write_text(
        "This task runs through chat and MCP, with no product web Generate button. No Browser UI screenshots were captured.\n"
        "Previously, node_repl browser returned Transport closed twice; CUA rejected a file:// evidence page and explicitly prohibited workaround, indirect execution, alternate surfaces or CDP.\n"
        "The same rejected browser route was not retried or bypassed in this run. Media frame sheets are not UI screenshots.\n"
        "Unblock: provide an authorized actual UI flow that shows the real generation action and request ID for each output, or change the acceptance contract.\n", encoding="utf-8")
    (REPORT / "logs/attempt_history.log").write_text(
        "Baseline: prior cover-only patch retained a single source video per output.\n"
        "Pilot 1: 10 planned shots; output was 12.30s rather than 12.00s. Cause: fps conversion added a frame at shot boundaries. Evidence: api/pilot_attempt_01.\n"
        "Pilot 2: added per-shot frame trim; output 12.00s, 10 shots from six sources. Evidence: api/pilot.\n"
        "Final: MCP id 302 rendered six outputs, each 10 shots from six sources. Evidence: api/final and frames/final_*_shots.jpg.\n"
        "Verification: after the voice-file and ASR changes, MCP id 303 re-rendered one real case with current code: 12.00s, 10 shots, six sources, QA passed. Evidence: api/verify.\n"
        "Acceptance remains blocked: 30 required Browser UI screenshots and UI/API bindings are absent.\n", encoding="utf-8")
    source_ok = all(s["unchanged"] for s in source_hashes)
    unique_outputs = len({case["output_sha256"] for case in cases})
    unique_covers = len({sha256(Path(case["cover"])) for case in cases})
    report_lines = [
        "# รายงานตัดวิดีโอหลายช็อตจากหลายไฟล์", "",
        "Project ID: SJ88-Ai-Agent-Auto-Cute", f"Repo Root: {ROOT}", "Environment: local", "",
        "## ผลงาน", "",
        "MCP request 302 สร้างวิดีโอ 6 ไฟล์ แต่ละไฟล์มี 10 ช็อตจากต้นฉบับ 6 ไฟล์ ช็อตละ 1.2 วินาที ความยาว output 12.0 วินาที มีภาพป้ายข้อความโปร่งใสที่เจนใหม่คนละใบ วางด้านบน 3 วินาทีแรก", "",
        f"ตรวจ API และ media ตามรายการใน test_matrix.json: {sum(c['api_valid'] for c in cases)}/6 และ {sum(c['media_valid'] for c in cases)}/6; SHA256 ต้นฉบับก่อน/หลัง {'ตรงกันทุกไฟล์' if source_ok else 'ไม่ตรงกันบางไฟล์'}. รูปใน frames/ มาจากเฟรม MP4 จริง ไม่ใช่ Browser UI screenshot", "",
        "ฟุตเทจอาจใช้ซ้ำข้าม output ได้ แต่ไม่ใช้ช่วงเวลาทับกันภายใน output เดียวกัน เสียงตามไฟล์ต้นทางของแต่ละช็อต QA แจ้ง audio_too_quiet ทุก output และยังไม่มีการรับรองด้วยการฟังโดยมนุษย์", "",
        "## Acceptance: BLOCKED / FAIL", "",
        "ไม่มี Browser UI screenshots ทั้ง 30 ภาพ และไม่มีข้อมูลฝั่ง UI สำหรับผูก request ID/mode/text hash จึงตัดสินแต่ละคู่ FAIL แม้ API และ media checks ผ่าน การทำงานนี้เป็นแชท + MCP ไม่มีปุ่ม Generate ของผลิตภัณฑ์ให้คลิกใน Browser", "",
        "ข้อจำกัด Browser จากรอบก่อน: node_repl ตอบ Transport closed สองครั้ง และ CUA ปฏิเสธ file:// พร้อมห้าม workaround/alternate browser/CDP ในรอบนี้ไม่ได้ลองเส้นทางที่ถูกปฏิเสธซ้ำหรือหลบเลี่ยง ดู logs/browser_blocker.log", "",
        "การปลดบล็อกต้องมีช่องทาง UI จริงที่ได้รับอนุญาตให้แสดงการส่งคำสั่งสร้างและ request ID เพื่อเก็บ 5 ภาพต่อกรณี หรือปรับเกณฑ์ acceptance; ภาพเฟรมวิดีโอใช้แทนไม่ได้", "",
        "## ประวัติ", "",
        "- Pilot 1: ได้ 12.30 วินาทีแทน 12.00 จากเฟรมเกินที่รอยต่อ", "- Pilot 2: จำกัดจำนวนเฟรมต่อช็อต ได้ 12.00 วินาที", "- Final: MCP 302 ได้ 6 output และตรวจเฟรมกลางช็อต 60 เฟรม", f"- Verify: MCP {verify_response['id']} ทดสอบโค้ดปัจจุบันด้วยไฟล์จริงอีกหนึ่ง output ได้ {verify_duration:.2f} วินาที {verify_shots} ช็อตจาก {verify_sources} ไฟล์", "",
        "## หลักฐาน", "", "- `api/final/{request,response,timing}.json` และสำเนา API ต่อคู่ใน `api/`", "- `pairs/*__binding.json`, `test_matrix.json`, `source_hash_validation.json`, `media_validation.json`", "- `frames/final_01_shots.jpg` ถึง `final_06_shots.jpg`, `frames/final_frame_comparison.json`", "- `logs/browser_blocker.log`, `logs/attempt_history.log`, `logs/pytest.log`", "- MP4 อยู่ใน `output/final/` บนเครื่อง; ไฟล์ MP4 ขนาดใหญ่ไม่รวมใน Git commit", "",
    ]
    (REPORT / "report.md").write_text("\n".join(report_lines), encoding="utf-8")
    rows = []
    for case in cases:
        name = Path(case["output"]).name
        rows.append(f'<tr><td>{case["id"]}</td><td>{case["shot_count"]}</td><td>{case["source_count"]}</td><td>12.0s</td><td>{"PASS" if case["media_valid"] else "FAIL"}</td><td>0/5</td><td>FAIL</td><td><a href="output/final/{html.escape(name)}">MP4</a> · <a href="frames/final_{case["id"][-2:]}_shots.jpg">เฟรม 10 ช็อต</a></td></tr>')
    page = f'''<!doctype html><html lang="th"><head><meta charset="utf-8"><title>Varied montage report</title>
<style>body{{font:16px/1.55 system-ui;max-width:1100px;margin:2rem auto;padding:0 1rem;background:#111827;color:#eef2ff}} .card{{background:#1f2937;border-radius:10px;padding:1rem;margin:1rem 0}} .block{{background:#4b1717}} table{{border-collapse:collapse;width:100%}}th,td{{text-align:left;padding:.5rem;border-bottom:1px solid #4b5563}}a{{color:#93c5fd}}img{{max-width:100%}}</style></head><body>
<h1>วิดีโอหลายช็อตจากหลายไฟล์</h1><section class="card block"><strong>BLOCKED / Acceptance FAIL</strong><p>ยังไม่มี Browser UI screenshots 30 ภาพ จึงจับคู่ UI/API ไม่ได้ แม้ผล API และ media ผ่าน</p></section>
<section class="card"><p>6 outputs · output ละ 10 ช็อต · 6 ต้นฉบับ · 12 วินาที · ป้ายใหม่ด้านบน · เสียงต้นฉบับตามช็อต</p>
<table><thead><tr><th>Output</th><th>ช็อต</th><th>แหล่ง</th><th>เวลา</th><th>Media</th><th>UI</th><th>Pair</th><th>หลักฐาน</th></tr></thead><tbody>{''.join(rows)}</tbody></table></section>
<section class="card"><h2>เฟรมจริง output 1</h2><img src="frames/final_01_shots.jpg" alt="10 เฟรมจากวิดีโอ output 1"><p>เป็นเฟรม media ไม่ใช่ภาพหน้าจอ Browser UI</p></section>
<section class="card"><h2>ข้อจำกัด</h2><p>node_repl Browser เคยปิดการเชื่อมต่อ และ CUA ปฏิเสธการเปิด file:// พร้อมห้ามเลี่ยงนโยบาย เสียงต้นฉบับเบา (audio_too_quiet) และยังไม่ได้รับรองด้วยการฟัง</p><p><a href="report.md">report.md</a> · <a href="summary.json">summary.json</a> · <a href="test_matrix.json">test_matrix.json</a> · <a href="logs/browser_blocker.log">blocker log</a></p></section></body></html>'''
    (REPORT / "report.html").write_text(page, encoding="utf-8")
    summary = {
        "project": "SJ88-Ai-Agent-Auto-Cute", "run_id": REPORT.name, "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "overall_status": "BLOCKED", "acceptance_status": "FAIL",
        "api_valid": sum(c["api_valid"] for c in cases), "media_valid": sum(c["media_valid"] for c in cases),
        "output_count": len(cases), "source_hashes_unchanged": source_ok,
        "unique_output_hashes": unique_outputs, "unique_cover_hashes": unique_covers,
        "current_code_real_media_verify": {"request_id": verify_response["id"], "output_count": len(verify_payload["outputs"]), "shot_count": verify_shots, "source_count": verify_sources, "duration_seconds": verify_duration, "receipt": "api/verify/response.json"},
        "pytest": {"passed": pytest_passed, "log": "logs/pytest.log"},
        "required_ui_screenshots": 30, "captured_ui_screenshots": 0,
        "pair_completeness_percent": 0, "pair_consistency_percent": 0,
        "blocker": "No product browser Generate UI; previously rejected file:// browser route and explicit no-workaround policy. No actual UI capture occurred in this run.",
        "next_step": "Provide an authorized real UI flow with request-id binding, or change the acceptance contract.",
        "audio_warning": "audio_too_quiet on all outputs; no human listening acceptance",
    }
    dump(REPORT / "summary.json", summary)
    print(json.dumps({"output_count": len(cases), "api_valid": summary["api_valid"], "media_valid": summary["media_valid"], "sources_unchanged": source_ok, "acceptance": "BLOCKED"}, ensure_ascii=False))


if __name__ == "__main__":
    main()
