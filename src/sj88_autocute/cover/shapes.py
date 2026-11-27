"""ASS vector shape builders and template factories shared by every cover preset."""
from __future__ import annotations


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
