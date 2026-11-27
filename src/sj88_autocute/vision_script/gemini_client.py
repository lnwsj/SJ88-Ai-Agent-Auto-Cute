"""Shared Gemini `generateContent` client with key-ring failover and JSON repair parsing."""
from __future__ import annotations

import json
import time
from typing import Any

import httpx

from ..config import ApiKeyRing


GEMINI_MODELS_BASE = "https://generativelanguage.googleapis.com/v1beta/models"


_SAFETY_CATEGORIES = (
    "HARM_CATEGORY_HARASSMENT",
    "HARM_CATEGORY_HATE_SPEECH",
    "HARM_CATEGORY_SEXUALLY_EXPLICIT",
    "HARM_CATEGORY_DANGEROUS_CONTENT",
)


_RETRYABLE_HTTP = {403, 408, 429, 500, 502, 503, 504}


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


FALLBACK_VISION_MODELS = ("gemini-2.5-flash", "gemini-2.5-flash-lite")


def _call_gemini_generate(
    model: str,
    payload: dict[str, Any],
    *,
    key_ring: ApiKeyRing,
    timeout: float = 28.0,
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
            attempts = key_ring.ordered_attempts()
            for attempt_idx, (key_slot, api_key) in enumerate(attempts):
                try:
                    res = client.post(url, headers={"x-goog-api-key": api_key}, json=req_body)
                except httpx.RequestError as exc:
                    last_error = f"{active_model} key#{key_slot + 1} network error: {key_ring.redact(exc)}"
                    # Timeout on an overloaded model -> switch model promptly instead of blocking all keys
                    if isinstance(exc, httpx.TimeoutException):
                        break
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
                    return text, key_slot + 1, active_model

                try:
                    msg = res.json().get("error", {}).get("message", res.text)
                except Exception:
                    msg = res.text
                last_error = f"{active_model} key#{key_slot + 1} HTTP {res.status_code}: {key_ring.redact(msg)}"
                # 503 high demand affects the whole model across keys -> fail over to next model immediately
                if res.status_code == 503:
                    break
                if res.status_code in _RETRYABLE_HTTP:
                    if attempt_idx + 1 < len(attempts):
                        time.sleep(1.0)
                    continue
                break

    raise RuntimeError(f"Gemini Vision ล้มเหลวทุกคีย์/โมเดล: {last_error}")
