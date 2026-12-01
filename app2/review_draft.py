"""Read product packaging in uploaded video frames and draft a Thai review."""

from __future__ import annotations

from dataclasses import dataclass, replace
from functools import lru_cache
import importlib.util
import math
import os
from pathlib import Path
import re
import subprocess
import unicodedata

import cv2
import numpy as np

from .media import inspect_video
from sj88_autocute.config import find_tool

REVIEW_DRAFT_VERSION = 2


class ReviewDraftError(RuntimeError):
    def __init__(self, code: str, message: str, status: int = 422):
        super().__init__(message)
        self.code = code
        self.status = status


@dataclass(frozen=True)
class Reading:
    text: str
    confidence: float
    at: float
    box: tuple[float, float, float, float]
    language_model: str = "th"
    corroborating: tuple[Reading, ...] = ()

    def evidence(self) -> dict:
        output = {"observed": self.text, "confidence": round(self.confidence, 3),
                  "at_seconds": round(self.at, 3), "box": list(self.box), "recognizer_language": self.language_model}
        if self.corroborating:
            output["corroborating"] = [item.evidence() for item in self.corroborating]
        return output


def _model_folder() -> Path | None:
    path = os.environ.get("APP2_REVIEW_OCR_MODELS")
    return Path(path).resolve() if path else None


def review_draft_available() -> bool:
    folder = _model_folder()
    return bool(folder and all((folder / name).is_file() for name in ("det.onnx", "rec.onnx", "rec.yml"))
                and importlib.util.find_spec("onnxruntime") and importlib.util.find_spec("yaml"))


@lru_cache(maxsize=1)
def _models(folder: Path):
    import onnxruntime as ort

    options = ort.SessionOptions()
    options.intra_op_num_threads = 4
    options.inter_op_num_threads = 1
    options.log_severity_level = 3
    detector = ort.InferenceSession(str(folder / "det.onnx"), options, providers=["CPUExecutionProvider"])

    thai = _load_recognizer(folder, "rec", options)
    english = _load_recognizer(folder, "en-rec", options) if all(
        (folder / name).is_file() for name in ("en-rec.onnx", "en-rec.yml")) else None
    return detector, thai, english


def _load_recognizer(folder: Path, name: str, options):
    import onnxruntime as ort
    import yaml

    config = yaml.safe_load((folder / f"{name}.yml").read_text(encoding="utf-8"))
    alphabet = ["", *config["PostProcess"]["character_dict"], " "]
    recognizer = ort.InferenceSession(str(folder / f"{name}.onnx"), options, providers=["CPUExecutionProvider"])
    if recognizer.get_outputs()[0].shape[-1] != len(alphabet):
        raise ValueError("OCR model and character dictionary are incompatible")
    return recognizer, alphabet


def _capture(source: Path, at: float) -> tuple[np.ndarray, float] | None:
    command = [find_tool("ffmpeg"), "-hide_banner", "-nostdin", "-loglevel", "info", "-threads", "2",
               "-copyts", "-start_at_zero",
               "-protocol_whitelist", "file,pipe", "-ss", f"{at:.3f}", "-i", str(source.resolve()),
               "-map", "0:V:0", "-an", "-sn", "-filter_threads", "1", "-vf",
               "showinfo,scale=1920:1920:force_original_aspect_ratio=decrease:force_divisible_by=2",
               "-fps_mode", "passthrough", "-frames:v", "1", "-q:v", "2", "-f", "image2pipe", "-vcodec", "mjpeg", "pipe:1"]
    result = subprocess.run(command, capture_output=True, check=True, timeout=16)
    if not result.stdout:
        return None
    frame = cv2.imdecode(np.frombuffer(result.stdout, dtype=np.uint8), cv2.IMREAD_COLOR)
    timestamp = re.search(rb"\bn:\s*0\s+pts:\s*\S+\s+pts_time:([\d.]+)", result.stderr)
    if frame is None or timestamp is None:
        return None
    return frame, float(timestamp.group(1))


def _ordered_box(box: np.ndarray) -> np.ndarray:
    left, right = np.split(box[np.argsort(box[:, 0])], 2)
    left = left[np.argsort(left[:, 1])]
    right = right[np.argsort(right[:, 1])]
    return np.array([left[0], right[0], right[1], left[1]], dtype=np.float32)


