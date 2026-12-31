"""Generic CSS cascade for every styled Anki note type.

All note types — KOReader English, Canadian Citizenship and user-made
templates alike — are styled from their own Anki CSS through this cascade:
element/class/id selectors, descendant, child and sibling combinators,
specificity, inheritance, scoped custom properties, inline ``style``
attributes and Anki's ``.nightMode`` rules.

Only the visual properties the native QML renderer can draw are extracted.
Animations, transitions, transforms, scripts, remote fonts and remote content
are ignored.  Stdlib only.
"""

from __future__ import annotations

import re

from .style import (
    _COLOR_TOKEN_RE,
    _first_px,
    _font_weight,
    _letter_spacing,
    _line_height,
    _NUM_PX_RE,
    _parse_declarations,
    _padding,
    _split_commas,
    _strip_comments,
    background_color,
    border_left,
    normalize_color,
)

_COMMENT_RE = re.compile(r"/\*.*?\*/", re.S)

TEXT_KEYS = (
    "color", "fontSize", "fontWeight", "italic", "lineHeight",
    "letterSpacing", "align", "uppercase",
)

# CSS properties that make up the stock Anki "Basic" card stylesheet.  Notes
# whose CSS only contains these in a single `.card` rule keep the neutral
# Omarchy fallback instead of being painted with hard-coded black/white.
_STOCK_CARD_PROPS = {
    "font-family", "font-size", "text-align", "color",
    "background-color", "background", "line-height",
}


def default_text() -> dict:
    return {
        "color": "",
        "fontSize": 16.0,
        "fontWeight": 400,
        "italic": False,
        "lineHeight": 1.4,
        "letterSpacing": 0.0,
        "align": "left",
        "uppercase": False,
    }


def _css_font_size(value: str, current: float) -> float | None:
    m = re.search(r"(-?\d+(?:\.\d+)?)\s*(px|pt|em|rem|%)?", value or "", re.I)
    if not m:
        return None
    try:
        number = float(m.group(1))
    except ValueError:
        return None
    unit = (m.group(2) or "px").lower()
    if unit == "px":
        size = number
    elif unit == "pt":
        size = number * 4.0 / 3.0
    elif unit == "em":
        size = current * number
    elif unit == "rem":
        size = 16.0 * number
    else:  # %
        size = current * number / 100.0
    if size <= 0:
        return None
    return round(max(6.0, min(96.0, size)), 2)


def apply_text_props(inherited: dict, props: dict, tag: str) -> dict:
    """Return the effective inherited text style for one element."""
    style = dict(inherited or default_text())
    tag = (tag or "").lower()

    # Small user-agent defaults so plain <b>/<i>/<h1> markup looks right.
    if tag in ("b", "strong") and style.get("fontWeight", 400) < 600:
        style["fontWeight"] = 700
    if tag in ("i", "em"):
        style["italic"] = True
    if tag in ("h1", "h2", "h3", "h4", "h5", "h6"):
        factor = {"h1": 2.0, "h2": 1.5, "h3": 1.17, "h4": 1.0, "h5": 0.83, "h6": 0.67}[tag]
        style["fontSize"] = round(style.get("fontSize", 16.0) * factor, 2)
        style["fontWeight"] = 700
    elif tag == "small":
        style["fontSize"] = round(style.get("fontSize", 16.0) * 0.84, 2)
    elif tag == "big":
        style["fontSize"] = round(style.get("fontSize", 16.0) * 1.2, 2)

    if "color" in props:
        colour = normalize_color(props["color"])
        if colour and colour.lower() not in ("inherit", "currentcolor", "initial", "unset"):
            style["color"] = colour
    if "font-size" in props:
        size = _css_font_size(props["font-size"], float(style.get("fontSize", 16.0)))
        if size:
            style["fontSize"] = size
    if "font-weight" in props:
        style["fontWeight"] = _font_weight(props["font-weight"], int(style.get("fontWeight", 400)))
    if "font-style" in props:
        style["italic"] = props["font-style"].strip().lower() in ("italic", "oblique")
    if "line-height" in props:
        style["lineHeight"] = _line_height(
            props["line-height"], float(style.get("fontSize", 16.0)),
            float(style.get("lineHeight", 1.4)),
        )
    if "letter-spacing" in props:
        style["letterSpacing"] = _letter_spacing(
            props["letter-spacing"], float(style.get("fontSize", 16.0))
        )
    if "text-align" in props:
        align = props["text-align"].strip().lower()
        if align in ("left", "start"):
            style["align"] = "left"
        elif align in ("center", "centre"):
            style["align"] = "center"
        elif align in ("right", "end"):
            style["align"] = "right"
    if "text-transform" in props:
        transform = props["text-transform"].strip().lower()
        if transform == "uppercase":
            style["uppercase"] = True
        elif transform in ("none", "lowercase", "capitalize"):
            style["uppercase"] = False
    return style


