"""Turn Anki's rendered card HTML into safe, structured blocks for QML.

AnkiConnect returns the question/answer already rendered by Anki (cloze,
conditionals and templates are done), wrapped in the note type's stylesheet
and class-heavy markup.  QML's rich text supports only a tiny subset of HTML
and CSS, and card text is untrusted input (shared decks), so this module:

  * drops <style>/<script> and every attribute except a few safe inline ones,
  * renders every styled note type through one generic CSS cascade
    (``generic_style.py``) into native boxes, label chips, text, images and
    audio buttons, regardless of the note's class names (KOReader, Canadian
    Citizenship, user-made templates, ...),
  * keeps text HTML to a whitelist of inline emphasis tags,
  * turns <img> into image blocks backed by a resolved local file URI,
  * resolves [sound:...] and [anki:play:q|a:n] placeholders into local audio
    URIs, attaching them to the box that contains them,
  * falls back to a flat, theme-coloured renderer for plain notes (stock
    Basic/Cloze CSS) or when no custom stylesheet is present.

Public API:
    render_html(raw_html, resolve_image, resolve_audio, resolve_play, css)
        -> (blocks, audio_uris)
"""

from __future__ import annotations

import html
import re
from html.parser import HTMLParser

from .generic_style import (
    GenericStyleSheet,
    apply_text_props,
    default_text,
    image_visual_from_props,
    resolve_vars,
    visual_from_props,
)
from .style import normalize_color

# Elements whose content is never shown.
SKIP_TAGS = {
    "style", "script", "head", "title", "noscript", "template",
    "svg", "math", "iframe", "object", "embed",
}

VOID_TAGS = {
    "area", "base", "br", "col", "embed", "hr", "img", "input",
    "link", "meta", "param", "source", "track", "wbr",
}

# Elements that start a new block in the flat fallback renderer.
BLOCK_TAGS = {
    "div", "p", "section", "article", "header", "footer", "main", "aside",
    "h1", "h2", "h3", "h4", "h5", "h6", "ul", "ol", "li", "table", "thead",
    "tbody", "tfoot", "tr", "blockquote", "pre", "hr", "figure", "figcaption",
    "dl", "dt", "dd",
}

# Inline formatting tags kept in the output (mapped to Qt-friendly names).
INLINE_MAP = {
    "b": "b", "strong": "b",
    "i": "i", "em": "i",
    "u": "u",
    "s": "s", "strike": "s", "del": "s",
    "sub": "sub", "sup": "sup",
    "code": "code", "kbd": "code", "tt": "code",
    "small": "small", "big": "big",
    "font": "font",
}

SOUND_RE = re.compile(r"\[sound:([^\]\r\n]+)\]")
# Newer Anki rewrites rendered audio fields to [anki:play:q:0] placeholders.
PLAY_RE = re.compile(r"\[anki:play:([qa]):(\d+)\]")
TTS_RE = re.compile(r"\[anki:play:[qa]:\d+\]")
COLOR_RE = re.compile(r"^(#[0-9a-fA-F]{3,8}|rgba?\([0-9.,%\s]{1,40}\)|[a-zA-Z]{3,20})$")
TAG_RE = re.compile(r"<[^>]+>")
WS_RE = re.compile(r"[ \t\r\n\f\v]+")
STYLE_BLOCK_RE = re.compile(r"<style\b[^>]*>(.*?)</style\s*>", re.I | re.S)


def _plain_of(rich: str) -> str:
    text = TAG_RE.sub(" ", rich)
    text = html.unescape(text).replace("\u00a0", " ")
    return WS_RE.sub(" ", text).strip()


def _strip_breaks(raw: str) -> str:
    raw = re.sub(r"^(<br\s*/?>)+", "", raw, flags=re.I)
    raw = re.sub(r"(<br\s*/?>)+$", "", raw, flags=re.I)
    return raw.strip()


# --------------------------------------------------------------------- tree