def _proposals(frame: np.ndarray, detector, long_edge: int) -> list[np.ndarray]:
    height, width = frame.shape[:2]
    factor = long_edge / max(height, width)
    scaled_w = max(32, round(width * factor / 32) * 32)
    scaled_h = max(32, round(height * factor / 32) * 32)
    resized = cv2.resize(frame, (scaled_w, scaled_h), interpolation=cv2.INTER_LINEAR).astype(np.float32)
    normalized = (resized / 255 - np.array([0.485, 0.456, 0.406], dtype=np.float32)) / np.array(
        [0.229, 0.224, 0.225], dtype=np.float32)
    heatmap = detector.run(None, {detector.get_inputs()[0].name: normalized.transpose(2, 0, 1)[None]})[0][0, 0]
    mask = (heatmap > 0.34).astype(np.uint8)
    contours, _ = cv2.findContours(mask, cv2.RETR_LIST, cv2.CHAIN_APPROX_SIMPLE)
    boxes = []
    for contour in sorted(contours, key=cv2.contourArea, reverse=True)[:100]:
        rect = cv2.minAreaRect(contour)
        center, (w, h), angle = rect
        if min(w, h) < 3 or w * h < 65:
            continue
        x, y, rw, rh = cv2.boundingRect(contour)
        local = np.zeros((rh, rw), dtype=np.uint8)
        cv2.fillPoly(local, [contour - [x, y]], 1)
        if cv2.mean(heatmap[y:y + rh, x:x + rw], mask=local)[0] < 0.54:
            continue
        padding = 1.38 * w * h / (w + h)
        points = cv2.boxPoints((center, (w + padding, h + padding), angle))
        points *= np.array([width / scaled_w, height / scaled_h], dtype=np.float32)
        boxes.append(_ordered_box(points))
    return boxes


def _recognize(frame: np.ndarray, box: np.ndarray, recognizer, alphabet: list[str]) -> tuple[str, float]:
    width = int(max(np.linalg.norm(box[0] - box[1]), np.linalg.norm(box[2] - box[3])))
    height = int(max(np.linalg.norm(box[0] - box[3]), np.linalg.norm(box[1] - box[2])))
    if min(width, height) < 4:
        return "", 0.0
    destination = np.array([(0, 0), (width, 0), (width, height), (0, height)], dtype=np.float32)
    crop = cv2.warpPerspective(frame, cv2.getPerspectiveTransform(box, destination), (width, height),
                               borderMode=cv2.BORDER_REPLICATE)
    if height > width * 1.6:
        crop = cv2.rotate(crop, cv2.ROTATE_90_COUNTERCLOCKWISE)
        width, height = height, width
    content_width = min(960, max(8, math.ceil(48 * width / height)))
    resized = cv2.resize(crop, (content_width, 48)).astype(np.float32)
    image = np.zeros((1, 3, 48, max(160, math.ceil(content_width / 32) * 32)), dtype=np.float32)
    image[0, :, :, :content_width] = ((resized / 255 - 0.5) / 0.5).transpose(2, 0, 1)
    probabilities = recognizer.run(None, {recognizer.get_inputs()[0].name: image})[0][0]
    indexes = probabilities.argmax(axis=1)
    positions = np.where((indexes > 0) & (indexes != np.r_[0, indexes[:-1]]))[0]
    if not len(positions):
        return "", 0.0
    text = "".join(alphabet[i] for i in indexes[positions]).strip()
    confidence = float(probabilities[positions, indexes[positions]].mean())
    return text, confidence


def _read_frame(frame: np.ndarray, at: float, models, long_edge: int = 1152, bilingual: bool = False) -> list[Reading]:
    detector, thai, english = models
    height, width = frame.shape[:2]
    readings = []
    for box in _proposals(frame, detector, long_edge):
        x0, y0 = box.min(axis=0)
        x1, y1 = box.max(axis=0)
        bounds = tuple(round(max(0., min(1., float(value))), 4)
                       for value in (x0 / width, y0 / height, x1 / width, y1 / height))
        text, confidence = _recognize(frame, box, *thai)
        if len(text) >= 3 and confidence >= 0.50:
            readings.append(Reading(text, confidence, at, bounds))
        if bilingual and english and not re.search(r"[ก-ฮ]{3,}", text):
            word, score = _recognize(frame, box, *english)
            if score >= 0.76 and _clean(word) in {"vegan", "tasty"}:
                readings.append(Reading(word, score, at, bounds, "en"))
    return readings


