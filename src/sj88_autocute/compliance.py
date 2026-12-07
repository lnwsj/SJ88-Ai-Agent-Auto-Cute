"""Thai E-Commerce Ad Compliance Guard (TikTok Shop, Shopee Video, Thai FDA / อย.) + Auto-Safe Rewrite."""
from __future__ import annotations

import json
import re
from typing import Any

from .config import ApiKeyRing, vision_model
from .vision_script import _call_gemini_generate, _parse_json

COMPLIANCE_PROFILES = ("none", "tiktok_shop", "shopee", "fda_th", "all")

# (rule_id, severity, regex_pattern, Thai explanation / safe alternative)
_FDA_RULES: tuple[tuple[str, str, re.Pattern[str], str], ...] = (
    ("fda_medical_cure", "block", re.compile(r"(?:หายขาด|รักษาโรค|รักษาหาย|แก้โรค|ต้านมะเร็ง|ป้องกันโรค)"),
     "ห้ามอ้างสรรพคุณรักษาโรค/หายขาดตามกฎ อย. — ปรับเป็น 'ช่วยดูแล' หรือ 'เหมาะสำหรับผู้ที่ใส่ใจ'"),
    ("fda_instant_result", "block", re.compile(r"(?:ขาวถาวร|ผอมทันที|ลดน้ำหนักทันใจ|เห็นผลใน\s*\d+\s*(?:วัน|ชม\.?|ชั่วโมง|นาที)|เห็นผลทันที)"),
     "ห้ามอ้างผลลัพธ์ถาวรหรือเห็นผลทันใจ — ปรับเป็น 'ช่วยบำรุงให้ดูดีขึ้นอย่างเป็นธรรมชาติ'"),
    ("fda_absolute_claim", "block", re.compile(r"(?:การันตีผล\s*100%|ปลอดภัย\s*100%|ดีที่สุดในโลก|อันดับ\s*1\s*ของโลก|ไม่มีผลข้างเคียง\s*100%)"),
     "ห้ามอ้างอิงผล 100% หรือที่สุดในโลกโดยไม่มีเอกสารรับรอง — ใช้คำรีวิวจากความรู้สึกจริง"),
    ("fda_overclaim_warn", "warn", re.compile(r"(?:100%|รับประกันผล|ดีที่สุด|ถูกที่สุด|ไม่มีผลข้างเคียง)"),
     "คำเสี่ยงโอเวอร์เคลม — ควรเลี่ยงหรือระบุเงื่อนไขตามจริง"),
)

_TIKTOK_SHOP_RULES: tuple[tuple[str, str, re.Pattern[str], str], ...] = (
    ("tt_offplatform_redirect", "block", re.compile(r"(?i)(?:แอดไลน์|add\s*line|@line|line\s*id|ทักแชท|ทักอินบ็อกซ์|อินบ็อกซ์|\binbox\b|โทรสั่ง|โอนเงิน|โอนตรง)"),
     "TikTok Shop ห้ามชวนออกนอกแอป (แอดไลน์/ทักแชท/โอนตรง) — เปลี่ยนเป็น 'กดตะกร้าเหลือง'"),
    ("tt_competitor_platform", "block", re.compile(r"(?i)(?:ช้อปปี้|\bshopee\b|ลาซาด้า|\blazada\b|เฟซบุ๊ก|\bfacebook\b)"),
     "TikTok Shop ลดการมองเห็นหากกล่าวถึงแพลตฟอร์มคู่แข่ง — ตัดชื่อแพลตฟอร์มอื่นออก"),
    ("tt_urgency_warn", "warn", re.compile(r"(?:จำนวนจำกัดวันนี้วันเดียว|หมดแล้วหมดเลยวันนี้|ลิงก์หน้าโปรไฟล์)"),
     "คำเร่งปิดการขาย/ลิงก์โปรไฟล์อาจถูกตรวจเข้มบน TikTok Shop"),
)

_SHOPEE_RULES: tuple[tuple[str, str, re.Pattern[str], str], ...] = (
    ("sp_offplatform_redirect", "block", re.compile(r"(?i)(?:แอดไลน์|add\s*line|@line|line\s*id|ทักเฟส|โอนตรง)"),
     "Shopee Video ห้ามพาผู้ซื้อออกนอกระบบ — เปลี่ยนเป็น 'กดตะกร้าส้มเลย'"),
    ("sp_competitor_platform", "block", re.compile(r"(?i)(?:ติ๊กต็อก|ติ๊กต๊อก|\btiktok\b|ลาซาด้า|\blazada\b)"),
     "หลีกเลี่ยงชื่อแพลตฟอร์มคู่แข่งบน Shopee Video"),
)


def _rules_for_profile(profile: str) -> list[tuple[str, str, re.Pattern[str], str]]:
    key = (profile or "none").strip().lower()
    if key == "none":
        return []
    if key == "fda_th":
        return list(_FDA_RULES)
    if key == "tiktok_shop":
        return list(_FDA_RULES) + list(_TIKTOK_SHOP_RULES)
    if key == "shopee":
        return list(_FDA_RULES) + list(_SHOPEE_RULES)
    if key == "all":
        return list(_FDA_RULES) + list(_TIKTOK_SHOP_RULES) + list(_SHOPEE_RULES)
    return list(_FDA_RULES)


