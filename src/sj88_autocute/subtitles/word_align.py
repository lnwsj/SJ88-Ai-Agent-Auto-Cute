"""Word-level alignment of a display script to recogniser output: which display word was heard, and when.

Real speech is recognised imperfectly — fillers the subtitles leave out, homophones, a whole passage missed or
replaced by a hallucinated syllable loop, the same word twice in the script. A global longest-match alignment
(the pronunciation-map path of `alignment._TimeMap`) then pairs a repeated word with the wrong occurrence and
bunches the cues. This aligner runs a monotonic dynamic program over the two word sequences instead: a pairing
scores `MATCH_GAIN * text similarity - MATCH_COST - PRIOR * distance from where the word is expected in time`, so a
weak candidate only wins near its expected place, recogniser words that are not in the script cost (almost) nothing
to skip, and display words that were not heard are simply left out and their times interpolated afterwards.
"""
from __future__ import annotations

import difflib
from typing import Callable

MATCH_GAIN = 1.6       # pairing score = MATCH_GAIN * similarity - MATCH_COST - PRIOR * distance
MATCH_COST = 0.7
PRIOR = 0.8            # weight of |heard - expected| / clip length
SKIP_DISPLAY = -0.22   # a display word the recogniser never heard
SKIP_ASR = -0.01       # recogniser word that is not in the script (filler, hallucination, duplicate of a 2nd pass)
SQUEEZE_COST = 0.8     # extra cost of pairing with a recogniser word too short for its text
CHARS_PER_SEC = 12.0   # speech is never faster than this: a shorter word is a squeezed hallucination
LEAD = 0.25            # seconds the first (unheard) words may start before the first recognised word
TAIL = 0.45            # seconds the last (unheard) words may run on after the last recognised word
MIN_STEP = 0.05        # seconds between the starts of consecutive words
MIN_WORD = 0.06        # shortest word
HOLD_GAP = 1.00        # a word this close to the next one is held until the next one starts (no blinking between cues)
HOLD_AFTER = 0.25      # after a longer pause the word lingers this long

_ratio_cache: dict[tuple[str, str], float] = {}


def _ratio(a: str, b: str) -> float:
    key = (a, b)
    if key not in _ratio_cache:
        _ratio_cache[key] = difflib.SequenceMatcher(None, a, b, autojunk=False).ratio()
    return _ratio_cache[key]


def word_anchors(anchors: list[tuple[float, float, str]], tokenize: Callable[[str], list[str]]) -> list[tuple[float, float, str]]:
    """Recogniser chunks split into words, each spread over its share of the chunk (`tts_only_asr.word_anchors`)."""
    words: list[tuple[float, float, str]] = []
    for start, end, text in anchors:
        tokens = tokenize(str(text)) or [str(text).strip()]
        total = sum(len(token) for token in tokens) or 1
        finish = max(float(end), float(start) + 0.02 * len(tokens))
        cursor = float(start)
        for token in tokens:
            following = cursor + (finish - float(start)) * len(token) / total
            words.append((cursor, max(cursor + 0.02, following), token))
            cursor = words[-1][1]
    return words


def heard_pairs(display_tokens: list[str], anchors: list[tuple[float, float, str]]) -> list[tuple[float, float] | None]:
    """(start, end) of the recogniser word every display token was paired with, or None when it was not heard."""
    count = len(anchors)
    heard: list[tuple[float, float] | None] = [None] * len(display_tokens)
    if not display_tokens or not count:
        return heard
    first, last = anchors[0][0], anchors[-1][1]
    span = max(1e-6, last - first)
    mids = [(start + end) / 2 for start, end, _text in anchors]
    lengths = [len(token) for token in display_tokens]
    total = sum(lengths) or 1
    expected, cursor = [], 0.0
    for length in lengths:                                   # where the word sits if the script were read evenly
        expected.append(first + (cursor + length / 2) / total * span)
        cursor += length
    negative = -1e9
    best = [[negative] * (count + 1) for _ in range(len(display_tokens) + 1)]
    move = [[0] * (count + 1) for _ in range(len(display_tokens) + 1)]
    best[0][0] = 0.0
    for i in range(len(display_tokens) + 1):
        for j in range(count + 1):
            if not (i or j):
                continue
            value, choice = negative, 0
            if i and j:
                start, end, heard_text = anchors[j - 1]
                # a recogniser word far too short for its text is a squeezed hallucination, not speech
                squeezed = SQUEEZE_COST if len(heard_text) >= 3 and end - start < 0.3 * len(heard_text) / CHARS_PER_SEC else 0.0
                candidate = (best[i - 1][j - 1] + MATCH_GAIN * _ratio(display_tokens[i - 1], heard_text)
                             - MATCH_COST - PRIOR * abs(mids[j - 1] - expected[i - 1]) / span - squeezed)
                if candidate > value:
                    value, choice = candidate, 1
            if i and best[i - 1][j] + SKIP_DISPLAY > value:
                value, choice = best[i - 1][j] + SKIP_DISPLAY, 2
            if j and best[i][j - 1] + SKIP_ASR > value:
                value, choice = best[i][j - 1] + SKIP_ASR, 3
            best[i][j], move[i][j] = value, choice
    i, j = len(display_tokens), count
    while i or j:
        choice = move[i][j]
        if choice == 1:
            heard[i - 1] = (anchors[j - 1][0], anchors[j - 1][1])
            i, j = i - 1, j - 1
        elif choice == 2:
            i -= 1
        else:
            j -= 1
    return heard


