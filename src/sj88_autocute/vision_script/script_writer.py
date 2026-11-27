"""Gemini Vision analysis: Thai script, cover lines, callouts, product ROIs and social pack."""
from __future__ import annotations

import base64
from pathlib import Path
from typing import Any

from ..config import ApiKeyRing, vision_model

from .gemini_client import _call_gemini_generate, _parse_json
from .prompts import HOOK_FRAMEWORKS, REVIEW_AND_VISUAL_PROMPT


# Thai read-aloud speed calibrated for Gemini 3.8 Flash TTS (~13.5-15 chars/sec)
CHARS_PER_SEC = 14.5


def parse_dialogue_turns(script: str) -> list[tuple[str, str]]:
    """Parse 2-speaker `A:` / `B:` dialogue lines into ordered `(speaker, line)` turns."""
    import re

    turns: list[tuple[str, str]] = []
    for raw_line in str(script or "").splitlines():
        line = raw_line.strip()
        if not line:
            continue
        m = re.match(r"^([ABab])\s*[:：\-]\s*(.+)$", line)
        if m:
            turns.append((m.group(1).upper(), m.group(2).strip()))
        elif turns:
            sp, prev = turns[-1]
            turns[-1] = (sp, f"{prev} {line}".strip())
    return turns


def strip_dialogue_markers(script: str) -> str:
    """Return clean spoken/display text with `A:` / `B:` labels removed."""
    turns = parse_dialogue_turns(script)
    if len(turns) >= 2:
        return " ".join(text for _sp, text in turns if text).strip()
    return str(script or "").strip()


def tighten_script_to_fit(
    script: str,
    max_chars: int,
    *,
    model: str | None = None,
    key_ring: ApiKeyRing | None = None,
) -> str:
    """Fast 1-shot rewrite to tighten an overlong Thai review script to fit target video duration."""
    ring = key_ring or ApiKeyRing()
    selected_model = (model or vision_model()).strip()
    prompt = (
        f"ย่อบทพากย์รีวิวสินค้าภาษาไทยด้านล่างให้กระชับและเป็นธรรมชาติ "
        f"โดยคงชื่อสินค้า สูตร และจุดเด่นสำคัญไว้ครบ แต่ความยาวต้องไม่เกิน {max_chars} ตัวอักษร "
        f"(ตอบกลับเฉพาะบทพากย์ล้วน ห้ามใส่คำอธิบายหรือเครื่องหมายคำพูด):\n\n{script}"
    )
    payload = {
        "contents": [{"parts": [{"text": prompt}]}],
        "generationConfig": {"temperature": 0.4, "maxOutputTokens": 512, "thinkingConfig": {"thinkingBudget": 0}},
    }
    text, _, _ = _call_gemini_generate(selected_model, payload, key_ring=ring, timeout=20.0)
    cleaned = " ".join(text.strip().strip('"').strip("'").split())
    return cleaned or script


def _clean_callouts(raw_callouts: Any, dur: float, limit: int) -> list[dict[str, Any]]:
    callouts: list[dict[str, Any]] = []
    for item in (raw_callouts or []):
        if not isinstance(item, dict):
            continue
        text = " ".join(str(item.get("text") or "").split()).strip()
        if not text:
            continue
        try:
            start = float(item.get("start", 0))
            end = float(item.get("end", 0))
        except (TypeError, ValueError):
            continue
        start = max(3.15, min(dur - 0.8, start))
        end = max(start + 1.2, min(dur - 0.25, end))
        if end > start + 0.5:
            callouts.append({"start": round(start, 2), "end": round(end, 2), "text": text[:36]})

    callouts.sort(key=lambda c: c["start"])
    clean_callouts: list[dict[str, Any]] = []
    for item in callouts:
        if clean_callouts and item["start"] < clean_callouts[-1]["end"] + 0.15:
            item["start"] = round(clean_callouts[-1]["end"] + 0.15, 2)
        if item["end"] - item["start"] >= 1.0:
            clean_callouts.append(item)
    return clean_callouts[:limit]