def resolve_vars(value: str, variables: dict) -> str:
    """Resolve ``var(--name, fallback)`` using an element's variable scope."""
    if not isinstance(value, str) or "var(" not in value:
        return value if isinstance(value, str) else ""
    out = value
    for _ in range(16):
        start = out.find("var(")
        if start == -1:
            break
        depth = 0
        end = -1
        for i in range(start + 4, len(out)):
            ch = out[i]
            if ch == "(":
                depth += 1
            elif ch == ")":
                if depth == 0:
                    end = i
                    break
                depth -= 1
        if end == -1:
            break
        inner = out[start + 4:end]
        # Split the first top-level comma into name / fallback.
        split_at = -1
        depth = 0
        for i, ch in enumerate(inner):
            if ch == "(":
                depth += 1
            elif ch == ")":
                depth = max(0, depth - 1)
            elif ch == "," and depth == 0:
                split_at = i
                break
        if split_at == -1:
            name, fallback = inner.strip(), ""
        else:
            name, fallback = inner[:split_at].strip(), inner[split_at + 1:].strip()
        replacement = variables.get(name.lower(), fallback)
        out = out[:start] + replacement + out[end + 1:]
    return out.strip()


def _named_colour(text: str) -> str:
    for part in (text or "").split():
        candidate = normalize_color(part)
        if candidate and candidate not in (
            "solid", "dashed", "dotted", "double", "none", "dashed", "inset", "outset",
        ):
            return candidate
    return ""


def uniform_border(props: dict) -> tuple[float, str]:
    """Extract a plain ``border: 1px solid #hex`` style."""
    width = 0.0
    colour = ""
    shorthand = props.get("border", "")
    if shorthand:
        m = _NUM_PX_RE.search(shorthand)
        if m:
            try:
                width = float(m.group(1))
            except ValueError:
                width = 0.0
        token = _COLOR_TOKEN_RE.search(shorthand)
        if token:
            colour = normalize_color(token.group(0))
        if not colour:
            colour = _named_colour(shorthand)
    if props.get("border-width"):
        width = _first_px(props["border-width"], width)
    if props.get("border-color"):
        colour = normalize_color(props["border-color"]) or colour
    return width, colour


def visual_from_props(props: dict) -> dict:
    """Visual box tokens for one element (light or dark computed props)."""
    width, accent = border_left(props)
    top, right, bottom, left = _padding(props)
    radius_values = []
    for part in (props.get("border-radius", "") or "").split():
        radius_values.append(_first_px(part, 0.0))
    radius = max(radius_values) if radius_values else 0.0
    box_width, box_colour = uniform_border(props)
    return {
        "bg": background_color(props),
        "accent": accent,
        "borderWidth": width,
        "boxBorderWidth": box_width,
        "boxBorderColor": box_colour,
        "radius": radius,
        "paddingTop": top,
        "paddingRight": right,
        "paddingBottom": bottom,
        "paddingLeft": left,
    }


def image_visual_from_props(props: dict) -> dict:
    width, colour = uniform_border(props)
    if not width:
        left_w, left_colour = border_left(props)
        if left_w:
            width, colour = left_w, left_colour
    if not colour:
        for key in ("border-top-color", "border-bottom-color", "border-left-color",
                    "border-right-color"):
            if props.get(key):
                colour = normalize_color(props[key])
                if colour:
                    break
    if not width and props.get("border-left"):
        width = _first_px(props["border-left"], 0.0)
        if not colour:
            token = _COLOR_TOKEN_RE.search(props["border-left"])
            colour = normalize_color(token.group(0)) if token else _named_colour(props["border-left"])
    radius_values = [_first_px(part, 0.0) for part in (props.get("border-radius", "") or "").split()]
    radius = max(radius_values) if radius_values else 0.0
    return {
        "borderColor": colour,
        "borderWidth": width,
        "radius": radius,
        "bg": background_color(props),
    }


