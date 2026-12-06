"""Opening cover templates (55 Voice8 V5/Signature presets), face-aware placement, and visual callouts.

Ported from Voice8 `app/product_cover.py` and `app/cover_face_placement.py` with zero FastAPI dependencies,
plus a clean top-zone visual callout badge renderer (`add_visual_callouts`) for "เติมตัวหนังสือตามภาพ".
"""
from __future__ import annotations

from itertools import islice
import math
from pathlib import Path
import re
import unicodedata
from typing import Any

from .logging_util import get_logger

_log = get_logger("cover")

REVIEW_STYLE = "review_pill"

COVER_PRESETS: dict[str, dict[str, Any]] = {
    REVIEW_STYLE: {
        "name": "ขาวขอบดำ · ป้ายแดง",
        "colors": ("#FFFFFF", "#FFFFFF"),
        "outline": ("#100E0E", "#760712", "#5D0914"),
    },
    "sticker": {"name": "สติกเกอร์ป๊อป", "colors": ("#FFFFFF", "#3A184A"), "outline": ("#351641", "#FFF0BD")},
    "market": {"name": "ป้ายขายเด่น", "colors": ("#FFFFFF", "#FFE266"), "outline": ("#4D1521", "#4D1521")},
    "premium": {"name": "พรีเมียม", "colors": ("#FFF5DD", "#AFEBD4"), "outline": ("#0F231F", "#0F231F")},
    "comic": {"name": "คอมิกรีวิว", "colors": ("#162438", "#FFFFFF"), "outline": ("#B4FFF6", "#162438")},
}

_REVIEW_FONT_SIZES = (86, 108, 79)
_REVIEW_OUTLINES = (5.0, 2.2, 4.0)
_REVIEW_CENTERS = (32, 106, 177)
_REVIEW_TEXT_WIDTHS = (388, 432, 376)
_REVIEW_PILL_TEXT_WIDTH = 375


def _box(left, top, right, bottom):
    return ((left, top), (right, top), (right, bottom), (left, bottom))


def _spark(x, y):
    return ((x, y - 19), (x + 6, y - 6), (x + 19, y), (x + 6, y + 6),
            (x, y + 19), (x - 6, y + 6), (x - 19, y), (x - 6, y - 6))


def _soft_box(left, top, right, bottom, radius):
    step = round(radius * 0.3)
    return ((left + radius, top), (right - radius, top),
            (right - step, top + step), (right, top + radius),
            (right, bottom - radius), (right - step, bottom - step),
            (right - radius, bottom), (left + radius, bottom),
            (left + step, bottom - step), (left, bottom - radius),
            (left, top + radius), (left + step, top + step))


def _template(name, description, colors, outline, graphics, *, frame=None,
              placement="top", sizes=(88, 77, 58), centers=(40, 115, 177)):
    return {
        "name": name, "description": description, "colors": colors, "outline": outline,
        "graphics": graphics, "frame": frame, "placement": placement,
        "font_sizes": sizes, "line_centers": centers, "outline_widths": (4.0, 3.3, 2.8),
    }


def _pastel(name, description, colors, graphics, **layout):
    return {
        **_template(name, description, colors, ("#FFFCF8",) * 3, graphics, **layout),
        "category": "pastel", "third_color": colors[1], "outer_outline": "#FFFCF8",
    }


def _slanted_band(left, top, right, bottom):
    return ((left + 21, top), (right, top), (right - 21, bottom), (left, bottom))


def _ticket_band(left, top, right, bottom):
    middle = (top + bottom) // 2
    return ((left, top), (right, top), (right - 13, middle), (right, bottom),
            (left, bottom), (left + 13, middle))