# Match culinary label vocabulary. A product class and each qualifier must have pictorial OCR evidence.
CATEGORIES = {
    "chicken_coating": ("ซอสเคลือบไก่", r"ซอสเคล[ืี][อี]?[บปพข][ไใ][กค]?(?:[่i])?|chickencoatingsauce"),
    "all_purpose_sauce": ("ซอสปรุงรสอเนกประสงค์", r"allpurposesauce|อเนกประสง[ค์ก]|อเนกประสง์ค์"),
    "sesame_dip": ("น้ำจิ้มงาคั่ว", r"(?:น้ำจิ้ม|น้ําจิ้ม|[นม][าํำ][อขยม][ิี]?ม?)งา[คก](?:[ั่]?ว)?|roastedsesamesauce"),
    "dipping_sauce": ("น้ำจิ้ม", r"น้ำจิ้ม|น้ําจิ้ม|dippingsauce"),
    "seasoning_powder": ("ผงปรุงรส", r"(?:ซอส)?ผงปร[ุู]?งร[สaศ]|cleanseasonings?|seasoningpowder"),
    "curry_paste": ("พริกแกง", r"พริกแกง|currypaste"),
    "cooking_sauce": ("ซอสปรุงรส", r"ซอสปร[ุู]?งรส|seasoningsauce"),
    "instant_noodles": ("บะหมี่กึ่งสำเร็จรูป", r"บะหมี่กึ่งสำเร็จรูป|instantnoodles"),
}
LABELS = {
    "hot_double": r"ส[ูี]ตร[เแ][ผย][็]ด(?:x|×|คูณ)2|(?:เผ็ด|เย็ด)คูณสอง",
    "hot": r"สูตร[เแ][ผย][็]ด|hot(?:and|&)?spic",
    "mala": r"(?:รส|รa)?หม[่า้]?า[ลส][่]?า|mala",
    "no_sugar_added": r"nosugaradded|ไม่ใส่น้ำตาล|ไม่ใส่น้ําตาล|ไม่เติมน้ำตาล",
    "pork": r"สูตรหมู|เน[ื็ั]?[อว้่]{0,3}หม[ูุ]?แท้?|porkflavou?r",
    "full_flavour": r"^(?:สูตร)?ครบรส$",
    "balanced": r"กลมกล่อม|กามกล่อม|กคมกคม",
    "vegan": r"vegan|วีแกน",
    "tasty": r"^tasty$",
    "soup": r"ปรุงน้ำซุป|ปรุงน้ําซุป|ปรุงน้ำ[ไๆา]|ปรุงน้ํา[ไๆา]|ปรุงซุป",
    "stir_fry": r"หมัก[.,·]?ผัด|อมก[.,·]?ผัด|ผัด[.,·]?ปรุง|stirfry",
    "hot_pot": r"ชาบู|ธาบู|ชาบไ|ซาบู|hotpot",
    "grill": r"ปิ้งย่าง|grill",
}


def _clean(text: str) -> str:
    return re.sub(r"[\s:()=–—_\-]", "", unicodedata.normalize("NFC", text).casefold())


def _impact(reading: Reading) -> float:
    x0, y0, x1, y1 = reading.box
    area = (x1 - x0) * (y1 - y0)
    return reading.confidence * (0.67 + min(0.33, math.sqrt(area) * 3.0))


def _matching(readings: list[Reading], pattern: str, *, confidence: float = 0.66) -> list[Reading]:
    matches = [item for item in readings if item.confidence >= confidence and re.search(pattern, _clean(item.text))]
    return sorted(matches, key=_impact, reverse=True)


def _near(a: Reading, b: Reading) -> bool:
    if a.at != b.at:
        return False
    ax0, ay0, ax1, ay1 = a.box
    bx0, by0, bx1, by1 = b.box
    x_distance = max(0., ax0 - bx1, bx0 - ax1)
    y_distance = max(0., ay0 - by1, by0 - ay1)
    return x_distance < 0.19 and y_distance < 0.26


def _supported(matches: list[Reading], *, single: float = 0.84, repeated: float = 0.71) -> Reading | None:
    if not matches:
        return None
    best = matches[0]
    times = [item.at for item in matches if item.confidence >= repeated]
    if best.confidence >= single or (times and max(times) - min(times) >= 0.25):
        return best
    return None


def _category(readings: list[Reading]) -> tuple[str, list[Reading]]:
    candidates = {key: _matching(readings, pattern) for key, (_, pattern) in CATEGORIES.items()}
    sesame_matches = _matching(readings, CATEGORIES["sesame_dip"][1], confidence=0.62)
    dip_context = _matching(readings, f"{LABELS['hot_pot']}|{LABELS['mala']}", confidence=0.72)
    contextual_sesame = (len({item.at for item in sesame_matches}) >= 2
                         and any(_near(item, context) for item in sesame_matches for context in dip_context))
    if contextual_sesame:
        candidates["sesame_dip"] = sesame_matches
    # Some specialized names also contain a broader class on the same label.
    broader = {"all_purpose_sauce": "cooking_sauce", "sesame_dip": "dipping_sauce"}
    for precise, broad in broader.items():
        if _supported(candidates[precise]) or (precise == "sesame_dip" and contextual_sesame):
            candidates[broad] = [item for item in candidates[broad] if not any(_near(item, p) for p in candidates[precise])]
    scores = {}
    for key, matches in candidates.items():
        best = _supported(matches)
        if key == "sesame_dip" and contextual_sesame and not best:
            best = matches[0]
        if best is not None:
            occurrences = len({item.at for item in matches})
            scores[key] = _impact(best) * (1 + 0.08 * min(4, occurrences - 1))
    if not scores:
        raise ReviewDraftError("REVIEW_LABEL_UNREADABLE", "อ่านชื่อสินค้าจากคลิปได้ไม่ชัด ลองใช้คลิปที่เห็นด้านหน้าฉลากชัดขึ้น")
    sorted_types = sorted(scores, key=scores.get, reverse=True)
    highest = sorted_types[0]
    if len(sorted_types) > 1 and scores[sorted_types[1]] >= scores[highest] * 0.94:
        other = sorted_types[1]
        first, second = candidates[highest][0], candidates[other][0]
        if not _near(first, second) and broader.get(highest) != other and broader.get(other) != highest:
            raise ReviewDraftError("REVIEW_PRODUCT_AMBIGUOUS", "พบฉลากหลายสินค้าในคลิป ลองใช้คลิปที่เห็นสินค้าหลักชัดขึ้น")
    return highest, candidates[highest]