def _parse_compound(text: str):
    if not text:
        return None
    tag = ""
    classes: set[str] = set()
    ids: set[str] = set()
    pseudos: set[str] = set()
    i = 0
    n = len(text)
    m = re.match(r"([A-Za-z][A-Za-z0-9-]*|\*)", text)
    if m:
        tag = m.group(1).lower()
        i = m.end()
    while i < n:
        ch = text[i]
        if ch == ".":
            m = re.match(r"\.([A-Za-z0-9_-]+)", text[i:])
            if not m:
                return None
            classes.add(m.group(1))
            i += m.end()
        elif ch == "#":
            m = re.match(r"#([A-Za-z0-9_-]+)", text[i:])
            if not m:
                return None
            ids.add(m.group(1))
            i += m.end()
        elif ch == ":":
            if text.startswith("::", i):
                return None
            m = re.match(r":([A-Za-z-]+)", text[i:])
            if not m:
                return None
            name = m.group(1).lower()
            i += m.end()
            if i < n and text[i] == "(":
                depth = 0
                j = i
                while j < n:
                    if text[j] == "(":
                        depth += 1
                    elif text[j] == ")":
                        depth -= 1
                        if depth == 0:
                            j += 1
                            break
                    j += 1
                if depth != 0:
                    return None
                i = j
            if name not in ("root", "first-child", "last-child"):
                return None
            pseudos.add(name)
        else:
            return None
    if not tag and not classes and not ids and not pseudos:
        return None
    return (tag, frozenset(classes), frozenset(ids), frozenset(pseudos))


def _parse_selector(raw: str):
    """Return alternating [compound, combinator, compound, ...] or None."""
    s = (raw or "").strip()
    if not s or "::" in s:
        return None
    tokens = []
    i = 0
    n = len(s)
    while i < n:
        while i < n and s[i].isspace():
            i += 1
        if i >= n:
            break
        if s[i] in ">+~":
            if not tokens or tokens[-1][0] == "comb":
                return None
            tokens.append(("comb", s[i]))
            i += 1
            continue
        if tokens and tokens[-1][0] == "compound":
            tokens.append(("comb", " "))
        j = i
        depth = 0
        while j < n:
            ch = s[j]
            if ch == "(":
                depth += 1
            elif ch == ")":
                depth = max(0, depth - 1)
            if depth == 0 and (ch.isspace() or ch in ">+~"):
                break
            j += 1
        comp = _parse_compound(s[i:j])
        if comp is None:
            return None
        tokens.append(("compound", comp))
        i = j
    if not tokens or tokens[-1][0] != "compound":
        return None
    out = []
    for kind, value in tokens:
        if kind == "compound":
            out.append(value)
        else:
            if not out:
                return None
            out.append(value)
    if len(out) % 2 == 0:
        return None
    return out


def _specificity(selector) -> tuple[int, int, int]:
    ids = classes = tags = 0
    for comp in selector[0::2]:
        tag, comp_classes, comp_ids, pseudos = comp
        ids += len(comp_ids)
        classes += len(comp_classes) + len(pseudos)
        if tag and tag != "*":
            tags += 1
    return (ids, classes, tags)


def _element_children(node) -> list:
    parent = getattr(node, "parent", None)
    if parent is None:
        return []
    return [c for c in parent.children if not isinstance(c, str) and getattr(c, "tag", "") != "#root"]


def _element_sibling(node, direction: int):
    siblings = _element_children(node)
    try:
        idx = siblings.index(node)
    except ValueError:
        return None
    idx += direction
    if 0 <= idx < len(siblings):
        return siblings[idx]
    return None