def _pill_band(left, top, right, bottom):
    return _soft_box(left, top, right, bottom, (bottom - top) // 2)


def _multicolor(name, description, inks, fills, edges, *, placement="middle", frame=None):
    bounds = ((9, 5, 447, 70), (15, 76, 441, 140), (9, 146, 447, 206))
    bands = [[(fill, edge(*rect))] for fill, edge, rect in zip(fills, edges, bounds)]
    return {
        **_template(name, description, inks[:2], ("#FFFCF8",) * 3, [],
                    placement=placement, frame=frame, sizes=(86, 76, 66), centers=(38, 108, 176)),
        "category": "pastel_multicolor", "third_color": inks[2], "outer_outline": "#FFFCF8",
        "line_graphics": bands,
    }


def _signature_cover(name, description, inks, outlines, bands, *, placement="top", frame=None,
                     sizes=(76, 69, 55), centers=(37, 109, 174), outer="#151616"):
    return {
        **_template(name, description, inks[:2], outlines, [], placement=placement,
                    frame=frame, sizes=sizes, centers=centers),
        "category": "signature", "third_color": inks[2], "outer_outline": outer, "line_graphics": bands,
    }


_V5_TEMPLATES: dict[str, dict[str, Any]] = {
    "native_green": _template(
        "เขียวเข้ม · กรอบสด", "หัวเขียวขอบขาวดำ พร้อมกรอบรอบเฟรม",
        ("#3EA55B", "#FFFFFF"), ("#FFFFFF", "#141B13", "#153E24"),
        [("#1A572C", _box(119, 152, 337, 202)), ("#7BDC75", _box(133, 151, 323, 155)),
         ("#85E66D", _spark(42, 41)), ("#85E66D", _spark(414, 41))], frame="#428D4B"),
    "amber_cream": _template(
        "ครีมทอง · อุ่นละมุน", "หัวส้มบนป้ายครีมโค้งมุม กรอบทองอ่อน",
        ("#A85219", "#FFFFFF"), ("#FFF4D1", "#322016", "#664628"),
        [("#725028", ((49, 8), (406, 8), (427, 86), (31, 86))),
         ("#FFEBC3", ((43, 0), (412, 0), (424, 76), (35, 76))),
         ("#B97C40", _box(139, 153, 317, 200))], frame="#DBAF70"),
    "cobalt_punch": _template(
        "น้ำเงินจัด · สปอร์ต", "กรอบน้ำเงินและป้ายเฉียงแบบสปอร์ต",
        ("#9AD8FF", "#FFFFFF"), ("#F5FDFF", "#0E244D", "#1B2C65"),
        [("#162B66", ((21, 84), (450, 73), (429, 148), (4, 155))),
         ("#2F63DD", ((31, 90), (441, 80), (421, 141), (15, 148))),
         ("#80D9FF", ((341, 156), (425, 153), (413, 164), (335, 168)))], frame="#3159B8"),
    "charcoal_mono": _template(
        "ขาวดำ · ตัวหนา", "ขาวขอบดำ กรอบเทาเข้มและเส้นขาวคั่น",
        ("#FFFFFF", "#E2EAF1"), ("#151515", "#16181C", "#212229"),
        [("#121418", _box(65, 4, 391, 82)), ("#D9E0E4", _box(114, 146, 342, 151)),
         ("#25282D", _box(111, 153, 345, 201))], frame="#565D64"),
    "pop_burst": _template(
        "ป๊อประเบิด · แดงขาว", "ปาดขาวเฉียง ดาวเหลือง และหัวแดงขนาดใหญ่",
        ("#EA3530", "#FFFFFF"), ("#FFFFFF", "#47150E", "#6B260D"),
        [("#4D1D16", ((8, 69), (454, 51), (438, 145), (14, 161))),
         ("#FFF9E8", ((10, 57), (451, 42), (443, 117), (21, 143))),
         ("#F7AE2C", _spark(39, 32)), ("#FFCB42", _spark(418, 151)),
         ("#EB5629", ((93, 145), (358, 137), (366, 202), (79, 207)))],
        placement="middle", sizes=(94, 73, 57), centers=(69, 126, 176)),
    "berry_label": _template(
        "เบอร์รี · ริบบิ้นคู่", "ริบบิ้นเฉียงชมพูกับม่วงสำหรับสองหัวข้อความ",
        ("#FFFFFF", "#FFF2F6"), ("#6A1C55", "#3B1355", "#702E51"),
        [("#3B1846", ((26, 20), (434, 4), (445, 87), (8, 100))),
         ("#D23D82", ((23, 11), (433, 0), (442, 78), (10, 92))),
         ("#7130A5", ((18, 97), (448, 86), (425, 154), (29, 158))),
         ("#FFABCA", _spark(409, 172))], placement="middle"),
    "mint_badge": _template(
        "มิ้นต์ · ป้ายรีวิว", "ป้ายเขียวมิ้นต์ ขีดมุมขาว และบรรทัดรองเข้ม",
        ("#F1FFEF", "#D0FFEA"), ("#0A594C", "#0F372B", "#1C644F"),
        [("#114539", _box(18, 12, 438, 92)), ("#2B9B76", _box(22, 8, 434, 81)),
         ("#D7FFDE", _box(31, 13, 66, 18)), ("#D7FFDE", _box(390, 72, 425, 77)),
         ("#185744", _box(96, 147, 360, 204))], placement="middle"),
    "yellow_flash": _template(
        "เหลืองแฟลช · สายโปร", "หัวเหลืองคมและแถบดำตัดทอง",
        ("#FFF34A", "#FFFFFF"), ("#161604", "#322000", "#2C2505"),
        [("#5F4704", ((33, 15), (452, 10), (419, 143), (6, 147))),
         ("#272205", ((32, 5), (445, 3), (419, 130), (9, 136))),
         ("#F9C917", ((23, 6), (50, 5), (28, 129), (4, 135))),
         ("#F9C917", ((414, 6), (442, 4), (420, 129), (394, 131))),
         ("#845500", _box(130, 151, 326, 200))], placement="middle"),
    "gold_editorial": _template(
        "ทองเข้ม · พรีเมียม", "เส้นทองบางและป้ายเขียวเข้มเรียบ",
        ("#FFE5A5", "#F9F6EC"), ("#171F18", "#18271D", "#3A3220"),
        [("#15291F", _box(31, 3, 425, 198)), ("#AB8A4A", _box(37, 9, 419, 12)),
         ("#AB8A4A", _box(37, 190, 419, 193)), ("#BDA16E", _box(122, 83, 334, 86)),
         ("#E6BD68", _spark(52, 39)), ("#E6BD68", _spark(404, 39))],
        placement="middle", sizes=(79, 70, 54)),
    "pastel_rose": _pastel(
        "ชมพูกุหลาบ · โบว์ริบบิ้น", "ป้ายชมพูซ้อนขาวกับปลายริบบิ้น",
        ("#711D46", "#563048"),
        [("#E6A2BA", ((4, 28), (96, 28), (96, 96), (4, 96), (24, 62))),
         ("#E6A2BA", ((360, 28), (452, 28), (432, 62), (452, 96), (360, 96))),
         ("#F7C4D6", _soft_box(22, 10, 434, 87, 32)),
         ("#FFF1F6", _soft_box(46, 88, 410, 144, 23)),
         ("#F7D5E2", _soft_box(98, 151, 358, 201, 22))],
        placement="middle", centers=(48, 116, 175)),
    "pastel_lavender": _pastel(
        "ลาเวนเดอร์ · ดาวประกาย", "ป้ายม่วงนุ่มขอบคู่และดาวครีม",
        ("#4E287D", "#41295D"),
        [("#AB91DB", _soft_box(14, 8, 442, 201, 26)),
         ("#E9DFFF", _soft_box(19, 13, 437, 196, 23)),
         ("#FBF6FF", _soft_box(34, 89, 422, 146, 24)),
         ("#FFF0B8", _spark(43, 38)), ("#FFF0B8", _spark(414, 170))],
        centers=(47, 116, 169)),
    "pastel_peach": _pastel(
        "พีช · สติกเกอร์ฉีก", "ป้ายพีชขอบฉีกกับแถบครีมเฉียง",
        ("#782F22", "#683C31"),
        [("#EEA68E", ((7, 24), (428, 9), (448, 26), (431, 42), (450, 56), (429, 75),
                      (442, 88), (21, 101), (32, 83), (10, 65), (29, 49))),
         ("#FFE1D4", ((21, 31), (419, 17), (433, 29), (418, 44), (435, 57), (415, 73),
                      (428, 81), (36, 93), (44, 81), (24, 65), (43, 49))),
         ("#FFF3DE", ((23, 98), (438, 87), (423, 149), (16, 155))),
         ("#FFC6AE", _soft_box(101, 152, 355, 201, 19))],
        placement="middle", centers=(51, 119, 176)),
    "pastel_mint": _pastel(
        "มิ้นต์อ่อน · ป้ายคู่", "ป้ายมิ้นต์เหลื่อมกันพร้อมกรอบบาง",
        ("#175B4F", "#224C43"),
        [("#94CCB7", _soft_box(29, 12, 441, 96, 26)),
         ("#C9F2E3", _soft_box(15, 3, 429, 85, 26)),
         ("#EAF9EF", _soft_box(50, 86, 421, 146, 21)),
         ("#B8E2CD", _box(108, 151, 348, 201)),
         ("#FFFDF1", _box(124, 155, 332, 158))],
        frame="#A4DBCB", centers=(44, 116, 176)),
    "pastel_sky": _pastel(
        "ฟ้าคราม · เมฆนุ่ม", "กลุ่มเมฆฟ้าและป้ายขาวละมุน",
        ("#194674", "#334E6E"),
        [("#BDDDF9", _soft_box(8, 21, 448, 92, 30)),
         ("#DBEEFF", _soft_box(42, 7, 177, 77, 31)),
         ("#DBEEFF", _soft_box(287, 10, 415, 78, 30)),
         ("#EDF8FF", _soft_box(23, 34, 433, 147, 32)),
         ("#CBE4F8", _soft_box(87, 152, 369, 203, 23))],
        centers=(57, 112, 177)),
    "pastel_lemon": _pastel(
        "เลมอนครีม · ซันไชน์", "กรอบครีมเหลืองและดาวเล็ก",
        ("#584415", "#59472F"),
        [("#F3D788", _soft_box(13, 9, 443, 199, 24)),
         ("#FFF1B8", _soft_box(19, 15, 437, 193, 21)),
         ("#FFF9E4", _soft_box(39, 83, 417, 144, 21)),
         ("#E8B849", _spark(44, 43)), ("#E8B849", _spark(414, 160))],
        centers=(46, 113, 169)),
    "pastel_sage": _pastel(
        "เซจ · ป้ายสมุนไพร", "ป้ายเขียวหม่นซ้อนครีมและใบไม้",
        ("#35523D", "#3E4D37"),
        [("#A4BD9C", _soft_box(19, 13, 437, 100, 17)),
         ("#DAE8CE", _soft_box(26, 7, 430, 90, 16)),
         ("#F6F1DF", _soft_box(31, 89, 425, 148, 17)),
         ("#CADABB", _soft_box(103, 152, 353, 200, 18)),
         ("#799776", ((14, 131), (22, 111), (42, 102), (39, 122), (25, 136))),
         ("#799776", ((442, 111), (433, 132), (413, 141), (417, 121), (430, 109)))],
        placement="middle", centers=(48, 119, 176)),
    "pastel_lilac": _pastel(
        "ม่วงชมพู · ป้ายสองชั้น", "แถบไลแลคและชมพูซ้อนเฉียง",
        ("#512D79", "#753256"),
        [("#C4ACED", ((17, 10), (447, 4), (427, 85), (8, 96))),
         ("#E8DAFA", ((29, 14), (439, 9), (417, 79), (16, 88))),
         ("#F7C7DD", ((13, 94), (432, 85), (448, 142), (29, 153))),
         ("#FFF0F8", _soft_box(81, 154, 375, 201, 21)),
         ("#FFD9EC", _spark(413, 35))],
        placement="middle", centers=(44, 118, 177)),
    "pastel_sand": _pastel(
        "วนิลลา · กระดาษคราฟต์", "การ์ดครีมซ้อนทรายและเส้นขอบบาง",
        ("#62412C", "#524336"),
        [("#D8B497", _box(25, 10, 431, 197)),
         ("#F5E1C8", _box(31, 15, 425, 192)),
         ("#FFF5E3", _box(40, 25, 416, 183)),
         ("#DABCA1", _box(89, 80, 367, 83)),
         ("#DABCA1", _box(114, 139, 342, 142)),
         ("#E8CCAC", ((381, 25), (416, 25), (416, 60)))],
        frame="#EBD3B6", centers=(51, 112, 163)),
    "pastel_sorbet": _pastel(
        "ซอร์เบต์ · คละสี", "สามป้ายชมพู ฟ้า และเหลือง",
        ("#692D53", "#284E65"),
        [("#F5C4DA", _soft_box(13, 7, 443, 84, 36)),
         ("#D6E8FA", _soft_box(26, 87, 430, 146, 29)),
         ("#FFF0BE", _soft_box(101, 151, 355, 201, 24)),
         ("#FFF6C8", _spark(44, 44)), ("#EBBFDE", _spark(410, 119))],
        placement="middle", centers=(45, 116, 175)),
    "multicolor_strawberry": _multicolor(
        "สตรอว์เบอร์รีมิลค์", "ชมพูกุหลาบ → ไลแลค → มิ้นต์",
        ("#80274D", "#543379", "#185748"), ("#F8C9DA", "#E7D9FA", "#D0F2E3"),
        (_pill_band, _pill_band, _pill_band)),
    "multicolor_sunrise": _multicolor(
        "ซันไรส์ซอร์เบต์", "พีช → เหลืองครีม → ฟ้าอ่อน",
        ("#7C3526", "#654B0D", "#234D74"), ("#FFD4BC", "#FFF0AD", "#D5ECFA"),
        (_slanted_band, _slanted_band, _slanted_band), placement="top"),
    "multicolor_garden": _multicolor(
        "สวนดอกไม้", "เขียวเซจ → ชมพูฝุ่น → ม่วงกลีบดอก",
        ("#335038", "#783753", "#4E3478"), ("#D6E6C8", "#F4D4E1", "#E8DDF8"),
        (_box, _pill_band, _box), frame="#B6CCAF"),
    "multicolor_ice": _multicolor(
        "ไอซ์เบอร์รี", "ฟ้าเย็น → ม่วงน้ำแข็ง → ชมพูเบอร์รี",
        ("#214E78", "#4D3D74", "#79345D"), ("#CBE8FC", "#DDDDF8", "#F8CBE8"),
        (_ticket_band, _ticket_band, _ticket_band), placement="top"),
    "multicolor_bakery": _multicolor(
        "เบเกอรี่เช้า", "ครีมโกโก้ → พีช → พิสตาชิโอ",
        ("#65422F", "#823B31", "#3E5735"), ("#F4E2C9", "#FFD5C8", "#E0EBC7"),
        (_box, _ticket_band, _pill_band)),
    "multicolor_beach": _multicolor(
        "ทะเลวันหยุด", "น้ำทะเล → เหลืองทราย → ชมพูปะการัง",
        ("#15565E", "#654C17", "#833C3E"), ("#C5EEEC", "#FAECC3", "#FFD4D1"),
        (_pill_band, _slanted_band, _pill_band), placement="top", frame="#ACDFDC"),
    "multicolor_cloud": _multicolor(
        "เมฆสามชั้น", "ฟ้าหมอก → วานิลลา → โรสครีม",
        ("#2F4D77", "#62502F", "#763C56"), ("#D9E6FF", "#FFF4D5", "#F9DAE5"),
        (_pill_band, _box, _ticket_band)),
    "multicolor_fruit": _multicolor(
        "ฟรุตพาเหรด", "ม่วงองุ่น → ส้มแอปริคอต → เขียวแพร์",
        ("#593077", "#85411D", "#405721"), ("#E6CFF6", "#FFDFC3", "#E2F1C8"),
        (_slanted_band, _ticket_band, _slanted_band), placement="top"),
    "multicolor_jelly": _multicolor(
        "เจลลีริบบิ้น", "ม่วงเจลลี → ชมพูบับเบิล → เลมอน",
        ("#592F83", "#852E54", "#665218"), ("#DCCAF8", "#FBC9E0", "#FFF1B7"),
        (_ticket_band, _slanted_band, _box)),
    "multicolor_macaron": _multicolor(
        "มาการองสามรส", "เลมอน → ลาเวนเดอร์ → เขียวมิ้นต์",
        ("#654A14", "#4D367E", "#18564B"), ("#FFEAA7", "#E5D9FA", "#CAF2DE"),
        (_box, _pill_band, _pill_band), placement="top", frame="#F1DEAA"),
}

_SIGNATURE_TEMPLATES: dict[str, dict[str, Any]] = {
    "quality_red_ticket": _signature_cover(
        "ตั๋วแดง · ขาวขอบดำ", "ป้ายตัดมุมแดงสด แถบขาว และบรรทัดรองสีหมึก",
        ("#FFFFFF", "#A51623", "#FFFFFF"), ("#4D0710", "#FFF9EB", "#14161B"),
        [
            [("#6A0C18", _ticket_band(8, 11, 448, 77)), ("#CD202C", _ticket_band(8, 4, 448, 70)),
             ("#FFD8D2", _box(44, 8, 85, 12)), ("#FFD8D2", _box(371, 61, 412, 65))],
            [("#FFF8EF", _slanted_band(13, 78, 443, 143))],
            [("#1B191D", _pill_band(27, 149, 429, 202))],
        ]),
    "quality_ink_strip": _signature_cover(
        "พาดหัวข่าว · ขาวดำ", "ตัวใหญ่บนป้ายดำกับเส้นคู่และกระดาษขาว",
        ("#FFFFFF", "#11161B", "#FFFFFF"), ("#101317", "#F8F7F2", "#13171B"),
        [
            [("#161A20", _box(10, 3, 446, 72)), ("#FFFFFF", _box(21, 7, 435, 10)),
             ("#FFFFFF", _box(21, 65, 435, 68))],
            [("#F9F7F0", _box(10, 78, 446, 142)), ("#333941", _box(15, 82, 23, 138))],
            [("#30353C", _box(36, 149, 420, 202)), ("#EDF0F3", _box(114, 198, 342, 201))],
        ], placement="middle"),
    "quality_mango_burst": _signature_cover(
        "มะม่วง · คอมิก", "ป้ายเหลืองทรงฟ้าผ่าและแถบม่วงเข้ม",
        ("#2C1837", "#FFF8CB", "#3A204C"), ("#FFF4B4", "#2F143B", "#FFF7D8"),
        [
            [("#5A2458", ((7, 27), (38, 9), (75, 12), (104, 2), (426, 5), (448, 28),
                          (428, 51), (451, 71), (26, 75), (32, 51))),
             ("#FFCF46", ((8, 24), (43, 10), (78, 13), (107, 3), (422, 6), (437, 25),
                          (417, 48), (438, 66), (30, 70), (36, 49)))],
            [("#48215B", _slanted_band(10, 78, 446, 143)), ("#F9AF52", _box(41, 132, 75, 137))],
            [("#FFE57D", _ticket_band(20, 148, 436, 203))],
        ], placement="middle", outer="#2D1936"),
    "quality_cyan_signal": _signature_cover(
        "ฟ้าไฟฟ้า · เทครีวิว", "ป้ายมุมตัดและเส้นเหมือนหน้าปัดอุปกรณ์",
        ("#A9F7FF", "#09283C", "#C8F8FF"), ("#0B2033", "#A0EEFA", "#123749"),
        [
            [("#10263A", ((28, 3), (436, 3), (446, 21), (446, 61), (426, 73), (10, 73), (10, 21))),
             ("#44DBF5", _box(27, 7, 90, 11)), ("#44DBF5", _box(366, 64, 430, 68))],
            [("#8CECF7", _slanted_band(10, 78, 446, 142)), ("#2D91B1", _box(35, 134, 93, 137))],
            [("#163D56", _box(38, 148, 418, 203)), ("#55DAEE", _box(47, 154, 53, 197)),
             ("#55DAEE", _box(402, 154, 408, 197))],
        ], frame="#2B9DB2"),
    "quality_plum_stage": _signature_cover(
        "พลัมทอง · เวที", "หัวสีทองบนป้ายพลัมทรงเวทีและป้ายงาช้าง",
        ("#FFE8AE", "#562738", "#FFF3CC"), ("#3D192E", "#FFF4E2", "#431C34"),
        [
            [("#A87358", _soft_box(11, 3, 445, 75, 29)), ("#471D39", _soft_box(16, 7, 440, 71, 24)),
             ("#D0A76C", _box(48, 62, 408, 65))],
            [("#FFF1D9", _pill_band(14, 78, 442, 141))],
            [("#67364D", _soft_box(40, 148, 416, 202, 14)), ("#F1CC82", _box(64, 197, 392, 201))],
        ], placement="middle", outer="#411C30"),
    "quality_olive_card": _signature_cover(
        "มะกอก · การ์ดกระดาษ", "ครีมบนป้ายมะกอก ขีดกระดาษและมุมมน",
        ("#FDF0C4", "#3B431F", "#F5F1D9"), ("#353D23", "#F7F0CF", "#303822"),
        [
            [("#3B4329", _box(14, 12, 450, 77)), ("#566536", _soft_box(7, 4, 443, 71, 12)),
             ("#DDE7A4", _box(25, 61, 82, 66))],
            [("#EEE4B9", _box(14, 78, 442, 142)), ("#74804D", _box(28, 83, 34, 137))],
            [("#424F2B", _soft_box(32, 148, 424, 202, 14))],
        ], outer="#302E1D"),
    "quality_peach_tags": _signature_cover(
        "พีช · ป้ายห้อย", "ป้ายพีชตัดมุมสลับงาช้างและเขียวอ่อน",
        ("#743628", "#6C492E", "#25493B"), ("#FFF3E6", "#FFF9E7", "#F0FFF1"),
        [
            [("#DA947B", ((9, 27), (31, 8), (447, 8), (447, 72), (31, 72), (9, 53))),
             ("#FFCCB1", ((9, 22), (31, 4), (447, 4), (447, 67), (31, 67), (9, 49))),
             ("#A15C4C", _soft_box(26, 30, 39, 43, 6))],
            [("#FFEFCD", _ticket_band(10, 78, 446, 142))],
            [("#CDE9D8", _slanted_band(20, 148, 436, 202))],
        ], placement="middle", outer="#FFFBF4"),
    "quality_lilac_stack": _signature_cover(
        "ม่วงนม · การ์ดซ้อน", "การ์ดม่วงขอบนมกับเงาเหลื่อมสีชมพู",
        ("#513276", "#744563", "#3D3F64"), ("#FDF3FF", "#FFF3F8", "#F4F4FF"),
        [
            [("#C58CBD", _soft_box(19, 12, 451, 78, 14)), ("#E2D1F6", _soft_box(9, 3, 441, 69, 14)),
             ("#F8EEFF", _box(31, 7, 126, 11))],
            [("#CE9BC8", _soft_box(20, 86, 448, 149, 14)), ("#F4D2E6", _soft_box(9, 77, 437, 141, 14))],
            [("#D7DDF8", _soft_box(20, 150, 436, 203, 14))],
        ], outer="#FFFAFF"),
    "quality_ocean_capsule": _signature_cover(
        "ทะเล · แคปซูล", "แคปซูลกรมท่าซ้อนเส้นน้ำ และป้ายฟองคลื่น",
        ("#E1FCF9", "#0C5A63", "#FFFFFF"), ("#0B3448", "#E8FFFC", "#0B4759"),
        [
            [("#79D9D7", _pill_band(9, 4, 447, 72)), ("#154B62", _pill_band(15, 9, 441, 67)),
             ("#8ADFD8", _box(52, 60, 104, 64))],
            [("#BDEFE6", _pill_band(10, 78, 446, 141))],
            [("#216F7A", _pill_band(24, 148, 432, 202))],
        ], placement="middle", outer="#0C3548"),
    "quality_coral_pop": _signature_cover(
        "คอรัล · โปสเตอร์สด", "ป้ายส้มคอรัลเฉียงตัดน้ำเงินและกระดาษครีม",
        ("#3D2043", "#FFEEE0", "#612E49"), ("#FFDAD1", "#29284F", "#FFF6EB"),
        [
            [("#683B76", _slanted_band(9, 13, 449, 76)), ("#FF917D", _slanted_band(8, 4, 448, 69)),
             ("#FFCEAA", _box(37, 58, 84, 63))],
            [("#3C3A73", _ticket_band(10, 79, 446, 143)), ("#F8C0A0", _box(118, 135, 338, 138))],
            [("#FBE0C7", _slanted_band(21, 148, 435, 203))],
        ], placement="middle", outer="#432944"),
    "quality_sunrise_sweep": _signature_cover(
        "ส้มพระอาทิตย์ · ปาดเฉียง", "ป้ายส้มเข้มซ้อนเงาแดงและเส้นสีอาทิตย์",
        ("#FFF8DD", "#653020", "#FFF5DA"), ("#59211B", "#FFF0C7", "#54241C"),
        [
            [("#933825", ((6, 17), (441, 5), (449, 64), (15, 77))),
             ("#DC622A", ((8, 10), (441, 2), (442, 58), (15, 69))),
             ("#FFD37E", ((24, 60), (146, 57), (146, 62), (25, 66)))],
            [("#FFE0A3", _soft_box(11, 78, 445, 143, 15))],
            [("#A64228", _slanted_band(34, 150, 422, 202))],
        ], outer="#662A21"),
    "quality_film_clap": _signature_cover(
        "ฟิล์ม · สเลตขาวดำ", "สเลตขอบลายเฉียงและแถบฟิล์มสลับขาว",
        ("#FFFFFF", "#171E28", "#FFFFFF"), ("#171B22", "#F6F6EB", "#15171B"),
        [
            [("#191C22", _box(10, 4, 446, 72)),
             *[("#F5F2E9", ((x + 6, 5), (x + 24, 5), (x + 18, 14), (x, 14))) for x in range(20, 421, 28)]],
            [("#F2EFE5", _ticket_band(12, 77, 444, 143)),
             ("#2F3440", _box(28, 84, 34, 136)), ("#2F3440", _box(422, 84, 428, 136))],
            [("#303640", _box(24, 150, 432, 203)), ("#A0A7AE", _box(56, 194, 400, 197))],
        ], placement="middle"),
    "quality_sapphire_stamp": _signature_cover(
        "แซฟไฟร์ · ตราประทับ", "ตราสีน้ำเงินขอบมุมตัด แถบฟ้าอ่อน และริบบิ้น",
        ("#E9F5FF", "#193D8A", "#FCF7EC"), ("#183A76", "#E5F0FF", "#152D60"),
        [
            [("#8BD2FF", _ticket_band(8, 3, 448, 73)), ("#224A9F", _ticket_band(16, 8, 440, 68)),
             ("#E3F5FF", _box(44, 12, 74, 15)), ("#E3F5FF", _box(382, 60, 412, 63))],
            [("#BBD9FF", _soft_box(14, 78, 442, 143, 16))],
            [("#233D74", _slanted_band(29, 150, 427, 203))],
        ], frame="#5178CC", outer="#162B52"),
    "quality_cherry_check": _signature_cover(
        "เชอร์รี · ลายตาราง", "ป้ายแดงเชอร์รีแต้มตารางสลับ แถบครีมกับชมพู",
        ("#FFF5EF", "#7C2342", "#6B1735"), ("#621933", "#FFF5E2", "#FFF2EF"),
        [
            [("#A82147", _soft_box(10, 4, 446, 72, 14)),
             *[("#FFF1DE", _box(x, 9 + (i % 2) * 8, x + 7, 16 + (i % 2) * 8))
               for i, x in enumerate((23, 31, 39, 47, 401, 409, 417, 425))]],
            [("#FCE2C8", _pill_band(15, 78, 441, 142))],
            [("#F8AFC0", _ticket_band(23, 148, 433, 203))],
        ], placement="middle", outer="#6C1536"),
    "quality_lime_meter": _signature_cover(
        "ไลม์ · ขีดสปีด", "ป้ายไลม์ตัดเขียวเข้มพร้อมขีดแนวสปอร์ต",
        ("#253B23", "#E9FFAC", "#22331C"), ("#EDFFBC", "#1A382D", "#F1FFBE"),
        [
            [("#BEE85E", _slanted_band(7, 4, 449, 72)),
             ("#516B32", ((20, 55), (53, 55), (48, 61), (16, 61))),
             ("#516B32", ((392, 10), (426, 10), (422, 16), (388, 16)))],
            [("#21483C", _ticket_band(12, 78, 444, 143))],
            [("#D7ED8E", _soft_box(28, 149, 428, 202, 17))],
        ], outer="#1E3629"),
    "quality_caramel_wrap": _signature_cover(
        "คาราเมล · ซองกระดาษ", "กระดาษน้ำตาลอุ่นซ้อนขอบเส้นเย็บและแถบโกโก้",
        ("#482D23", "#FFF2DC", "#4C2E22"), ("#FBE1BB", "#502D24", "#FCEBD2"),
        [
            [("#F4C78F", _box(9, 4, 447, 72)),
             *[("#9B694F", _box(x, 8, x + 12, 11)) for x in range(24, 415, 22)]],
            [("#714538", _soft_box(12, 79, 444, 143, 10))],
            [("#FFE1B5", _ticket_band(24, 148, 432, 202))],
        ], placement="middle", outer="#553328"),
    "quality_cloud_postcard": _signature_cover(
        "ฟ้าหมอก · โปสต์การ์ด", "ป้ายฟ้าขอบขาว แถบครีม และมุมไปรษณียบัตร",
        ("#234975", "#435368", "#285374"), ("#F6FCFF", "#FFFBF3", "#F4FAFF"),
        [
            [("#F9FCFF", _box(8, 2, 448, 73)), ("#C9E5F8", _box(13, 7, 443, 68)),
             ("#7EA7C9", _box(407, 11, 435, 16)), ("#7EA7C9", _box(407, 19, 435, 23))],
            [("#FFF5E1", _box(14, 78, 442, 142)), ("#BAD6ED", _box(21, 82, 28, 138))],
            [("#D7EAF6", _pill_band(25, 148, 431, 203))],
        ], outer="#F7FBFE"),
    "quality_rose_arc": _signature_cover(
        "กุหลาบ · ป้ายครึ่งวง", "ป้ายโค้งสีชมพูและแถบเบอร์รีตัดสีครีม",
        ("#722F51", "#FFF1E6", "#693345"), ("#FFF1F3", "#6C3159", "#FFF7EF"),
        [
            [("#D38DA5", _pill_band(8, 6, 448, 76)), ("#F4BCD0", _pill_band(14, 3, 442, 69)),
             ("#FFF4F4", _soft_box(40, 15, 59, 34, 9)), ("#FFF4F4", _soft_box(397, 37, 416, 56, 9))],
            [("#873A64", _pill_band(12, 78, 444, 142))],
            [("#FCE0D3", _soft_box(26, 148, 430, 202, 16))],
        ], placement="middle", outer="#743251"),
    "quality_jade_fold": _signature_cover(
        "หยก · มุมพับ", "การ์ดหยกมุมพับและแถบสะระแหน่",
        ("#E8FFF2", "#1D6252", "#F3FFF0"), ("#17473D", "#EAFFF1", "#1F554B"),
        [
            [("#25715F", ((8, 4), (421, 4), (448, 27), (448, 72), (8, 72))),
             ("#73C5A7", ((420, 5), (447, 27), (420, 27))),
             ("#A7E1BD", _box(24, 62, 112, 66))],
            [("#C7EBD5", _slanted_band(10, 78, 446, 142))],
            [("#245C4D", _box(28, 149, 428, 203))],
        ], outer="#193F39"),
    "quality_noir_marquee": _signature_cover(
        "ดำทอง · ไฟป้าย", "ป้ายดำทรงโรงหนัง ขอบทอง และดวงไฟรอบหัว",
        ("#FFE6A2", "#5D391B", "#FFF0C5"), ("#322212", "#FFF0BF", "#463321"),
        [
            [("#AE7842", _soft_box(7, 3, 449, 74, 17)), ("#281D1B", _soft_box(12, 7, 444, 70, 13)),
             *[("#F3C979", _soft_box(x, 10, x + 5, 15, 2)) for x in range(25, 433, 22)]],
            [("#F4D49A", _ticket_band(12, 78, 444, 143))],
            [("#65452F", _pill_band(29, 149, 427, 202))],
        ], placement="middle", outer="#3B241C"),
}

_V5_RENDER_TEMPLATES = {**_V5_TEMPLATES, **_SIGNATURE_TEMPLATES}
ALL_COVER_STYLES = {**COVER_PRESETS, **_V5_RENDER_TEMPLATES}

_CLASSIC_GRAPHICS = {
    REVIEW_STYLE: [
        ("#700913", ((55, 65), (401, 65), (420, 71), (435, 84), (442, 102), (442, 122),
                     (435, 140), (420, 153), (401, 159), (55, 159), (36, 153), (21, 140),
                     (14, 122), (14, 102), (21, 84), (36, 71))),
        ("#D30916", ((55, 60), (401, 60), (420, 66), (435, 79), (442, 97), (442, 117),
                     (435, 135), (420, 148), (401, 154), (55, 154), (36, 148), (21, 135),
                     (14, 117), (14, 97), (21, 79), (36, 66))),
        ("#FFDB75", ((41, 36), (46, 46), (57, 50), (46, 54), (41, 64), (36, 54), (25, 50), (36, 46))),
        ("#FFDB75", ((407, 157), (411, 164), (419, 167), (411, 170), (407, 177), (403, 170), (395, 167), (403, 164))),
    ],
    "sticker": [
        ("#301643", ((15, 26), (411, 13), (445, 112), (29, 126))),
        ("#953BA5", ((8, 18), (408, 5), (432, 103), (22, 117))),
        ("#F29ACA", ((18, 22), (409, 9), (412, 20), (21, 33))),
        ("#372140", ((66, 121), (452, 112), (446, 193), (54, 196))),
        ("#FFDA76", ((64, 114), (448, 105), (439, 185), (54, 189))),
        ("#FFF0B8", ((12, 136), (22, 117), (30, 136), (48, 145), (29, 153), (20, 173), (11, 153), (0, 145))),
    ],
    "market": [
        ("#43131F", ((18, 15), (455, 15), (423, 196), (12, 196))),
        ("#AF244B", ((13, 8), (453, 8), (430, 111), (1, 111))),
        ("#EE5476", ((13, 8), (453, 8), (449, 21), (10, 21))),
        ("#75213C", ((2, 120), (430, 120), (417, 188), (13, 188))),
        ("#FFE266", ((18, 120), (33, 120), (28, 188), (13, 188))),
        ("#FFE266", ((397, 27), (429, 27), (424, 34), (392, 34))),
    ],
    "premium": [
        ("#29473F", ((5, 9), (452, 9), (452, 197), (5, 197))),
        ("#E1CF9E", ((0, 3), (450, 3), (450, 191), (0, 191))),
        ("#17342F", ((2, 5), (448, 5), (448, 189), (2, 189))),
        ("#C6AA74", ((45, 107), (405, 107), (405, 109), (45, 109))),
        ("#C6AA74", ((16, 18), (78, 18), (78, 21), (16, 21))),
        ("#C6AA74", ((372, 174), (434, 174), (434, 177), (372, 177))),
    ],
    "comic": [
        ("#172438", ((2, 44), (22, 28), (22, 6), (66, 14), (412, 4), (441, 25), (438, 42),
                     (456, 64), (441, 83), (443, 190), (40, 202), (13, 179), (19, 141), (2, 121))),
        ("#63E1DD", ((17, 48), (39, 32), (33, 16), (70, 23), (410, 13), (429, 28), (427, 46),
                     (444, 65), (431, 80), (432, 108), (33, 123), (14, 111))),
        ("#263755", ((32, 130), (436, 115), (435, 180), (39, 192), (19, 174))),
        ("#FFF170", ((0, 32), (11, 18), (20, 31), (10, 44))),
        ("#FFF170", ((423, 188), (438, 174), (453, 186), (441, 200))),
    ],
}


def list_cover_styles() -> list[dict[str, str]]:
    out: list[dict[str, str]] = []
    for style_id, spec in ALL_COVER_STYLES.items():
        cat = spec.get("category") or ("classic" if style_id in COVER_PRESETS else "v5")
        out.append({"id": style_id, "name": spec["name"], "category": cat})
    return out


def clean_cover_lines(value: list[str] | None, limit: int = 3) -> list[str]:
    if not value:
        return []
    result: list[str] = []
    for line in value[:limit]:
        if not isinstance(line, str):
            continue
        clean = " ".join(re.sub(r"[{}\\\x00-\x1f\x7f]", " ", line).split())
        if len(clean) > 44:
            clean = clean[:43]
            while clean and unicodedata.category(clean[-1]).startswith("M"):
                clean = clean[:-1]
            clean += "…"
        if clean:
            result.append(clean)
    return result


def _text_width_em(line: str) -> float:
    width = 0.0
    for char in line:
        if unicodedata.category(char).startswith("M"):
            continue
        if char == " ":
            width += 0.32
        elif char in "MW@%" or unicodedata.east_asian_width(char) in ("F", "W"):
            width += 1.05
        elif "\u0e01" <= char <= "\u0e5b":
            width += 0.62 if char in "ฌญณฒฬำ" else 0.46
        else:
            width += 0.60
    return max(1.0, width)


def _ass_color(hex_color: str, alpha_percent: int = 0) -> str:
    raw = hex_color.lstrip("#")
    if len(raw) != 6:
        raw = "FFFFFF"
    if alpha_percent > 0:
        aa = round(max(0, min(100, alpha_percent)) * 255 / 100)
        return f"&H{aa:02X}{raw[4:6]}{raw[2:4]}{raw[0:2]}&"
    return f"&H{raw[4:6]}{raw[2:4]}{raw[0:2]}&"


def _ass_time(seconds: float) -> str:
    ticks = max(0, round(float(seconds) * 100))
    hours, rem = divmod(ticks, 360_000)
    minutes, rem = divmod(rem, 6_000)
    secs, centiseconds = divmod(rem, 100)
    return f"{hours}:{minutes:02d}:{secs:02d}.{centiseconds:02d}"


def _selected_cover_top(position: str | None, height: int, block: float) -> float | None:
    if position == "top":
        return height * 0.055
    if position == "center":
        return (height - block) / 2
    if position == "bottom":
        return height * 0.92 - block
    return None


def _rect_overlap(a: tuple[float, float, float, float], b: tuple[float, float, float, float]) -> float:
    w = max(0.0, min(a[2], b[2]) - max(a[0], b[0]))
    h = max(0.0, min(a[3], b[3]) - max(a[1], b[1]))
    return w * h


def _rect_iou(a: tuple[float, float, float, float], b: tuple[float, float, float, float]) -> float:
    inter = _rect_overlap(a, b)
    if inter <= 0:
        return 0.0
    union = _rect_overlap(a, a) + _rect_overlap(b, b) - inter
    return inter / max(1e-6, union)


def detect_faces_3dir(frames: list[Path]) -> dict[str, Any]:
    """3-direction OpenCV face detector (frontal-alt2 + left/right profile) with multi-frame confirmation.

    Ported from Voice8 V6 `v6_autocute_pro_face_geometry.py` + `cover_face_placement.py`.
    Single-frame accidental detections (lamps, plates) are downgraded unless confirmed across
    frames or by multiple detectors.
    """
    try:
        import cv2
        casc_dir = Path(cv2.data.haarcascades)
        frontal = cv2.CascadeClassifier(str(casc_dir / "haarcascade_frontalface_alt2.xml"))
        if frontal.empty():
            frontal = cv2.CascadeClassifier(str(casc_dir / "haarcascade_frontalface_default.xml"))
        profile = cv2.CascadeClassifier(str(casc_dir / "haarcascade_profileface.xml"))
        if frontal.empty():
            _log.warning("OpenCV Haar face cascades unavailable; cover face avoidance disabled")
            return {"confirmed": [], "single": [], "sampled": 0, "available": False}
    except Exception as exc:
        _log.warning("Face detection init failed (%s); cover face avoidance disabled", exc)
        return {"confirmed": [], "single": [], "sampled": 0, "available": False}

    raw_hits: list[tuple[int, str, tuple[float, float, float, float]]] = []
    sampled = 0
    for f_idx, frame in enumerate(islice(frames, 6)):
        img = cv2.imread(str(frame), cv2.IMREAD_GRAYSCALE)
        if img is None:
            continue
        sampled += 1
        fh, fw = img.shape
        ratio = min(1.0, 640.0 / max(fh, fw))
        if ratio < 1.0:
            img = cv2.resize(img, (max(1, round(fw * ratio)), max(1, round(fh * ratio))), interpolation=cv2.INTER_AREA)
        fh, fw = img.shape
        eq = cv2.equalizeHist(img)
        min_side = max(24, round(min(fw, fh) * 0.08))

        detectors = [("frontal", frontal, eq, False)]
        if not profile.empty():
            detectors.append(("profile_l", profile, eq, False))
            detectors.append(("profile_r", profile, cv2.flip(eq, 1), True))

        for det_name, det, src, mirrored in detectors:
            found = det.detectMultiScale(src, scaleFactor=1.08, minNeighbors=5, minSize=(min_side, min_side))
            for x, y, w, h in found[:4]:
                x, y, w, h = int(x), int(y), int(w), int(h)
                if mirrored:
                    x = fw - x - w
                box = (
                    max(0.0, (x - w * 0.14) / fw),
                    max(0.0, (y - h * 0.22) / fh),
                    min(1.0, (x + w * 1.14) / fw),
                    min(1.0, (y + h * 1.14) / fh),
                )
                raw_hits.append((f_idx, det_name, box))

    # Cluster overlapping detections across frames/detectors
    clusters: list[dict[str, Any]] = []
    for f_idx, det_name, box in raw_hits:
        matched = None
        for cl in clusters:
            if _rect_iou(cl["box"], box) >= 0.30:
                matched = cl
                break
        if matched is None:
            clusters.append({"frames": {f_idx}, "detectors": {det_name}, "boxes": [box], "box": box})
        else:
            matched["frames"].add(f_idx)
            matched["detectors"].add(det_name)
            matched["boxes"].append(box)
            xs1, ys1, xs2, ys2 = zip(*matched["boxes"])
            matched["box"] = (
                sum(xs1) / len(xs1), sum(ys1) / len(ys1),
                sum(xs2) / len(xs2), sum(ys2) / len(ys2),
            )

    confirmed: list[tuple[float, float, float, float]] = []
    single: list[tuple[float, float, float, float]] = []
    for cl in clusters:
        if len(cl["frames"]) >= 2 or len(cl["detectors"]) >= 2 or sampled <= 1:
            confirmed.append(cl["box"])
        else:
            single.append(cl["box"])
    return {"confirmed": confirmed, "single": single, "sampled": sampled, "available": True}


def detect_salient_product_boxes(frames: list[Path]) -> list[dict[str, Any]]:
    """Fallback edge-density ROI detector when Vision product_boxes are unavailable."""
    try:
        import cv2
        import numpy as np
    except Exception as exc:
        _log.warning("OpenCV unavailable for product ROI fallback (%s)", exc)
        return []
    if not frames:
        return []
    img = cv2.imread(str(frames[0]))
    if img is None:
        return []
    small = cv2.resize(img, (240, 426), interpolation=cv2.INTER_AREA)
    gray = cv2.cvtColor(small, cv2.COLOR_BGR2GRAY)
    edges = cv2.Canny(gray, 70, 160)
    # Inspect high-detail central band (y=12%..82%) for main product/label cluster
    h, w = edges.shape
    roi = edges[int(h * 0.12):int(h * 0.82), int(w * 0.08):int(w * 0.92)]
    ys, xs = np.where(roi > 0)
    if len(xs) < 400:
        return []
    x1 = (int(np.percentile(xs, 10)) + int(w * 0.08)) / w
    x2 = (int(np.percentile(xs, 90)) + int(w * 0.08)) / w
    y1 = (int(np.percentile(ys, 10)) + int(h * 0.12)) / h
    y2 = (int(np.percentile(ys, 90)) + int(h * 0.12)) / h
    if x2 - x1 < 0.15 or y2 - y1 < 0.15:
        return []
    return [{"kind": "product", "label": "salient_subject", "box": [round(x1, 4), round(y1, 4), round(x2, 4), round(y2, 4)]}]


def choose_adaptive_cover_layout(
    frames: list[Path],
    width: int,
    height: int,
    *,
    requested_position: str = "auto",
    subtitle_position: int = 84,
    subtitles_enabled: bool = True,
    product_boxes: list[dict[str, Any]] | None = None,
    platform: str = "clean",
) -> dict[str, Any]:
    """3-stage adaptive cover placement (standard -> shifted -> scaled) avoiding faces, product labels, subs, and app UI.

    Ported from Voice8 V6 `V6_AUTOCUTE_PRO_FACE_PLACEMENT.md` adaptive fallback spec.
    """
    from .platform_safe import get_platform_profile

    prof = get_platform_profile(platform)
    top_floor = float(prof["top_min_percent"])
    eff_sub_pos = min(int(prof["sub_max_percent"]), int(subtitle_position)) if platform != "clean" else int(subtitle_position)

    face_scan = detect_faces_3dir(frames)
    faces = face_scan["confirmed"]
    prod_items = list(product_boxes or [])
    if not prod_items and frames:
        prod_items = detect_salient_product_boxes(frames)
    prod_rects = [tuple(item["box"]) for item in prod_items if item.get("box") and len(item["box"]) == 4]

    protected_boxes = [
        *[{"kind": "face", "label": "face", "box": [round(v, 4) for v in f]} for f in faces],
        *prod_items,
    ]

    base_scale = min(width * 0.90 / 456, height * 0.24 / 208)
    base_w_norm = (456 * base_scale) / max(1, width)
    base_h_norm = (208 * base_scale) / max(1, height)

    def make_rect(top_pct: float, scale_factor: float) -> tuple[float, float, float, float]:
        w_n = min(0.96, base_w_norm * scale_factor)
        h_n = min(0.40, base_h_norm * scale_factor)
        x1 = max(0.02, (1.0 - w_n) / 2.0)
        y1 = max(top_floor / 100.0, min(0.95 - h_n, top_pct / 100.0))
        return (x1, y1, x1 + w_n, y1 + h_n)

    sub_y = eff_sub_pos / 100.0
    sub_band = (0.0, max(0.0, sub_y - 0.065), 1.0, min(1.0, sub_y + 0.065)) if subtitles_enabled else None

    def evaluate(rect: tuple[float, float, float, float], pref_y: float) -> tuple[float, float, float, float, float]:
        rect_area = max(1e-6, _rect_overlap(rect, rect))
        sub_ov = (_rect_overlap(rect, sub_band) / rect_area) if sub_band else 0.0
        face_ov = max((_rect_overlap(rect, f) / max(1e-6, _rect_overlap(f, f)) for f in faces), default=0.0)
        # Track both fraction of product occluded and fraction of cover box sitting on top of products
        prod_ov = max((_rect_overlap(rect, p) / max(1e-6, _rect_overlap(p, p)) for p in prod_rects), default=0.0)
        cover_on_prod = max((_rect_overlap(rect, p) / rect_area for p in prod_rects), default=0.0)
        return (sub_ov, face_ov, prod_ov, cover_on_prod, abs(rect[1] - pref_y))

    pref_top = max(4.8, top_floor)
    if requested_position in {"top", "center", "bottom"}:
        pos_top = {
            "top": pref_top,
            "center": (1.0 - base_h_norm) * 50.0,
            "bottom": max(pref_top, (min(0.92, (eff_sub_pos - 6) / 100.0) - base_h_norm) * 100.0),
        }[requested_position]
        rect = make_rect(pos_top, 1.0)
        sub_ov, face_ov, prod_ov, _, _ = evaluate(rect, rect[1])
        return {
            "stage": "manual",
            "strategy": "manual",
            "platform": platform,
            "position": requested_position,
            "top_percent": round(rect[1] * 100.0, 2),
            "scale_factor": 1.0,
            "selected_rect": [round(v, 4) for v in rect],
            "selected_face_overlap": round(face_ov, 4),
            "selected_product_overlap": round(prod_ov, 4),
            "selected_sub_overlap": round(sub_ov, 4),
            "face_count": len(faces),
            "single_frame_faces": len(face_scan["single"]),
            "protected_boxes": protected_boxes,
        }

    # Check if the default top safe zone is free of confirmed faces
    top_ref_rect = make_rect(pref_top, 1.0)
    _, top_face_ov, _, _, _ = evaluate(top_ref_rect, pref_top / 100.0)
    top_face_free = top_face_ov <= 0.02

    def candidate_allowed(top_pct: float, prod_ov: float, cover_on_prod: float) -> bool:
        """Prevent dropping covers onto middle/lower full-bleed food/subjects when no face blocks the top."""
        if not top_face_free or top_pct < 20.0:
            return True
        # Only move below the top safe zone without a face forcing us if the lower slot is genuinely clear
        return prod_ov <= 0.05 and cover_on_prod <= 0.08

    # Stage 1: standard positions (top, center, bottom) at full scale 1.0
    std_candidates = [
        ("top", pref_top),
        ("center", (1.0 - base_h_norm) * 50.0),
        ("bottom", max(pref_top, (0.90 - base_h_norm) * 100.0)),
    ]
    best = None
    for pos_name, top_pct in std_candidates:
        rect = make_rect(top_pct, 1.0)
        sub_ov, face_ov, prod_ov, cover_on_prod, dist = evaluate(rect, pref_top / 100.0)
        if not candidate_allowed(top_pct, prod_ov, cover_on_prod):
            continue
        score = (sub_ov > 0.02, face_ov > 0.02, round(face_ov, 3), round(prod_ov, 3), dist)
        cand = (score, "standard", pos_name, rect, 1.0, face_ov, prod_ov, sub_ov)
        if best is None or cand[0] < best[0]:
            best = cand

    # Stage 2: shifted vertical sweep if standard overlaps faces or >18% of a product box
    if best and (best[5] > 0.02 or best[6] > 0.18 or best[7] > 0.02):
        for top_pct in [max(3.2, top_floor), max(4.0, top_floor), max(5.5, top_floor + 0.5), 8.5, 12.0, 18.0, 26.0, 38.0, 52.0, 62.0]:
            rect = make_rect(top_pct, 1.0)
            sub_ov, face_ov, prod_ov, cover_on_prod, dist = evaluate(rect, pref_top / 100.0)
            if not candidate_allowed(top_pct, prod_ov, cover_on_prod):
                continue
            score = (sub_ov > 0.02, face_ov > 0.02, round(face_ov, 3), round(prod_ov, 3), dist)
            pos_name = "top" if top_pct < 25 else ("center" if top_pct < 55 else "bottom")
            cand = (score, "shifted", pos_name, rect, 1.0, face_ov, prod_ov, sub_ov)
            if cand[0] < best[0]:
                best = cand

    # Stage 3: scaled fallback — reserve deep scaling (0.78/0.72) for face avoidance; use gentle 0.88 for top product clearance
    if best and (best[5] > 0.02 or best[6] > 0.22 or best[7] > 0.02):
        scale_ladder = (0.88, 0.78, 0.72) if not top_face_free else (0.88,)
        sweep_tops = (
            [max(3.2, top_floor), max(4.5, top_floor), 8.0, 11.0, 52.0, 60.0]
            if not top_face_free
            else [max(3.2, top_floor), max(4.0, top_floor), max(5.0, top_floor + 0.5), 52.0, 60.0]
        )
        for sf in scale_ladder:
            for top_pct in sweep_tops:
                rect = make_rect(top_pct, sf)
                sub_ov, face_ov, prod_ov, cover_on_prod, dist = evaluate(rect, top_floor / 100.0)
                if not candidate_allowed(top_pct, prod_ov, cover_on_prod):
                    continue
                score = (sub_ov > 0.02, face_ov > 0.02, round(face_ov, 3), round(prod_ov, 3), dist + (1.0 - sf) * 0.25)
                pos_name = "top" if top_pct < 25 else ("center" if top_pct < 55 else "bottom")
                cand = (score, "scaled", pos_name, rect, sf, face_ov, prod_ov, sub_ov)
                if cand[0] < best[0]:
                    best = cand

    _, stage, pos_name, rect, sf, face_ov, prod_ov, sub_ov = best
    return {
        "stage": stage,
        "strategy": "adaptive_face_product" if (faces or prod_rects) else "default_top",
        "platform": platform,
        "position": pos_name,
        "top_percent": round(rect[1] * 100.0, 2),
        "scale_factor": sf,
        "selected_rect": [round(v, 4) for v in rect],
        "selected_face_overlap": round(face_ov, 4),
        "selected_product_overlap": round(prod_ov, 4),
        "selected_sub_overlap": round(sub_ov, 4),
        "face_count": len(faces),
        "single_frame_faces": len(face_scan["single"]),
        "protected_boxes": protected_boxes,
    }


def detect_face_safe_position(
    frames: list[Path],
    width: int,
    height: int,
    subtitle_position: int = 84,
    *,
    product_boxes: list[dict[str, Any]] | None = None,
    platform: str = "clean",
) -> dict[str, Any]:
    """Backward-compatible wrapper around `choose_adaptive_cover_layout`."""
    return choose_adaptive_cover_layout(
        frames, width, height,
        requested_position="auto",
        subtitle_position=subtitle_position,
        product_boxes=product_boxes,
        platform=platform,
    )


def choose_callout_top_percent(
    protected_boxes: list[dict[str, Any]] | None,
    *,
    subtitle_position: int = 84,
    default_top_percent: float = 6.2,
    platform: str = "clean",
) -> float:
    """Pick the cleanest safe vertical slot for top visual callout badges respecting platform UI."""
    from .platform_safe import get_platform_profile

    prof = get_platform_profile(platform)
    min_top = float(prof["callout_default_percent"]) if platform != "clean" else 5.2
    eff_default = max(min_top, float(default_top_percent))
    if not protected_boxes:
        return round(eff_default, 2)
    faces = [tuple(b["box"]) for b in protected_boxes if b.get("kind") == "face" and b.get("box")]
    prods = [tuple(b["box"]) for b in protected_boxes if b.get("kind") != "face" and b.get("box")]
    sub_y = subtitle_position / 100.0
    sub_band = (0.0, max(0.0, sub_y - 0.06), 1.0, min(1.0, sub_y + 0.06))

    top_candidates = sorted({round(max(min_top, p), 2) for p in (5.2, 6.2, 7.8, 10.0, 12.5)})
    lower_pct = max(16.0, subtitle_position - 13.0)

    def score_slot(pct: float) -> tuple[bool, float, float, float, float]:
        rect = (0.10, max(0.02, pct / 100.0 - 0.026), 0.90, min(0.95, pct / 100.0 + 0.026))
        sub_ov = _rect_overlap(rect, sub_band)
        face_ov = max((_rect_overlap(rect, f) / max(1e-6, _rect_overlap(f, f)) for f in faces), default=0.0)
        prod_ov = max((_rect_overlap(rect, p) / max(1e-6, _rect_overlap(p, p)) for p in prods), default=0.0)
        return (sub_ov > 0.001, round(face_ov, 3), round(prod_ov, 3), abs(pct - eff_default), pct)

    top_scored = [score_slot(p) for p in top_candidates]
    best = min(top_scored, key=lambda s: s[:4])

    low = score_slot(lower_pct)
    top_has_face = best[1] > 0.02
    lower_is_genuinely_clear = (not low[0]) and (low[1] <= 0.02) and (low[2] <= 0.03)
    if (top_has_face and low[:3] < best[:3]) or (best[2] > 0.08 and lower_is_genuinely_clear):
        best = low
    return round(best[4], 2)


def resolve_cover_duration(video_duration: float, duration_mode: str = "intro_3s", custom_sec: float = 3.0) -> float:
    """Resolve Voice8 cover duration modes (`intro_3s` | `intro_5s` | `full` | `custom`)."""
    dur = max(0.5, float(video_duration))
    mode = (duration_mode or "intro_3s").strip().lower()
    if mode == "full":
        return dur
    if mode == "intro_5s":
        return min(dur, 5.0)
    if mode == "custom":
        return min(dur, max(0.5, float(custom_sec)))
    return min(dur, max(0.5, float(custom_sec) if custom_sec != 3.0 else 3.0))


def sanitize_cover_custom(custom: list[dict[str, Any]] | dict[str, Any] | None) -> list[dict[str, Any]]:
    """Validate per-line custom cover overrides (ported from Voice8 V5_AUTO_CUSTOM_COVERS)."""
    if not custom:
        return []
    raw_lines = custom.get("lines") if isinstance(custom, dict) else custom
    if not isinstance(raw_lines, list):
        return []
    out: list[dict[str, Any]] = []
    for item in raw_lines[:3]:
        if not isinstance(item, dict):
            continue
        def _hex(val: Any, fallback: str) -> str:
            s = str(val or "").strip()
            return s.upper() if re.fullmatch(r"#[0-9A-Fa-f]{6}", s) else fallback

        size = int(item.get("size") or 76)
        ow = int(item.get("outline_width") if item.get("outline_width") is not None else 4)
        out.append({
            "color": _hex(item.get("color"), "#FFFFFF"),
            "background": _hex(item.get("background"), "#C81D25"),
            "outline": _hex(item.get("outline"), "#141414"),
            "size": max(32, min(96, size)),
            "outline_width": max(0, min(8, ow)),
        })
    return out


def append_opening_cover_ass(
    ass_path: Path,
    *,
    width: int,
    height: int,
    duration: float,
    lines: list[str],
    style: str = "quality_red_ticket",
    font: str = "Bai Jamjuree",
    position: str = "top",
    duration_sec: float = 3.0,
    duration_mode: str = "intro_3s",
    subtitle_position: int = 84,
    adaptive_layout: dict[str, Any] | None = None,
    cover_custom: list[dict[str, Any]] | dict[str, Any] | None = None,
    animate: bool = True,
    text_anim: str = "slide_alt",
    anim_speed: str = "normal",
    enter_anim: bool = False,
) -> dict[str, Any]:
    """Append Voice8 opening cover graphics + styled Thai lines with synchronized enter/exit motion."""
    from .text_anim import build_animated_dialogues, normalize_text_anim

    if style not in ALL_COVER_STYLES:
        raise ValueError(f"ไม่พบแบบปก {style!r}")
    custom_lines = sanitize_cover_custom(cover_custom)
    limit = 3 if (custom_lines or style == REVIEW_STYLE or style in _V5_RENDER_TEMPLATES) else 2
    cleaned = clean_cover_lines(lines, limit)
    end_sec = resolve_cover_duration(duration, duration_mode=duration_mode, custom_sec=duration_sec)
    if not cleaned or end_sec <= 0:
        return {"status": "unavailable", "style": style, "lines": []}

    scale_mult = float((adaptive_layout or {}).get("scale_factor") or 1.0)
    scale_mult = max(0.65, min(1.0, scale_mult))
    explicit_top_pct = (adaptive_layout or {}).get("top_percent")

    eff_anim = "none" if not animate else normalize_text_anim(text_anim, fallback="slide_alt")
    allow_exit = (duration_mode != "full") or (eff_anim not in {"pop", "none"})
    rows: list[str] = []

    def add_anim(
        layer: int,
        x: int,
        y: int,
        align: int,
        tags: str,
        text: str,
        *,
        item_index: int = 0,
        is_shape: bool = False,
        override_preset: str | None = None,
    ) -> None:
        rows.extend(
            build_animated_dialogues(
                layer=layer,
                start=0.0,
                end=end_sec,
                x=x,
                y=y,
                align=align,
                width=width,
                height=height,
                base_tags=tags,
                enter_text=text,
                preset=(override_preset or eff_anim),
                role="cover",
                item_index=item_index,
                speed=anim_speed,
                is_shape=is_shape,
                allow_enter=enter_anim,
                allow_exit=allow_exit,
            )
        )

    def draw_shape(
        color: str,
        points,
        x: int,
        y: int,
        factor: float,
        layer: int = 1,
        opacity: int = 100,
        *,
        item_index: int = 0,
        override_preset: str | None = None,
    ) -> None:
        if opacity <= 0:
            return
        coords = [f"{round(px * factor)} {round(py * factor)}" for px, py in points]
        alpha = rf"\1a&H{round(255 * (100 - opacity) / 100):02X}&" if opacity < 100 else ""
        add_anim(
            layer, x, y, 7,
            rf"\bord0\shad0\1c{_ass_color(color)}{alpha}\p1",
            f"m {coords[0]} l {' '.join(coords[1:])}",
            item_index=item_index,
            is_shape=True,
            override_preset=override_preset,
        )

    if custom_lines:
        # Per-line custom cover renderer (Voice8 V5_AUTO_CUSTOM_COVERS)
        scale = min(width * 0.90 / 456, height * 0.24 / 208) * scale_mult
        left = round((width - 456 * scale) / 2)
        block = 208 * scale
        top = height * float(explicit_top_pct) / 100.0 if explicit_top_pct is not None else (
            _selected_cover_top(position if position in {"top", "center", "bottom"} else None, height, block) or height * 0.05
        )
        top = round(max(height * 0.03, min(top, height * 0.95 - block)))
        band_rects = ((10, 4, 446, 70), (14, 76, 442, 141), (20, 147, 436, 203))
        band_centers = (37, 108, 175)
        for i, line in enumerate(cleaned):
            spec = custom_lines[min(i, len(custom_lines) - 1)]
            band_pts = _pill_band(*band_rects[i]) if i == 2 else _slanted_band(*band_rects[i])
            draw_shape("#141414", [(px, py + 5) for px, py in band_pts], left, top, scale, layer=1, opacity=45, item_index=i)
            draw_shape(spec["background"], band_pts, left, top, scale, layer=1, item_index=i)
            x = width // 2
            y = top + round(band_centers[i] * scale)
            size = max(16, round(min(spec["size"], 384 / _text_width_em(line)) * scale))
            border = max(0, round(spec["outline_width"] * scale))
            tags = (
                rf"\fn{font}\fs{size}\b1\shad0"
                rf"\bord{border}\1c{_ass_color(spec['color'])}\3c{_ass_color(spec['outline'])}"
            )
            add_anim(3, x, y, 5, tags, line, item_index=i)
    elif style in _V5_RENDER_TEMPLATES:
        preset = _V5_RENDER_TEMPLATES[style]
        scale = min(width * 0.90 / 456, height * 0.24 / 208) * scale_mult
        left = round((width - 456 * scale) / 2)
        block = 208 * scale
        if explicit_top_pct is not None:
            top = height * float(explicit_top_pct) / 100.0
        else:
            top = _selected_cover_top(position if position in {"top", "center", "bottom"} else None, height, block)
        if top is None:
            caption_y = height * subtitle_position / 100
            gap = height * 0.07
            top = height * (0.05 if preset.get("placement") == "top" else 0.42)
            if top - gap <= caption_y <= top + block + gap:
                above = caption_y - gap - block
                top = above if above >= height * 0.04 else caption_y + gap
        top = round(max(height * 0.03, min(top, height * 0.95 - block)))

        if preset.get("frame"):
            thick = max(2, round(min(width, height) * 0.014))
            for rect in (_box(0, 0, width, thick), _box(0, height - thick, width, height),
                         _box(0, thick, thick, height - thick), _box(width - thick, thick, width, height - thick)):
                draw_shape(preset["frame"], rect, 0, 0, 1, override_preset=("pop" if animate else "none"))

        has_per_line_gfx = bool(preset.get("line_graphics"))
        for color, points in preset.get("graphics", ()):
            draw_shape(color, points, left, top, scale, item_index=0)
        for band_idx, band in enumerate(preset.get("line_graphics", ())[:len(cleaned)]):
            for color, points in band:
                draw_shape(color, points, left, top, scale, item_index=band_idx)

        colors = (*preset["colors"], preset.get("third_color", "#FFFFFF"))
        outer_outline = _ass_color(preset.get("outer_outline", "#151616"))
        for i, line in enumerate(cleaned):
            x = width // 2
            y = top + round(preset["line_centers"][i] * scale)
            size = max(16, round(min(preset["font_sizes"][i], 386 / _text_width_em(line)) * scale))
            border = max(1, round(preset["outline_widths"][i] * scale))
            idx_for_anim = i if has_per_line_gfx else 0
            tags = rf"\fn{font}\fs{size}\b1\i1\shad0\1c{_ass_color(colors[i])}"
            add_anim(2, x, y, 5, tags + rf"\bord{border + max(1, round(2.5 * scale))}\3c{outer_outline}", line, item_index=idx_for_anim)
            add_anim(3, x, y, 5, tags + rf"\bord{border}\3c{_ass_color(preset['outline'][i])}", line, item_index=idx_for_anim)
    else:
        preset = COVER_PRESETS[style]
        review = style == REVIEW_STYLE
        colors = (*preset["colors"], "#FFFFFF") if review else preset["colors"]
        scale = min(width * (0.90 if review else 0.84) / 456, height * 0.25 / 208) * scale_mult
        left = round((width - 456 * scale) / 2)
        if explicit_top_pct is not None:
            top = round(max(height * 0.03, min(height * float(explicit_top_pct) / 100.0, height * 0.95 - 208 * scale)))
        else:
            selected_top = _selected_cover_top(position if position in {"top", "center", "bottom"} else None, height, 208 * scale)
            top = round(selected_top if selected_top is not None else height * 0.05)

        for color, polygon in _CLASSIC_GRAPHICS[style]:
            draw_shape(color, polygon, left, top, scale, item_index=0)

        for idx, line in enumerate(cleaned, start=1 if review and len(cleaned) == 1 else 0):
            x = width // 2
            if review:
                tw = _text_width_em(line)
                w_limit = _REVIEW_PILL_TEXT_WIDTH if idx == 1 else _REVIEW_TEXT_WIDTHS[idx]
                fsize = min(_REVIEW_FONT_SIZES[idx], w_limit / tw)
                size = max(16, round(fsize * scale))
                y = top + round(_REVIEW_CENTERS[idx] * scale)
                outline = _REVIEW_OUTLINES[idx]
            else:
                visible = sum(not unicodedata.category(ch).startswith("M") for ch in line)
                size = max(16, round(min(49 if idx == 0 else 38, 390 / max(1, visible) / 0.75) * scale))
                y = top + round((62 if idx == 0 else 151) * scale)
                outline = 2.3
            add_anim(
                2, x, y, 5,
                rf"\fn{font}\fs{size}\b1\i{int(review)}"
                rf"\bord{max(1, round(outline * scale))}\shad0"
                rf"\1c{_ass_color(colors[idx])}\3c{_ass_color(preset['outline'][idx])}",
                line,
                item_index=0,
            )

    with ass_path.open("a", encoding="utf-8") as stream:
        stream.write("\n" + "\n".join(rows) + "\n")

    return {
        "status": "applied",
        "style": "custom" if custom_lines else style,
        "style_name": "Custom Per-Line" if custom_lines else ALL_COVER_STYLES[style]["name"],
        "position": position,
        "scale_factor": scale_mult,
        "duration_mode": duration_mode,
        "duration_seconds": round(end_sec, 2),
        "animated": animate,
        "text_anim": eff_anim,
        "anim_speed": anim_speed,
        "custom": custom_lines or None,
        "lines": cleaned,
    }


def append_watermark_ass(
    ass_path: Path,
    *,
    width: int,
    height: int,
    duration: float,
    text: str,
    font: str = "Bai Jamjuree",
    platform: str = "clean",
) -> None:
    """Append a subtle brand watermark inside the platform-safe corner (avoiding TikTok/Reels HUD)."""
    from .platform_safe import get_platform_profile

    clean = " ".join(re.sub(r"[{}\\\x00-\x1f\x7f]", " ", str(text or "")).split()).strip()[:36]
    if not clean:
        return
    prof = get_platform_profile(platform)
    wx, wy, align = prof["watermark_pos"]
    fs = max(22, round(min(width, height) * 0.026))
    x = round(width * wx)
    y = round(height * wy)
    cutoff = _ass_time(duration)
    row = (
        f"Dialogue: 4,0:00:00.00,{cutoff},Default,,0,0,0,,"
        rf"{{\an{align}\pos({x},{y})\fn{font}\fs{fs}\b1\bord1.5\shad0\1c&HFFFFFF&\1a&H55&\3c&H000000&\3a&H66&}}{clean}"
    )
    with ass_path.open("a", encoding="utf-8") as stream:
        stream.write("\n" + row + "\n")


def render_cover_preview_jpg(
    frame_jpg: Path,
    out_jpg: Path,
    *,
    width: int,
    height: int,
    lines: list[str],
    style: str,
    font: str,
    fonts_dir: Path,
    position: str = "top",
    adaptive_layout: dict[str, Any] | None = None,
    cover_custom: list[dict[str, Any]] | dict[str, Any] | None = None,
    watermark: str = "",
    platform: str = "clean",
) -> Path:
    """Render an instant JPEG preview / social thumbnail of the opening cover on a real video frame."""
    import tempfile
    from .config import find_tool
    from .media import run_subprocess

    out_jpg.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="cover_prev_") as tmpdir:
        ass = Path(tmpdir) / "preview.ass"
        ass.write_text(
            "\n".join([
                "[Script Info]", "ScriptType: v4.00+", "WrapStyle: 2", "ScaledBorderAndShadow: yes",
                f"PlayResX: {width}", f"PlayResY: {height}", "",
                "[V4+ Styles]",
                "Format: Name,Fontname,Fontsize,PrimaryColour,SecondaryColour,OutlineColour,BackColour,"
                "Bold,Italic,Underline,StrikeOut,ScaleX,ScaleY,Spacing,Angle,BorderStyle,Outline,Shadow,"
                "Alignment,MarginL,MarginR,MarginV,Encoding",
                f"Style: Default,{font},48,&H00FFFFFF,&H00FFFFFF,&H00000000,&H00000000,-1,0,0,0,100,100,0,0,1,3,1,5,20,20,0,1",
                "", "[Events]",
                "Format: Layer,Start,End,Style,Name,MarginL,MarginR,MarginV,Effect,Text",
            ]) + "\n",
            encoding="utf-8",
        )
        append_opening_cover_ass(
            ass, width=width, height=height, duration=3.0, lines=lines,
            style=style, font=font, position=position, adaptive_layout=adaptive_layout,
            cover_custom=cover_custom, animate=False,
        )
        if watermark:
            append_watermark_ass(ass, width=width, height=height, duration=3.0, text=watermark, font=font, platform=platform)

        ass_f = str(ass.resolve()).replace("\\", "/").replace(":", r"\:").replace("'", r"\'")
        fdir_f = str(fonts_dir.resolve()).replace("\\", "/").replace(":", r"\:").replace("'", r"\'")
        vf = f"scale={width}:{height}:force_original_aspect_ratio=increase,crop={width}:{height},ass='{ass_f}':fontsdir='{fdir_f}'"
        res = run_subprocess([
            find_tool("ffmpeg"), "-hide_banner", "-loglevel", "error", "-nostdin", "-y",
            "-i", str(frame_jpg), "-vf", vf, "-frames:v", "1", "-q:v", "2", str(out_jpg),
        ], timeout=60)
        if res.returncode != 0 or not out_jpg.is_file():
            raise RuntimeError(f"สร้างภาพพรีวิวปกไม่สำเร็จ: {(res.stderr or b'').decode('utf-8', 'replace')[-300:]}")
    return out_jpg