def _brand(readings: list[Reading], anchors: list[Reading]) -> tuple[str, list[Reading]]:
    # Preserve source association even when the brand is printed on two lines.
    nearby = [item for item in readings if any(_near(item, anchor) for anchor in anchors)]
    thai_pure = _matching(nearby, r"เพียวฟ[ูุ้ั]+ดส[์]?|purefoods", confidence=0.75)
    if thai_pure:
        return "เพียวฟู้ดส์", thai_pure[:1]
    for pure in _matching(nearby, r"^pure$", confidence=0.82):
        foods = next((r for r in _matching(nearby, r"^foods$", confidence=0.72) if _near(r, pure)), None)
        if foods is not None:
            return "เพียวฟู้ดส์", [pure, foods]
    for nize in _matching(nearby, r"^(?:nize|[tdvyl]i?ze|ize)$|(?:ไนซ์?|ในซ)ซีซันน", confidence=0.72):
        logo = next((r for r in _matching(nearby, r"^seasonings?$", confidence=0.83) if _near(r, nize)), None)
        if logo is not None or _clean(nize.text) == "nize":
            return "ไนซ์ ซีซันนิ่ง", [nize, logo] if logo else [nize]
    return "", []


def _qualifiers(readings: list[Reading], anchors: list[Reading], product: str) -> dict[str, Reading]:
    nearby = [item for item in readings if any(_near(item, anchor) for anchor in anchors)]
    if product == "seasoning_powder":
        # Curved tubs sometimes show the variant and front name at different turning angles.
        nearby = readings
    facts = {}
    for name, pattern in LABELS.items():
        direct = _matching(nearby, pattern)
        proof = _supported(direct, single=0.82, repeated=0.69)
        if name == "full_flavour" and not proof and "pork" in facts:
            exact = _matching(nearby, pattern, confidence=0.50)
            proof = next((item for item in exact if _near(item, facts["pork"])
                          and (item.confidence >= 0.75 or item.corroborating)), None)
        if name == "pork" and not proof and product == "seasoning_powder":
            exact_flavour = _matching(nearby, LABELS["full_flavour"], confidence=0.75)
            proof = next((item for item in direct if item.confidence >= 0.78 and any(_near(item, c) for c in exact_flavour)), None)
        if proof:
            facts[name] = proof
    if product == "seasoning_powder" and "pork" in facts and "balanced" in facts:
        exact = _matching(nearby, r"^(?:สูตร)?กลมกล่อม$", confidence=0.72)
        meats = _matching(nearby, LABELS["pork"], confidence=0.74)
        pairs = [(meat, flavour) for meat in meats for flavour in exact
                 if _near(meat, flavour) and _above_pork(flavour.box, meat)]
        if pairs:
            meat, flavour = max(pairs, key=lambda pair: _impact(pair[0]) + _impact(pair[1]))
            if meat.at != facts["pork"].at:
                meat = replace(meat, corroborating=(facts["pork"],))
            if flavour.at != facts["balanced"].at:
                flavour = replace(flavour, corroborating=(facts["balanced"],))
            facts.update(pork=meat, balanced=flavour)
    return facts


