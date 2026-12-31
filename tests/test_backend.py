#!/usr/bin/env python3
"""Unit tests for the Anki bridge against a fake AnkiConnect server.

No real Anki collection is touched. Run from the plugin folder:

    python3 -m unittest discover -s tests -v
"""

from __future__ import annotations

import base64
import json
import sys
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

PLUGIN = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PLUGIN / "bin"))

from anki_lib.render import render_html  # noqa: E402
from anki_lib.service import ALL_DECKS, AnkiError, Service  # noqa: E402

TINY_PNG = base64.b64encode(b"\x89PNG\r\n\x1a\n" + b"0" * 32).decode()


class FakeAnki:
    def __init__(self):
        self.lock = threading.Lock()
        self.decks = {
            "Canadian": {"id": 1, "new_limit": 1},
            "Default": {"id": 2, "new_limit": 2},
        }
        self.cards = {
            101: {"cardId": 101, "deck": "Canadian", "kind": "review", "due": 1, "due_today": True, "answered": False,
                  "q": '<style>.card{font-size:20px}</style><div class="q">Question <b>117</b></div><div class="answer-option">A. One</div><div class="cc-label">Memory picture</div><img src="pic.jpg">',
                  "a": "<div>Answer <i>yes</i></div><div>Second [sound:clip.mp3]</div>"},
            102: {"cardId": 102, "deck": "Canadian", "kind": "review", "due": 2, "due_today": True, "answered": False,
                  "q": "<div>Second review</div>", "a": "<div>Second answer</div>"},
            103: {"cardId": 103, "deck": "Canadian", "kind": "new", "due": 1, "due_today": False, "answered": False,
                  "q": "<div>New card</div>", "a": "<div>New answer</div>"},
            104: {"cardId": 104, "deck": "Canadian", "kind": "new", "due": 2, "due_today": False, "answered": False,
                  "q": "<div>Second new (over limit)</div>", "a": "<div>nope</div>"},
            201: {"cardId": 201, "deck": "Default", "kind": "learn", "due": 3, "due_today": True, "answered": False,
                  "q": "<div>[anki:play:q:0]Hello</div>", "a": "<div>World</div>"},
            202: {"cardId": 202, "deck": "Default", "kind": "new", "due": 1, "due_today": False, "answered": False,
                  "q": "<div>Default new</div>", "a": "<div>Default answer</div>"},
        }
        self.undo_stack = []
        self.reviewed_today = 0
        self.sync_calls = 0
        self.sync_error = None

    # -- helpers ---------------------------------------------------------
    def deck_of(self, name):
        return self.decks[name]

    def stats(self, names):
        out = {}
        for name in names:
            if name not in self.decks:
                continue
            new_seen = sum(1 for c in self.cards.values()
                           if c["deck"] == name and c["kind"] == "new" and c["answered"])
            new_remaining = max(0, self.decks[name]["new_limit"] - new_seen)
            new_total = sum(1 for c in self.cards.values() if c["deck"] == name and c["kind"] == "new")
            new_count = min(new_remaining, new_total)
            learn = sum(1 for c in self.cards.values()
                        if c["deck"] == name and c["kind"] == "learn" and not c["answered"])
            review = sum(1 for c in self.cards.values()
                         if c["deck"] == name and c["kind"] == "review" and not c["answered"])
            total = sum(1 for c in self.cards.values() if c["deck"] == name)
            out[str(self.decks[name]["id"])] = {
                "deck_id": self.decks[name]["id"], "name": name,
                "new_count": new_count, "learn_count": learn, "review_count": review,
                "total_in_deck": total,
            }
        return out

    def find(self, query):
        import re
        m = re.search(r'deck:"((?:[^"\\]|\\.)*)"', query)
        deck = m.group(1).replace('\\"', '"').replace("\\\\", "\\") if m else None
        due = "is:due" in query
        new = "is:new" in query
        only_learn = "is:learn" in query and "-is:learn" not in query
        no_learn = "-is:learn" in query
        out = []
        for cid, card in self.cards.items():
            if deck and card["deck"] != deck:
                continue
            if not deck and m:
                continue
            if due and not (card["due_today"] and not card["answered"] and card["kind"] in ("review", "learn")):
                continue
            if new and not (card["kind"] == "new" and not card["answered"]):
                continue
            if only_learn and card["kind"] != "learn":
                continue
            if no_learn and card["kind"] == "learn":
                continue
            out.append((card["due"], cid))
        return [cid for _due, cid in sorted(out)]

    def info(self, cid):
        c = self.cards.get(cid)
        if not c or c["answered"]:
            return {}
        queue = {"new": 0, "learn": 1, "review": 2}[c["kind"]]
        labels = ["<\u20681\u2069m", "\u20685.2\u2069mo", "\u20681.3\u2069y", "\u20682.2\u2069y"]
        return {
            "cardId": cid, "question": c["q"], "answer": c["a"], "css": ".x{}",
            "deckName": c["deck"], "modelName": "basic", "queue": queue, "type": queue,
            "nextReviews": labels, "due": c["due"],
        }

    def answer(self, cid, ease):
        c = self.cards.get(cid)
        if not c or c["answered"] or cid in [s[0] for s in self.undo_stack]:
            return False
        snapshot = json.loads(json.dumps(c))
        self.undo_stack.append((cid, snapshot, self.reviewed_today))
        c["answered"] = True
        self.reviewed_today += 1
        return True

    def undo(self):
        if not self.undo_stack:
            raise RuntimeError("nothing to undo")
        cid, snapshot, reviewed = self.undo_stack.pop()
        self.cards[cid] = snapshot
        self.reviewed_today = reviewed
        return True

    # -- JSON-RPC --------------------------------------------------------
    def handle(self, action, params):
        if action == "version":
            return 6
        if action == "deckNamesAndIds":
            return {name: d["id"] for name, d in self.decks.items()}
        if action == "getDeckStats":
            return self.stats(params.get("decks") or [])
        if action == "findCards":
            return self.find(str(params.get("query", "")))
        if action == "cardsInfo":
            return [self.info(int(cid)) for cid in (params.get("cards") or [])]
        if action == "answerCards":
            out = []
            for entry in params.get("answers") or []:
                out.append(self.answer(int(entry["cardId"]), int(entry["ease"])))
            return out
        if action == "guiUndo":
            return self.undo()
        if action == "getNumCardsReviewedToday":
            return self.reviewed_today
        if action == "retrieveMediaFile":
            name = params.get("filename")
            if name == "pic.jpg":
                return TINY_PNG
            if name == "clip.mp3":
                return base64.b64encode(b"ID3fake").decode()
            return False
        if action == "sync":
            if self.sync_error:
                raise RuntimeError(self.sync_error)
            self.sync_calls += 1
            return None
        raise RuntimeError(f"unsupported action: {action}")