class _Node:
    __slots__ = ("tag", "attrs", "classes", "children", "parent")

    def __init__(self, tag: str, attrs: dict, parent=None):
        self.tag = tag
        self.attrs = attrs
        self.classes = set((attrs.get("class") or "").split())
        self.children: list = []
        self.parent = parent


class _TreeBuilder(HTMLParser):
    def __init__(self, root: _Node):
        super().__init__(convert_charrefs=True)
        self.root = root
        self.stack = [root]
        self.skip_stack: list[str] = []

    def handle_starttag(self, tag, attrs):
        tag = tag.lower()
        if tag in SKIP_TAGS:
            self.skip_stack.append(tag)
            return
        if self.skip_stack:
            return
        attr = {str(k).lower(): (v or "") for k, v in attrs}
        node = _Node(tag, attr, self.stack[-1])
        self.stack[-1].children.append(node)
        if tag not in VOID_TAGS:
            self.stack.append(node)

    def handle_startendtag(self, tag, attrs):
        tag = tag.lower()
        if tag in SKIP_TAGS or self.skip_stack:
            return
        attr = {str(k).lower(): (v or "") for k, v in attrs}
        node = _Node(tag, attr, self.stack[-1])
        self.stack[-1].children.append(node)

    def handle_endtag(self, tag):
        tag = tag.lower()
        if tag in SKIP_TAGS:
            for idx in range(len(self.skip_stack) - 1, -1, -1):
                if self.skip_stack[idx] == tag:
                    del self.skip_stack[idx:]
                    break
            return
        if self.skip_stack:
            return
        for idx in range(len(self.stack) - 1, 0, -1):
            if self.stack[idx].tag == tag:
                del self.stack[idx:]
                return

    def handle_data(self, data):
        if self.skip_stack or not data:
            return
        self.stack[-1].children.append(data)


def _parse_tree(raw: str) -> _Node:
    root = _Node("#root", {}, None)
    builder = _TreeBuilder(root)
    builder.feed(raw or "")
    builder.close()
    return root


def _plain_text(node) -> str:
    if isinstance(node, str):
        return node
    parts = []
    if node.tag in SKIP_TAGS:
        return ""
    for child in node.children:
        if isinstance(child, str):
            parts.append(child)
        else:
            parts.append(_plain_text(child))
    return "".join(parts)


# ------------------------------------------------- flat renderer (fallback)