def word_times(display_tokens: list[str], anchors: list[tuple[float, float, str]]) -> list[tuple[float, float, bool]]:
    """(start, end, heard) for every display token: heard tokens take their recogniser word, unheard ones are spread
    over the gap between their heard neighbours — before the first / after the last one over LEAD / TAIL seconds —
    so that no word is ever shorter than MIN_WORD and no cue can collapse to zero length."""
    count = len(display_tokens)
    if not count:
        return []
    heard = heard_pairs(display_tokens, anchors)
    times: list[list[float] | None] = [None] * count
    known = [index for index, pair in enumerate(heard) if pair is not None]
    if not known:
        first, last = (anchors[0][0], anchors[-1][1]) if anchors else (0.0, max(0.5, MIN_STEP * count))
        step = max(MIN_STEP, (last - first) / count)
        return [(first + step * index, first + step * index + max(MIN_WORD, step * 0.9), False) for index in range(count)]
    for index in known:
        start, end = heard[index]
        times[index] = [start, max(end, start + MIN_WORD)]
    edges = [None] + known + [None]
    for before, after in zip(edges, edges[1:]):
        first = 0 if before is None else before + 1
        last = count if after is None else after
        gap = last - first
        if gap <= 0:
            continue
        start = max(0.0, heard[before][1] - MIN_WORD) if before is not None else max(0.0, heard[after][0] - LEAD)
        finish = heard[after][0] if after is not None else heard[before][1] + TAIL
        step = max(MIN_STEP, (finish - start) / (gap + 1))
        for offset in range(gap):
            begin = min(start + step * (offset + 1), finish + MIN_STEP * (offset - gap))
            length = max(MIN_STEP, min(step * 0.9, 0.6)) if after is not None else max(MIN_WORD, min(step * 0.9, 0.6))
            times[first + offset] = [begin, min(begin + length, finish)]     # never runs into the next heard word
    out: list[tuple[float, float, bool]] = []
    previous = -1.0
    for index in range(count):
        begin, finish = times[index]
        if heard[index] is None:                 # an interpolated word never pushes a heard one off its real time
            begin = max(begin, previous + MIN_STEP)
        finish = max(finish, begin + (MIN_WORD if heard[index] is not None else MIN_STEP))
        out.append([begin, finish, heard[index] is not None])
        previous = begin
    for index, item in enumerate(out):          # two recogniser passes may stamp two heard words with overlapping
        if index + 1 < count and out[index + 1][2]:   # times: a word never runs into the next heard one
            item[1] = max(min(item[1], out[index + 1][0]), item[0] + (MIN_WORD if item[2] else MIN_STEP))
    # a cue ends with its last word: without a hold the subtitle blinks off in every short pause between phrases
    for index, item in enumerate(out):
        if index + 1 < count:
            following = out[index + 1][0]
            held = following if following - item[1] <= HOLD_GAP else min(item[1] + HOLD_AFTER, following - 0.05)
            item[1] = max(item[1], held, item[0] + (MIN_WORD if item[2] else MIN_STEP))
        else:
            item[1] += HOLD_AFTER
    return [tuple(item) for item in out]


__all__ = ["heard_pairs", "word_anchors", "word_times"]
