"""Clause-aware Thai WordSub chunker and cue builder with timed words."""
from __future__ import annotations

import re
import unicodedata
from typing import Any

from .alignment import _TimeMap
from .lexicon import _ATTACH_PREV_WORDS, _DANGLING_TAIL_WORDS, _tokenize


MIN_CUE_SEC = 0.35
MIN_WORD_CUE = 0.50   # word-by-word timed (WordSub) cue: shortest readable display when a pause is next to it


MAX_WORDS_WORDSUB = 3


def build_lines(script: str, max_chars: int, *, wordsub: bool = False) -> list[list[tuple[str, int, int, bool]]]:
    """Thai phrase-aware caption splitting (ported from Voice8 subtitle_routes.build_lines)."""
    max_chars = max(6, int(max_chars))
    phrases = [p for p in re.split(r"\s+|(?<=[,.!?;:…])", script) if p and p.strip()]
    lines: list[list[tuple[str, int, int, bool]]] = []
    offset = 0

    for phrase in phrases:
        toks: list[tuple[str, int, int]] = []
        for w in _tokenize(phrase):
            toks.append((w, offset, offset + len(w)))
            offset += len(w)
        if not toks:
            continue
        if wordsub:
            lines.append([(w, a, b, i == 0) for i, (w, a, b) in enumerate(toks)])
            continue
        total = sum(len(w) for w, _a, _b in toks)
        if total <= max_chars:
            lines.append([(w, a, b, i == 0) for i, (w, a, b) in enumerate(toks)])
            continue
        if len(toks) < 2:
            solo, start, _ = toks[0]
            for k in range(0, len(solo), max_chars):
                piece = solo[k:k + max_chars]
                lines.append([(piece, start + k, start + k + len(piece), k == 0)])
            continue

        parts = -(-total // max_chars)
        cum = [0]
        for w, _a, _b in toks:
            cum.append(cum[-1] + len(w))

        def cost(i: int, target: float) -> float:
            frag = len(toks[i - 1][0]) <= 2 or len(toks[i][0]) <= 2
            return abs(cum[i] - target) + (4.0 if frag else 0.0)

        cuts = [0]
        for j in range(1, parts):
            target = total * j / parts
            idx = min(range(1, len(toks)), key=lambda i: cost(i, target))
            if idx > cuts[-1]:
                cuts.append(idx)
        cuts.append(len(toks))
        for ci, (lo, hi) in enumerate(zip(cuts, cuts[1:])):
            chunk = toks[lo:hi]
            if chunk:
                lines.append([(w, a, b, ci == 0 and i == 0) for i, (w, a, b) in enumerate(chunk)])

    if wordsub:
        raw_tokens = [word for phrase in lines for word in phrase]
        # Step 1: Attach trailing punctuation / Thai repetition marks (ๆ, ฯ) to the preceding token
        merged_tokens: list[tuple[str, int, int, bool]] = []
        for w, a, b, starts_phrase in raw_tokens:
            is_attachable = (
                w in {"ๆ", "ฯ", "!", "?", ".", ",", "…", "！", "？"}
                or all(unicodedata.category(ch).startswith("P") for ch in w)
            )
            if merged_tokens and is_attachable:
                pw, pa, _pb, p_phrase = merged_tokens[-1]
                joiner = " " if (w == "ๆ" and starts_phrase) else ""
                merged_tokens[-1] = (pw + joiner + w, pa, b, p_phrase)
            else:
                merged_tokens.append((w, a, b, starts_phrase))

        # Step 2: Clause-Aware Thai WordSub Chunker (2..4 words)
        # Avoids splitting compound phrases & prevents dangling connectors (`แค่`, `หรือ`, `ก็`, `กับ`) at cue end!
        chunks: list[list[tuple[str, int, int, bool]]] = []
        cur: list[tuple[str, int, int, bool]] = []
        for tok in merged_tokens:
            w, _a, _b, starts_phrase = tok
            w_clean = re.sub(r"[!?,.;:…]+$", "", w).strip()
            cur_chars = sum(len(t[0]) for t in cur)

            if not cur:
                cur.append(tok)
                continue

            # Pull short intensifier/particle suffixes into current chunk if <= 4 tokens & fits nicely
            if w_clean in _ATTACH_PREV_WORDS and len(cur) <= MAX_WORDS_WORDSUB and cur_chars + len(w) <= max_chars + 4:
                cur.append(tok)
                continue

            # Prefer breaking on a natural phrase boundary once we already have >= 2 words
            should_break = False
            if len(cur) >= MAX_WORDS_WORDSUB:
                should_break = True
            elif starts_phrase and len(cur) >= 2 and cur_chars >= 7:
                should_break = True
            elif cur_chars + len(w) > max_chars and len(cur) >= 2:
                should_break = True

            if should_break:
                # Never leave a dangling connector (`แค่`, `หรือ`, `ก็`, `กับ`...) at the end of a cue
                last_clean = re.sub(r"[!?,.;:…]+$", "", cur[-1][0]).strip()
                if len(cur) >= 2 and last_clean in _DANGLING_TAIL_WORDS:
                    carry = cur.pop()
                    chunks.append(cur)
                    cur = [carry, tok]
                else:
                    chunks.append(cur)
                    cur = [tok]
            else:
                cur.append(tok)

        if cur:
            # Merge a tiny trailing 1-word orphan into previous cue if it fits cleanly
            if len(cur) == 1 and chunks and len(chunks[-1]) < 4 and sum(len(t[0]) for t in chunks[-1]) + len(cur[0][0]) <= max_chars + 4:
                chunks[-1].append(cur[0])
            else:
                chunks.append(cur)
        return chunks

    merged: list[list[tuple[str, int, int, bool]]] = []
    for line in lines:
        ln = sum(len(w) for w, *_r in line)
        if merged:
            prev_len = sum(len(w) for w, *_r in merged[-1])
            if ln < max_chars * 0.4 and prev_len + ln + 1 <= max_chars:
                merged[-1].extend(line)
                continue
        merged.append(line)
    return merged


def _render_line(words: list[dict[str, Any]]) -> str:
    out: list[str] = []
    for i, w in enumerate(words):
        if i and w.get("phrase"):
            out.append(" ")
        out.append(w["text"])
    return "".join(out)


def _readable_word_cues(cues: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Word-timed cues follow the voice exactly, so a phrase said in a flash gets a cue nobody can read: grow every cue
    shorter than `MIN_WORD_CUE` — first into the pause after it, then out of the next cue's and the previous cue's time
    while those stay readable themselves."""
    for i in range(1, len(cues)):               # two cues are never on screen at once: one that runs into the next ends where
        previous, cue = cues[i - 1], cues[i]    # the next begins — unless that would make it unreadable, then the next waits
        if cue["start"] < previous["start"]:
            cue["start"] = cue["words"][0]["start"] = previous["start"]
        if previous["end"] > cue["start"]:
            if cue["start"] - previous["start"] >= MIN_WORD_CUE:
                previous["end"] = previous["words"][-1]["end"] = cue["start"] - 0.02
            else:
                cue["start"] = cue["words"][0]["start"] = previous["end"] + 0.02
    for i, cue in enumerate(cues):
        short = MIN_WORD_CUE - (cue["end"] - cue["start"])
        if short <= 0:
            continue
        following, previous = (cues[i + 1] if i + 1 < len(cues) else None), (cues[i - 1] if i else None)
        room = short if following is None else following["start"] - 0.02 - cue["end"]
        grow = min(short, max(0.0, room))
        cue["end"] += grow
        short -= grow
        if short > 0 and following is not None:
            take = min(short, max(0.0, following["end"] - following["start"] - MIN_WORD_CUE - 0.02))
            cue["end"] += take
            following["start"] += take
            following["words"][0]["start"] = following["start"]
            short -= take
        if short > 0 and previous is not None:
            take = min(short, max(0.0, previous["end"] - previous["start"] - MIN_WORD_CUE - 0.02))
            cue["start"] -= take
            previous["end"] -= take
            previous["words"][-1]["end"] = previous["end"]
        cue["words"][0]["start"], cue["words"][-1]["end"] = cue["start"], cue["end"]
    return cues


def build_cues(
    script: str,
    anchors: list[tuple[float, float, str]],
    max_chars: int,
    *,
    wordsub: bool = False,
    tts_script: str = "",
) -> list[dict[str, Any]]:
    clean = re.sub(r"\s+", "", script)
    tts_clean = re.sub(r"\s+", "", tts_script) if tts_script else ""
    tmap = _TimeMap(anchors, len(clean), display_clean=clean, tts_clean=tts_clean)
    lines = build_lines(script, max_chars, wordsub=wordsub)
    tmap.set_tokens([(w, a, b) for line in lines for (w, a, b, _nf) in line])
    cues: list[dict[str, Any]] = []
    for line in lines:
        words = [{"text": w, "start": tmap.t(a), "end": tmap.t(b, closing=True), "phrase": nf, "heard": tmap.heard(a)} for w, a, b, nf in line]
        start, end = words[0]["start"], words[-1]["end"]
        if wordsub and end <= start:
            continue
        cues.append({
            "text": _render_line(words),
            "start": start,
            "end": end if wordsub else max(end, start + MIN_CUE_SEC),
            "words": words,
        })
    if wordsub:
        return _readable_word_cues(cues)

    for i, cue in enumerate(cues):
        if i:
            cue["start"] = max(cue["start"], cues[i - 1]["end"] + 0.02)
        cue["end"] = max(cue["end"], cue["start"] + MIN_CUE_SEC)
        if i + 1 < len(cues):
            cue["end"] = min(cue["end"], max(cue["start"] + MIN_CUE_SEC, cues[i + 1]["start"] - 0.02))
    return cues