def _clean_social_pack(raw: Any, product_name: str, cover_lines: list[str]) -> dict[str, Any]:
    sp = raw if isinstance(raw, dict) else {}
    title_fallback = " ".join(cover_lines[:2]).strip() or product_name or "รีวิวสินค้าเด็ด"
    hashtags = [
        (h if h.startswith("#") else f"#{h}")
        for h in (sp.get("hashtags") or [])
        if isinstance(h, str) and h.strip()
    ][:8]
    if not hashtags:
        hashtags = ["#รีวิวสินค้า", "#ป้ายยา", "#ของดีบอกต่อ", "#TikTokป้ายยา"]
    return {
        "tiktok_caption": str(sp.get("tiktok_caption") or title_fallback).strip()[:220],
        "reels_caption": str(sp.get("reels_caption") or sp.get("tiktok_caption") or title_fallback).strip()[:260],
        "youtube_title": str(sp.get("youtube_title") or title_fallback).strip()[:90],
        "hashtags": hashtags,
        "pinned_comment_cta": str(sp.get("pinned_comment_cta") or "ใครลองแล้วชอบรสไหน คอมเมนต์บอกกันหน่อยน้า!").strip()[:180],
    }


def analyze_frames_and_write_script(
    frame_paths: list[Path],
    duration: float,
    *,
    tone: str = "รีวิวสายกิน/ขายของ สดใส เป็นกันเอง น่าลอง",
    note: str = "",
    length_scale: float = 0.88,
    cover_line_count: int = 3,
    callout_count: int = 3,
    variants: int = 1,
    dialogue: bool = False,
    hook_framework: str = "auto",
    loop_ending: bool = False,
    model: str | None = None,
    key_ring: ApiKeyRing | None = None,
) -> dict[str, Any]:
    """Send ordered video frames to Gemini Vision and get script, cover, callouts, product ROIs, social pack & optional Hook A/B/C variants."""
    if not frame_paths:
        raise ValueError("ต้องมีอย่างน้อย 1 เฟรมสำหรับวิเคราะห์ภาพ")

    ring = key_ring or ApiKeyRing()
    selected_model = (model or vision_model()).strip()
    dur = max(4.0, float(duration))
    scale = max(0.55, min(1.15, float(length_scale)))
    max_chars = max(65, int(dur * CHARS_PER_SEC * scale))
    min_chars = max(45, int(max_chars * 0.72))
    cover_line_count = max(1, min(3, int(cover_line_count)))
    cover_char_limit = 22 if cover_line_count == 3 else 28
    callout_count = max(0, min(5, int(callout_count)))
    n_variants = max(1, min(3, int(variants)))

    extra_lines: list[str] = []
    fw_key = (hook_framework or "auto").strip().lower()
    fw_spec = HOOK_FRAMEWORKS.get(fw_key, HOOK_FRAMEWORKS["auto"])
    extra_lines.append(f"- สูตรเปิดคลิป (Hook Framework = {fw_key}): {fw_spec['instruction']}")
    if loop_ending:
        extra_lines.append(
            "- โหมด Infinite Loop Ending: เขียนประโยคสุดท้ายให้เชื่อมต่อลื่นไหลกลับไปที่ประโยคแรกของบทพูดได้พอดี "
            "เมื่อคลิปวนเล่นซ้ำ (เช่น จบด้วย '...และนี่แหละคือเหตุผลว่า' เพื่อให้ต่อเข้าประโยคเปิดอย่างเนียน)"
        )
    if note.strip():
        extra_lines.append(f"- ข้อมูลเพิ่มเติมจากผู้ใช้: {note.strip()}")
    if dialogue:
        extra_lines.append(
            "- รูปแบบบทสนทนา 2 คน (Q&A ถาม-ตอบ): เขียนช่อง script สลับกัน 4 บรรทัดโดยขึ้นต้นด้วย `A: ` และ `B: ` "
            "(A ถามหรือเปิดฮุกสั้น ๆ, B ตอบรีวิวชูจุดเด่นและปิดชวนลอง) รวมทั้งหมดไม่เกินความยาวเป้าหมาย"
        )
    if n_variants > 1:
        extra_lines.append(
            f'- เพิ่มคีย์ "variants" เป็นอาเรย์ {n_variants} แบบสำหรับทำ Hook A/B Test จากคลิปเดียวกัน '
            f'(มุมต่างกัน เช่น สายอยากลอง/สายแก้ปัญหา/สายความคุ้ม) แต่ละรายการมี '
            f'{{"angle": "ชื่อมุมฮุกสั้น ๆ", "script": "...", "cover_lines": [...], "visual_callouts": [...]}} '
            f'โดยใช้ข้อเท็จจริงจากสินค้าจริงเท่านั้น'
        )
    extra = ("\n" + "\n".join(extra_lines)) if extra_lines else ""

    prompt = REVIEW_AND_VISUAL_PROMPT.format(
        tone=(tone or "รีวิวสินค้าสายมั่นใจ สดใส เป็นกันเอง").strip(),
        duration=round(dur, 1),
        min_chars=min_chars,
        max_chars=max_chars,
        cover_line_count=cover_line_count,
        cover_char_limit=cover_char_limit,
        callout_count=callout_count,
        extra=extra,
    )

    parts: list[dict[str, Any]] = [{"text": prompt}]
    for fpath in frame_paths:
        parts.append({
            "inlineData": {
                "mimeType": "image/jpeg",
                "data": base64.b64encode(fpath.read_bytes()).decode("ascii"),
            }
        })

    payload = {
        "contents": [{"parts": parts}],
        "generationConfig": {
            "responseMimeType": "application/json",
            "temperature": 0.78 if n_variants > 1 else 0.75,
            "maxOutputTokens": 3072 if n_variants > 1 else 2048,
            "thinkingConfig": {"thinkingBudget": 0},
        },
    }

    try:
        raw_text, key_slot, actual_model = _call_gemini_generate(selected_model, payload, key_ring=ring)
    except PermissionError:
        safer_prompt = prompt + "\n- เน้นบรรยายสินค้า ฉลาก และลักษณะอาหารที่เห็นตรง ๆ แบบสุภาพ"
        payload["contents"] = [{"parts": [{"text": safer_prompt}, *parts[1:]]}]
        payload["generationConfig"]["temperature"] = 0.25
        raw_text, key_slot, actual_model = _call_gemini_generate(selected_model, payload, key_ring=ring)

    data = _parse_json(raw_text)
    script = str(data.get("script") or "").strip().strip('"').strip()
    if not script:
        raise RuntimeError("Gemini ไม่ได้ส่งบทพากย์กลับมา")

    product_name = str(data.get("product_name") or "").strip()
    raw_cover = data.get("cover_lines") or []
    cover_lines = [str(x).strip() for x in raw_cover if str(x).strip()][:cover_line_count]
    clean_callouts = _clean_callouts(data.get("visual_callouts"), dur, callout_count)
    social_pack = _clean_social_pack(data.get("social_pack"), product_name, cover_lines)

    # Parse Hook A/B/C variants when requested
    parsed_variants: list[dict[str, Any]] = []
    for idx, v in enumerate((data.get("variants") or [])[:n_variants]):
        if not isinstance(v, dict):
            continue
        v_script = str(v.get("script") or "").strip().strip('"').strip()
        if not v_script:
            continue
        v_cover = [str(x).strip() for x in (v.get("cover_lines") or []) if str(x).strip()][:cover_line_count] or cover_lines
        v_callouts = _clean_callouts(v.get("visual_callouts"), dur, callout_count) or clean_callouts
        parsed_variants.append({
            "label": chr(ord("A") + idx),
            "angle": str(v.get("angle") or f"Hook {chr(ord('A') + idx)}").strip()[:48],
            "script": v_script,
            "cover_lines": v_cover,
            "visual_callouts": v_callouts,
        })
    if n_variants > 1 and not parsed_variants:
        parsed_variants = [{
            "label": "A",
            "angle": "Primary Hook",
            "script": script,
            "cover_lines": cover_lines,
            "visual_callouts": clean_callouts,
        }]

    # Parse normalized product bounding boxes [x1, y1, x2, y2]
    product_boxes: list[dict[str, Any]] = []
    for item in (data.get("product_boxes") or [])[:4]:
        if not isinstance(item, dict):
            continue
        box = item.get("box")
        if not isinstance(box, list) or len(box) != 4:
            continue
        try:
            x1, y1, x2, y2 = [max(0.0, min(1.0, float(v))) for v in box]
        except (TypeError, ValueError):
            continue
        if x2 - x1 >= 0.06 and y2 - y1 >= 0.06:
            product_boxes.append({
                "kind": "product",
                "label": str(item.get("label") or "product").strip()[:40],
                "box": [round(x1, 4), round(y1, 4), round(x2, 4), round(y2, 4)],
            })

    return {
        "product_name": product_name,
        "script": script,
        "cover_lines": cover_lines,
        "visual_callouts": clean_callouts,
        "product_boxes": product_boxes,
        "social_pack": social_pack,
        "variants": parsed_variants,
        "chars": len(script),
        "estimated_seconds": round(len(script) / CHARS_PER_SEC, 1),
        "model": actual_model,
        "api_key_slot": key_slot,
        "frames_used": len(frame_paths),
    }
