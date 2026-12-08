"""Compose Gemini's verbatim transcript and point-in-time vocal events."""
from __future__ import annotations

import re


# Google's recommended English event tags for Gemini 3.8, including for Thai speech.
# https://aistudio.google.com/docs/speech-generation#vocal-bursts
VOCAL_EVENTS = frozenset("""
argh breath cackle cheer chuckle chuckles cough cry exhales gasp giggle groan growl
grunt grr hiss laugh laughter moan pant pff phew scream shout shriek sigh sighs sneeze
snicker snort sob throat-clearing tsk whimper whispers whispering yawn
""".split()) | {"heavy breath", "short pause", "long pause"}
_TAG = re.compile(r"<([A-Za-z][^<>\r\n]*)>")
_BROKEN_MARKUP = re.compile(r"</?[a-zA-Z]|<!|<\s*>|<[<>]|[<>]>|&lt;[a-zA-Z]", re.IGNORECASE)
_REACTION = re.compile(r"โอ้โห|ว้าว|โหห+|\b(?:wow|whoa)\b", re.IGNORECASE)
_ACTION = re.compile(r"ใครสนใจ|กดตะกร้า|\btap (?:the |your )?(?:basket|cart)\b", re.IGNORECASE)
_CLAUSE = re.compile(r"[!?。！？…;；]\s*|[.,:]\s+|\n+|(?<=[\u0E00-\u0E7F])\s+(?=[\u0E00-\u0E7F])")
_CREATOR = {"tiktok", "high_energy", "urgent", "playful", "storytelling", "confident_review", "expectation_turn", "hand_demo"}


def _automatic_events(text: str, profile: str) -> str:
    """Prefer a reaction or transition already present in the locked words."""
    if profile in _CREATOR:
        reaction = _REACTION.search(text)
        if reaction:
            event = "gasp" if profile in {"tiktok", "high_energy", "playful"} else "short pause"
            index = reaction.start()
            if index or event != "short pause":
                return _insert(text, index, event)
        action = _ACTION.search(text)
        if action and action.start() > 0:
            return _insert(text, action.start(), "short pause")

    for boundary in _CLAUSE.finditer(text):
        if boundary.end() < len(text):
            return _insert(text, boundary.end(), "short pause")
    # A single compact marketing hook can carry one preparatory breath. A short,
    # unbroken informational phrase is better left alone.
    if profile in _CREATOR:
        return _insert(text, 0, "breath")
    return text


def _insert(text: str, index: int, event: str) -> str:
    # Only add spaces at an existing word boundary. A cue inside a continuous
    # Thai clause must leave the original word sequence intact when removed.
    spacer = " " if index == 0 or text[index - 1].isspace() else ""
    return f"{text[:index]}<{event}>{spacer}{text[index:]}"


def prepare_speech_text(text: str, tone_profile: str, tagged_text: str | None = None) -> tuple[str, str]:
    """Validate an authored delivery against its plain script or plan default events."""
    spoken = text.strip()
    if not spoken:
        raise ValueError("บทพากย์ต้องมีข้อความ")
    if tagged_text is None and not _TAG.search(spoken):
        if _BROKEN_MARKUP.search(spoken):
            raise ValueError("แท็กกำกับเสียงไม่สมบูรณ์")
        return spoken, _automatic_events(spoken, (tone_profile or "tiktok").strip().lower())

    # Legacy direct callers may already embed the provider's tags in their text.
    submitted = spoken if tagged_text is None else tagged_text.strip()
    events = _TAG.findall(submitted)
    if not events or any(event not in VOCAL_EVENTS for event in events):
        raise ValueError("ใช้แท็กกำกับเสียงของ Google เช่น <short pause> หรือ <gasp>")
    stripped = _TAG.sub("", submitted)
    if _BROKEN_MARKUP.search(stripped):
        raise ValueError("แท็กกำกับเสียงไม่สมบูรณ์")
    plain = " ".join(stripped.split())
    if not plain or (tagged_text is not None and plain != " ".join(spoken.split())):
        raise ValueError("ข้อความเมื่อถอดแท็กต้องตรงกับบทพากย์เดิมทุกคำ")
    return (plain if tagged_text is None else spoken), submitted


def inline_events(submitted: str) -> list[dict[str, str | int]]:
    return [{"tag": match.group(), "text_offset": match.start()} for match in _TAG.finditer(submitted)]
