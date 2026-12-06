"""Gemini 3.8 Flash Vision -> Thai product-review script, cover lines, and visual callouts.

Combines Voice8's proven prompts:
- `app/v6_auto_product_review.py` (anti-hallucination, direct viewer-facing Thai review voice)
- `app/video_routes.py` (frame-ordered narration + cover_lines JSON + safety retry)
- Visual callout extraction ("เติมตัวหนังสือตามภาพ") synced to what's actually visible in the frames
"""
from __future__ import annotations

import base64
import json
from pathlib import Path
import time
from typing import Any

import httpx

from .config import ApiKeyRing, vision_model
from .contracts import VisionResult

GEMINI_MODELS_BASE = "https://generativelanguage.googleapis.com/v1beta/models"

# Thai read-aloud speed calibrated for Gemini 3.8 Flash TTS (~13.5-15 chars/sec)
CHARS_PER_SEC = 14.5

HOOK_FRAMEWORKS: dict[str, dict[str, str]] = {
    "auto": {
        "name": "อัตโนมัติ (หยุดนิ้วแบบธรรมชาติ)",
        "instruction": "เปิดประโยคแรกให้ดึงความสนใจทันทีแบบครีเอเตอร์คุยกับเพื่อน หลีกเลี่ยงการเปิดด้วยชื่อแบรนด์แบบโฆษณาแข็ง ๆ",
    },
    "pain_to_payoff": {
        "name": "จี้ปัญหา → แก้ทันที",
        "instruction": "เปิด 2 วินาทีแรกด้วยการจี้ปัญหาที่คนดูเจอบ่อย (เช่น เบื่อเมนูเดิม ๆ จืด ๆ / ขี้เกียจปรุงยุ่งยาก) แล้วเฉลยทันทีว่าสินค้านี้แก้จบในขั้นตอนเดียว",
    },
    "curiosity_gap": {
        "name": "ชวนสงสัย (Curiosity Gap)",
        "instruction": "เปิดด้วยคำถามหรือความลับชวนสงสัยที่ทำให้คนดูต้องหยุดดูต่อเพื่อรอคำตอบ (เช่น ทำไมจานนี้ถึงฉ่ำเหมือนร้านดังได้ในไม่กี่วิ?) แล้วค่อยเฉลยชื่อสินค้า",
    },
    "challenge": {
        "name": "ท้าทายสายตัวจริง",
        "instruction": "เปิดด้วยการท้าทายกลุ่มเป้าหมายตรง ๆ แบบสนุกเร้าใจ (เช่น สายแซ่บกล้าลองไหม?! / ใครชอบรสจัดห้ามพลาด!) แล้วชูจุดพีคของสินค้าทันที",
    },
    "secret_hack": {
        "name": "สูตรลับ / แฮ็กชีวิตง่าย",
        "instruction": "เปิดแบบแชร์สูตรลับหรือทริคเด็ดที่ทำตามได้ง่ายมาก (เช่น สูตรลับเมนูเด็ดแบบไม่ต้องปรุงเพิ่ม แค่มีซองนี้ติดครัว!) แล้วโชว์ผลลัพธ์น่าใช้",
    },
    "pov_story": {
        "name": "เล่าเรื่อง POV ใกล้ตัว",
        "instruction": "เปิดด้วยสถานการณ์ POV ใกล้ตัวที่คนดูอินตามได้ทันที (เช่น เมื่ออยากกินของอร่อยตอนดึกแต่ไม่อยากรอนาน...) แล้วพาเข้าสู่ตัวสินค้าอย่างเนียน",
    },
}

_SAFETY_CATEGORIES = (
    "HARM_CATEGORY_HARASSMENT",
    "HARM_CATEGORY_HATE_SPEECH",
    "HARM_CATEGORY_SEXUALLY_EXPLICIT",
    "HARM_CATEGORY_DANGEROUS_CONTENT",
)
_RETRYABLE_HTTP = {403, 408, 429, 500, 502, 503, 504}