def _compose(product: str, brand: str, facts: dict[str, Reading], duration: float) -> tuple[str, str, str, set[str]]:
    category = CATEGORIES[product][0]
    qualifiers = []
    used = set()
    if product == "chicken_coating":
        if "hot_double" in facts:
            qualifiers = ["สูตรเผ็ดคูณสอง"]
            used.add("hot_double")
        elif "hot" in facts:
            qualifiers = ["สูตรเผ็ด"]
            used.add("hot")
        cover = "ปีกไก่ฉ่ำซอส" + (" สายเผ็ด" if qualifiers else "")
        hook = "อยากกินปีกไก่ฉ่ำซอสสักจานไหม"
        suggestions = ["ลองคลุกไก่ทอดตอนร้อน ๆ ให้ซอสเคลือบทั่ว", "กินคู่บะหมี่ร้อน ๆ หรือข้าวสวยก็น่าลอง"]
    elif product in {"sesame_dip", "dipping_sauce"}:
        if "mala" in facts:
            qualifiers = ["รสหม่าล่า"]
            used.add("mala")
        cover = "ชาบูจิ้มหม่าล่า" if qualifiers else "น้ำจิ้มคู่มื้อชาบู"
        hook = "ชวนทำมื้อปิ้งย่างกับเพื่อน"
        suggestions = ["ลองจิ้มหมูย่างกับน้ำจิ้มทีละนิด", "จะกินคู่ชาบูร้อน ๆ ก็เข้ากัน"]
    elif product == "all_purpose_sauce":
        if "no_sugar_added" in facts:
            qualifiers = ["สูตรไม่ใส่น้ำตาล"]
            used.add("no_sugar_added")
        cover = "ซุปเห็ดก็ได้ ผัดผักก็เข้า"
        hook = "ซุปเห็ดร้อน ๆ หรือผัดผักมื้อนี้ เลือกได้ทั้งสอง"
        suggestions = ["ค่อย ๆ เติมในหม้อซุปแล้วชิม", "วันไหนอยากผัดผักก็หยิบซอสขวดเดิมมาปรุงได้"]
    elif product == "seasoning_powder":
        if "pork" in facts and "full_flavour" in facts and _near(facts["pork"], facts["full_flavour"]):
            qualifiers = ["สูตรหมูครบรส"]
            used.update(("pork", "full_flavour"))
        elif "pork" in facts and "balanced" in facts and _near(facts["pork"], facts["balanced"]):
            qualifiers = ["สูตรหมูกลมกล่อม"]
            used.update(("pork", "balanced"))
        elif "balanced" in facts:
            qualifiers = ["สูตรกลมกล่อม"]
            used.add("balanced")
        elif "vegan" in facts:
            qualifiers = ["สูตรวีแกน"]
            used.add("vegan")
        cover = "ซุปเห็ดร้อน ๆ" + (" " + qualifiers[0] if qualifiers else "")
        hook = "ซุปเห็ดร้อน ๆ กับข้าวสวยสักถ้วย มื้อนี้ลงตัวเลย"
        suggestions = ["เติมทีละนิดแล้วชิมให้พอดี", "โรยต้นหอมก่อนตัก น่าจะเข้ากับน้ำซุปร้อน ๆ"]
        if "vegan" in facts and "pork" not in used:
            used.add("vegan")
            if qualifiers != ["สูตรวีแกน"]:
                suggestions.insert(0, "ตัวผงเป็นสูตรวีแกน ใช้กับซุปเห็ดล้วนได้")
            else:
                hook = "ชอบน้ำซุปร้อน ๆ ที่ตักเห็ดได้เต็มคำไหม"
                suggestions = ["ค่อย ๆ เติมผงลงในน้ำซุปแล้วชิม", "มื้อไหนอยากงดเนื้อ เอาไปปรุงซุปเห็ดล้วนได้"]
    elif product == "curry_paste":
        cover, hook = "แกงร้อน ๆ กินคู่ข้าวสวย", "อยากทำแกงสักหม้อไว้กินกับข้าวสวยไหม"
        suggestions = ["ลองผัดพริกแกงให้หอมก่อนเติมกะทิ", "ค่อย ๆ ชิมให้ได้รสที่ชอบแล้วตักเสิร์ฟร้อน ๆ"]
    elif product == "instant_noodles":
        cover, hook = "บะหมี่ร้อน ๆ เพิ่มไข่สักฟอง", "อยากได้ชามอุ่น ๆ สักมื้อไหม"
        suggestions = ["ลองทำตามวิธีปรุงบนซองแล้วใส่ไข่กับผัก", "ตักเสิร์ฟตอนร้อน ๆ กำลังน่ากิน"]
    else:
        cover, hook = "ปรุงซุปให้น่าตัก", "อยากซดซุปร้อน ๆ สักถ้วยไหม"
        suggestions = ["ลองค่อย ๆ เติมซอสตอนน้ำซุปเดือดเบา ๆ แล้วชิม", "ตักคู่ข้าวสวยร้อน ๆ ก็น่าลอง"]

    title = " ".join(part for part in (category, brand, *qualifiers) if part)
    punctuation = "?" if hook.endswith("ไหม") else "!"
    parts = [hook + punctuation, "ใช้" + title, *suggestions, "ใครอยากลองกดตะกร้าเหลืองเลย!"]
    limit = min(560, math.floor(duration * 9.55))
    letters = lambda text: len(re.sub(r"\s+", "", text))
    if sum(map(letters, parts[:2])) > limit:
        parts = parts[1:]
    if letters(parts[0]) > limit:
        parts[0] = "ใช้" + category
    output = []
    for part in parts:
        if sum(map(letters, output)) + letters(part) <= limit:
            output.append(part)
    return title, cover, " ".join(output), used