def append_visual_callouts_ass(
    ass_path: Path,
    *,
    width: int,
    height: int,
    callouts: list[dict[str, Any]],
    font: str = "Bai Jamjuree",
    top_percent: float = 6.8,
    accent_bg: str = "#C81D25",
    accent_fg: str = "#FFFFFF",
    animate: bool = True,
    text_anim: str = "slide_alt",
    anim_speed: str = "normal",
) -> list[dict[str, Any]]:
    """Append crisp top-safe-zone visual callout pills ('เติมตัวหนังสือตามภาพ') with synchronized enter/exit motion."""
    from .text_anim import build_animated_dialogues, normalize_text_anim

    if not callouts:
        return []

    eff_anim = "none" if not animate else normalize_text_anim(text_anim, fallback="slide_alt")
    rows: list[str] = []
    applied: list[dict[str, Any]] = []
    center_x = width // 2
    center_y = round(height * top_percent / 100.0)
    base_fs = max(40, round(min(width, height) * 0.052))

    for idx, item in enumerate(callouts):
        text = " ".join(re.sub(r"[{}\\\x00-\x1f\x7f]", " ", str(item.get("text") or "")).split()).strip()
        if not text:
            continue
        start = float(item.get("start", 0))
        end = float(item.get("end", 0))
        if end <= start + 0.3:
            continue

        em = _text_width_em(text)
        fs = min(base_fs, max(28, round((width * 0.80) / em)))
        pill_w = min(round(width * 0.90), max(round(width * 0.48), round(em * fs + fs * 1.8)))
        pill_h = round(fs * 1.68)
        radius = min(pill_h // 2, round(fs * 0.55))
        left = center_x - pill_w // 2
        top = center_y - pill_h // 2
        pts = _soft_box(0, 0, pill_w, pill_h, radius)
        coords = [f"{round(px)} {round(py)}" for px, py in pts]
        shape_body = f"m {coords[0]} l {' '.join(coords[1:])}"

        # Shadow + crisp white-rimmed accent pill + optional ROI downward pointer + bold Thai text in exact lockstep!
        rows.extend(build_animated_dialogues(
            layer=1, start=start, end=end, x=left, y=top + 7, align=7,
            width=width, height=height, base_tags=r"\bord0\shad0\1c&H000000&\1a&H7A&\p1",
            enter_text=shape_body, preset=eff_anim, role="callout", item_index=idx,
            speed=anim_speed, is_shape=True,
        ))
        rows.extend(build_animated_dialogues(
            layer=2, start=start, end=end, x=left, y=top, align=7,
            width=width, height=height,
            base_tags=rf"\bord3\shad0\1c{_ass_color(accent_bg)}\3c&HFFFFFF&\1a&H08&\p1",
            enter_text=shape_body, preset=eff_anim, role="callout", item_index=idx,
            speed=anim_speed, is_shape=True,
        ))
        # Subtle centered downward pointer arrow beneath the pill connecting eyes to product below
        ptr_w = max(24, round(fs * 0.48))
        ptr_h = max(14, round(fs * 0.28))
        ptr_body = f"m 0 0 l {ptr_w} 0 {ptr_w // 2} {ptr_h}"
        rows.extend(build_animated_dialogues(
            layer=2, start=start, end=end, x=center_x - ptr_w // 2, y=top + pill_h - 2, align=7,
            width=width, height=height,
            base_tags=rf"\bord2\shad0\1c{_ass_color(accent_bg)}\3c&HFFFFFF&\p1",
            enter_text=ptr_body, preset=eff_anim, role="callout", item_index=idx,
            speed=anim_speed, is_shape=True,
        ))
        rows.extend(build_animated_dialogues(
            layer=3, start=start, end=end, x=center_x, y=center_y, align=5,
            width=width, height=height,
            base_tags=rf"\fn{font}\fs{fs}\b1\bord2.5\shad0\1c{_ass_color(accent_fg)}\3c&H141414&",
            enter_text=text, preset=eff_anim, role="callout", item_index=idx,
            speed=anim_speed, is_shape=False,
        ))
        applied.append({"start": round(start, 2), "end": round(end, 2), "text": text})

    if rows:
        with ass_path.open("a", encoding="utf-8") as stream:
            stream.write("\n" + "\n".join(rows) + "\n")
    return applied


def append_progress_bar_ass(
    ass_path: Path,
    *,
    width: int,
    height: int,
    duration: float,
    color: str = "#FFE84D",
    track_color: str = "#000000",
    bar_height: int = 10,
) -> dict[str, Any]:
    """Append a sleek retention progress bar smoothly filling 0% -> 100% along the very top edge."""
    dur = max(0.5, float(duration))
    h = max(6, min(16, int(bar_height)))
    t0, t1 = _ass_time(0.0), _ass_time(dur)
    dur_ms = max(100, int(round(dur * 1000)))
    rect_path = f"m 0 0 l {width} 0 {width} {h} 0 {h}"
    rows = [
        f"Dialogue: 4,{t0},{t1},Default,,0,0,0,,"
        rf"{{\an7\pos(0,0)\bord0\shad0\1c{_ass_color(track_color)}\1a&H99&\p1}}{rect_path}",
        f"Dialogue: 5,{t0},{t1},Default,,0,0,0,,"
        rf"{{\an7\pos(0,0)\bord0\shad0\1c{_ass_color(color)}\clip(0,0,0,{h})\t(0,{dur_ms},\clip(0,0,{width},{h}))\p1}}{rect_path}",
    ]
    with ass_path.open("a", encoding="utf-8") as stream:
        stream.write("\n" + "\n".join(rows) + "\n")
    return {"applied": True, "height_px": h, "color": color}


def append_basket_cta_ass(
    ass_path: Path,
    *,
    width: int,
    height: int,
    duration: float,
    text: str = "กดตะกร้าเหลือง!",
    font: str = "Bai Jamjuree",
    platform: str = "tiktok",
    window_sec: float = 3.2,
) -> dict[str, Any]:
    """Append an eye-catching animated lower-left floating yellow-basket CTA badge + bouncing downward arrow
    during the final ~3.2s WHILE the product video is still moving!"""
    clean = " ".join(re.sub(r"[{}\\\x00-\x1f\x7f]", " ", str(text or "")).split()).strip()[:28]
    dur = float(duration)
    if not clean or dur < 3.6:
        return {"applied": False}

    st = max(1.5, dur - max(1.8, min(5.0, float(window_sec))))
    en = max(st + 1.0, dur - 0.08)
    t0, t1 = _ass_time(st), _ass_time(en)

    fs = max(32, min(46, round(min(width, height) * 0.038)))
    em = _text_width_em(clean)
    pill_w = min(round(width * 0.58), max(round(width * 0.36), round(em * fs + fs * 1.4)))
    pill_h = round(fs * 1.65)
    rad = min(pill_h // 2, 26)
    left = round(width * 0.055)
    # Position neatly right above TikTok Shop's real lower-left yellow basket icon (never colliding with 74% subs!)
    top = round(height * (0.815 if platform != "clean" else 0.865))
    cx = left + pill_w // 2
    cy = top + pill_h // 2

    pts = _soft_box(0, 0, pill_w, pill_h, rad)
    coords = [f"{round(px)} {round(py)}" for px, py in pts]
    pill_body = f"m {coords[0]} l {' '.join(coords[1:])}"

    # Bouncing downward arrow pointing straight at the basket corner
    aw, ah = 36, 28
    arrow_x = left + round(pill_w * 0.24)
    arrow_y = top + pill_h + 6
    arrow_body = f"m 12 0 l 24 0 24 14 36 14 18 28 0 14 12 14"

    slide_x = -pill_w - 40
    rows = [
        # Drop shadow
        f"Dialogue: 4,{t0},{t1},Default,,0,0,0,,"
        rf"{{\an7\move({slide_x},{top + 6},{left},{top + 6},0,240)\bord0\shad0\1c&H000000&\1a&H77&\fad(60,120)\p1}}{pill_body}",
        # Golden yellow pill with crisp red border
        f"Dialogue: 5,{t0},{t1},Default,,0,0,0,,"
        rf"{{\an7\move({slide_x},{top},{left},{top},0,240)\bord3.5\shad0\1c{_ass_color('#FFE84D')}\3c{_ass_color('#D30916')}\fad(60,120)\p1}}{pill_body}",
        # Bold dark Thai CTA label with gentle attention pulse
        f"Dialogue: 6,{t0},{t1},Default,,0,0,0,,"
        rf"{{\an5\move({slide_x + pill_w // 2},{cy},{cx},{cy},0,240)\fn{font}\fs{fs}\b1\bord0\shad0\1c&H141414&\fad(60,120)"
        rf"\t(400,650,\fscx106\fscy106)\t(650,900,\fscx100\fscy100)\t(1200,1450,\fscx106\fscy106)\t(1450,1700,\fscx100\fscy100)}}{clean}",
    ]
    # Emit rhythmic vertical bouncing arrow cycles so viewers' eyes drop right to the yellow basket
    cur_t = st + 0.22
    step = 0.48
    while cur_t < en - 0.15:
        seg_e = min(en, cur_t + step)
        mid_t = cur_t + (seg_e - cur_t) * 0.5
        rows.append(
            f"Dialogue: 6,{_ass_time(cur_t)},{_ass_time(mid_t)},Default,,0,0,0,,"
            rf"{{\an7\move({arrow_x},{arrow_y},{arrow_x},{arrow_y + 16},0,{int((mid_t - cur_t) * 1000)})\bord2.5\shad0\1c{_ass_color('#FFE84D')}\3c{_ass_color('#D30916')}\p1}}{arrow_body}"
        )
        rows.append(
            f"Dialogue: 6,{_ass_time(mid_t)},{_ass_time(seg_e)},Default,,0,0,0,,"
            rf"{{\an7\move({arrow_x},{arrow_y + 16},{arrow_x},{arrow_y},0,{int((seg_e - mid_t) * 1000)})\bord2.5\shad0\1c{_ass_color('#FFE84D')}\3c{_ass_color('#D30916')}\p1}}{arrow_body}"
        )
        cur_t = seg_e

    with ass_path.open("a", encoding="utf-8") as stream:
        stream.write("\n" + "\n".join(rows) + "\n")
    return {"applied": True, "text": clean, "start": round(st, 2), "end": round(en, 2)}