REVIEW_AND_VISUAL_PROMPT = """นี่คือเฟรมที่ตัดมาจากคลิปวิดีโอตามลำดับเวลา (เฟรมแรก = ต้นคลิป, เฟรมสุดท้าย = ท้ายคลิป)

วิเคราะห์ทุกเฟรมและอ่านข้อความบนฉลาก/ซองสินค้าทั้งหมดเงียบ ๆ ก่อนตอบ แล้วสร้างข้อมูลภาษาไทยสำหรับทำคลิปสั้น TikTok/Reels แบบรีวิวสินค้าที่ฟังเป็นธรรมชาติ ชวนดู น่ากิน/น่าใช้ และตรงกับภาพจริง 100%

ตอบกลับเป็น JSON รูปแบบนี้เท่านั้น (ห้ามใส่ markdown หรือคำอธิบายนอก JSON):
{{
  "product_name": "ชื่อสินค้าและแบรนด์ที่อ่านได้จริงจากภาพ",
  "script": "บทพากย์เสียงภาษาไทยต่อเนื่องสำหรับอ่านออกเสียง",
  "cover_lines": ["หัวข้อเปิดสั้นเด่น", "จุดเด่นที่เห็นจริง", "คำปิดสั้น ๆ"],
  "visual_callouts": [
    {{"start": 3.2, "end": 6.6, "text": "ป้ายสั้นตรงกับภาพช่วงที่ 1"}},
    {{"start": 6.8, "end": 10.2, "text": "ป้ายสั้นจุดเด่นจากฉลากช่วงที่ 2"}},
    {{"start": 10.4, "end": 13.8, "text": "ป้ายสั้นชวนลองช่วงท้าย"}}
  ],
  "product_boxes": [
    {{"label": "ซองสินค้า/โลโก้", "box": [0.28, 0.14, 0.80, 0.54]}},
    {{"label": "จานอาหาร/ตัวสินค้าเด่น", "box": [0.10, 0.54, 0.92, 0.90]}}
  ],
  "social_pack": {{
    "tiktok_caption": "แคปชันสั้นชวนดูพร้อมโพสต์ TikTok ไม่เกิน 140 ตัวอักษร",
    "reels_caption": "แคปชันโพสต์ Instagram Reels/Facebook ชวนลอง",
    "youtube_title": "ชื่อคลิป YouTube Shorts ไม่เกิน 70 ตัวอักษร",
    "hashtags": ["#รีวิวของอร่อย", "#ป้ายยาของกิน", "#TikTokพากิน", "#ซอสเคลือบไก่"],
    "pinned_comment_cta": "คอมเมนต์ปักหมุดชวนคุยหรือถามคนดู"
  }}
}}

ข้อกำหนดของ script (อ้างอิงแนวทาง Voice8 V6 Product Review):
- โทน: {tone}
- คลิปยาว {duration} วินาที เขียนบทให้อ่านจบพอดีและไม่ยาวเกินคลิป: ความยาวเป้าหมายประมาณ {min_chars}–{max_chars} ตัวอักษร (นับทุกตัวอักษร ห้ามเกิน {max_chars} ตัวอักษร)
- เปิด 3 วินาทีแรกด้วยประโยคฮุกที่ดึงดูด คุยกับคนดูโดยตรงแบบครีเอเตอร์รีวิวจริง
- ระบุชื่อสินค้า แบรนด์ สูตร และจุดเด่นที่ยืนยันได้จริงจากฉลากและภาพในคลิป เช่น ถ้าเป็นอาหาร/ซอส ให้ชูความฉ่ำ ความหอม รสเผ็ดเข้ม และความทำง่ายตามที่ฉลากระบุ
- เว้นวรรคตามจังหวะหายใจธรรมชาติของภาษาไทย เพื่อให้ TTS พากย์ได้จังหวะดีและซับตัดบรรทัดสวย
- ห้ามเล่าว่า "ในคลิปนี้เห็น..." หรือ "มีมือถืออยู่..." ให้พูดรีวิวสินค้าตรง ๆ กับคนดู
- ห้ามเดาราคา โปรโมชัน ส่วนลด หรือสรรพคุณที่ไม่ได้เห็นบนฉลาก
- ห้ามใส่เวลากำกับ ห้ามใส่ "ผู้พากย์:" ห้ามใส่ emoji ห้ามใส่ markdown

ข้อกำหนดของ cover_lines (ปกเปิดคลิป 3 วินาทีแรก):
- เขียน {cover_line_count} บรรทัด สั้น กระชับ อ่านจบในพริบตา บรรทัดละไม่เกิน {cover_char_limit} ตัวอักษร (3–6 พยางค์ต่อบรรทัดจะสวยมาก)
- ใช้ชื่อสินค้า/สูตร/จุดเด่นจริงจากภาพ เช่น บรรทัด 1 = จุดเด่นหรือชื่อสินค้า, บรรทัด 2 = สูตรหรือคีย์เวิร์ดเด่น, บรรทัด 3 = วิธีใช้หรือจุดขายสั้น ๆ

ข้อกำหนดของ visual_callouts (เติมตัวหนังสือ/ป้ายจุดเด่นตามภาพหลังปก 3 วิ):
- สร้าง {callout_count} ป้ายสั้น ๆ แต่ละป้ายไม่เกิน 24 ตัวอักษร เริ่มหลังวินาที 3.2 และจบก่อนคลิปหมดอย่างน้อย 1 วินาที ไม่ทับซ้อนเวลากัน
- ข้อความต้องสอดคล้องกับสิ่งที่มองเห็นจริงในภาพช่วงเวลานั้น ๆ

ข้อกำหนดของ product_boxes (กรอบตำแหน่งสินค้า/โลโก้ในพิกัด 0.0–1.0 แบบ [x1, y1, x2, y2]):
- ระบุ 1–2 กรอบหลักที่ห้ามให้ป้ายข้อความบัง (เช่น โลโก้/ชื่อสินค้าบนซอง และตัวสินค้า/จานอาหารเด่น)
- ถ้าไม่ชัดให้คืน []{extra}"""