class _Renderer(HTMLParser):
    """Flat fallback for plain notes and notes with stock Basic CSS."""

    def __init__(self, resolve_image, resolve_audio, resolve_play=None):
        super().__init__(convert_charrefs=True)
        self.resolve_image = resolve_image
        self.resolve_audio = resolve_audio
        self.resolve_play = resolve_play
        self.blocks = []
        self.audio = []
        self._buf = []
        self._skip = []
        self._inline = []  # [(source tag, output tag)]
        self._next_role = None
        self._in_cell = False

    # -- helpers ---------------------------------------------------------
    def _flush(self):
        role = self._next_role
        self._next_role = None
        if not self._buf:
            return
        while self._inline:
            _src, out = self._inline.pop()
            self._buf.append(f"</{out}>")
        raw = "".join(self._buf).strip()
        self._buf = []
        # Trim leading/trailing breaks left by block boundaries.
        raw = re.sub(r"^(<br\s*/?>)+", "", raw, flags=re.I)
        raw = re.sub(r"(<br\s*/?>)+$", "", raw, flags=re.I).strip()
        if not raw:
            return
        plain = _plain_of(raw)
        if not plain:
            return
        block = {"type": "text", "html": raw, "plain": plain}
        if role:
            block["role"] = role
        self.blocks.append(block)

    def _add_audio_uri(self, uri):
        if isinstance(uri, str) and uri and uri not in self.audio:
            self.audio.append(uri)

    def _add_audio(self, name: str):
        name = name.strip()
        if not name:
            return
        uri = self.resolve_audio(name) if self.resolve_audio else None
        self._add_audio_uri(uri)

    # -- HTMLParser API --------------------------------------------------
    def handle_starttag(self, tag, attrs):
        tag = tag.lower()
        if self._skip:
            if tag in SKIP_TAGS:
                self._skip.append(tag)
            return
        if tag in SKIP_TAGS:
            self._skip.append(tag)
            return
        attr = {k.lower(): (v or "") for k, v in attrs}

        if tag == "img":
            self._flush()
            src = attr.get("src", "").strip()
            alt = attr.get("alt", "").strip()
            uri = None
            if src and self.resolve_image:
                try:
                    uri = self.resolve_image(src)
                except Exception:
                    uri = None
            if uri:
                self.blocks.append({"type": "image", "src": uri, "name": src, "alt": alt})
            elif alt:
                self.blocks.append({"type": "text", "html": html.escape(alt), "plain": alt})
            return

        if tag == "br":
            if self._buf:
                self._buf.append("<br/>")
            return

        if tag in BLOCK_TAGS:
            self._flush()
            classes = attr.get("class", "").lower()
            if "label" in classes:
                self._next_role = "label"
            elif tag in ("h1", "h2", "h3", "h4", "h5", "h6"):
                self._next_role = "heading"
            if tag == "li":
                self._buf.append("• ")
            if tag in ("td", "th") and self._in_cell:
                self._buf.append("  ·  ")
            if tag == "tr":
                self._in_cell = False
            return

        if tag in ("td", "th"):
            if self._in_cell and self._buf:
                self._buf.append("  ·  ")
            self._in_cell = True
            return

        if tag in INLINE_MAP:
            out = INLINE_MAP[tag]
            if out == "font":
                color = attr.get("color", "").strip()
                if not COLOR_RE.match(color):
                    return
                self._buf.append(f'<font color="{html.escape(color, quote=True)}">')
                self._inline.append((tag, "font"))
            else:
                self._buf.append(f"<{out}>")
                self._inline.append((tag, out))
            return

    def handle_startendtag(self, tag, attrs):
        tag = tag.lower()
        if tag == "br":
            if self._buf:
                self._buf.append("<br/>")
            return
        if tag == "img":
            self.handle_starttag(tag, attrs)
            return

    def handle_endtag(self, tag):
        tag = tag.lower()
        if self._skip:
            if tag in SKIP_TAGS and tag == self._skip[-1]:
                self._skip.pop()
            return
        if tag in BLOCK_TAGS:
            self._flush()
            self._in_cell = False
            return
        if tag in INLINE_MAP:
            for idx in range(len(self._inline) - 1, -1, -1):
                src, out = self._inline[idx]
                if src == tag:
                    while len(self._inline) > idx:
                        _s, o = self._inline.pop()
                        self._buf.append(f"</{o}>")
                    return

    def handle_data(self, data):
        if self._skip or not data:
            return
        text = data
        if "[sound:" in text:
            def _keep(match):
                self._add_audio(match.group(1))
                return " "
            text = SOUND_RE.sub(_keep, text)
        if "[anki:play:" in text:
            def _keep_play(match):
                if self.resolve_play:
                    try:
                        self._add_audio_uri(self.resolve_play(match.group(1), int(match.group(2))))
                    except Exception:
                        pass
                return " "
            text = PLAY_RE.sub(_keep_play, text)
        if "[anki:play:" in text:
            text = TTS_RE.sub(" ", text)
        text = WS_RE.sub(" ", text)
        if not text:
            return
        if not self._buf:
            text = text.lstrip()
        if not text:
            return
        self._buf.append(html.escape(text, quote=False))

    def close(self):
        super().close()
        self._flush()


# ------------------------------------------- generic CSS renderer

_INLINE_TAGS = {
    "span", "a", "b", "strong", "i", "em", "u", "s", "strike", "del",
    "sub", "sup", "code", "kbd", "tt", "small", "big", "font", "mark", "label",
}


