"""Build an evidence report for the six real PNG callout renders."""
from __future__ import annotations

from datetime import datetime, timezone
import hashlib
import html
import json
from pathlib import Path
import re
import shutil

REPORT = Path(__file__).resolve().parent
ROOT = REPORT.parents[2]


def dump(path: Path, value: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def main() -> None:
    media = json.loads((REPORT / "media_validation.json").read_text(encoding="utf-8"))
    sources = json.loads((REPORT / "source_hash_validation.json").read_text(encoding="utf-8"))
    delivery = json.loads((REPORT / "delivery_manifest.json").read_text(encoding="utf-8"))
    pytest_text = (REPORT / "logs/pytest.log").read_text(encoding="utf-8")
    pytest_match = re.search(r"(\d+) passed", pytest_text)
    cases = []
    stages = ["01_open_page", "02_input_ready", "03_click_generate", "04_result_state", "05_audio_ready_or_error"]
    for item in media:
        i = item["index"]
        api = REPORT / "api" / f"clip_{i:02d}"
        request = json.loads((api / "request.json").read_text(encoding="utf-8"))
        response = json.loads((api / "response.json").read_text(encoding="utf-8"))
        payload = json.loads(response["result"]["content"][0]["text"])
        pair_id = f"png-callout-{i:02d}-{request['id']}"
        screenshots = [f"screenshots/{pair_id}__{stage}.png" for stage in stages]
        api_paths = {}
        for kind in ("request", "response", "timing"):
            relative = f"api/{pair_id}__{kind}.json"
            shutil.copyfile(api / f"{kind}.json", REPORT / relative)
            api_paths[kind] = relative
        requested = request["params"]["arguments"]["callouts"]
        returned = payload["visual_callouts"]
        api_text_matches = [
            hashlib.sha256(src["text"].encode("utf-8")).hexdigest() == dst["text_sha256"] and src["text"] == dst["text"]
            for src, dst in zip(requested, returned)
        ]
        api_consistent = (request["id"] == response["id"] and len(api_text_matches) == 2
                          and all(api_text_matches) and item["checks"]["art_sha256_matches"])
        binding = {
            "pair_id": pair_id, "testcase_id": f"clip_{i:02d}",
            "screenshots": screenshots, "captured_screenshots": [], "missing_screenshots": screenshots,
            "api_request_file": api_paths["request"], "api_response_file": api_paths["response"], "api_timing_file": api_paths["timing"],
            "ui_request_id": None, "api_request_id": request["id"], "response_id": response["id"],
            "request_id_match": False, "api_request_response_id_match": request["id"] == response["id"],
            "ui_mode": None, "api_mode": "patch/png_image_art", "ui_text_hash": None,
            "api_text_hashes": [entry["text_sha256"] for entry in returned],
            "api_text_hashes_match": api_text_matches, "mode_text_hash_match": False,
            "api_consistent": api_consistent, "output_sha256": item["output_sha256"],
            "pair_verdict": "FAIL", "reason": "Browser UI evidence and UI-side binding do not exist.",
        }
        dump(REPORT / "pairs" / f"{pair_id}__binding.json", binding)
        cases.append({
            "id": f"clip_{i:02d}", "pair_id": pair_id, "screenshots": screenshots,
            "request_file": api_paths["request"], "response_file": api_paths["response"], "timing_file": api_paths["timing"],
            "api_consistent": api_consistent, "media_checks": item["checks"], "media_passed": all(item["checks"].values()),
            "output": item["video"], "output_sha256": item["output_sha256"],
            "frame_sheet": item["frame_sheet"], "callouts": returned, "qa_warnings": item["warnings"],
            "pair_verdict": "FAIL",
        })
    dump(REPORT / "test_matrix.json", {"schema_version": 1, "testcases": cases})
    (REPORT / "screenshots/README.md").write_text("No Browser UI screenshots were captured. The user reference and video frames are not Browser UI screenshots.\n", encoding="utf-8")
    (REPORT / "logs/browser_blocker.log").write_text(
        "This task uses chat and MCP; no Browser UI Generate action or UI-side request ID was captured.\n"
        "In the prior run node_repl Browser returned Transport closed twice and CUA rejected file:// with an explicit no-workaround policy.\n"
        "That rejected route was not retried or bypassed in this run. The attached user image and extracted video frames are not UI screenshots.\n"
        "Required: an authorized real UI flow with visible request ID and five screenshots per case, or a change in acceptance criteria.\n", encoding="utf-8")
    (REPORT / "logs/attempt_history.log").write_text(
        "RCA: the old ASS callout used font size 56 on 1080x1920; the user requested larger image-based text.\n"
        "Generated: 12 transparent PNGs, one per callout per output; words inspected visually.\n"
        "Pilot: MCP 400 rendered the two PNG callouts on the first 10-shot montage.\n"
        "Final: MCP 401-406 rendered six outputs; real frame timing, audio stream hash and source hashes checked.\n"
        "Verification pilot: MCP 400 rerun after validation changes; output and two PNG receipts succeeded.\n"
        "Acceptance remains blocked by absent Browser UI screenshots and UI/API binding.\n", encoding="utf-8")
    unique_png = {c["art_sha256"] for item in media for c in item["callouts"]}
    passed_media = sum(case["media_passed"] for case in cases)
    passed_api = sum(case["api_consistent"] for case in cases)
    summary = {
        "run_id": REPORT.name, "project": "SJ88-Ai-Agent-Auto-Cute", "repo_root": str(ROOT),
        "generated_at_utc": datetime.now(timezone.utc).isoformat(), "overall_status": "BLOCKED", "acceptance_status": "FAIL",
        "outputs": len(cases), "api_consistent": passed_api, "media_passed": passed_media,
        "png_count": sum(len(item["callouts"]) for item in media), "unique_png_sha256_count": len(unique_png),
        "original_sources_unchanged": all(source["unchanged"] for source in sources),
        "original_audio_streams_match": sum(item["checks"]["audio_stream_copied"] for item in media),
        "required_ui_screenshots": len(cases) * 5, "captured_ui_screenshots": 0,
        "pair_completeness_percent": 0, "pair_consistency_percent": 0,
        "pytest_passed": int(pytest_match.group(1)) if pytest_match else None,
        "blocker": "No actual Browser UI generation flow and no UI-side IDs were captured. The previously rejected file:// route has an explicit no-workaround policy.",
        "next_step": "Provide an authorized actual Browser UI flow with request-id binding or change the acceptance criteria.",
        "audio_warning": "audio_too_quiet on all six source-preserving outputs; human listening not performed",
        "delivery": {"archive": delivery["archive"], "sha256": delivery["sha256"],
                     "videos_verified": sum(v["kind"] == "video" and v["match"] for v in delivery["verified"]),
                     "pngs_verified": sum(v["kind"] == "png" and v["match"] for v in delivery["verified"])},
    }
    dump(REPORT / "summary.json", summary)
    lines = [
        "# รายงาน PNG ตัวหนังสือขนาดใหญ่ระหว่างคลิป", "",
        "Project: SJ88-Ai-Agent-Auto-Cute", f"Repo: {ROOT}", "Environment: local", "",
        "## ผลลัพธ์", "",
        "เจน PNG โปร่งใส 12 ภาพ ใส่คำไทยลงในภาพตั้งแต่ขั้นสร้าง แยก 2 ภาพต่อวิดีโอทั้ง 6 คลิป และวางขนาดใหญ่ด้านบนตามเวลาของแต่ละข้อความ", "",
        f"API ผูก request/response และ text hash ภายในได้ {passed_api}/6; media checks {passed_media}/6; PNG มี SHA256 ไม่ซ้ำ {len(unique_png)}/12; audio stream ตรงกับผลก่อนแก้ 6/6 และ source hashes ไม่เปลี่ยน", "",
        "ทุกคลิปใช้วิดีโอ 12 วินาทีที่มี 10 ช็อตจาก 6 แหล่งเดิม ภาพปกเปิดคลิปยังเป็นป้ายที่แยกแต่ละคลิป ภาพข้อความ PNG ถูกตรวจในเฟรมจริงที่ 4.5 และ 10.4 วินาที และตรวจว่าหายที่ 7.0 และ 11.9 วินาที", "",
        "ภาพตัวอย่างเดิม `frames/user_reference.png` เป็นภาพที่ผู้ใช้แนบ ส่วน `frames/all_callouts_overview.jpg` และ `frames/clip_*_timing.jpg` เป็นเฟรมจากวิดีโอ ไม่ใช่ Browser UI screenshots", "",
        "## ผลทดสอบ", "",
        f"- pytest: {summary['pytest_passed']} passed (`logs/pytest.log`)",
        f"- ZIP: ตรวจ SHA256 ตรง {summary['delivery']['videos_verified']}/6 MP4 และ {summary['delivery']['pngs_verified']}/12 PNG (`delivery_manifest.json`)",
        "- เสียงต้นทางมี warning `audio_too_quiet` ทั้ง 6 คลิป; ยังไม่มีการรับรองด้วยการฟังโดยมนุษย์", "",
        "## Acceptance: BLOCKED / FAIL", "",
        "ไม่มี Browser UI screenshots 30 ภาพ และไม่มี request ID/mode/text hash ฝั่ง UI ให้จับคู่ จึงกำหนด pair ทั้ง 6 เป็น FAIL แม้ API/media ผ่าน งานนี้ทำผ่านแชทและ MCP; รายละเอียดข้อจำกัดใน `logs/browser_blocker.log`", "",
        "Browser ในรอบก่อนปฏิเสธการเปิด file:// และห้ามใช้วิธีเลี่ยงนโยบาย รอบนี้ไม่ได้ลองหรือหลบเลี่ยงเส้นทางเดิม ต้องมี UI จริงที่ได้รับอนุญาตพร้อม request ID หรือปรับเกณฑ์ acceptance ก่อนปิด gate", "",
        "## หลักฐาน", "", "- `api/clip_*/{request,response,timing}.json`, `pairs/*__binding.json`, `test_matrix.json`",
        "- `generation_manifest.json` คือ prompt ที่ใช้สร้างภาพ; `callout_art_prompts.*` คือ prompt template ที่สคริปต์ปัจจุบันสร้าง",
        "- `media_validation.json`, `source_hash_validation.json`, `delivery_manifest.json`, `logs/attempt_history.log`",
        "- ไฟล์ MP4 และ ZIP อยู่ใน `output/final/` และ `output/` บนเครื่อง และไม่รวมใน Git commit", "",
    ]
    (REPORT / "report.md").write_text("\n".join(lines), encoding="utf-8")
    rows = []
    for case in cases:
        name = Path(case["output"]).name
        rows.append(f'<tr><td>{case["id"]}</td><td>2</td><td>{"PASS" if case["api_consistent"] else "FAIL"}</td><td>{"PASS" if case["media_passed"] else "FAIL"}</td><td>0/5</td><td>FAIL</td><td><a href="output/final/{html.escape(name)}">MP4</a></td></tr>')
    page = f'''<!doctype html><html lang="th"><head><meta charset="utf-8"><title>PNG callout report</title>
<style>body{{font:16px/1.5 system-ui;max-width:1100px;margin:2rem auto;padding:0 1rem;background:#111827;color:#eef2ff}}.card{{background:#1f2937;border-radius:10px;padding:1rem;margin:1rem 0}}.blocked{{background:#4b1717}}table{{border-collapse:collapse;width:100%}}th,td{{text-align:left;padding:.5rem;border-bottom:1px solid #4b5563}}a{{color:#93c5fd}}img{{max-width:100%}}</style></head><body>
<h1>ตัวหนังสือ PNG ขนาดใหญ่ระหว่างคลิป</h1><section class="card blocked"><strong>BLOCKED · Acceptance FAIL</strong><p>ไม่มี Browser UI screenshots 30 ภาพ จึงจับคู่ UI/API ไม่ได้ แม้ API และ media ผ่าน</p></section>
<section class="card"><p>6 วิดีโอ · วิดีโอละ 2 PNG ใหม่ · 10 ช็อตจาก 6 แหล่ง · 12 วินาที</p><p><a href="output/SJ88_PNG_Callouts_6videos.zip">ZIP วิดีโอ 6 ไฟล์และ PNG 12 ภาพ</a></p>
<table><thead><tr><th>Clip</th><th>PNG</th><th>API</th><th>Media</th><th>UI</th><th>Pair</th><th>Output</th></tr></thead><tbody>{''.join(rows)}</tbody></table></section>
<section class="card"><h2>ภาพที่ผู้ใช้แนบ</h2><img src="frames/user_reference.png" alt="ภาพข้อความเดิมที่ผู้ใช้แนบ"><p>เป็นภาพอ้างอิง ไม่ใช่ Browser UI screenshot ของ testcase</p></section>
<section class="card"><h2>เฟรมจริงพร้อม PNG ทั้ง 12 ช่วง</h2><img src="frames/all_callouts_overview.jpg" alt="ตัวหนังสือ PNG จากวิดีโอจริงทั้งหกคลิป"><p>เป็นเฟรมจากวิดีโอ ไม่ใช่ Browser UI screenshot</p></section>
<section class="card"><p>เสียงต้นทางค่อนข้างเบา; ยังไม่ได้รับรองด้วยการฟัง</p><p><a href="report.md">report.md</a> · <a href="summary.json">summary.json</a> · <a href="test_matrix.json">test_matrix.json</a> · <a href="logs/browser_blocker.log">blocker log</a></p></section></body></html>'''
    (REPORT / "report.html").write_text(page, encoding="utf-8")
    print(json.dumps({"outputs": len(cases), "api_consistent": passed_api, "media_passed": passed_media,
                      "png_count": summary["png_count"], "unique_png": len(unique_png), "acceptance": "BLOCKED"}, ensure_ascii=False))


if __name__ == "__main__":
    main()