def _sample_times(duration: float) -> list[float]:
    opening = {time for time in (0.30, 0.95, 1.65, 2.20) if time < duration - 0.10}
    uniform = {round(duration * fraction / 16, 3) for fraction in range(2, 16)}
    midpoints = {round(duration * fraction, 3) for fraction in (1 / 3, 2 / 3)}
    return sorted(opening | uniform | midpoints)


def _scan(source: Path, times: list[float], models, resolution: int = 1152, *,
          bilingual: bool = False, enhance_contrast: bool = False) -> list[Reading]:
    readings = []
    clahe = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(8, 8)) if enhance_contrast else None
    for time in times:
        captured = _capture(source, time)
        if captured:
            frame, actual_time = captured
            if clahe is not None:
                luma = clahe.apply(cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY))
                frame = cv2.cvtColor(luma, cv2.COLOR_GRAY2BGR)
            readings.extend(_read_frame(frame, actual_time, models, resolution, bilingual))
    return readings


def _expanded_quad(box: np.ndarray, x0: float, x1: float, y0: float, y1: float) -> np.ndarray:
    def point(x, y):
        top = box[0] * (1 - x) + box[1] * x
        bottom = box[3] * (1 - x) + box[2] * x
        return top * (1 - y) + bottom * y

    return np.array([point(x0, y0), point(x1, y0), point(x1, y1), point(x0, y1)], dtype=np.float32)


def _recover_mala(source: Path, times: list[float], models) -> tuple[list[Reading], list[Reading]]:
    """Resolve faded marks over a detected variant line and bind it to the same sesame label."""
    detector, thai, _ = models
    contrast = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(8, 8))
    for seek in times:
        capture = _capture(source, seek)
        if not capture:
            continue
        frame, at = capture
        height, width = frame.shape[:2]
        neighbors = _read_frame(frame, at, models)
        sesame = _matching(neighbors, r"(?:น้ำจิ้ม|น้ําจิ้ม|[hนม][าํำ][อขจยม][ิี]?ม?)งา", confidence=0.62)
        label_context = _matching(neighbors, f"{LABELS['hot_pot']}|{LABELS['grill']}|สำหรับ|ลำหรับ|เหมาะกับ", confidence=0.76)
        if not sesame or not label_context:
            continue
        luma = contrast.apply(cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY))
        enhanced = cv2.cvtColor(luma, cv2.COLOR_GRAY2BGR)
        for box in _proposals(frame, detector, 1920):
            x0, y0 = box.min(axis=0)
            x1, y1 = box.max(axis=0)
            x0, y0, x1, y1 = (float(x0 / width), float(y0 / height), float(x1 / width), float(y1 / height))
            nearby = [item for item in sesame if item.box[2] <= (x0 + x1) / 2
                      and abs(item.box[2] - x0) <= 0.10
                      and abs((item.box[1] + item.box[3] - y0 - y1) / 2) <= 0.065]
            if not nearby or not any(_near(anchor, context) for anchor in nearby for context in label_context):
                continue
            rough, confidence = _recognize(frame, box, *thai)
            if confidence < 0.55 or not re.search(LABELS["mala"], _clean(rough)):
                continue
            for padding in ((-0.08, 1.08, -0.62, 1.43), (-0.10, 1.10, -0.28, 1.22)):
                expanded = _expanded_quad(box, *padding)
                text, confidence = _recognize(enhanced, expanded, *thai)
                if re.search(r"หม่าล่า|mala", _clean(text)) and confidence >= 0.82:
                    x0, y0 = expanded.min(axis=0)
                    x1, y1 = expanded.max(axis=0)
                    bounds = tuple(round(max(0.0, min(1.0, float(v))), 4)
                                   for v in (x0 / width, y0 / height, x1 / width, y1 / height))
                    return nearby, [Reading(text, confidence, at, bounds)]
    return [], []


def _above_pork(box: tuple[float, float, float, float], pork: Reading) -> bool:
    x0, y0, x1, y1 = box
    px0, py0, px1, py1 = pork.box
    overlap = min(x1, px1) - max(x0, px0)
    return (overlap >= min(x1 - x0, px1 - px0) * 0.42
            and py0 - 0.12 < y0 < py0 and py0 - 0.09 < y1 < py1 + 0.015)


def _same_label_row(a: Reading, b: Reading) -> bool:
    ax0, ay0, ax1, ay1 = a.box
    bx0, by0, bx1, by1 = b.box
    x_overlap = min(ax1, bx1) - max(ax0, bx0)
    y_center_movement = abs((ay0 + ay1 - by0 - by1) / 2)
    return x_overlap >= 0.5 * min(ax1 - ax0, bx1 - bx0) and y_center_movement <= 0.045


