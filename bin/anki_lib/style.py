"""Shared CSS colour, length and declaration helpers.

This module holds the small stdlib-only parsing helpers used by the generic
note-CSS cascade (``generic_style.py``): colour normalisation, CSS variable
resolution primitives, font/line-height/letter-spacing parsing, padding and
border extraction.  Everything is stdlib only; no markup or script is executed.
"""

from __future__ import annotations

import re

_COMMENT_RE = re.compile(r"/\*.*?\*/", re.S)
_HEX_RE = re.compile(r"#([0-9a-fA-F]{3,8})")
_RGB_RE = re.compile(r"rgba?\(([^)]*)\)", re.I)
_COLOR_TOKEN_RE = re.compile(r"#[0-9a-fA-F]{3,8}|rgba?\([^)]*\)", re.I)
_NUM_PX_RE = re.compile(r"(-?\d+(?:\.\d+)?)\s*px", re.I)
_NUM_RE = re.compile(r"(-?\d+(?:\.\d+)?)")


def _strip_comments(css: str) -> str:
    return _COMMENT_RE.sub("", css or "")


def _split_commas(text: str) -> list[str]:
    parts = []
    depth = 0
    start = 0
    for i, ch in enumerate(text):
        if ch == "(":
            depth += 1
        elif ch == ")":
            depth = max(0, depth - 1)
        elif ch == "," and depth == 0:
            parts.append(text[start:i])
            start = i + 1
    parts.append(text[start:])
    return parts


def _parse_declarations(block: str) -> dict:
    out = {}
    for raw in block.split(";"):
        if ":" not in raw:
            continue
        prop, value = raw.split(":", 1)
        prop = prop.strip().lower()
        value = value.strip()
        if not prop or not value:
            continue
        if value.lower().endswith("!important"):
            value = value[: -len("!important")].strip()
        out[prop] = value
    return out


def normalize_color(value: str) -> str:
    """Turn a CSS colour token into a QML-friendly #RRGGBB / #AARRGGBB."""
    if not isinstance(value, str):
        return ""
    text = value.strip().strip('"').strip("'")
    if not text:
        return ""
    low = text.lower()
    if low in ("transparent", "none", "inherit", "initial", "unset"):
        return "transparent" if low == "transparent" else ""

    if "gradient(" in low:
        m = _COLOR_TOKEN_RE.search(text)
        if not m:
            return ""
        text = m.group(0)
        low = text.lower()

    hex_match = _HEX_RE.fullmatch(text)
    if hex_match:
        digits = hex_match.group(1)
        if len(digits) == 3:
            digits = "".join(ch * 2 for ch in digits)
        elif len(digits) == 4:
            digits = "".join(ch * 2 for ch in digits)
            # CSS #RGBA -> RRGGBBAA -> QML #AARRGGBB
            digits = digits[6:8] + digits[0:6]
        elif len(digits) == 8:
            # CSS #RRGGBBAA -> QML #AARRGGBB
            digits = digits[6:8] + digits[0:6]
        elif len(digits) != 6:
            return ""
        return "#" + digits.lower()

    rgb_match = _RGB_RE.fullmatch(text)
    if rgb_match:
        body = rgb_match.group(1).strip()
        alpha = 1.0
        if "/" in body:
            body, alpha_text = body.split("/", 1)
            alpha_text = alpha_text.strip()
            try:
                alpha = float(alpha_text[:-1]) / 100.0 if alpha_text.endswith("%") else float(alpha_text)
            except ValueError:
                alpha = 1.0
        parts = [p for p in re.split(r"[\s,]+", body.strip()) if p]
        if len(parts) >= 4:
            try:
                alpha = float(parts[3][:-1]) / 100.0 if parts[3].endswith("%") else float(parts[3])
            except ValueError:
                alpha = 1.0
        if len(parts) < 3:
            return ""
        try:
            channels = []
            for part in parts[:3]:
                if part.endswith("%"):
                    channels.append(round(float(part[:-1]) * 2.55))
                else:
                    channels.append(round(float(part)))
        except ValueError:
            return ""
        channels = [max(0, min(255, c)) for c in channels]
        alpha = max(0.0, min(1.0, alpha))
        if alpha >= 0.999:
            return "#%02x%02x%02x" % tuple(channels)
        return "#%02x%02x%02x%02x" % (round(alpha * 255), channels[0], channels[1], channels[2])

    if re.fullmatch(r"[a-zA-Z]{3,24}", text):
        return low
    return ""