class AnkiHandler(BaseHTTPRequestHandler):
    fake: FakeAnki = None  # type: ignore

    def log_message(self, *args):
        pass

    def do_POST(self):
        length = int(self.headers.get("Content-Length") or 0)
        try:
            req = json.loads(self.rfile.read(length) or b"{}")
            if not isinstance(req.get("params", {}), dict):
                raise RuntimeError("params must be an object")
            result = self.fake.handle(req.get("action", ""), req.get("params") or {})
            body = {"result": result, "error": None}
        except Exception as exc:  # noqa: BLE001
            body = {"result": None, "error": str(exc)}
        raw = json.dumps(body).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)


class RenderTests(unittest.TestCase):
    def test_blocks_are_sanitised_and_split(self):
        blocks, audio = render_html(
            '<style>.x{}</style><script>alert(1)</script>'
            '<div class="question-number">Question <b>117</b></div>'
            '<div class="cc-label">Memory picture</div>'
            '<div><img src="pic.jpg" onerror="x"></div>'
            '<div>listen [sound:clip.mp3] now</div>'
            '<div>[anki:play:q:0]Hello</div>',
            resolve_image=lambda name: "file:///tmp/" + name if name == "pic.jpg" else None,
            resolve_audio=lambda name: "file:///tmp/" + name if name == "clip.mp3" else None,
        )
        self.assertEqual([b["type"] for b in blocks], ["text", "text", "image", "text", "text"])
        self.assertEqual(blocks[0]["plain"], "Question 117")
        self.assertEqual(blocks[0]["html"], "Question <b>117</b>")
        self.assertEqual(blocks[1]["role"], "label")
        self.assertEqual(blocks[2]["src"], "file:///tmp/pic.jpg")
        self.assertNotIn("[sound:", blocks[3]["plain"])
        self.assertEqual(audio, ["file:///tmp/clip.mp3"])
        self.assertEqual(blocks[4]["plain"], "Hello")
        text_dump = json.dumps(blocks)
        self.assertNotIn("script", text_dump)
        self.assertNotIn("onerror", text_dump)
        self.assertNotIn("anki:play", text_dump)

    def test_markup_in_card_text_is_escaped(self):
        blocks, _audio = render_html("<div>&lt;img src=x onerror=alert(1)&gt;</div>")
        self.assertEqual(blocks[0]["plain"], "<img src=x onerror=alert(1)>")
        self.assertNotIn("<img", blocks[0]["html"])
        self.assertIn("&lt;img", blocks[0]["html"])

    def test_missing_image_falls_back_to_alt(self):
        blocks, _audio = render_html('<div><img src="missing.jpg" alt="diagram"></div>', None, None)
        self.assertEqual(blocks[0]["plain"], "diagram")

    def test_koreader_sections_take_colors_and_audio_from_note(self):
        css = """
        .card { --ko-word-bg: #eaf1ff; --ko-word-bar: #1d4ed8;
                --ko-word-label-bg: #d5e3ff; --ko-word-label-ink: #153a8a;
                --ko-sentence-bg: #e8f2fd; --ko-sentence-bar: #1a66b3;
                --ko-sentence-label-bg: #d3e5fa; --ko-sentence-label-ink: #14518f;
                --ko-target: #153a8a; --ko-text: #16181d; }
        .ko-block { padding: 12px 14px 14px; border-left: 5px solid #6b7280;
                    border-radius: 0 8px 8px 0; background: #f0f0ec; }
        .ko-word-block { background: var(--ko-word-bg); border-left-color: var(--ko-word-bar); }
        .ko-word-block .ko-label { color: var(--ko-word-label-ink); background: var(--ko-word-label-bg); }
        .ko-label { font-size: 13px; font-weight: 800; letter-spacing: 0.09em; }
        .ko-word, .ko-word-reminder { font-size: 38px; font-weight: 800; line-height: 1.2; color: var(--ko-text); }
        .ko-sentence-block { background: var(--ko-sentence-bg); border-left-color: var(--ko-sentence-bar); }
        .ko-sentence-block .ko-label { color: var(--ko-sentence-label-ink); background: var(--ko-sentence-label-bg); }
        .ko-sentence { font-size: 20px; font-weight: 600; line-height: 1.45; color: var(--ko-text); }
        .ko-sentence b { color: var(--ko-target); font-weight: 800; }
        .nightMode .ko-word-block { background: #17243a; }
        .nightMode .ko-sentence-block { background: #142236; }
        """
        html = (
            '<div class="ko-card ko-back">'
            '<div class="ko-block ko-word-block">'
            '<div class="ko-block-head"><div class="ko-label">Word</div>'
            '<div class="ko-audio">[anki:play:a:0]</div></div>'
            '<div class="ko-word-reminder">resilient</div></div>'
            '<div class="ko-block ko-sentence-block">'
            '<div class="ko-block-head"><div class="ko-label">Sentence</div>'
            '<div class="ko-audio">[anki:play:a:1]</div></div>'
            '<div class="ko-sentence">He stayed <b>resilient</b>.</div></div>'
            '</div>'
        )
        urls = {"a:0": "file:///tmp/word.mp3", "a:1": "file:///tmp/sentence.mp3"}
        blocks, audio = render_html(
            html,
            resolve_play=lambda face, index: urls.get(f"{face}:{index}"),
            css=css,
        )
        self.assertEqual([b["type"] for b in blocks], ["section", "section"])
        word, sentence = blocks
        self.assertEqual(word["label"], "Word")
        # The label inside .ko-block-head becomes a chip, not a body block.
        self.assertEqual([b["type"] for b in word["blocks"]], ["text"])
        self.assertEqual([b["type"] for b in sentence["blocks"]], ["text"])
        self.assertEqual(word["bg"], "#eaf1ff")
        self.assertEqual(word["accent"], "#1d4ed8")
        self.assertEqual(word["labelBg"], "#d5e3ff")
        self.assertEqual(word["labelInk"], "#153a8a")
        self.assertEqual(word["paddingTop"], 12.0)
        self.assertEqual(word["radius"], 8.0)
        self.assertEqual(word["blocks"][0]["fontSize"], 38.0)
        self.assertEqual(word["blocks"][0]["fontWeight"], 800)
        self.assertEqual(word["audio"], ["file:///tmp/word.mp3"])
        self.assertEqual(sentence["bg"], "#e8f2fd")
        self.assertEqual(sentence["accent"], "#1a66b3")
        self.assertEqual(sentence["label"], "Sentence")
        self.assertEqual(sentence["audio"], ["file:///tmp/sentence.mp3"])
        self.assertIn('<font color="#153a8a"><b>resilient</b></font>', sentence["blocks"][0]["html"])
        # The dark palette comes from the note's .nightMode rules.
        self.assertEqual(word["darkBg"], "#17243a")
        self.assertEqual(sentence["darkBg"], "#142236")
        self.assertEqual(word["bg"], "#eaf1ff")
        self.assertEqual(audio, ["file:///tmp/word.mp3", "file:///tmp/sentence.mp3"])


    def test_generic_note_uses_note_css_blocks_and_night_palette(self):
        css = """
        html, body { margin: 0; padding: 0; background: #ffffff; }
        .card {
          --cc-text: #16181d;
          --cc-question-bg: #e8f2fd; --cc-question-bar: #1a66b3;
          --cc-question-label-bg: #d3e5fa; --cc-question-label-ink: #14518f;
          --cc-option-bg: #f3f7fc; --cc-option-bar: #8fb3dd; --cc-option-ink: #16181d;
          --cc-answer-bg: #e7f4ec; --cc-answer-bar: #157347;
          --cc-answer-label-bg: #cfe9d9; --cc-answer-label-ink: #105a38;
          --cc-picture-bg: #f8eeee; --cc-picture-bar: #a13a32;
          --cc-picture-label-bg: #f2d9d6; --cc-picture-label-ink: #8a2b24;
          --cc-img-border: #c6cbd2;
          color: var(--cc-text); font-size: 18px; line-height: 1.45; text-align: left;
        }
        .nightMode .card, .card.nightMode {
          --cc-text: #f2f4f7;
          --cc-question-bg: #142236; --cc-question-bar: #73b4f2;
          --cc-question-label-bg: #203653; --cc-question-label-ink: #a9d1fb;
          --cc-option-bg: #171d27; --cc-option-bar: #4d6f9e; --cc-option-ink: #e6ebf2;
          --cc-answer-bg: #14251c; --cc-answer-bar: #64d28f;
          --cc-answer-label-bg: #1f3d2d; --cc-answer-label-ink: #9ce7ba;
          --cc-picture-bg: #2a1a19; --cc-picture-bar: #e08a80;
          --cc-picture-label-bg: #442725; --cc-picture-label-ink: #f3b1a9;
          --cc-img-border: #3a3f48;
        }
        .cc-label, .question-number {
          display: table; margin: 0 0 6px; padding: 2px 8px; border-radius: 4px;
          font-size: 13px; font-weight: 800; line-height: 1.35;
          letter-spacing: 0.09em; text-transform: uppercase;
          color: var(--cc-question-label-ink); background: var(--cc-question-label-bg);
        }
        .question-text {
          padding: 12px 14px 14px; border-left: 5px solid var(--cc-question-bar);
          border-radius: 0 8px 8px 0; background: var(--cc-question-bg);
        }
        .question-main { font-size: 23px; font-weight: 700; color: var(--cc-text); }
        .answer-option {
          margin-top: 7px; padding: 8px 12px; border-left: 4px solid var(--cc-option-bar);
          border-radius: 0 6px 6px 0; background: var(--cc-option-bg);
          color: var(--cc-option-ink); font-size: 18px; font-weight: 500;
        }
        .cc-back .answer-option { display: none; }
        .cc-back .question-text { padding: 10px 14px 12px; }
        .cc-back .question-main { font-size: 20px; }
        .cc-block {
          padding: 12px 14px 14px; border-left: 5px solid #6b7280;
          border-radius: 0 8px 8px 0; background: #f0f0ec;
        }
        .cc-answer-block { background: var(--cc-answer-bg); border-left-color: var(--cc-answer-bar); }
        .cc-answer-block .cc-label { color: var(--cc-answer-label-ink); background: var(--cc-answer-label-bg); }
        .cc-answer { font-size: 23px; font-weight: 700; color: var(--cc-text); }
        .cc-picture-block { background: var(--cc-picture-bg); border-left-color: var(--cc-picture-bar); }
        .cc-picture-block .cc-label { color: var(--cc-picture-label-ink); background: var(--cc-picture-label-bg); }
        .cc-picture img {
          border: 1px solid var(--cc-img-border); border-radius: 8px; background: #ffffff;
        }
        .cc-block + .cc-block { margin-top: 10px; }
        """
        question = (
            '<div class="cc-card cc-front"><div class="cc-question-block">'
            '<div class="question-text"><div class="question-number">Question 211</div>'
            '<div class="question-main">Who has the right to enter and leave Canada at will?</div></div>'
            '<div class="answer-option"> A. Prisoners</div>'
            '<div class="answer-option"> B. Job seekers</div>'
            '</div><div class="cc-block cc-picture-block"><div class="cc-label">Memory picture</div>'
            '<div class="cc-picture"><img src="pic.jpg"></div></div></div>'
        )
        answer = (
            '<div class="cc-card cc-back"><div class="cc-question-block">'
            '<div class="question-text"><div class="question-number">Question 211</div>'
            '<div class="question-main">Who has the right to enter and leave Canada at will?</div></div>'
            '<div class="answer-option"> A. Prisoners</div></div>'
            '<div class="cc-block cc-answer-block"><div class="cc-label">Correct answer</div>'
            '<div class="cc-answer"><b>C.</b> Canadian citizens</div></div></div>'
        )
        blocks, audio = render_html(
            question, resolve_image=lambda name: "file:///tmp/" + name, css=css
        )
        self.assertEqual(audio, [])
        self.assertEqual([b["type"] for b in blocks], ["section"] * 4)
        question_box, option_a, option_b, picture_box = blocks
        self.assertEqual(question_box["label"], "Question 211")
        self.assertEqual(question_box["bg"], "#e8f2fd")
        self.assertEqual(question_box["darkBg"], "#142236")
        self.assertEqual(question_box["accent"], "#1a66b3")
        self.assertEqual(question_box["darkAccent"], "#73b4f2")
        self.assertEqual(question_box["labelBg"], "#d3e5fa")
        self.assertEqual(question_box["darkLabelBg"], "#203653")
        self.assertEqual(question_box["labelInk"], "#14518f")
        self.assertEqual(question_box["darkLabelInk"], "#a9d1fb")
        self.assertTrue(question_box["labelUppercase"])
        self.assertEqual(question_box["radius"], 8.0)
        self.assertEqual(question_box["paddingTop"], 12.0)
        self.assertEqual(question_box["blocks"][0]["fontSize"], 23.0)
        self.assertEqual(question_box["blocks"][0]["fontWeight"], 700)
        self.assertEqual(question_box["blocks"][0]["color"], "#16181d")
        self.assertEqual(question_box["blocks"][0]["colorDark"], "#f2f4f7")
        self.assertEqual(option_a["label"], "")
        self.assertEqual(option_a["bg"], "#f3f7fc")
        self.assertEqual(option_a["darkBg"], "#171d27")
        self.assertEqual(option_a["accent"], "#8fb3dd")
        self.assertEqual(option_a["borderWidth"], 4.0)
        self.assertEqual(option_a["blocks"][0]["plain"], "A. Prisoners")
        self.assertEqual(option_a["blocks"][0]["colorDark"], "#e6ebf2")
        self.assertEqual(option_b["blocks"][0]["plain"], "B. Job seekers")
        self.assertEqual(picture_box["label"], "Memory picture")
        self.assertEqual(picture_box["darkLabelBg"], "#442725")
        image = picture_box["blocks"][0]
        self.assertEqual(image["type"], "image")
        self.assertEqual(image["src"], "file:///tmp/pic.jpg")
        self.assertEqual(image["borderColor"], "#c6cbd2")
        self.assertEqual(image["borderColorDark"], "#3a3f48")
        self.assertEqual(image["borderWidth"], 1.0)
        self.assertEqual(image["radius"], 8.0)
        self.assertEqual(image["bg"], "#ffffff")

        blocks, _audio = render_html(answer, None, None, None, css)
        self.assertEqual(blocks[0]["label"], "Question 211")
        self.assertEqual(blocks[0]["paddingTop"], 10.0)
        self.assertEqual(blocks[0]["blocks"][0]["fontSize"], 20.0)
        answer_box = blocks[1]
        self.assertEqual(answer_box["label"], "Correct answer")
        self.assertEqual(answer_box["bg"], "#e7f4ec")
        self.assertEqual(answer_box["darkBg"], "#14251c")
        self.assertEqual(answer_box["accent"], "#157347")
        self.assertEqual(answer_box["darkAccent"], "#64d28f")
        self.assertEqual(answer_box["labelInk"], "#105a38")
        self.assertEqual(answer_box["darkLabelInk"], "#9ce7ba")
        self.assertEqual(answer_box["darkLabelBg"], "#1f3d2d")
        self.assertEqual(answer_box["blocks"][0]["fontSize"], 23.0)
        self.assertEqual(answer_box["blocks"][0]["fontWeight"], 700)
        self.assertEqual(answer_box["blocks"][0]["plain"], "C. Canadian citizens")
        # `.cc-back .answer-option { display: none; }` hides the options.
        self.assertEqual(len(blocks), 2)

    def test_generic_renderer_keeps_plain_basic_cards_flat(self):
        css = ".card { font-family: Arial; font-size: 20px; text-align: center; color: black; }"
        raw = '<div class="card">Question <b>bold</b></div>'
        blocks, _audio = render_html(raw, None, None, None, css)
        self.assertEqual([b["type"] for b in blocks], ["text"])
        self.assertEqual(blocks[0]["plain"], "Question bold")
        self.assertNotIn("fontSize", blocks[0])
        # A styled Basic card (custom rules) does take the generic path.
        custom = ".card { color: #333; font-size: 17px; } .card b { color: #1d4ed8; }"
        blocks, _audio = render_html("<div>Question <b>bold</b></div>", None, None, None, custom)
        self.assertEqual(blocks[0]["type"], "text")
        self.assertEqual(blocks[0]["fontSize"], 17.0)
        self.assertEqual(blocks[0]["color"], "#333333")
        self.assertIn('<font color="#1d4ed8"><b>bold</b></font>', blocks[0]["html"])

    def test_generic_audio_placeholders_attach_to_css_box(self):
        css = ".word { display: block; padding: 10px; border-radius: 6px; background: #eaf1ff; }"
        raw = '<div class="word">resilient [sound:word.mp3] [anki:play:q:1]</div>'
        blocks, audio = render_html(
            raw,
            resolve_audio=lambda name: "file:///tmp/" + name if name == "word.mp3" else None,
            resolve_play=lambda face, index: "file:///tmp/extra.mp3" if (face, index) == ("q", 1) else None,
            css=css,
        )
        self.assertEqual(len(blocks), 1)
        box = blocks[0]
        self.assertEqual(box["type"], "section")
        self.assertEqual(box["blocks"][0]["plain"], "resilient")
        self.assertEqual(box["audio"], ["file:///tmp/word.mp3", "file:///tmp/extra.mp3"])
        self.assertEqual(audio, ["file:///tmp/word.mp3", "file:///tmp/extra.mp3"])
        self.assertNotIn("[sound:", json.dumps(blocks))
        self.assertNotIn("anki:play", json.dumps(blocks))

    def test_light_only_css_text_adapts_on_dark_surface(self):
        css = ".card { color: #111; font-size: 20px; } .box { border-left: 4px solid #888; padding: 8px; }"
        raw = '<div>Top text</div><div class="box">Boxed text</div>'
        blocks, _audio = render_html(raw, None, None, None, css)
        self.assertEqual(blocks[0]["type"], "text")
        self.assertEqual(blocks[0]["color"], "#111111")
        self.assertTrue(blocks[0]["adaptiveColor"])
        self.assertNotIn("colorDark", blocks[0])
        box = blocks[1]
        self.assertEqual(box["type"], "section")
        self.assertEqual(box["bg"], "transparent")
        self.assertEqual(box["darkBg"], "transparent")
        self.assertEqual(box["accent"], "#888888")
        self.assertEqual(box["borderWidth"], 4.0)
        text = box["blocks"][0]
        self.assertEqual(text["color"], "#111111")
        self.assertTrue(text["adaptiveColor"])

    def test_generic_cascade_handles_selectors_and_skips_unsupported_css(self):
        css = """
        @font-face { font-family: X; src: url(https://example.com/x.woff2); }
        @keyframes flash { from { opacity: 0; } to { opacity: 1; } }
        :root { --accent: #123456; }
        .card { color: #222; font-size: 16px; }
        .panel > .item:first-child {
          background: #eeeeff; border-left: 4px solid var(--accent); padding: 6px 8px;
        }
        .panel > .item + .item { background: #ffeeee; }
        .item:hover, .item::before, [data-x] { color: red; background: blue; }
        #special.item { color: #ffffff; background: #333333; }
        .hide { display: none; }
        .nightMode .panel > .item { background: #112233; }
        """
        raw = (
            '<div class="panel">'
            '<div class="item">First <b>bold</b></div>'
            '<div class="item" id="special">Second <span style="color: #0a0">green</span></div>'
            '<div class="item hide">Hidden</div>'
            '</div>'
        )
        blocks, _audio = render_html(raw, None, None, None, css)
        self.assertEqual([b["type"] for b in blocks], ["section", "section"])
        first, second = blocks
        self.assertEqual(first["bg"], "#eeeeff")
        self.assertEqual(first["darkBg"], "#112233")
        self.assertEqual(first["accent"], "#123456")
        self.assertEqual(first["borderWidth"], 4.0)
        self.assertEqual(first["paddingTop"], 6.0)
        self.assertEqual(first["paddingRight"], 8.0)
        self.assertEqual(first["blocks"][0]["html"], "First <b>bold</b>")
        self.assertEqual(first["blocks"][0]["color"], "#222222")
        # ID specificity beats the later descendant rule for the second item.
        self.assertEqual(second["bg"], "#333333")
        self.assertEqual(second["darkBg"], "#333333")
        self.assertEqual(second["blocks"][0]["color"], "#ffffff")
        self.assertIn('<font color="#00aa00">green</font>', second["blocks"][0]["html"])
        self.assertEqual(
            [b["blocks"][0]["plain"] for b in blocks],
            ["First bold", "Second green"],
        )
        self.assertNotIn("Hidden", json.dumps(blocks))
        self.assertNotIn("example.com", json.dumps(blocks))

    def test_malformed_css_does_not_break_card_rendering(self):
        css = ".card { color: red; .broken { background: ; } } @media screen { .x { color: blue; } } }"
        raw = '<div class="x">Still readable</div>'
        blocks, audio = render_html(raw, None, None, None, css)
        self.assertEqual(audio, [])
        self.assertTrue(blocks)
        self.assertIn("Still readable", json.dumps(blocks))


class ServiceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.fake = FakeAnki()
        AnkiHandler.fake = cls.fake
        cls.server = ThreadingHTTPServer(("127.0.0.1", 0), AnkiHandler)
        cls.port = cls.server.server_address[1]
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()

    def setUp(self):
        self.fake.undo_stack.clear()
        self.fake.reviewed_today = 0
        self.fake.sync_calls = 0
        self.fake.sync_error = None
        for cid, card in FakeAnki().cards.items():
            self.fake.cards[cid] = card
        self.tmp = tempfile.TemporaryDirectory()
        self.home = Path(self.tmp.name)
        shell = {
            "bar": {"layout": {"right": [{
                "id": "0m0.ankibar",
                "endpoint": f"http://127.0.0.1:{self.port}",
                "autoSync": True, "syncOnClose": True,
            }]}}
        }
        (self.home / ".config/omarchy").mkdir(parents=True)
        (self.home / ".config/omarchy/shell.json").write_text(json.dumps(shell))
        self.service = Service(home=self.home)

    def tearDown(self):
        self.tmp.cleanup()

    def test_summary_picks_busiest_deck_and_hides_empty(self):
        summary = self.service.summary()
        self.assertTrue(summary["connected"])
        self.assertEqual(summary["deck"], "Canadian")
        names = [d["name"] for d in summary["decks"]]
        self.assertEqual(names, [ALL_DECKS, "Canadian", "Default"])
        self.assertEqual(summary["counts"], {"new": 1, "learn": 0, "review": 2, "pending": 3, "total": 4})
        self.assertEqual(summary["settings"]["idlePollSeconds"], 60)

    def test_open_session_renders_card_and_respects_new_limit(self):
        state = self.service.open_session()
        cur = state["current"]
        self.assertEqual(cur["cardId"], 101)
        self.assertEqual(cur["kind"], "review")
        self.assertEqual(cur["nextReviews"], ["<1m", "5.2mo", "1.3y", "2.2y"])
        self.assertEqual([b["type"] for b in cur["question"]], ["text", "text", "text", "image"])
        self.assertEqual(cur["question"][0]["html"], "Question <b>117</b>")
        self.assertEqual(cur["question"][2]["role"], "label")
        self.assertTrue(Path(cur["question"][3]["src"].replace("file://", "")).is_file())
        self.assertEqual(len(cur["answerAudio"]), 1)
        # Learning cards first, then reviews, then at most new_limit new cards.
        self.assertEqual(self.service.queue, [101, 102, 103])
        state = self.service.select_deck("Default")
        self.assertEqual(state["current"]["cardId"], 201)
        self.assertEqual(state["current"]["kind"], "learn")
        self.assertEqual(state["current"]["question"][0]["plain"], "Hello")
        self.assertEqual({d["name"] for d in state["decks"]}, {ALL_DECKS, "Canadian", "Default"})

    def test_answer_then_undo_restores_card_and_counts(self):
        state = self.service.open_session()
        self.assertEqual(state["current"]["cardId"], 101)
        state = self.service.answer(3)
        self.assertEqual(state["answered"], 1)
        self.assertTrue(state["canUndo"])
        self.assertEqual(state["current"]["cardId"], 102)
        self.assertEqual(state["counts"]["review"], 1)
        self.assertEqual(state["current"]["deck"], "Canadian")
        state = self.service.undo()
        self.assertEqual(state["answered"], 0)
        self.assertFalse(state["canUndo"])
        self.assertEqual(state["current"]["cardId"], 101)
        self.assertEqual(state["counts"]["review"], 2)
        self.assertEqual(self.fake.reviewed_today, 0)

    def test_answer_rejects_invalid_grade_and_no_card(self):
        with self.assertRaises(AnkiError):
            self.service.answer(3)
        self.service.open_session()
        with self.assertRaises(AnkiError):
            self.service.answer(9)
        self.assertFalse(self.fake.cards[101]["answered"])

    def test_new_card_consumes_daily_allowance(self):
        self.service.open_session()
        self.service.answer(3)   # 101 review
        self.service.answer(3)   # 102 review
        state = self.service.answer(3)  # 103 new
        self.assertIsNone(state["current"])
        self.assertEqual(state["counts"]["pending"], 0)
        self.assertEqual(state["remaining"], 0)

    def test_select_deck_persists_and_switches_queue(self):
        self.service.open_session()
        state = self.service.select_deck("Default")
        self.assertEqual(state["deck"], "Default")
        self.assertEqual(state["answered"], 0)
        saved = json.loads((self.home / ".local/state/omarchy/anki/state.json").read_text())
        self.assertEqual(saved["deck"], "Default")
        with self.assertRaises(AnkiError):
            self.service.select_deck("Nope")
        # A fresh process remembers the chosen deck.
        again = Service(home=self.home)
        self.assertEqual(again.summary()["deck"], "Default")

    def test_media_names_with_paths_are_refused(self):
        self.assertIsNone(self.service._media("../secret.jpg"))
        self.assertIsNone(self.service._media("dir/pic.jpg"))
        self.assertIsNone(self.service._media(".."))
        self.assertIsNone(self.service._media("missing.jpg"))
        self.assertIsNotNone(self.service._media("pic.jpg"))

    def test_sync_success_and_error_are_reported(self):
        result = self.service.sync()
        self.assertEqual(result["sync"]["state"], "ok")
        self.assertEqual(self.fake.sync_calls, 1)
        self.fake.sync_error = "sync: auth not configured"
        with self.assertRaises(AnkiError) as ctx:
            self.service.sync()
        self.assertIn("auth not configured", str(ctx.exception))
        self.assertEqual(self.service.sync_state["state"], "error")
        self.assertIn("auth not configured", self.service.sync_state["message"])

    def test_koreader_template_audio_maps_to_per_section_buttons(self):
        css = """
        .card { --ko-word-bg: #eaf1ff; --ko-word-bar: #1d4ed8;
                --ko-word-label-bg: #d5e3ff; --ko-word-label-ink: #153a8a;
                --ko-sentence-bg: #e8f2fd; --ko-sentence-bar: #1a66b3;
                --ko-sentence-label-bg: #d3e5fa; --ko-sentence-label-ink: #14518f;
                --ko-target: #153a8a; --ko-text: #16181d; }
        .ko-block { padding: 12px 14px 14px; border-left: 5px solid #6b7280;
                    border-radius: 0 8px 8px 0; background: #f0f0ec; }
        .ko-word-block { background: var(--ko-word-bg); border-left-color: var(--ko-word-bar); }
        .ko-word-block .ko-label { color: var(--ko-word-label-ink); background: var(--ko-word-label-bg); }
        .ko-label { font-size: 13px; font-weight: 800; }
        .ko-word, .ko-word-reminder { font-size: 30px; font-weight: 800; color: var(--ko-text); }
        .ko-sentence-block { background: var(--ko-sentence-bg); border-left-color: var(--ko-sentence-bar); }
        .ko-sentence-block .ko-label { color: var(--ko-sentence-label-ink); background: var(--ko-sentence-label-bg); }
        .ko-sentence { font-size: 20px; font-weight: 600; color: var(--ko-text); }
        .ko-sentence b { color: var(--ko-target); }
        """
        fields = {
            "Target Word": {"value": "resilient", "order": 0},
            "Word Audio": {"value": "[sound:word.mp3]", "order": 1},
            "Sentence": {"value": "He stayed <b>resilient</b>.", "order": 2},
            "Sentence Audio": {"value": "[sound:sentence.mp3]", "order": 3},
        }
        q_html = (
            '<div class="ko-card ko-front"><div class="ko-block ko-word-block">'
            '<div class="ko-block-head"><div class="ko-label">Word</div>'
            '<div class="ko-audio">[anki:play:q:0]</div></div>'
            '<div class="ko-word">resilient</div></div></div>'
        )
        a_html = (
            '<div class="ko-card ko-back">'
            '<div class="ko-block ko-word-block"><div class="ko-block-head">'
            '<div class="ko-label">Word</div><div class="ko-audio">[anki:play:a:0]</div></div>'
            '<div class="ko-word-reminder">resilient</div></div>'
            '<div class="ko-block ko-sentence-block"><div class="ko-block-head">'
            '<div class="ko-label">Sentence</div><div class="ko-audio">[anki:play:a:1]</div></div>'
            '<div class="ko-sentence">He stayed <b>resilient</b>.</div></div></div>'
        )
        info = {
            "cardId": 301, "deckName": "KOReader Test", "modelName": "KOReader English",
            "ord": 0, "queue": 0, "type": 0, "nextReviews": ["<1m", "6m", "10m", "5d"],
            "question": q_html, "answer": a_html, "css": css, "fields": fields,
        }
        template = {
            "Front": '<div class="ko-word-block">{{Word Audio}}{{Target Word}}</div>',
            "Back": '<div>{{Word Audio}}{{Sentence Audio}}{{Sentence}}</div>',
        }
        self.assertTrue(hasattr(self.service, "_render_card"))
        self.service._template_for = lambda model, ord_value: template
        base = Path("/tmp/fake-media")
        self.service._media = lambda name: base / name
        rendered = self.service._render_card(info)
        word_uri = (base / "word.mp3").as_uri()
        sentence_uri = (base / "sentence.mp3").as_uri()
        self.assertEqual(rendered["question"][0]["label"], "Word")
        self.assertEqual(rendered["question"][0]["blocks"][0]["plain"], "resilient")
        self.assertEqual(rendered["question"][0]["audio"], [word_uri])
        self.assertEqual(rendered["questionAudio"], [word_uri])
        self.assertEqual(rendered["answer"][0]["label"], "Word")
        self.assertEqual(rendered["answer"][0]["audio"], [word_uri])
        self.assertEqual(rendered["answer"][1]["label"], "Sentence")
        self.assertEqual(rendered["answer"][1]["audio"], [sentence_uri])
        self.assertEqual(rendered["answerAudio"], [word_uri, sentence_uri])
        self.assertEqual(
            self.service._template_sounds(template["Back"], fields),
            ["word.mp3", "sentence.mp3"],
        )

    def test_handoff_keeps_current_card_and_reveal_across_surfaces(self):
        state = self.service.open_session()
        self.assertEqual(state["current"]["cardId"], 101)
        self.assertTrue(self.service.set_handoff(102, True)["ok"])
        other = Service(home=self.home)
        state = other.open_session()
        self.assertEqual(state["current"]["cardId"], 102)
        self.assertTrue(state["handoffRevealed"])
        self.assertEqual(other.queue[0], 102)
        self.assertFalse((self.home / ".local/state/omarchy/anki/handoff.json").exists())
        # A normal reopen without a handoff starts unrevealed.
        again = Service(home=self.home)
        state = again.open_session()
        self.assertFalse(state["handoffRevealed"])

    def test_test_connection_uses_form_values_and_reports_errors(self):
        endpoint = f"http://127.0.0.1:{self.port}"
        result = self.service.test_connection(endpoint + "/", "")
        self.assertTrue(result["ok"])
        self.assertEqual(result["version"], 6)
        self.assertEqual(result["decks"], 2)
        self.assertEqual(result["endpoint"], endpoint)
        with self.assertRaises(AnkiError) as ctx:
            self.service.test_connection("ftp://example", "")
        self.assertIn("http://", str(ctx.exception))
        with self.assertRaises(AnkiError) as ctx:
            self.service.test_connection("http://127.0.0.1:9", "")
        self.assertIn("not reachable", str(ctx.exception))

    def test_save_settings_persists_and_preserves_shell_json(self):
        shell_path = self.home / ".config/omarchy/shell.json"
        doc = json.loads(shell_path.read_text())
        doc["theme"] = "catppuccin"
        doc["bar"]["layout"]["right"][0]["customKey"] = "keep-me"
        shell_path.write_text(json.dumps(doc))
        # A picked deck from the deck chooser is stored separately.
        state_path = self.home / ".local/state/omarchy/anki/state.json"
        state_path.parent.mkdir(parents=True, exist_ok=True)
        state_path.write_text(json.dumps({"deck": "Canadian"}))

        endpoint = f"http://127.0.0.1:{self.port}"
        result = self.service.save_settings({
            "endpoint": endpoint + "/", "apiKey": "secret",
            "deck": "Default", "autoSync": False, "syncOnClose": False,
            "showCount": False,
        })
        saved = json.loads(shell_path.read_text())
        entry = saved["bar"]["layout"]["right"][0]
        self.assertEqual(saved["theme"], "catppuccin")
        self.assertEqual(entry["customKey"], "keep-me")
        self.assertEqual(entry["endpoint"], endpoint)
        self.assertEqual(entry["apiKey"], "secret")
        self.assertEqual(entry["deck"], "Default")
        self.assertFalse(entry["autoSync"])
        self.assertFalse(entry["showCount"])
        self.assertEqual(result["entry"]["endpoint"], endpoint)
        self.assertEqual(result["config"]["defaultDeck"], "Default")
        self.assertNotIn("deck", json.loads(state_path.read_text()))
        # A fresh bridge process reads the new endpoint/key.
        fresh = Service(home=self.home)
        self.assertEqual(fresh.cfg["endpoint"], endpoint)
        self.assertEqual(fresh.cfg["apiKey"], "secret")
        self.assertEqual(fresh.summary()["deck"], "Default")
        with self.assertRaises(AnkiError):
            self.service.save_settings({"endpoint": "not-a-url"})

    def test_summary_reports_offline_instead_of_crashing(self):
        shell = {"bar": {"layout": {"right": [{
            "id": "0m0.ankibar", "endpoint": "http://127.0.0.1:9",
        }]}}}
        (self.home / ".config/omarchy/shell.json").write_text(json.dumps(shell))
        summary = Service(home=self.home).summary()
        self.assertFalse(summary["connected"])
        self.assertIn("not reachable", summary["error"])
        self.assertEqual(summary["counts"]["pending"], 0)


if __name__ == "__main__":
    unittest.main(verbosity=2)