def _read_flavour_near_pork(source: Path, seek: float, models, pork: Reading) -> list[Reading]:
    captured = _capture(source, seek)
    if not captured:
        return []
    frame, at = captured
    detector, thai, _ = models
    height, width = frame.shape[:2]
    hsv = cv2.cvtColor(frame, cv2.COLOR_BGR2HSV)
    low_saturation = cv2.cvtColor(255 - hsv[:, :, 1], cv2.COLOR_GRAY2BGR)
    readings = []
    for resolution in (1152, 1536, 1920):
        for quad in _proposals(frame, detector, resolution):
            x0, y0 = quad.min(axis=0)
            x1, y1 = quad.max(axis=0)
            bounds = tuple(round(max(0., min(1., float(v))), 4)
                           for v in (x0 / width, y0 / height, x1 / width, y1 / height))
            if not _above_pork(bounds, pork):
                continue
            for view in (frame, low_saturation):
                text, confidence = _recognize(view, quad, *thai)
                if confidence >= 0.50 and re.fullmatch(LABELS["full_flavour"], _clean(text)):
                    readings.append(Reading(text, confidence, at, bounds))
    return readings


def _recover_pork_flavour(source: Path, duration: float, times: list[float], models, pork: Reading,
                         readings: list[Reading]) -> tuple[Reading | None, list[float]]:
    original = min((seek for seek in times if 0 <= pork.at - seek <= 0.085),
                   key=lambda seek: pork.at - seek, default=max(0.0, pork.at - 0.01))
    seeks = [round(original, 3)]
    seeks.extend(round(original + offset, 3) for offset in (0.13, 0.26, -0.13, -0.26)
                 if 0 <= original + offset < duration - 0.04)
    primary = [item for item in _matching(readings, LABELS["full_flavour"], confidence=0.50)
               if _near(item, pork) and _above_pork(item.box, pork)]
    sampled = []
    for seek in seeks:
        sampled.append(seek)
        rescanned = _read_flavour_near_pork(source, seek, models, pork)
        primary.extend(item for item in rescanned if item.at == pork.at)
        if not primary:
            continue
        best = max(primary, key=lambda item: item.confidence)
        if best.confidence >= 0.78:
            return best, sampled
        corroborating = [item for item in rescanned if item.confidence >= 0.70
                         and 0.07 <= abs(item.at - best.at) <= 0.32 and _same_label_row(best, item)]
        if corroborating:
            strongest = max(corroborating, key=lambda item: item.confidence)
            return replace(best, corroborating=(strongest,)), sampled
    return None, sampled


def _recover_balanced_pair(source: Path, duration: float, times: list[float], models, pork: Reading
                           ) -> tuple[list[Reading], list[float]]:
    original = min((seek for seek in times if 0 <= pork.at - seek <= 0.085),
                   key=lambda seek: pork.at - seek, default=max(0.0, pork.at - 0.01))
    contrast = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(8, 8))
    sampled = []
    for offset in (0.0, 0.13, 0.26, -0.13, -0.26):
        seek = round(original + offset, 3)
        if not 0 <= seek < duration - 0.04:
            continue
        sampled.append(seek)
        captured = _capture(source, seek)
        if not captured:
            continue
        frame, at = captured
        regular = _read_frame(frame, at, models)
        luma = contrast.apply(cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY))
        contrast_frame = cv2.cvtColor(luma, cv2.COLOR_GRAY2BGR)
        reread = [*regular, *_read_frame(contrast_frame, at, models, 1536)]
        meats = [item for item in _matching(reread, LABELS["pork"], confidence=0.74)
                 if _same_label_row(item, pork)]
        flavours = _matching(reread, r"^(?:สูตร)?กลมกล่อม$", confidence=0.72)
        pairs = [(meat, flavour) for meat in meats for flavour in flavours
                 if _near(meat, flavour) and _above_pork(flavour.box, meat)]
        if pairs:
            return list(max(pairs, key=lambda pair: _impact(pair[0]) + _impact(pair[1]))), sampled
    return [], sampled