def audit_compliance(
    fields: dict[str, Any],
    *,
    profile: str = "tiktok_shop",
) -> dict[str, Any]:
    """Scan script, cover lines, callouts, end-card, and social copy against Thai ad-compliance rules."""
    key = (profile or "none").strip().lower()
    rules = _rules_for_profile(key)
    if not rules:
        return {"profile": "none", "passed": True, "blocker_count": 0, "warning_count": 0, "violations": []}

    flat: list[tuple[str, str]] = []
    for fname, val in fields.items():
        if isinstance(val, str) and val.strip():
            flat.append((fname, val))
        elif isinstance(val, list):
            for idx, item in enumerate(val):
                if isinstance(item, str) and item.strip():
                    flat.append((f"{fname}[{idx}]", item))
                elif isinstance(item, dict) and str(item.get("text") or "").strip():
                    flat.append((f"{fname}[{idx}]", str(item["text"])))
        elif isinstance(val, dict):
            for sub_k, sub_v in val.items():
                if isinstance(sub_v, str) and sub_v.strip():
                    flat.append((f"{fname}.{sub_k}", sub_v))

    violations: list[dict[str, Any]] = []
    seen: set[tuple[str, str, str]] = set()
    for fname, text in flat:
        for rule_id, severity, pattern, advice in rules:
            for m in pattern.finditer(text):
                matched = m.group(0).strip()
                sig = (fname, rule_id, matched.lower())
                if sig in seen:
                    continue
                seen.add(sig)
                violations.append({
                    "field": fname,
                    "rule_id": rule_id,
                    "severity": severity,
                    "match": matched,
                    "advice": advice,
                })

    blockers = [v for v in violations if v["severity"] == "block"]
    warnings = [v for v in violations if v["severity"] != "block"]
    return {
        "profile": key,
        "passed": len(blockers) == 0,
        "blocker_count": len(blockers),
        "warning_count": len(warnings),
        "violations": violations,
    }


def auto_rewrite_compliant(
    *,
    script: str,
    cover_lines: list[str],
    callouts: list[dict[str, Any]],
    end_card: str = "",
    profile: str = "tiktok_shop",
    key_ring: ApiKeyRing | None = None,
) -> dict[str, Any]:
    """Rewrite flagged copy into policy-safe Thai creator wording via Gemini before spending TTS."""
    audit_before = audit_compliance(
        {"script": script, "cover_lines": cover_lines, "callouts": callouts, "end_card": end_card},
        profile=profile,
    )
    if audit_before["passed"] or not audit_before["violations"]:
        return {
            "rewritten": False,
            "script": script,
            "cover_lines": cover_lines,
            "callouts": callouts,
            "end_card": end_card,
            "audit": audit_before,
        }

    ring = key_ring or ApiKeyRing()
    issues_txt = "\n".join(f"- [{v['field']}] พบคำต้องห้าม '{v['match']}' ({v['advice']})" for v in audit_before["violations"])
    prompt = f"""ปรับแก้ข้อความรีวิวสินค้าภาษาไทยด้านล่างให้ผ่านกฎโฆษณาของ {profile} และ อย. ไทย 100% โดยยังคงความน่าสนใจและความยาวใกล้เคียงเดิม

ปัญหาที่ตรวจพบ:
{issues_txt}

ข้อมูลเดิม (JSON):
{json.dumps({"script": script, "cover_lines": cover_lines, "callout_texts": [c.get("text", "") for c in callouts], "end_card": end_card}, ensure_ascii=False)}

ตอบกลับเป็น JSON รูปแบบนี้เท่านั้น:
{{
  "script": "บทพากย์ใหม่ที่ปลอดภัยและเป็นธรรมชาติ",
  "cover_lines": ["บรรทัด 1", "บรรทัด 2", "บรรทัด 3"],
  "callout_texts": ["ป้าย 1", ...],
  "end_card": "ข้อความปุ่ม CTA ใหม่"
}}"""
    payload = {
        "contents": [{"parts": [{"text": prompt}]}],
        "generationConfig": {
            "responseMimeType": "application/json",
            "temperature": 0.35,
            "maxOutputTokens": 1536,
            "thinkingConfig": {"thinkingBudget": 0},
        },
    }
    raw_text, _, _ = _call_gemini_generate(vision_model(), payload, key_ring=ring, timeout=22.0)
    data = _parse_json(raw_text)

    new_script = str(data.get("script") or script).strip()
    new_cover = [str(x).strip() for x in (data.get("cover_lines") or cover_lines) if str(x).strip()][:3]
    new_ctexts = data.get("callout_texts") or []
    new_callouts = []
    for idx, c in enumerate(callouts):
        copy = dict(c)
        if idx < len(new_ctexts) and str(new_ctexts[idx]).strip():
            rewritten_text = str(new_ctexts[idx]).strip()[:36]
            if copy.get("art_path") and rewritten_text != str(copy.get("text") or "").strip():
                raise ValueError("ข้อความถูกแก้หลังสร้าง PNG แล้ว กรุณาเจนภาพข้อความใหม่ให้ตรงกับข้อความที่แก้")
            copy["text"] = rewritten_text
        new_callouts.append(copy)
    new_end = str(data.get("end_card") if data.get("end_card") is not None else end_card).strip()

    audit_after = audit_compliance(
        {"script": new_script, "cover_lines": new_cover, "callouts": new_callouts, "end_card": new_end},
        profile=profile,
    )
    return {
        "rewritten": True,
        "script": new_script,
        "cover_lines": new_cover,
        "callouts": new_callouts,
        "end_card": new_end,
        "audit_before": audit_before,
        "audit": audit_after,
    }