def _extend_ctx(ctx: dict, node, sheet: GenericStyleSheet) -> dict:
    raw_props, raw_custom = sheet.local(node)
    variables = dict(ctx.get("variables") or {})
    for name, value in raw_custom.items():
        variables[name.lower()] = value
    props = {key: resolve_vars(value, variables) for key, value in raw_props.items()}
    attrs = getattr(node, "attrs", None)
    if getattr(node, "tag", "") == "font" and isinstance(attrs, dict) and "color" not in raw_props:
        colour = normalize_color(attrs.get("color", ""))
        if colour:
            props["color"] = colour
    text = apply_text_props(ctx.get("text") or default_text(), props, getattr(node, "tag", ""))
    return {"variables": variables, "props": props, "text": text}


def _generic_text_payload(style: dict) -> dict:
    return {
        "fontSize": round(float(style.get("fontSize") or 16.0), 2),
        "fontWeight": int(style.get("fontWeight") or 400),
        "italic": bool(style.get("italic")),
        "color": style.get("color") or "",
        "lineHeight": round(float(style.get("lineHeight") or 1.4), 2),
        "align": style.get("align") or "left",
        "letterSpacing": round(float(style.get("letterSpacing") or 0.0), 2),
        "uppercase": bool(style.get("uppercase")),
    }


class _GenericCollector:
    """Pending inline text plus finished blocks for one card face or box."""

    def __init__(self, top_level: bool = False):
        self.top_level = top_level
        self.blocks: list[dict] = []
        self.audio: list[str] = []
        self._html: list[str] = []
        self._html_dark: list[str] = []
        self._style = None
        self._style_dark = None

    def add_audio(self, uri) -> None:
        if isinstance(uri, str) and uri and uri not in self.audio:
            self.audio.append(uri)

    def add(self, html_light: str, html_dark: str, style_light: dict, style_dark: dict) -> None:
        if not html_light and not html_dark:
            return
        if self._style is None:
            self._style = style_light
            self._style_dark = style_dark
        self._html.append(html_light)
        self._html_dark.append(html_dark)

    def has_open(self) -> bool:
        return self._style is not None

    def flush(self) -> None:
        if self._style is None:
            self._html = []
            self._html_dark = []
            return
        raw_light = _strip_breaks("".join(self._html).strip())
        raw_dark = _strip_breaks("".join(self._html_dark).strip()) or raw_light
        style_light = self._style
        style_dark = self._style_dark or style_light
        self._html = []
        self._html_dark = []
        self._style = None
        self._style_dark = None
        if not raw_light:
            return
        plain = _plain_of(raw_light)
        if not plain:
            return
        block = {"type": "text", "html": raw_light, "plain": plain}
        block.update(_generic_text_payload(style_light))
        dark_colour = style_dark.get("color") or ""
        if dark_colour and dark_colour != (style_light.get("color") or ""):
            block["colorDark"] = dark_colour
        elif self.top_level and style_light.get("color"):
            # No .nightMode override for text sitting directly on the plugin
            # surface: use the Omarchy theme foreground on a dark desktop.
            block["adaptiveColor"] = True
        if raw_dark and raw_dark != raw_light:
            block["htmlDark"] = raw_dark
        self.blocks.append(block)