class GenericStyleSheet:
    """Cascade for arbitrary note CSS, parsed once per light/dark mode."""

    def __init__(self, css: str = "", night: bool = False):
        self.night = bool(night)
        self.rules: list[tuple[list, tuple, int, dict]] = []
        self.raw_rules: list[tuple[str, dict]] = []
        self._local_cache: dict[int, tuple[dict, dict]] = {}
        self._parse(_strip_comments(css or ""))

    # -- parsing ---------------------------------------------------------
    def _parse(self, css: str) -> None:
        i = 0
        n = len(css)
        order = 0
        while i < n:
            while i < n and css[i].isspace():
                i += 1
            if i >= n:
                break
            if css[i] == "@":
                j = css.find("{", i)
                semi = css.find(";", i)
                if semi != -1 and (j == -1 or semi < j):
                    i = semi + 1
                    continue
                if j == -1:
                    break
                depth = 0
                p = j
                while p < n:
                    if css[p] == "{":
                        depth += 1
                    elif css[p] == "}":
                        depth -= 1
                        if depth == 0:
                            p += 1
                            break
                    p += 1
                i = p
                continue
            j = css.find("{", i)
            if j == -1:
                break
            selector_text = css[i:j].strip()
            depth = 0
            p = j
            while p < n:
                if css[p] == "{":
                    depth += 1
                elif css[p] == "}":
                    depth -= 1
                    if depth == 0:
                        break
                p += 1
            block = css[j + 1:p]
            i = p + 1
            if not selector_text:
                continue
            decls = _parse_declarations(block)
            if not decls:
                continue
            self.raw_rules.append((selector_text, decls))
            for raw_selector in _split_commas(selector_text):
                sel = _parse_selector(raw_selector)
                if not sel:
                    continue
                order += 1
                self.rules.append((sel, _specificity(sel), order, decls))

    # -- matching --------------------------------------------------------
    def _node_classes(self, node) -> set[str]:
        classes = set(getattr(node, "classes", ()) or ())
        attrs = getattr(node, "attrs", None)
        if self.night and isinstance(attrs, dict) and attrs.get("data-va") in ("html", "body"):
            classes.add("nightMode")
            classes.add("night_mode")
        return classes

    @staticmethod
    def _node_id(node) -> str:
        attrs = getattr(node, "attrs", None)
        if isinstance(attrs, dict):
            return str(attrs.get("id") or "").strip()
        return ""

    def _match_compound(self, comp, node) -> bool:
        tag, classes, ids, pseudos = comp
        node_tag = (getattr(node, "tag", "") or "").lower()
        if not node_tag or node_tag == "#root":
            return False
        if tag and tag != "*" and tag != node_tag:
            return False
        if classes and not classes.issubset(self._node_classes(node)):
            return False
        if ids:
            node_id = self._node_id(node)
            if not ids.issubset(set(node_id.split())):
                return False
        for pseudo in pseudos:
            if pseudo == "root":
                parent = getattr(node, "parent", None)
                if not (node_tag == "html" and (parent is None or getattr(parent, "tag", "") == "#root")):
                    return False
            elif pseudo in ("first-child", "last-child"):
                siblings = _element_children(node)
                if not siblings:
                    return False
                if pseudo == "first-child" and siblings[0] is not node:
                    return False
                if pseudo == "last-child" and siblings[-1] is not node:
                    return False
        return True

    def _match_at(self, selector, pos: int, node) -> bool:
        if not self._match_compound(selector[pos], node):
            return False
        if pos == 0:
            return True
        combinator = selector[pos - 1]
        prev_pos = pos - 2
        if combinator == ">":
            parent = getattr(node, "parent", None)
            if parent is None or getattr(parent, "tag", "") == "#root":
                return False
            return self._match_at(selector, prev_pos, parent)
        if combinator == " ":
            parent = getattr(node, "parent", None)
            while parent is not None and getattr(parent, "tag", "") != "#root":
                if self._match_at(selector, prev_pos, parent):
                    return True
                parent = getattr(parent, "parent", None)
            return False
        if combinator == "+":
            sibling = _element_sibling(node, -1)
            return sibling is not None and self._match_at(selector, prev_pos, sibling)
        if combinator == "~":
            sibling = _element_sibling(node, -1)
            while sibling is not None:
                if self._match_at(selector, prev_pos, sibling):
                    return True
                sibling = _element_sibling(sibling, -1)
            return False
        return False

    # -- cascade ---------------------------------------------------------
    def local(self, node) -> tuple[dict, dict]:
        """Return ``(props_raw, custom_raw)`` after cascade for one element."""
        key = id(node)
        cached = self._local_cache.get(key)
        if cached is not None:
            return cached
        matched = []
        for selector, spec, order, decls in self.rules:
            if self._match_at(selector, len(selector) - 1, node):
                matched.append((spec, order, decls))
        matched.sort(key=lambda item: (item[0], item[1]))
        props: dict[str, str] = {}
        custom: dict[str, str] = {}
        for _spec, _order, decls in matched:
            for prop, value in decls.items():
                if prop.startswith("--"):
                    custom[prop.lower()] = value
                else:
                    props[prop] = value
        attrs = getattr(node, "attrs", None)
        if isinstance(attrs, dict) and attrs.get("style"):
            for prop, value in _parse_declarations(attrs["style"]).items():
                if prop.startswith("--"):
                    custom[prop.lower()] = value
                else:
                    props[prop] = value
        result = (props, custom)
        self._local_cache[key] = result
        return result

    @classmethod
    def has_custom_style(cls, css: str) -> bool:
        """True when the CSS goes beyond the stock `.card` wrapper."""
        sheet = cls(css or "", night=False)
        for selector_text, decls in sheet.raw_rules:
            selectors = [s.strip().lower() for s in _split_commas(selector_text) if s.strip()]
            if any(sel != ".card" for sel in selectors):
                return True
            if set(decls) - _STOCK_CARD_PROPS:
                return True
        return False
