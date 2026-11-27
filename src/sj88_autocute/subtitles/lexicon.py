"""Thai tokenizer (PyThaiNLP newmm) plus the e-commerce compound / keyword word lists."""
from __future__ import annotations


# Ported from Voice8 EXTRA_WORDS + food/e-commerce vocabulary so Thai tokenizer never splits compounds awkwardly
EXTRA_WORDS = {
    "โซล่าเซลล์", "โซลาร์เซลล์", "โซล่า", "โซลาร์", "สปอร์ตไลท์", "สปอตไลท์", "ไฟสปอร์ตไลท์",
    "แอลอีดี", "ไอพี", "ยูเอสบี", "บลูทูธ", "ไวไฟ", "ไร้สาย", "พาวเวอร์แบงค์", "สมาร์ทโฟน",
    "แบตเตอรี่", "ทัชสกรีน", "เซ็นเซอร์", "รีโมท", "ไอโฟน", "แอนดรอยด์", "เอียร์บัด", "ไมโครโฟน",
    "ลำโพง", "หูฟัง", "กันน้ำ", "กันฝุ่น", "กันกระแทก", "ชาร์จเร็ว", "ไทป์ซี", "แอมป์", "วัตต์",
    "โวลต์", "มิลลิแอมป์", "ไฮไลท์", "โปรโมชั่น", "ออนไลน์", "ไลฟ์สด", "ช้อปปี้", "ลาซาด้า", "ติ๊กต็อก",
    "เพียวฟู้ดส์", "ซอสเคลือบไก่", "ซอสเคลือบ", "สูตรเผ็ด", "คูณสอง", "ไก่ทอด", "บะหมี่", "มาม่า", "เกาหลี", "ซอสเกาหลี",
    "เผ็ดจี๊ด", "จัดเต็ม", "กลมกล่อม", "ทำง่าย", "แค่คลุก", "ต้องลอง", "ห้ามพลาด", "สายแซ่บ",
    "เต็มรส", "จัดจ้าน", "สะใจ", "อร่อยฟิน", "หอมฉ่ำ", "ฟินสุดๆ", "น่ากิน", "เข้มข้น", "กรอบนอกนุ่มใน",
}


# Thai connectors / prepositions that must NOT be left dangling at the end of a WordSub cue
_DANGLING_TAIL_WORDS = frozenset({
    "แค่", "หรือ", "ก็", "กับ", "ของ", "ที่", "ใน", "จาก", "เพื่อ", "และ", "แต่", "ว่า",
    "เป็น", "จะ", "ต้อง", "ไม่", "ให้", "คือ", "ถ้า", "เมื่อ", "จน", "แบบ", "เอา",
    "ความ", "การ", "ผู้", "นัก",
})


# Short Thai suffixes/intensifiers that should stay glued to the preceding token rather than starting a new cue
_ATTACH_PREV_WORDS = frozenset({
    "จี๊ด", "เต็ม", "เลย", "นะ", "คะ", "ค่ะ", "ครับ", "น้า", "มาก", "สุด", "จริง", "สุดๆ",
})


# Built-in commercial power words for automatic keyword pop-highlighting
_POWER_KEYWORDS = frozenset({
    "เผ็ด", "เผ็ดจี๊ด", "จัดเต็ม", "ฉ่ำ", "หอมฉ่ำ", "อร่อย", "อร่อยฟิน", "ฟิน", "ทำง่าย", "แค่คลุก",
    "ต้องลอง", "ห้ามพลาด", "คุ้ม", "เด็ด", "แซ่บ", "สายแซ่บ", "ฟรี", "ลด", "โปร", "ใหม่", "แท้", "ดีจริง",
})


_TOKENIZER = None


def _tokenize(text: str) -> list[str]:
    global _TOKENIZER
    try:
        if _TOKENIZER is None:
            from pythainlp.corpus.common import thai_words
            from pythainlp.tokenize import Tokenizer
            _TOKENIZER = Tokenizer(custom_dict=set(thai_words()) | EXTRA_WORDS, engine="newmm")
        return [t for t in _TOKENIZER.word_tokenize(text) if t.strip()]
    except Exception:
        return [text[i:i + 6] for i in range(0, len(text), 6)]