class _GenericRenderer:
    """Render arbitrary note HTML + CSS into style-aware native blocks."""

    def __init__(self, css: str, resolve_image, resolve_audio, resolve_play):
        self.sheet_light = GenericStyleSheet(css, night=False)
        self.sheet_dark = GenericStyleSheet(css, night=True)
        self.resolve_image = resolve_image
        self.resolve_audio = resolve_audio
        self.resolve_play = resolve_play
        self.face_audio: list[str] = []

    def _add_face_audio(self, uri) -> None:
        if isinstance(uri, str) and uri and uri not in self.face_audio:
            self.face_audio.append(uri)

    # -- text ------------------------------------------------------------
    def _text_to_html(self, data: str, sink: _GenericCollector) -> str:
        text = data
        if "[sound:" in text:
            def keep_sound(match):
                name = match.group(1).strip()
                uri = None
                if name and self.resolve_audio:
                    try:
                        uri = self.resolve_audio(name)
                    except Exception:
                        uri = None
                sink.add_audio(uri)
                return " "
            text = SOUND_RE.sub(keep_sound, text)
        if "[anki:play:" in text:
            def keep_play(match):
                uri = None
                if self.resolve_play:
                    try:
                        uri = self.resolve_play(match.group(1), int(match.group(2)))
                    except Exception:
                        uri = None
                sink.add_audio(uri)
                return " "
            text = PLAY_RE.sub(keep_play, text)
        text = TTS_RE.sub(" ", text)
        text = WS_RE.sub(" ", text)
        return html.escape(text, quote=False)

    @staticmethod
    def _wrap_inline(tag: str, inner: str, style: dict, parent: dict) -> str:
        if not inner or not inner.strip():
            return inner
        out = inner
        weight = style.get("fontWeight") or 400
        parent_weight = parent.get("fontWeight") or 400
        if weight > parent_weight and weight >= 600:
            out = f"<b>{out}</b>"
        if style.get("italic") and not parent.get("italic"):
            out = f"<i>{out}</i>"
        if tag == "u":
            out = f"<u>{out}</u>"
        if tag in ("s", "strike", "del"):
            out = f"<s>{out}</s>"
        if tag in ("sub", "sup", "code", "kbd", "tt"):
            mapped = {"kbd": "code", "tt": "code"}.get(tag, tag)
            out = f"<{mapped}>{out}</{mapped}>"
        colour = style.get("color") or ""
        if colour and colour != (parent.get("color") or ""):
            out = f'<font color="{html.escape(colour, quote=True)}">{out}</font>'
        return out

    def _serialize_inline(self, node, parent_light: dict, parent_dark: dict,
                          sink: _GenericCollector) -> tuple[str, str]:
        if isinstance(node, str):
            text = self._text_to_html(node, sink)
            return text, text
        tag = node.tag.lower()
        if tag in SKIP_TAGS:
            return "", ""
        cl = _extend_ctx(parent_light, node, self.sheet_light)
        cd = _extend_ctx(parent_dark, node, self.sheet_dark)
        if (cl["props"].get("display") or "").strip().lower() == "none":
            return "", ""
        if (cl["props"].get("visibility") or "").strip().lower() == "hidden":
            return "", ""
        if tag == "br":
            return "<br/>", "<br/>"
        if tag == "img":
            return "", ""
        inner_light: list[str] = []
        inner_dark: list[str] = []
        for child in node.children:
            hl, hd = self._serialize_inline(child, cl, cd, sink)
            inner_light.append(hl)
            inner_dark.append(hd)
        light = self._wrap_inline(tag, "".join(inner_light), cl["text"], parent_light["text"])
        dark = self._wrap_inline(tag, "".join(inner_dark), cd["text"], parent_dark["text"])
        return light, dark

    # -- structure -------------------------------------------------------
    @staticmethod
    def _contains_block_or_img(node) -> bool:
        for child in node.children:
            if not isinstance(child, _Node):
                continue
            if child.tag in BLOCK_TAGS or child.tag == "img":
                return True
            if _GenericRenderer._contains_block_or_img(child):
                return True
        return False

    def _is_chip(self, node, cl: dict, _cd: dict, parent_light: dict) -> bool:
        tag = node.tag.lower()
        if tag in SKIP_TAGS or tag in ("img", "br"):
            return False
        if self._contains_block_or_img(node):
            return False
        text = WS_RE.sub(" ", _plain_text(node)).strip()
        if not text or len(text) > 80:
            return False
        if any(isinstance(ch, _Node) and ch.tag.lower() in (
            "div", "p", "table", "ul", "ol", "li", "section", "article",
            "h1", "h2", "h3", "h4", "h5", "h6",
        ) for ch in node.children):
            return False
        visual = visual_from_props(cl["props"])
        if not visual["bg"]:
            return False
        if visual["accent"] and visual["borderWidth"] > 0:
            return False
        style = cl["text"]
        parent_size = float(parent_light["text"].get("fontSize") or 0)
        size = float(style.get("fontSize") or 0)
        small_padding = visual["paddingTop"] <= 6 and visual["paddingBottom"] <= 6
        hint = any(
            re.search(r"label|badge|chip|tag|number|eyebrow|kicker|pill", str(cls), re.I)
            for cls in node.classes
        )
        return bool(
            style.get("uppercase") or small_padding
            or (parent_size > 0 and size <= parent_size * 0.86) or hint
        )

    @staticmethod
    def _is_visual_ctx(ctx: dict) -> bool:
        visual = visual_from_props(ctx["props"])
        return bool(
            visual["bg"] or (visual["accent"] and visual["borderWidth"] > 0)
            or visual["boxBorderWidth"] > 0
        )

    def _find_label_chip(self, node, cl: dict, cd: dict, depth: int = 0):
        """Find a label chip direct or inside transparent header wrappers.

        Notes often group the chip and an audio button in a flex header (for
        example KOReader's ``.ko-block-head``).  Only transparent wrappers are
        searched so a nested coloured card is not mistaken for a label.
        """
        if depth > 4:
            return None
        for child in node.children:
            if not isinstance(child, _Node):
                continue
            tag = child.tag.lower()
            if tag in SKIP_TAGS or tag in ("img", "br"):
                continue
            ccl = _extend_ctx(cl, child, self.sheet_light)
            ccd = _extend_ctx(cd, child, self.sheet_dark)
            props = ccl["props"]
            if (props.get("display") or "").strip().lower() == "none":
                continue
            if (props.get("visibility") or "").strip().lower() == "hidden":
                continue
            if self._is_chip(child, ccl, ccd, cl):
                text = WS_RE.sub(" ", _plain_text(child)).strip()
                if text:
                    return child, text, ccl, ccd
                continue
            if not self._is_visual_ctx(ccl):
                found = self._find_label_chip(child, ccl, ccd, depth + 1)
                if found:
                    return found
        return None

    def _emit_image(self, node, cl: dict, cd: dict, collector: _GenericCollector) -> None:
        src = str(node.attrs.get("src") or "").strip()
        alt = str(node.attrs.get("alt") or "").strip()
        uri = None
        if src and self.resolve_image:
            try:
                uri = self.resolve_image(src)
            except Exception:
                uri = None
        if not uri:
            if alt:
                escaped = html.escape(alt, quote=False)
                collector.add(escaped, escaped, cl["text"], cd["text"])
            return
        iv = image_visual_from_props(cl["props"])
        ivd = image_visual_from_props(cd["props"])
        block = {"type": "image", "src": uri, "name": src, "alt": alt}
        if iv["borderColor"]:
            block["borderColor"] = iv["borderColor"]
        if iv["borderWidth"]:
            block["borderWidth"] = round(float(iv["borderWidth"]), 2)
        if iv["radius"]:
            block["radius"] = round(float(iv["radius"]), 2)
        if iv["bg"]:
            block["bg"] = iv["bg"]
        if ivd["borderColor"]:
            block["borderColorDark"] = ivd["borderColor"]
        if ivd["bg"] and ivd["bg"] != iv["bg"]:
            block["bgDark"] = ivd["bg"]
        collector.blocks.append(block)

    def _make_box(self, node, cl: dict, cd: dict, collector: _GenericCollector) -> None:
        vl = visual_from_props(cl["props"])
        vd = visual_from_props(cd["props"])

        label_node = None
        label_text = ""
        label_cl = None
        label_cd = None
        label_info = self._find_label_chip(node, cl, cd)
        if label_info:
            label_node, label_text, label_cl, label_cd = label_info
        skip_ids = {id(label_node)} if label_node is not None else set()

        inner = _GenericCollector()
        for child in node.children:
            if isinstance(child, str):
                escaped = self._text_to_html(child, inner)
                inner.add(escaped, escaped, cl["text"], cd["text"])
            elif isinstance(child, _Node) and id(child) not in skip_ids:
                self._walk(child, cl, cd, inner, cl["text"], cd["text"],
                           in_box=True, skip_ids=skip_ids)
        inner.flush()

        # A box with no opaque background of its own sits on the desktop
        # surface.  If the note has no dark text colour for it, let QML use
        # the theme foreground on a dark desktop (otherwise light-only CSS
        # could draw dark text on a dark panel).
        if not vl["bg"] and not vd["bg"]:
            for block in inner.blocks:
                if block.get("type") == "text" and block.get("color") and not block.get("colorDark"):
                    block["adaptiveColor"] = True

        accent_width = vl["borderWidth"] if vl["accent"] else 0.0
        dark_accent_width = vd["borderWidth"] if vd["accent"] else 0.0
        box = {
            "type": "section",
            "label": label_text,
            "bg": vl["bg"] or "transparent",
            "accent": vl["accent"] if accent_width else "",
            "borderWidth": round(float(accent_width or 0.0), 2),
            "radius": round(float(vl["radius"] or 0.0), 2),
            "paddingTop": round(float(vl["paddingTop"] or 0.0), 2),
            "paddingRight": round(float(vl["paddingRight"] or 0.0), 2),
            "paddingBottom": round(float(vl["paddingBottom"] or 0.0), 2),
            "paddingLeft": round(float(vl["paddingLeft"] or 0.0), 2),
            "darkBg": vd["bg"] or "transparent",
            "darkAccent": vd["accent"] if dark_accent_width else "",
        }
        if vl["boxBorderWidth"] > 0:
            box["boxBorderWidth"] = round(float(vl["boxBorderWidth"]), 2)
            box["boxBorderColor"] = vl["boxBorderColor"]
            box["boxBorderColorDark"] = vd["boxBorderColor"] or vl["boxBorderColor"]

        if label_cl is not None and label_text:
            ls = label_cl["text"]
            lds = label_cd["text"]
            lv = visual_from_props(label_cl["props"])
            lvd = visual_from_props(label_cd["props"])
            box["labelInk"] = ls.get("color") or ""
            box["labelBg"] = lv.get("bg") or "transparent"
            box["labelSize"] = round(float(ls.get("fontSize") or 13.0), 2)
            box["labelWeight"] = int(ls.get("fontWeight") or 700)
            box["labelLetterSpacing"] = round(float(ls.get("letterSpacing") or 0.0), 2)
            box["labelUppercase"] = bool(ls.get("uppercase"))
            box["darkLabelInk"] = lds.get("color") or ""
            box["darkLabelBg"] = lvd.get("bg") or "transparent"

        box["blocks"] = inner.blocks
        box["audio"] = list(inner.audio)
        for uri in inner.audio:
            self._add_face_audio(uri)
        if not inner.blocks and not inner.audio and not label_text:
            return
        collector.blocks.append(box)

    def _walk_children(self, node, ctx_light: dict, ctx_dark: dict,
                       collector: _GenericCollector, base_light: dict,
                       base_dark: dict, in_box: bool, skip_ids=None) -> None:
        for child in node.children:
            if isinstance(child, str):
                escaped = self._text_to_html(child, collector)
                collector.add(escaped, escaped, base_light, base_dark)
            elif isinstance(child, _Node) and (not skip_ids or id(child) not in skip_ids):
                self._walk(child, ctx_light, ctx_dark, collector, base_light, base_dark,
                           in_box, skip_ids=skip_ids)

    def _walk(self, node, ctx_light: dict, ctx_dark: dict,
              collector: _GenericCollector, base_light: dict,
              base_dark: dict, in_box: bool, skip_ids=None) -> None:
        if skip_ids and id(node) in skip_ids:
            return
        cl = _extend_ctx(ctx_light, node, self.sheet_light)
        cd = _extend_ctx(ctx_dark, node, self.sheet_dark)
        props = cl["props"]
        if (props.get("display") or "").strip().lower() == "none":
            return
        if (props.get("visibility") or "").strip().lower() == "hidden":
            return
        tag = node.tag.lower()
        if tag in SKIP_TAGS:
            return
        if tag == "img":
            collector.flush()
            self._emit_image(node, cl, cd, collector)
            return
        if tag == "br":
            if collector.has_open():
                collector.add("<br/>", "<br/>", base_light, base_dark)
            return
        is_visual = self._is_visual_ctx(cl)
        if tag in _INLINE_TAGS:
            if self._contains_block_or_img(node) and not is_visual:
                collector.flush()
                self._walk_children(node, cl, cd, collector, cl["text"], cd["text"],
                                    in_box, skip_ids=skip_ids)
                collector.flush()
                return
            hl, hd = self._serialize_inline(node, ctx_light, ctx_dark, collector)
            collector.add(hl, hd, base_light, base_dark)
            return
        if is_visual:
            collector.flush()
            if in_box:
                # A box inside a box: keep the outer surface and flatten the
                # inner one's content into the same set of text/image blocks.
                self._walk_children(node, cl, cd, collector, cl["text"], cd["text"],
                                    in_box=True, skip_ids=skip_ids)
                return
            self._make_box(node, cl, cd, collector)
            return
        if tag in BLOCK_TAGS:
            collector.flush()
            if tag == "li":
                collector.add("• ", "• ", cl["text"], cd["text"])
            self._walk_children(node, cl, cd, collector, cl["text"], cd["text"],
                                in_box, skip_ids=skip_ids)
            collector.flush()
            return
        self._walk_children(node, cl, cd, collector, cl["text"], cd["text"],
                            in_box, skip_ids=skip_ids)

    def render(self, raw: str) -> tuple[list[dict], list[str]]:
        root = _parse_tree(raw)
        # Anki renders cards inside html > body.card > #qa.  Mirror that
        # structure with virtual ancestors so `.card`, `body.nightMode`,
        # `#qa` and descendant selectors resolve the same way.
        html_node = _Node("html", {"data-va": "html"}, None)
        body_node = _Node("body", {"data-va": "body", "class": "card"}, html_node)
        html_node.children.append(body_node)
        qa_node = _Node("div", {"data-va": "qa", "id": "qa"}, body_node)
        body_node.children.append(qa_node)
        for child in list(root.children):
            if isinstance(child, _Node):
                child.parent = qa_node
                qa_node.children.append(child)

        base = {"variables": {}, "props": {}, "text": default_text()}
        html_l = _extend_ctx(base, html_node, self.sheet_light)
        html_d = _extend_ctx(base, html_node, self.sheet_dark)
        body_l = _extend_ctx(html_l, body_node, self.sheet_light)
        body_d = _extend_ctx(html_d, body_node, self.sheet_dark)
        qa_l = _extend_ctx(body_l, qa_node, self.sheet_light)
        qa_d = _extend_ctx(body_d, qa_node, self.sheet_dark)

        collector = _GenericCollector(top_level=True)
        self._walk_children(qa_node, qa_l, qa_d, collector, qa_l["text"], qa_d["text"], in_box=False)
        collector.flush()
        for uri in collector.audio:
            self._add_face_audio(uri)
        return collector.blocks, list(self.face_audio)


def render_html(raw_html, resolve_image=None, resolve_audio=None,
                resolve_play=None, css=""):
    """Return (blocks, audio_uris) for one rendered card face."""
    raw = raw_html if isinstance(raw_html, str) else ""

    style_sources = [css or ""]
    style_sources.extend(STYLE_BLOCK_RE.findall(raw))
    css_text = "\n".join(source for source in style_sources if source)

    # Every styled note type (KOReader, Canadian Citizenship, custom shared
    # decks, ...) goes through the same CSS cascade.  Notes with only stock
    # Basic CSS keep the neutral flat/theme renderer.
    if raw.strip() and GenericStyleSheet.has_custom_style(css_text):
        try:
            return _GenericRenderer(
                css_text, resolve_image, resolve_audio, resolve_play
            ).render(raw)
        except Exception:
            pass

    parser = _Renderer(resolve_image, resolve_audio, resolve_play)
    try:
        parser.feed(raw)
        parser.close()
    except Exception:
        plain = _plain_of(TAG_RE.sub(" ", raw))
        blocks = [{"type": "text", "html": html.escape(plain), "plain": plain}] if plain else []
        return blocks, parser.audio
    parser._flush()
    return parser.blocks, parser.audio