def _first_px(value: str, default: float = 0.0) -> float:
    m = _NUM_PX_RE.search(value or "")
    if m:
        try:
            return float(m.group(1))
        except ValueError:
            return default
    return default


def _first_number(value: str, default: float = 0.0) -> float:
    m = _NUM_RE.search(value or "")
    if m:
        try:
            return float(m.group(1))
        except ValueError:
            return default
    return default


def _font_weight(value: str, default: int = 400) -> int:
    if not value:
        return default
    low = value.strip().lower()
    if low in ("bold", "bolder"):
        return 700
    if low in ("normal", "lighter"):
        return 400
    try:
        return max(100, min(900, int(round(float(low)))))
    except ValueError:
        return default


def _line_height(value: str, font_size: float, default: float = 1.35) -> float:
    if not value:
        return default
    low = value.strip().lower()
    if low == "normal":
        return default
    if low.endswith("px"):
        size = _first_px(low, 0.0)
        if size > 0 and font_size > 0:
            return max(0.9, min(2.4, size / font_size))
        return default
    try:
        number = float(low)
        if 0.8 <= number <= 3.0:
            return number
    except ValueError:
        pass
    return default


def _letter_spacing(value: str, font_size: float) -> float:
    if not value:
        return 0.0
    low = value.strip().lower()
    if low in ("normal", "0"):
        return 0.0
    m = _NUM_RE.search(low)
    if not m:
        return 0.0
    try:
        number = float(m.group(1))
    except ValueError:
        return 0.0
    if low.endswith("em") or low.endswith("rem"):
        return max(-2.0, min(8.0, number * font_size))
    if low.endswith("px"):
        return max(-2.0, min(8.0, number))
    return 0.0


def _padding(decls: dict) -> tuple[float, float, float, float]:
    raw = decls.get("padding", "")
    tokens = [part for part in raw.split() if part.strip()] if raw else []
    values = [_first_px(part, 0.0) for part in tokens]
    if len(values) == 1:
        top = right = bottom = left = values[0]
    elif len(values) == 2:
        top = bottom = values[0]
        right = left = values[1]
    elif len(values) == 3:
        top, right, bottom = values
        left = right
    elif len(values) >= 4:
        top, right, bottom, left = values[:4]
    else:
        top = right = bottom = left = 0.0
    for side, key in (("top", "padding-top"), ("right", "padding-right"),
                      ("bottom", "padding-bottom"), ("left", "padding-left")):
        if key in decls:
            value = _first_px(decls[key], 0.0)
            if side == "top":
                top = value
            elif side == "right":
                right = value
            elif side == "bottom":
                bottom = value
            else:
                left = value
    return top, right, bottom, left


def background_color(decls: dict) -> str:
    for key in ("background-color", "background"):
        value = decls.get(key, "")
        if not value:
            continue
        colour = normalize_color(value)
        if colour and colour != "transparent":
            return colour
        if colour == "transparent" and key == "background-color":
            continue
    return ""


def border_left(decls: dict) -> tuple[float, str]:
    width = 0.0
    colour = ""
    shorthand = decls.get("border-left", "")
    if shorthand:
        m = _NUM_PX_RE.search(shorthand)
        if m:
            width = float(m.group(1))
        token = _COLOR_TOKEN_RE.search(shorthand)
        if token:
            colour = normalize_color(token.group(0))
        elif " " in shorthand:
            # Named colour (e.g. "4px solid red").
            for part in shorthand.split():
                candidate = normalize_color(part)
                if candidate and candidate not in ("solid", "dashed", "dotted", "double", "none"):
                    colour = candidate
                    break
    if decls.get("border-left-width"):
        width = _first_px(decls["border-left-width"], width)
    if decls.get("border-left-color"):
        colour = normalize_color(decls["border-left-color"]) or colour
    return width, colour
