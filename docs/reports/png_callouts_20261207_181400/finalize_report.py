"""Record the validator's actual result after all report files are present."""
from __future__ import annotations

import json
from pathlib import Path

REPORT = Path(__file__).resolve().parent
result = json.loads((REPORT / "logs/evidence_validator.json").read_text(encoding="utf-8"))
path = REPORT / "summary.json"
summary = json.loads(path.read_text(encoding="utf-8"))
summary.update({"checks_passed": result["checks_passed"], "checks_total": result["checks_total"],
                "critical_errors": result["critical_errors"],
                "pair_completeness_percent": result["pair_completeness"],
                "pair_consistency_percent": result["pair_consistency"],
                "evidence_validator": {"verdict": result["verdict"], "exit_code": 2, "result_file": "logs/evidence_validator.json"},
                "gates": {"pair_completeness_100_percent": result["pair_completeness"] == 100,
                          "pair_consistency_100_percent": result["pair_consistency"] == 100,
                          "checks_passed_equals_total": result["checks_passed"] == result["checks_total"],
                          "critical_errors_zero": result["critical_errors"] == 0,
                          "all_required_artifacts_exist": False}})
path.write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
md = REPORT / "report.md"
md.write_text(md.read_text(encoding="utf-8") + f"\nEvidence validator: **{result['verdict']}**, checks **{result['checks_passed']}/{result['checks_total']}**, critical_errors **{result['critical_errors']}**, pair completeness/consistency **{result['pair_completeness']}%/{result['pair_consistency']}%** (`logs/evidence_validator.json`).\n", encoding="utf-8")
html_path = REPORT / "report.html"
page = html_path.read_text(encoding="utf-8")
page = page.replace("ไม่มี Browser UI screenshots 30 ภาพ จึงจับคู่ UI/API ไม่ได้ แม้ API และ media ผ่าน", f"ไม่มี Browser UI screenshots 30 ภาพ จึงจับคู่ UI/API ไม่ได้ แม้ API และ media ผ่าน; validator {result['checks_passed']}/{result['checks_total']}, critical_errors {result['critical_errors']}")
html_path.write_text(page, encoding="utf-8")
print(json.dumps({"verdict": result["verdict"], "checks": f"{result['checks_passed']}/{result['checks_total']}", "critical_errors": result["critical_errors"]}))
