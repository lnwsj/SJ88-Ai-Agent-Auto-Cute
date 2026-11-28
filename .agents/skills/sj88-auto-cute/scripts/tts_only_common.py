"""Shared helpers for the TTS-only render workflow (Gemini API keys are used for voice generation ONLY).

The agent reads the frames itself and writes ONE JSON "content" file per batch
(references/tts_only_example.content.json). These helpers load and validate that file, write the
`*_draft.json` files consumed by the stock `render --from-draft` option, translate the bilingual
subtitle line locally from the phrase glossary, and provide word timestamps from the local
`openai/whisper-large-v3-turbo` model instead of Gemini Vision / faster-whisper `small`.
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path
from typing import Any

SKILL_DIR = Path(__file__).resolve().parents[1]
REPO_ROOT = SKILL_DIR.parents[2]
sys.path.insert(0, str(REPO_ROOT / "src"))

TTS_MODEL_LABEL = "gemini-3.8-flash-tts"  # label for the receipt of a reused voice take (the only Google model called)
CHARS_PER_SEC = 11.3  # measured 2026-11-27 on short-phrase Thai scripts (10.2–11.3); long-phrase scripts ran 12–13.4
PRESET_VOICE_SPEED = 1.04  # presets/spicy_review.json
MAX_CUE_CHARS = 15  # int((1080 * 0.84) / (103 * 0.56)): every 1080-px-wide output (9:16 and 1:1)
REQUIRED_CLIP_KEYS = ("product", "end_card_sub", "phrases", "cover_lines", "callouts", "product_boxes", "social_pack")


def use_utf8_console() -> None:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")


def compact(text: str) -> str:
    return re.sub(r"\s+", "", text or "")


def script_of(clip: dict[str, Any]) -> str:
    return " ".join(str(thai).strip() for thai, _en in clip["phrases"])


def validate_content(data: Any) -> list[str]:
    """Return human-readable problems of a content file (empty list = usable)."""
    problems: list[str] = []
    if not isinstance(data, dict):
        return ["content must be a JSON object"]
    clips = data.get("clips")
    if not isinstance(clips, dict) or not clips:
        return ["'clips' must be a non-empty object keyed by clip stem"]
    for stem, clip in clips.items():
        where = f"clips.{stem}"
        if not isinstance(clip, dict):
            problems.append(f"{where}: must be an object")
            continue
        for key in REQUIRED_CLIP_KEYS:
            if key not in clip:
                problems.append(f"{where}: missing '{key}'")
        phrases = clip.get("phrases")
        if not isinstance(phrases, list) or not phrases:
            problems.append(f"{where}.phrases: must be a non-empty list of [thai, english]")
        else:
            for index, pair in enumerate(phrases):
                ok = isinstance(pair, (list, tuple)) and len(pair) == 2 and all(
                    isinstance(part, str) and part.strip() for part in pair)
                if not ok:
                    problems.append(f"{where}.phrases[{index}]: must be [thai, english]")
        for index, line in enumerate(clip.get("cover_lines") or []):
            if not isinstance(line, str) or not line.strip():
                problems.append(f"{where}.cover_lines[{index}]: must be a non-empty string")
            elif len(line) > 44:
                problems.append(f"{where}.cover_lines[{index}]: longer than 44 characters")
        for index, callout in enumerate(clip.get("callouts") or []):
            text = callout.get("text") if isinstance(callout, dict) else None
            start, end = (callout or {}).get("start"), (callout or {}).get("end")
            if not (isinstance(text, str) and text.strip()):
                problems.append(f"{where}.callouts[{index}]: needs a non-empty 'text'")
            elif not (isinstance(start, (int, float)) and isinstance(end, (int, float)) and end > start):
                problems.append(f"{where}.callouts[{index}]: needs numeric 'start' < 'end' (seconds)")
        for index, item in enumerate(clip.get("product_boxes") or []):
            box = item.get("box") if isinstance(item, dict) else None
            valid = isinstance(box, list) and len(box) == 4 and all(
                isinstance(v, (int, float)) for v in box) and 0 <= box[0] < box[2] <= 1 and 0 <= box[1] < box[3] <= 1
            if not valid:
                problems.append(f"{where}.product_boxes[{index}]: 'box' must be [x1, y1, x2, y2] in 0..1")
        if clip.get("fx") is not None and not isinstance(clip["fx"], list):
            problems.append(f"{where}.fx: must be a list")
        for index, item in enumerate(clip.get("fx") or []):
            problem = fx_problem(item)
            if problem:
                problems.append(f"{where}.fx[{index}]: {problem}")
        for index, item in enumerate(clip.get("censor") or []):
            at = item.get("at") if isinstance(item, dict) else None
            box = item.get("box") if isinstance(item, dict) else None
            box_ok = isinstance(box, list) and len(box) == 4 and all(isinstance(v, (int, float)) for v in box) and 0 <= box[0] < box[2] <= 1 and 0 <= box[1] < box[3] <= 1
            if not (isinstance(at, (int, float)) and at >= 0):
                problems.append(f"{where}.censor[{index}]: needs a numeric 'at' (source seconds)")
            elif not box_ok:
                problems.append(f"{where}.censor[{index}]: 'box' must be [x1, y1, x2, y2] in 0..1 of the source frame")
            for edge in ("since", "until"):  # optional: the stretch of source time this seed is responsible for
                if edge in item and not (isinstance(item[edge], (int, float)) and item[edge] >= 0):
                    problems.append(f"{where}.censor[{index}]: '{edge}' must be a number of source seconds")
        if not isinstance(clip.get("social_pack"), dict):
            problems.append(f"{where}.social_pack: must be an object")
        for key in ("phrases", "cover_lines", "callouts", "product_boxes"):
            if key in clip and clip[key] is not None and not isinstance(clip[key], list):
                problems.append(f"{where}.{key}: must be a list")
    return problems


def fx_problem(item: Any) -> str:
    """Why a product FX event cannot be drawn (empty string = fine). Kinds follow cover.product_fx."""
    from sj88_autocute.cover import PRODUCT_FX_KINDS

    if not isinstance(item, dict):
        return "must be an object"
    kind = str(item.get("kind") or "")
    box = item.get("box")
    box_ok = (isinstance(box, list) and len(box) == 4 and all(isinstance(v, (int, float)) for v in box)
              and 0 <= box[0] < box[2] <= 1 and 0 <= box[1] < box[3] <= 1)
    if kind not in PRODUCT_FX_KINDS:
        return f"unknown kind '{kind}' (use {' / '.join(PRODUCT_FX_KINDS)})"
    if not box_ok:
        return "'box' must be [x1, y1, x2, y2] in 0..1 (x1 < x2, y1 < y2)"
    if item.get("start") is None and not str(item.get("at") or "").strip():
        return "needs 'start' (seconds) or 'at' (a phrase of the script)"
    return ""


def load_content(path: Path) -> dict[str, Any]:
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    problems = validate_content(data)
    if problems:
        raise ValueError("content file problems:\n - " + "\n - ".join(problems))
    return data


def clip_args(clip: dict[str, Any]) -> list[str]:
    """Per-clip extra CLI flags ('args', or the legacy 'extra_args' key)."""
    args = clip.get("args") or clip.get("extra_args") or []
    return [str(a) for a in args]


def flag_value(args: list[str], flag: str, default: str = "") -> str:
    """Value of `--flag value` in an argv list (last occurrence wins, like argparse), or `default`."""
    for index in range(len(args) - 1, 0, -1):
        if args[index - 1] == flag:
            return str(args[index])
    return default


def clip_flag(clip: dict[str, Any], flag: str, default: str = "") -> str:
    return flag_value(clip_args(clip), flag, default)


def clip_input(stem: str, clip: dict[str, Any]) -> Path:
    raw = Path(str(clip.get("input") or f"input/{stem}.mp4"))
    if not raw.is_absolute():
        raw = (Path.cwd() / raw) if (Path.cwd() / raw).is_file() else (REPO_ROOT / raw)
    return raw


def clip_duration(stem: str, clip: dict[str, Any]) -> float:
    if isinstance(clip.get("duration"), (int, float)) and clip["duration"] > 0:
        return float(clip["duration"])
    from sj88_autocute.media import probe_video

    return float(probe_video(clip_input(stem, clip))["duration"])


def natural_fit_window(duration: float, cps: float = CHARS_PER_SEC, voice_speed: float = PRESET_VOICE_SPEED) -> tuple[int, int]:
    """Script length (characters, no spaces) whose spoken length lands in the pipeline's `natural_fit` band."""
    low = (0.94 * float(duration) - 0.35) * voice_speed * cps
    high = (1.02 * float(duration) - 0.35) * voice_speed * cps
    return round(low), round(high)