def _parse_json(text: str) -> dict[str, Any]:
    cleaned = text.strip()
    if cleaned.startswith("```"):
        parts = cleaned.split("```")
        if len(parts) >= 2:
            cleaned = parts[1]
            if cleaned.lower().startswith("json"):
                cleaned = cleaned[4:]
    cleaned = cleaned.strip()
    try:
        parsed = json.loads(cleaned)
        if isinstance(parsed, dict):
            return parsed
    except json.JSONDecodeError:
        start, end = cleaned.find("{"), cleaned.rfind("}")
        if start >= 0 and end > start:
            parsed = json.loads(cleaned[start:end + 1])
            if isinstance(parsed, dict):
                return parsed
    raise RuntimeError(f"Gemini ส่งข้อมูลที่ไม่ใช่ JSON: {text[:240]}")


FALLBACK_VISION_MODELS = ("gemini-3.5-flash-lite", "gemini-2.5-flash")


def _call_gemini_generate(
    model: str,
    payload: dict[str, Any],
    *,
    key_ring: ApiKeyRing,
    timeout: float = 30.0,
) -> tuple[str, int, str]:
    req_body = {
        **payload,
        "safetySettings": [
            {"category": cat, "threshold": "BLOCK_ONLY_HIGH"}
            for cat in _SAFETY_CATEGORIES
        ],
    }
    models_to_try = [model] + [m for m in FALLBACK_VISION_MODELS if m != model]
    last_error = "ไม่สามารถเรียก Gemini API ได้"

    with httpx.Client(timeout=httpx.Timeout(timeout, connect=8.0)) as client:
        for active_model in models_to_try:
            url = f"{GEMINI_MODELS_BASE}/{active_model}:generateContent"
            model_body = req_body
            if "lite" in active_model.lower() and isinstance(req_body.get("generationConfig"), dict) and "thinkingConfig" in req_body["generationConfig"]:
                gc = dict(req_body["generationConfig"])
                gc.pop("thinkingConfig", None)
                model_body = {**req_body, "generationConfig": gc}
            try:
                attempts = key_ring.ordered_attempts(max_wait=5.0)
            except RuntimeError as exc:
                last_error = str(exc)
                continue
            overload_hits = 0
            for attempt_idx, (key_slot, api_key) in enumerate(attempts):
                if not key_ring.is_available(key_slot):
                    continue
                try:
                    res = client.post(url, headers={"x-goog-api-key": api_key}, json=model_body)
                except httpx.RequestError as exc:
                    last_error = f"{active_model} key#{key_slot + 1} network error: {key_ring.redact(exc)}"
                    wait = key_ring.mark_unavailable(key_slot)
                    # Try several keys before switching model on transient timeout
                    if isinstance(exc, httpx.TimeoutException):
                        overload_hits += 1
                        if overload_hits >= 10:
                            break
                    if attempt_idx + 1 < len(attempts):
                        time.sleep(min(wait, 0.5))
                    continue

                if res.status_code == 200:
                    data = res.json()
                    cand = (data.get("candidates") or [{}])[0]
                    finish = cand.get("finishReason")
                    parts = (cand.get("content") or {}).get("parts") or []
                    text = "".join(p.get("text", "") for p in parts).strip()
                    if finish == "PROHIBITED_CONTENT":
                        raise PermissionError("PROHIBITED_CONTENT")
                    if not text:
                        last_error = f"{active_model} key#{key_slot + 1} empty response (finishReason={finish})"
                        continue
                    key_ring.mark_success(key_slot)
                    return text, key_slot + 1, active_model

                try:
                    msg = res.json().get("error", {}).get("message", res.text)
                except Exception:
                    msg = res.text
                last_error = f"{active_model} key#{key_slot + 1} HTTP {res.status_code}: {key_ring.redact(msg)}"
                # Key-specific 400/401/404 (e.g. Vertex AQ.* key vs AI Studio AIza* key)
                if res.status_code in {400, 401, 404}:
                    key_ring.mark_invalid(key_slot)
                    continue
                # 503 high demand can be key/region-specific -> cool the slot, try next key
                if res.status_code == 503:
                    overload_hits += 1
                    wait = key_ring.mark_unavailable(key_slot)
                    if overload_hits >= 10:
                        break
                    if attempt_idx + 1 < len(attempts):
                        time.sleep(min(wait, 0.5))
                    continue
                if res.status_code == 429:
                    wait = key_ring.mark_rate_limited(key_slot, response=res)
                    if attempt_idx + 1 < len(attempts):
                        time.sleep(min(wait, 2.0))
                    continue
                if res.status_code in _RETRYABLE_HTTP:
                    wait = key_ring.mark_unavailable(key_slot)
                    if attempt_idx + 1 < len(attempts):
                        time.sleep(min(wait, 1.0))
                    continue
                break

    raise RuntimeError(f"Gemini Vision ล้มเหลวทุกคีย์/โมเดล: {last_error}")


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
) -> VisionResult:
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

    result: VisionResult = {
        "product_name": product_name,
        "script": script,
        "cover_lines": cover_lines,
        "visual_callouts": clean_callouts,  # type: ignore[typeddict-item]
        "product_boxes": product_boxes,  # type: ignore[typeddict-item]
        "social_pack": social_pack,  # type: ignore[typeddict-item]
        "variants": parsed_variants,  # type: ignore[typeddict-item]
        "chars": len(script),
        "estimated_seconds": round(len(script) / CHARS_PER_SEC, 1),
        "model": actual_model,
        "api_key_slot": key_slot,
        "frames_used": len(frame_paths),
    }
    return result