def _resolve(source: Path, duration: float, models) -> tuple[str, list[Reading], list[Reading], list[float]]:
    times = _sample_times(duration)
    readings = _scan(source, times, models)
    try:
        product, anchors = _category(readings)
    except ReviewDraftError as error:
        if error.code != "REVIEW_LABEL_UNREADABLE":
            raise
        additional = [round(duration * fraction, 3) for fraction in (0.08, 0.21, 0.29, 0.45, 0.57, 0.71, 0.84, 0.96)]
        readings.extend(_scan(source, additional, models, 1536))
        times.extend(additional)
        product, anchors = _category(readings)
    qualifiers = _qualifiers(readings, anchors, product)
    if (product == "seasoning_powder" and "pork" in qualifiers
            and not {"full_flavour", "balanced", "vegan"} & qualifiers.keys()):
        recovered, sampled = _recover_pork_flavour(source, duration, times, models, qualifiers["pork"], readings)
        if recovered:
            readings.append(recovered)
            qualifiers = _qualifiers(readings, anchors, product)
        times.extend(sampled)
    uncertain_powder = product == "seasoning_powder" and not {"full_flavour", "balanced", "vegan"} & qualifiers.keys()
    uncertain_dip = product == "sesame_dip" and "mala" not in qualifiers
    if uncertain_powder or uncertain_dip:
        label_frames = sorted({item.at for item in anchors if item.at > duration * 0.10})[:3]
        original_seeks = []
        if uncertain_dip:
            label_frames = sorted({item.at for item in anchors[:3]})
            context = _matching(readings, LABELS["hot_pot"], confidence=0.76)
            if context:
                first_context_frame = min(item.at for item in context)
                label_frames.insert(0, first_context_frame)
                original_seeks = [seek for seek in times if 0 <= first_context_frame - seek <= 0.085]
        offsets = (-0.60, -0.28, 0.0) if uncertain_dip else (-0.28, 0.0, 0.30, 0.60)
        additional = sorted({round(t + dt, 3) for t in label_frames for dt in offsets if 0 <= t + dt < duration - 0.04})
        new_readings = _scan(source, additional, models, 1920, bilingual=uncertain_powder, enhance_contrast=uncertain_dip)
        pattern = CATEGORIES[product][1]
        new_anchors = _matching(new_readings, pattern, confidence=0.62 if uncertain_dip else 0.66)
        anchors = sorted([*anchors, *new_anchors], key=_impact, reverse=True)
        readings.extend(new_readings)
        times.extend(additional)
        if uncertain_dip and "mala" not in _qualifiers(readings, anchors, product):
            bound_anchors, recovered = _recover_mala(source, sorted(set(original_seeks + additional)), models)
            anchors.extend(bound_anchors)
            readings.extend(recovered)
    qualifiers = _qualifiers(readings, anchors, product)
    if (product == "seasoning_powder" and "pork" in qualifiers and "balanced" in qualifiers
            and not _near(qualifiers["pork"], qualifiers["balanced"])):
        paired, sampled = _recover_balanced_pair(source, duration, times, models, qualifiers["pork"])
        readings.extend(paired)
        times.extend(sampled)
    return product, anchors, readings, sorted(set(times))


def draft_review(source: Path, *, duration: float | None = None) -> dict:
    """Draft from the decoded video alone, keeping each label claim traceable to a frame."""
    if not review_draft_available():
        raise ReviewDraftError("REVIEW_ENGINE_UNAVAILABLE", "ระบบอ่านฉลากยังไม่พร้อม กรุณาลองใหม่อีกครั้ง", 503)
    try:
        models = _models(_model_folder())
    except Exception as exc:
        raise ReviewDraftError("REVIEW_ENGINE_UNAVAILABLE", "เปิดโมเดลอ่านฉลากไม่ได้ กรุณาลองใหม่อีกครั้ง", 503) from exc
    try:
        source = Path(source).resolve(strict=True)
        if duration is None:
            duration = inspect_video(source)["duration"]
        if not math.isfinite(duration) or duration < 6:
            raise ReviewDraftError("REVIEW_CLIP_SHORT", "เลือกคลิปยาวอย่างน้อย 6 วินาทีเพื่อให้ระบบทำบทรีวิวได้")
        product, anchors, readings, times = _resolve(source, duration, models)
    except (subprocess.SubprocessError, OSError, KeyError, ValueError, StopIteration, cv2.error) as exc:
        raise ReviewDraftError("REVIEW_VIDEO_UNREADABLE", "อ่านเฟรมจากคลิปนี้ไม่ได้ กรุณาลองส่งออกไฟล์วิดีโอใหม่") from exc

    brand, brand_items = _brand(readings, anchors)
    facts = _qualifiers(readings, anchors, product)
    title, cover, narration, script_facts = _compose(product, brand, facts, duration)
    evidence = {
        "model": "pp-ocrv5-mobile-th-onnx",
        "source_seconds": duration,
        "sampled_seconds": times,
        "requested_seek_seconds": times,
        "observed_frame_seconds": sorted({round(item.at, 3) for item in readings}),
        "timestamp_basis": "FFmpeg frame PTS relative to uploaded media start",
        "product": {"class": product, "label": CATEGORIES[product][0],
                    "observations": [item.evidence() for item in anchors[:3]]},
        "brand": {"label": brand, "observations": [item.evidence() for item in brand_items]} if brand else None,
        "qualifiers": {key: {**item.evidence(), "used_in_copy": key in script_facts}
                       for key, item in facts.items()},
        "menu_basis": "culinary recommendations based on product class",
    }
    return {"schema_version": REVIEW_DRAFT_VERSION, "title": title, "cover": cover,
            "narration_text": narration, "evidence": evidence}