def draft_for(stem: str, clip: dict[str, Any]) -> dict[str, Any]:
    """`--from-draft` payload: everything the stock render needs instead of a Gemini Vision call."""
    script = script_of(clip)
    return {
        "ok": True,
        "mode": "draft",
        "photo_mode": False,
        "author": "manual draft (agent read the frames; no Gemini Vision)",
        "source_video": str(clip_input(stem, clip)),
        "platform": "tiktok",
        "aspect": "9:16",
        "product_name": str(clip["product"]),
        "raw_script": script,
        "display_script": script,
        "cover_style": clip_flag(clip, "--cover-style", "quality_red_ticket"),
        "cover_lines": [str(line) for line in clip["cover_lines"]],
        "visual_callouts": [dict(item) for item in clip["callouts"]],
        "product_boxes": [dict(item) for item in clip["product_boxes"]],
        "fx": [dict(item) for item in (clip.get("fx") or [])],
        "censor": [dict(item) for item in (clip.get("censor") or [])],
        "social_pack": dict(clip["social_pack"]),
        "variants": [],
    }


def write_drafts(content: dict[str, Any], drafts_dir: Path, stems: list[str] | None = None) -> dict[str, Path]:
    """Write `<stem>_draft.json` (+ `pronunciation.json` when the batch has one); returns stem -> draft path."""
    drafts_dir.mkdir(parents=True, exist_ok=True)
    written: dict[str, Path] = {}
    for stem in stems or content["clips"]:
        path = drafts_dir / f"{stem}_draft.json"
        path.write_text(json.dumps(draft_for(stem, content["clips"][stem]), ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        written[stem] = path
    pronunciation = content.get("pronunciation") or {}
    path = drafts_dir / "pronunciation.json"
    path.write_text(json.dumps(pronunciation, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return written


def install_tokenizer(extra_words: list[str] | None = None) -> None:
    """Give the subtitle chunker's Thai tokenizer the product vocabulary (same class/dictionary + our words).

    Without it newmm splits e.g. `ซีฟู้ด` -> `ซี|ฟู้ด`, `เขยะ` -> `เข|ยะ`, and WordSub then breaks cues mid-word.
    """
    from pythainlp.corpus.common import thai_words
    from pythainlp.tokenize import Tokenizer

    from sj88_autocute.subtitles import lexicon

    words = (set(thai_words()) | set(lexicon.EXTRA_WORDS) | {str(w) for w in (extra_words or [])}) - {""}
    lexicon._TOKENIZER = Tokenizer(custom_dict=words, engine="newmm")


def phrase_tokens(phrase: str) -> list[str]:
    """Tokens the way the WordSub chunker sees a script phrase after its punctuation / ๆ merge step."""
    import unicodedata

    from sj88_autocute.subtitles import _tokenize

    def attachable(word: str) -> bool:  # same test as subtitles.chunker.build_lines (step 1)
        return word in {"ๆ", "ฯ", "!", "?", ".", ",", "…", "！", "？"} or all(
            unicodedata.category(ch).startswith("P") for ch in word)

    merged: list[str] = []
    for part_index, part in enumerate(str(phrase).split()):
        for token_index, word in enumerate(_tokenize(part)):
            starts_part = part_index > 0 and token_index == 0
            if merged and attachable(word):
                merged[-1] += (" " if (word == "ๆ" and starts_part) else "") + word
            else:
                merged.append(word)
    return merged


def cue_words(phrase: str) -> list[str]:
    """Phrase tokens with trailing intensifiers (`เลย`, `มาก`, …) folded in — the chunker glues such tails onto the cue."""
    from sj88_autocute.subtitles.lexicon import _ATTACH_PREV_WORDS

    words = phrase_tokens(phrase)
    while len(words) > 2 and re.sub(r"[!?,.;:…]+$", "", words[-1]).strip() in _ATTACH_PREV_WORDS:
        words = words[:-2] + [words[-2] + words[-1]]
    return words


class GlossTranslator:
    """Local Thai->English subtitle translation driven by the hand-written phrase glossary.

    Cue texts are contiguous slices of the whitespace-stripped script, so each cue is located in the script
    and translated with the English of the phrases it covers (a partially covered phrase contributes a
    proportional number of words) — correct for any cue chunking (9:16, WordSub, 1:1).
    """

    def __init__(self, phrases: list[tuple[str, str]] | list[list[str]]):
        self.spans: list[tuple[int, int, str]] = []
        self.clean = ""
        self.pos = 0
        self.translated = 0
        self.untranslated = 0
        for thai, english in phrases:
            text = compact(str(thai))
            self.spans.append((len(self.clean), len(self.clean) + len(text), str(english).strip()))
            self.clean += text

    @staticmethod
    def _phrase_words(start: int, end: int, phrase_start: int, phrase_end: int, english: str) -> list[str]:
        words = english.split()
        covered = (min(end, phrase_end) - max(start, phrase_start)) / max(1, phrase_end - phrase_start)
        if covered >= 0.999:
            return words
        count = max(1, round(len(words) * covered))
        return words[-count:] if start > phrase_start else words[:count]

    def translate_text(self, text: str) -> str:
        needle = compact(text)
        index = self.clean.find(needle, self.pos) if needle else -1
        if index < 0 and needle:
            index = self.clean.find(needle)
        if index < 0:
            return ""
        end = index + len(needle)
        self.pos = end
        out: list[str] = []
        for phrase_start, phrase_end, english in self.spans:
            if phrase_end <= index or phrase_start >= end:
                continue
            out.extend(self._phrase_words(index, end, phrase_start, phrase_end, english))
        return " ".join(out)

    def __call__(self, cues: list[dict[str, Any]], target_lang: str = "en", *, key_ring: Any = None) -> list[dict[str, Any]]:
        if not cues or not str(target_lang or "").strip():
            return cues
        self.pos = 0
        out: list[dict[str, Any]] = []
        for cue in cues:
            copy = dict(cue)
            english = self.translate_text(str(copy.get("text", "")))
            if english:
                copy["secondary_text"] = english
                self.translated += 1
            else:
                self.untranslated += 1
            out.append(copy)
        return out


def cue_report(clip: dict[str, Any], *, max_chars: int = MAX_CUE_CHARS, cps: float = CHARS_PER_SEC) -> list[dict[str, Any]]:
    """Run the stock WordSub chunker on the script with proportional fake timing (no audio, no API).

    `mixed` = a cue boundary falls inside a phrase (the chunker had to split a phrase) or the cue text was
    not found in the script; such cues read badly in Thai and get a stitched English line.
    """
    from sj88_autocute.subtitles import _tokenize, build_cues

    script = script_of(clip)
    plain = compact(script)
    tokens = _tokenize(plain)
    anchors: list[tuple[float, float, str]] = []
    cursor = 0.0
    for token in tokens:
        step = len(token) / float(cps)
        anchors.append((cursor, cursor + step, token))
        cursor += step
    translator = GlossTranslator(clip["phrases"])
    report: list[dict[str, Any]] = []
    position = 0
    for cue in translator(build_cues(script, anchors, max_chars, wordsub=True)):
        needle = compact(str(cue.get("text", "")))
        index = plain.find(needle, position) if needle else -1
        end = index + len(needle)
        if index >= 0:
            position = end
        touched = [i for i, (s, e, _en) in enumerate(translator.spans) if index >= 0 and s < end and e > index]
        partial = [i for i in touched if not (translator.spans[i][0] >= index and translator.spans[i][1] <= end)]
        report.append({
            "start": round(float(cue.get("start", 0.0)), 2),
            "end": round(float(cue.get("end", 0.0)), 2),
            "text": str(cue.get("text", "")),
            "english": str(cue.get("secondary_text", "")),
            "phrases": touched,
            "mixed": index < 0 or bool(partial),
        })
    return report


def srt_for(mp4: Path, stem: str) -> Path:
    """SRT file that belongs to one export-matrix MP4 of a rendered clip folder."""
    if mp4.name.endswith("_edited.mp4"):
        return mp4.with_name(f"{stem}_subtitles.srt")
    return mp4.with_suffix(".srt")


def parse_srt(path: Path) -> list[dict[str, Any]]:
    def seconds(stamp: str) -> float:
        hours, minutes, rest = stamp.strip().split(":")
        return int(hours) * 3600 + int(minutes) * 60 + float(rest.replace(",", "."))

    cues: list[dict[str, Any]] = []
    if not path.is_file():
        return cues
    for block in path.read_text(encoding="utf-8").strip().split("\n\n"):
        lines = block.splitlines()
        if len(lines) >= 3 and " --> " in lines[1]:
            start, end = (seconds(part) for part in lines[1].split(" --> "))
            cues.append({
                "start": start, "end": end, "text": lines[2].strip(),
                "secondary_text": lines[3].strip() if len(lines) > 3 else "",
            })
    return cues


def default_common_args() -> list[str]:
    """Flags shared by every clip of a batch (README สูตร 1 + the TTS-only additions). A content file may override them."""
    return [
        "--preset", str(REPO_ROOT / "presets" / "spicy_review.json"), "--platform", "tiktok",
        "--audio-master", "tiktok_punch", "--bgm-mood", "cooking", "--sfx",
        "--compliance", "tiktok_shop", "--auto-safe-rewrite", "--highlight-keywords", "auto",
        "--bilingual-sub", "en", "--export-matrix", "tiktok,reels,clean:1:1",
        "--end-card", "กดตะกร้าเลย!", "--zip", "--anim-speed", "fast", "--no-self-retry",
    ]
