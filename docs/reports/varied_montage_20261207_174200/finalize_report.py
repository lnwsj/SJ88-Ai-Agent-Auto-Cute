"""Insert the actual evidence-validator verdict after the report files exist."""
from __future__ import annotations

import json
from pathlib import Path

REPORT = Path(__file__).resolve().parent
validator = json.loads((REPORT / "logs/evidence_validator.json").read_text(encoding="utf-8"))
summary_path = REPORT / "summary.json"
summary = json.loads(summary_path.read_text(encoding="utf-8"))
summary["checks_passed"] = validator["checks_passed"]
summary["checks_total"] = validator["checks_total"]
summary["critical_errors"] = validator["critical_errors"]
summary["pair_completeness_percent"] = validator["pair_completeness"]
summary["pair_consistency_percent"] = validator["pair_consistency"]
summary["evidence_validator"] = {"verdict": validator["verdict"], "exit_code": 2, "result_file": "logs/evidence_validator.json"}
delivery = json.loads((REPORT / "delivery_manifest.json").read_text(encoding="utf-8"))
summary["delivery"] = {
    "archive": delivery["archive"], "sha256": delivery["archive_sha256"],
    "verified_videos": sum(item["match"] for item in delivery["videos"]),
}
summary["gates"] = {
    "pair_completeness_100_percent": validator["pair_completeness"] == 100,
    "pair_consistency_100_percent": validator["pair_consistency"] == 100,
    "checks_passed_equals_total": validator["checks_passed"] == validator["checks_total"],
    "critical_errors_zero": validator["critical_errors"] == 0,
    "all_required_artifacts_exist": False,
}
summary_path.write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
md_path = REPORT / "report.md"
md = md_path.read_text(encoding="utf-8")
md += f"\nEvidence validator: **{validator['verdict']}**, checks **{validator['checks_passed']}/{validator['checks_total']}**, critical_errors **{validator['critical_errors']}**, pair completeness/consistency **{validator['pair_completeness']}%/{validator['pair_consistency']}%**. รายละเอียด `logs/evidence_validator.json`\n"
md += f"\nไฟล์ ZIP: `{delivery['archive']}`; SHA256 `{delivery['archive_sha256']}`; ตรวจ SHA256 วิดีโอใน ZIP ตรงกับไฟล์จริง **{sum(item['match'] for item in delivery['videos'])}/6** (`delivery_manifest.json`).\n"
md_path.write_text(md, encoding="utf-8")
html_path = REPORT / "report.html"
page = html_path.read_text(encoding="utf-8")
page = page.replace("ยังไม่มี Browser UI screenshots 30 ภาพ จึงจับคู่ UI/API ไม่ได้ แม้ผล API และ media ผ่าน", f"ยังไม่มี Browser UI screenshots 30 ภาพ จึงจับคู่ UI/API ไม่ได้ แม้ผล API และ media ผ่าน; evidence validator {validator['checks_passed']}/{validator['checks_total']}, critical_errors {validator['critical_errors']}")
page = page.replace("<h2>เฟรมจริง output 1</h2>", '<h2>เฟรมจริง output 1</h2><p><a href="output/SJ88_10shots_6videos.zip">ZIP ทั้ง 6 วิดีโอ (ตรวจ SHA256 แล้ว)</a></p>')
html_path.write_text(page, encoding="utf-8")
print(json.dumps({"verdict": validator["verdict"], "checks_passed": validator["checks_passed"], "checks_total": validator["checks_total"], "critical_errors": validator["critical_errors"]}))
