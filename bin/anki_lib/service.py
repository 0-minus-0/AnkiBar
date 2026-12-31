"""AnkiConnect-backed review service for the omarchy Anki plugin.

The plugin's two surfaces (bar panel and fullscreen overlay) each run their
own bridge process. All real state lives in Anki: this service only reads
due cards through AnkiConnect, hands answers back to Anki's own scheduler
(`answerCards`), and renders faces into blocks the QML can draw.

Stdlib only.
"""

from __future__ import annotations

import base64
import hashlib
import json
import os
import re
import time
import urllib.error
import urllib.request
from pathlib import Path

from .render import render_html

PLUGIN_ID = "0m0.ankibar"
DEFAULT_ENDPOINT = "http://127.0.0.1:8765"
ALL_DECKS = "__all__"
ZERO_COUNTS = {"new": 0, "learn": 0, "review": 0, "pending": 0, "total": 0}
MAX_MEDIA_BYTES = 24 * 1024 * 1024
EXT_RE = re.compile(r"^\.[A-Za-z0-9]{1,8}$")
BIDI_RE = re.compile(r"[\u2066-\u2069\u200e\u200f]")
SOUND_TAG_RE = re.compile(r"\[sound:([^\]\r\n]+)\]")
TEMPLATE_FIELD_RE = re.compile(r"\{\{\s*([^{}]+?)\s*\}\}")
ENDPOINT_RE = re.compile(r"^https?://[^\s]+$")

SETTING_BOOLS = ("showCount", "autoSync", "syncOnClose")
SETTING_INTS = {
    "syncIdleSeconds": (60, 5, 3600),
    "activePollSeconds": (30, 5, 3600),
    "idlePollSeconds": (60, 10, 3600),
}


class AnkiError(Exception):
    """A failure worth showing to the user."""


def _as_bool(value, default):
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return bool(value)
    if isinstance(value, str):
        low = value.strip().lower()
        if low in ("1", "true", "yes", "on"):
            return True
        if low in ("0", "false", "no", "off"):
            return False
    return default


def _as_int(value, default, low, high):
    try:
        number = int(value)
    except (TypeError, ValueError):
        return default
    return max(low, min(high, number))


def _clean_label(value) -> str:
    text = BIDI_RE.sub("", str(value or "")).strip()
    # Anki sometimes wraps the number in "<" markers for new/learning cards;
    # keep the useful part only.
    return text[:24]


def find_plugin_entry(doc) -> dict:
    """Locate this plugin's settings object anywhere sensible in shell.json."""
    found = {}

    def consider(obj):
        if isinstance(obj, dict) and obj.get("id") == PLUGIN_ID:
            for key, value in obj.items():
                if key != "id":
                    found[key] = value

    if not isinstance(doc, dict):
        return found
    bar = doc.get("bar")
    layout = bar.get("layout") if isinstance(bar, dict) else None
    if isinstance(layout, dict):
        for items in layout.values():
            if isinstance(items, list):
                for item in items:
                    consider(item)
    plugins = doc.get("plugins")
    if isinstance(plugins, list):
        for item in plugins:
            consider(item)
    elif isinstance(plugins, dict):
        for key, value in plugins.items():
            if key == PLUGIN_ID and isinstance(value, dict):
                consider({"id": key, **value})
    return found


class AnkiConnect:
    """Minimal AnkiConnect JSON-RPC client (params wrapper, version 6)."""

    def __init__(self, endpoint: str, api_key: str = ""):
        self.endpoint = endpoint
        self.api_key = api_key

    def call(self, action: str, params: dict | None = None, timeout: float = 25):
        payload = {"action": action, "version": 6, "params": params or {}}
        if self.api_key:
            payload["key"] = self.api_key
        request = urllib.request.Request(
            self.endpoint,
            data=json.dumps(payload).encode("utf-8"),
            headers={"Content-Type": "application/json"},
        )
        try:
            with urllib.request.urlopen(request, timeout=timeout) as response:
                body = response.read(8 * 1024 * 1024)
        except urllib.error.HTTPError as exc:
            detail = ""
            try:
                detail = json.loads(exc.read().decode("utf-8", "replace")).get("error") or ""
            except Exception:
                detail = ""
            raise AnkiError(detail or f"AnkiConnect HTTP {exc.code}") from exc
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            reason = getattr(exc, "reason", exc)
            raise AnkiError(
                f"Anki is not reachable at {self.endpoint} ({reason}). "
                "Is Anki running with AnkiConnect?"
            ) from exc
        try:
            data = json.loads(body.decode("utf-8", "replace"))
        except Exception as exc:
            raise AnkiError("AnkiConnect returned a response that is not JSON") from exc
        if not isinstance(data, dict):
            raise AnkiError("AnkiConnect returned an unexpected response")
        error = data.get("error")
        if error:
            raise AnkiError(str(error))
        return data.get("result")


class Service:
    """Stateful (per-process) review session over AnkiConnect."""

    def __init__(self, home: str | os.PathLike | None = None):
        self.home = Path(home).expanduser() if home else Path.home()
        self.state_path = self.home / ".local/state/omarchy/anki/state.json"
        self.handoff_path = self.home / ".local/state/omarchy/anki/handoff.json"
        self.shell_path = self.home / ".config/omarchy/shell.json"
        self.cache_dir = self.home / ".cache/omarchy-anki/media"
        self.cfg = self._load_cfg()
        self.client = AnkiConnect(self.cfg["endpoint"], self.cfg["apiKey"])
        self.decks = []          # non-empty decks + the "All decks" entry first
        self.deck = None         # active deck name or ALL_DECKS
        self.queue = []          # remaining card ids; current is queue[0]
        self.current = None      # rendered current card
        self.answered = 0
        self.can_undo = False
        self.sync_state = {"state": "idle", "message": "", "at": 0}
        self.reviewed_today = 0
        self._failed_media = set()
        self._templates_cache = {}

    # ------------------------------------------------------------- config
    def _load_cfg(self) -> dict:
        entry = {}
        try:
            doc = json.loads(self.shell_path.read_text(encoding="utf-8"))
            entry = find_plugin_entry(doc)
        except Exception:
            entry = {}
        endpoint = str(entry.get("endpoint") or DEFAULT_ENDPOINT).strip().rstrip("/")
        if not ENDPOINT_RE.match(endpoint):
            endpoint = DEFAULT_ENDPOINT
        cfg = {
            "endpoint": endpoint,
            "apiKey": str(entry.get("apiKey") or "").strip(),
            "deck": str(entry.get("deck") or "").strip(),
            "autoSync": _as_bool(entry.get("autoSync"), True),
            "syncOnClose": _as_bool(entry.get("syncOnClose"), True),
            "syncIdleSeconds": _as_int(entry.get("syncIdleSeconds"), 60, 5, 3600),
            "activePollSeconds": _as_int(entry.get("activePollSeconds"), 30, 5, 3600),
            "idlePollSeconds": _as_int(entry.get("idlePollSeconds"), 60, 10, 3600),
            "showCount": _as_bool(entry.get("showCount"), True),
        }
        old = getattr(self, "cfg", None)
        if old is None or (old.get("endpoint"), old.get("apiKey")) != (cfg["endpoint"], cfg["apiKey"]):
            self.client = AnkiConnect(cfg["endpoint"], cfg["apiKey"])
        self.cfg = cfg
        return cfg

    # -------------------------------------------------------------- state
    def _read_state(self) -> dict:
        try:
            data = json.loads(self.state_path.read_text(encoding="utf-8"))
            return data if isinstance(data, dict) else {}
        except Exception:
            return {}

    def _write_state(self, data: dict) -> None:
        try:
            self._write_json(self.state_path, data, mode=0o600, indent=1)
        except Exception:
            pass

    def _write_json(self, path: Path, data, mode: int | None = None, indent: int = 2) -> None:
        """Atomically write JSON; keep an existing file's permissions when given."""
        path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        if mode is None:
            try:
                mode = path.stat().st_mode & 0o777
            except OSError:
                mode = 0o600
        tmp = path.with_name(path.name + ".tmp.%d" % os.getpid())
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, mode)
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as handle:
                json.dump(data, handle, ensure_ascii=False, indent=indent)
                handle.write("\n")
            os.replace(tmp, path)
        except Exception:
            try:
                tmp.unlink()
            except OSError:
                pass
            raise

    def _save_deck(self, deck: str) -> None:
        data = self._read_state()
        data["deck"] = deck
        self._write_state(data)

    # ------------------------------------------------------------ handoff
    def set_handoff(self, card_id=None, revealed=False) -> dict:
        """Remember the card on screen when swapping panel <-> overlay."""
        try:
            cid = int(card_id) if card_id is not None else None
        except (TypeError, ValueError):
            cid = None
        if cid is None:
            self._clear_handoff()
            return {"ok": False}
        data = {
            "cardId": cid,
            "revealed": bool(revealed),
            "deck": self.deck or "",
        }
        try:
            self._write_json(self.handoff_path, data, mode=0o600, indent=1)
        except Exception as exc:  # noqa: BLE001
            raise AnkiError(f"Could not save surface handoff: {exc}") from exc
        return {"ok": True}

    def _read_handoff(self) -> dict:
        try:
            data = json.loads(self.handoff_path.read_text(encoding="utf-8"))
            return data if isinstance(data, dict) else {}
        except Exception:
            return {}

    def _clear_handoff(self) -> None:
        try:
            self.handoff_path.unlink()
        except OSError:
            pass

    # -------------------------------------------------------- AnkiConnect
    def _call(self, action: str, params: dict | None = None, timeout: float = 25):
        return self.client.call(action, params, timeout)

    def _find(self, query: str) -> list[int]:
        result = self._call("findCards", {"query": query}) or []
        if not isinstance(result, list):
            return []
        out = []
        for item in result:
            try:
                out.append(int(item))
            except (TypeError, ValueError):
                continue
        return out

    @staticmethod
    def _deck_query(deck: str) -> str:
        escaped = deck.replace("\\", "\\\\").replace('"', '\\"')
        return f'deck:"{escaped}"'

    def refresh_decks(self) -> None:
        """Reload deck names, today's counts and reviewed-today from Anki."""
        raw = self._call("deckNamesAndIds", {}) or {}
        names = list(raw.keys()) if isinstance(raw, dict) else []
        stats = self._call("getDeckStats", {"decks": names}) or {}
        values = list(stats.values()) if isinstance(stats, dict) else (stats if isinstance(stats, list) else [])
        by_name = {}
        for item in values:
            if isinstance(item, dict) and item.get("name") in raw:
                by_name[item["name"]] = item

        decks = []
        for name in names:
            item = by_name.get(name, {})
            new = max(0, int(item.get("new_count") or 0))
            learn = max(0, int(item.get("learn_count") or 0))
            review = max(0, int(item.get("review_count") or 0))
            total = max(0, int(item.get("total_in_deck") or 0))
            decks.append({
                "name": name, "new": new, "learn": learn, "review": review,
                "pending": new + learn + review, "total": total,
            })

        shown = [d for d in decks if d["total"] > 0]
        shown.sort(key=lambda d: (-d["pending"], -d["total"], d["name"].lower()))
        if shown:
            aggregate = {
                "name": ALL_DECKS, "label": "All decks",
                "new": sum(d["new"] for d in shown),
                "learn": sum(d["learn"] for d in shown),
                "review": sum(d["review"] for d in shown),
                "pending": sum(d["pending"] for d in shown),
                "total": sum(d["total"] for d in shown),
            }
            self.decks = [aggregate] + shown
        else:
            self.decks = []

        try:
            reviewed = self._call("getNumCardsReviewedToday", {}) or 0
            self.reviewed_today = max(0, int(reviewed))
        except AnkiError:
            self.reviewed_today = 0

    def _shown_decks(self) -> list[dict]:
        return [d for d in self.decks if d.get("name") != ALL_DECKS]

    def _deck_entry(self, deck: str | None) -> dict:
        for item in self.decks:
            if item.get("name") == deck:
                return item
        return dict(ZERO_COUNTS)

    def _counts_for(self, deck: str | None) -> dict:
        entry = self._deck_entry(deck)
        return {key: max(0, int(entry.get(key) or 0)) for key in ZERO_COUNTS}

    def _resolve_deck(self) -> str | None:
        valid = {d["name"] for d in self.decks}
        saved = self._read_state().get("deck")
        for candidate in (saved, self.cfg.get("deck")):
            if isinstance(candidate, str) and candidate in valid:
                return candidate
        shown = self._shown_decks()
        if shown:
            return shown[0]["name"]
        return ALL_DECKS if self.decks else None

    # --------------------------------------------------------------- queue
    def _build_queue(self) -> None:
        if not self.deck:
            self.queue = []
            return
        if self.deck == ALL_DECKS:
            due_scope = "is:due"
            new_scope = "is:new"
        else:
            scope = self._deck_query(self.deck)
            due_scope = f"{scope} is:due"
            new_scope = f"{scope} is:new"
        learning = self._find(f"{due_scope} is:learn")
        reviews = self._find(f"{due_scope} -is:learn")
        new_limit = self._counts_for(self.deck).get("new", 0)
        fresh = self._find(new_scope)[: max(0, new_limit)]
        merged = []
        seen = set()
        for cid in learning + reviews + fresh:
            if cid not in seen:
                seen.add(cid)
                merged.append(cid)
        self.queue = merged

    def _load_current(self) -> None:
        guard = 0
        while self.queue and guard < 5:
            guard += 1
            cid = self.queue[0]
            info = self._call("cardsInfo", {"cards": [cid]}) or []
            card = None
            if isinstance(info, list) and info and isinstance(info[0], dict):
                card = info[0] if info[0].get("cardId") else None
            if not card:
                self.queue.pop(0)
                continue
            self.current = self._render_card(card)
            return
        self.current = None

    def _template_for(self, model_name: str, ord_value) -> dict | None:
        """Fetch (once per process) the template that rendered this card."""
        if not model_name:
            return None
        templates = self._templates_cache.get(model_name)
        if templates is None:
            try:
                raw = self._call("modelTemplates", {"modelName": model_name}) or {}
            except AnkiError:
                raw = {}
            templates = []
            if isinstance(raw, dict):
                for item in raw.values():
                    if isinstance(item, dict):
                        templates.append(item)
            self._templates_cache[model_name] = templates
        if not templates:
            return None
        try:
            index = int(ord_value or 0)
        except (TypeError, ValueError):
            index = 0
        if index < 0 or index >= len(templates):
            index = 0
        return templates[index]

    @staticmethod
    def _template_sounds(template_text: str, fields: dict) -> list[str]:
        """Sound filenames referenced by one face template, in template order.

        Anki renders ``{{Sound Field}}`` containing ``[sound:clip.mp3]`` as
        ``[anki:play:q:0]`` / ``[anki:play:a:0]``.  Reading the template in
        order lets us map each placeholder index back to the real clip.
        """
        names: list[str] = []
        if not isinstance(template_text, str) or not isinstance(fields, dict):
            return names
        for match in TEMPLATE_FIELD_RE.finditer(template_text):
            token = match.group(1).strip()
            if not token or token[0] in "#/^!":
                continue
            # {{tts ...}}, {{type:Field}}, {{cloze:Field}}, {{hint:Field}}, ...
            head = token.split(":", 1)[0].strip().lower()
            if head in ("tts", "tts-voices"):
                continue
            field_name = token.split(":")[-1].strip()
            if not field_name or field_name in ("FrontSide", "BackSide", "Tags", "Deck", "Subdeck", "Card", "Type"):
                continue
            value = fields.get(field_name)
            if isinstance(value, dict):
                value = value.get("value")
            if not isinstance(value, str):
                continue
            for sound in SOUND_TAG_RE.findall(value):
                name = sound.strip()
                if name:
                    names.append(name)
        return names

    def _render_card(self, info: dict) -> dict:
        def resolve_media(name: str):
            path = self._media(name)
            return path.as_uri() if path else None

        fields = info.get("fields") if isinstance(info.get("fields"), dict) else {}
        template = self._template_for(str(info.get("modelName") or ""), info.get("ord"))
        sounds_by_face = {"q": [], "a": []}
        if template:
            front = template.get("Front") or template.get("qfmt") or ""
            back = template.get("Back") or template.get("afmt") or ""
            sounds_by_face["q"] = self._template_sounds(front, fields)
            sounds_by_face["a"] = self._template_sounds(back, fields)

        def resolve_play(face: str, index: int):
            names = sounds_by_face.get(face) or []
            if isinstance(index, int) and 0 <= index < len(names):
                return resolve_media(names[index])
            return None

        css = str(info.get("css") or "")
        question, q_audio = render_html(
            info.get("question") or "", resolve_media, resolve_media, resolve_play, css
        )
        answer, a_audio = render_html(
            info.get("answer") or "", resolve_media, resolve_media, resolve_play, css
        )
        labels = info.get("nextReviews") or []
        next_reviews = [_clean_label(x) for x in labels][:4]
        queue = int(info.get("queue") or 0)
        card_type = int(info.get("type") or 0)
        if queue == 0 or card_type == 0:
            kind = "new"
        elif queue in (1, 3) or card_type in (1, 3):
            kind = "learn"
        else:
            kind = "review"
        return {
            "cardId": int(info["cardId"]),
            "deck": str(info.get("deckName") or ""),
            "model": str(info.get("modelName") or ""),
            "kind": kind,
            "question": question,
            "answer": answer,
            "questionAudio": q_audio,
            "answerAudio": a_audio,
            "nextReviews": next_reviews,
        }

    # --------------------------------------------------------------- media
    @staticmethod
    def _safe_media_name(name: str) -> bool:
        if not isinstance(name, str) or not name or len(name) > 255:
            return False
        if name in (".", "..") or "/" in name or "\\" in name or "\x00" in name:
            return False
        if any(ord(ch) < 32 for ch in name):
            return False
        return Path(name).name == name and not Path(name).is_absolute()

    def _media(self, name: str) -> Path | None:
        name = str(name or "").strip()
        if not self._safe_media_name(name) or name in self._failed_media:
            return None
        ext = Path(name).suffix
        if not EXT_RE.match(ext):
            ext = ".bin"
        key = hashlib.sha1(name.encode("utf-8")).hexdigest()[:24] + ext.lower()
        path = self.cache_dir / key
        try:
            if path.is_file() and path.stat().st_size > 0:
                return path
        except OSError:
            pass
        try:
            encoded = self._call("retrieveMediaFile", {"filename": name}, timeout=40)
        except AnkiError:
            self._failed_media.add(name)
            return None
        if not isinstance(encoded, str) or not encoded:
            self._failed_media.add(name)
            return None
        try:
            raw = base64.b64decode(encoded)
        except Exception:
            self._failed_media.add(name)
            return None
        if not raw or len(raw) > MAX_MEDIA_BYTES:
            self._failed_media.add(name)
            return None
        try:
            self.cache_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
            tmp = path.with_name(path.name + ".tmp.%d" % os.getpid())
            fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
            with os.fdopen(fd, "wb") as handle:
                handle.write(raw)
            os.replace(tmp, path)
            return path
        except OSError:
            self._failed_media.add(name)
            return None

    # ------------------------------------------------------------- payload
    def _settings_payload(self) -> dict:
        return {
            "autoSync": bool(self.cfg.get("autoSync", True)),
            "syncOnClose": bool(self.cfg.get("syncOnClose", True)),
            "syncIdleSeconds": int(self.cfg.get("syncIdleSeconds", 60)),
            "activePollSeconds": int(self.cfg.get("activePollSeconds", 30)),
            "idlePollSeconds": int(self.cfg.get("idlePollSeconds", 60)),
            "showCount": bool(self.cfg.get("showCount", True)),
        }

    def _config_payload(self) -> dict:
        return {
            "endpoint": self.cfg.get("endpoint", DEFAULT_ENDPOINT),
            "apiKey": self.cfg.get("apiKey", ""),
            "defaultDeck": self.cfg.get("deck", ""),
        }

    def _payload(self, include_current: bool = True) -> dict:
        counts = self._counts_for(self.deck) if self.deck else dict(ZERO_COUNTS)
        return {
            "connected": True,
            "endpoint": self.cfg["endpoint"],
            "config": self._config_payload(),
            "deck": self.deck or "",
            "decks": self.decks,
            "counts": counts,
            "reviewedToday": self.reviewed_today,
            "remaining": len(self.queue),
            "current": self.current if include_current else None,
            "answered": self.answered,
            "canUndo": self.can_undo,
            "sync": self.sync_state,
            "settings": self._settings_payload(),
        }

    # ------------------------------------------------------------ RPC API
    def summary(self) -> dict:
        """Cheap poll for the bar badge / closed state; never raises."""
        try:
            self._load_cfg()
            self.refresh_decks()
            if self.deck not in {d["name"] for d in self.decks}:
                self.deck = self._resolve_deck()
            return self._payload(include_current=False)
        except AnkiError as exc:
            counts = dict(ZERO_COUNTS)
            return {
                "connected": False,
                "error": str(exc),
                "endpoint": self.cfg.get("endpoint", DEFAULT_ENDPOINT),
                "config": self._config_payload(),
                "deck": self.deck or "",
                "decks": [],
                "counts": counts,
                "reviewedToday": 0,
                "remaining": 0,
                "current": None,
                "answered": self.answered,
                "canUndo": self.can_undo,
                "sync": self.sync_state,
                "settings": self._settings_payload(),
            }

    def open_session(self) -> dict:
        self._load_cfg()
        self.refresh_decks()
        self.deck = self._resolve_deck()
        if self.deck:
            self._save_deck(self.deck)
        self.answered = 0
        self.can_undo = False
        self._build_queue()
        handoff = self._read_handoff()
        handoff_card = None
        handoff_revealed = False
        if handoff:
            try:
                handoff_card = int(handoff.get("cardId"))
            except (TypeError, ValueError):
                handoff_card = None
            if handoff_card is not None and handoff_card in self.queue:
                if self.queue and self.queue[0] != handoff_card:
                    self.queue.remove(handoff_card)
                    self.queue.insert(0, handoff_card)
                handoff_revealed = bool(handoff.get("revealed"))
            self._clear_handoff()
        self._load_current()
        payload = self._payload()
        applied = bool(
            handoff_card is not None
            and self.current is not None
            and int(self.current.get("cardId", -1)) == handoff_card
        )
        payload["handoffRevealed"] = handoff_revealed if applied else False
        return payload

    def state(self) -> dict:
        if self.cfg is None:
            return self.open_session()
        return self._payload()

    def refresh(self) -> dict:
        """Reload settings/deck/counts and rebuild the queue, keeping the card
        on screen if it is still due."""
        previous = self.current["cardId"] if self.current else None
        self._load_cfg()
        self.refresh_decks()
        valid = {d["name"] for d in self.decks}
        if self.deck not in valid:
            self.deck = self._resolve_deck()
            if self.deck:
                self._save_deck(self.deck)
        self._build_queue()
        if previous is not None and previous in self.queue:
            self.queue.remove(previous)
            self.queue.insert(0, previous)
            self._load_current()
        elif previous is not None:
            # The card on screen is no longer due (answered elsewhere, or the
            # day rolled over): move on.
            self.answered = max(0, self.answered)
            self._load_current()
        else:
            self._load_current()
        return self._payload()

    def answer(self, ease: int) -> dict:
        if not self.current:
            raise AnkiError("No card is showing")
        if ease not in (1, 2, 3, 4):
            raise AnkiError("Invalid grade")
        cid = self.current["cardId"]
        result = self._call("answerCards", {"answers": [{"cardId": cid, "ease": int(ease)}]})
        if not (isinstance(result, list) and result and result[0] is True):
            raise AnkiError("Anki did not accept that answer (the card may have changed)")
        self.answered += 1
        self.can_undo = True
        if self.queue and self.queue[0] == cid:
            self.queue.pop(0)
        elif cid in self.queue:
            self.queue.remove(cid)
        self._load_cfg()
        self.refresh_decks()
        self._load_current()
        return self._payload()

    def undo(self) -> dict:
        target = self.current["cardId"] if self.current else None
        try:
            self._call("guiUndo", {})
        except AnkiError as exc:
            raise AnkiError(f"Undo failed: {exc}") from exc
        self.can_undo = False
        self.answered = max(0, self.answered - 1)
        self._load_cfg()
        # Anki's undo runs on its GUI event loop, so the collection can still
        # show the card as answered for a moment after guiUndo returns. Wait
        # for the card to come back due before rebuilding the queue.
        deadline = time.time() + 2.5
        while True:
            try:
                self.refresh_decks()
                self._build_queue()
            except AnkiError:
                raise
            if target is None or target in self.queue or time.time() >= deadline:
                break
            time.sleep(0.15)
        self._load_current()
        return self._payload()

    def select_deck(self, deck: str) -> dict:
        self._load_cfg()
        self.refresh_decks()
        valid = {d["name"] for d in self.decks}
        if deck not in valid:
            raise AnkiError(f"Unknown deck: {deck}")
        self._save_deck(deck)
        self.deck = deck
        self.answered = 0
        self.can_undo = False
        self._build_queue()
        self._load_current()
        return self._payload()

    def sync(self) -> dict:
        self._load_cfg()
        now = int(time.time())
        try:
            self._call("sync", {}, timeout=180)
        except AnkiError as exc:
            message = str(exc)
            self.sync_state = {"state": "error", "message": message, "at": now}
            raise AnkiError(message) from exc
        self.sync_state = {"state": "ok", "message": "", "at": now}
        return {"sync": self.sync_state}

    # -------------------------------------------------------- settings RPC
    def test_connection(self, endpoint=None, api_key=None) -> dict:
        """Probe a (possibly unsaved) AnkiConnect endpoint without touching state."""
        raw_endpoint = endpoint if endpoint is not None else self.cfg.get("endpoint", DEFAULT_ENDPOINT)
        ep = str(raw_endpoint or "").strip().rstrip("/")
        if not ep:
            raise AnkiError("Enter the AnkiConnect URL (usually http://127.0.0.1:8765)")
        if not ENDPOINT_RE.match(ep):
            raise AnkiError("AnkiConnect URL must start with http:// or https://")
        key = api_key if api_key is not None else self.cfg.get("apiKey", "")
        client = AnkiConnect(ep, str(key or "").strip())
        try:
            version = client.call("version", {}, timeout=8)
            decks = client.call("deckNamesAndIds", {}, timeout=12)
        except AnkiError as exc:
            raise AnkiError(str(exc)) from exc
        deck_count = len(decks) if isinstance(decks, dict) else 0
        return {
            "ok": True,
            "endpoint": ep,
            "version": version if version is not None else 6,
            "decks": deck_count,
        }

    def _find_entry_ref(self, doc: dict):
        """Locate this plugin's settings dict inside shell.json."""
        bar = doc.get("bar")
        layout = bar.get("layout") if isinstance(bar, dict) else None
        if isinstance(layout, dict):
            for items in layout.values():
                if isinstance(items, list):
                    for item in items:
                        if isinstance(item, dict) and item.get("id") == PLUGIN_ID:
                            return item
        plugins = doc.get("plugins")
        if isinstance(plugins, list):
            for item in plugins:
                if isinstance(item, dict) and item.get("id") == PLUGIN_ID:
                    return item
        elif isinstance(plugins, dict):
            value = plugins.get(PLUGIN_ID)
            if isinstance(value, dict):
                value.setdefault("id", PLUGIN_ID)
                return value
        return None

    def save_settings(self, values: dict) -> dict:
        """Validate and persist the plugin's shell.json entry.

        The plugin owns its own visible settings view (Omarchy does not render
        a generic form for bar-widget schemas), so this is the single writer
        used by both the panel and the overlay.
        """
        if not isinstance(values, dict):
            raise AnkiError("Invalid settings")
        try:
            doc = json.loads(self.shell_path.read_text(encoding="utf-8"))
            if not isinstance(doc, dict):
                raise ValueError("shell.json is not an object")
        except Exception as exc:  # noqa: BLE001
            raise AnkiError("Could not read ~/.config/omarchy/shell.json") from exc
        entry = self._find_entry_ref(doc)
        if entry is None:
            raise AnkiError("This plugin is not in your shell.json bar layout")
        old_entry = dict(entry)

        new = dict(entry)
        if "endpoint" in values:
            ep = str(values.get("endpoint") or "").strip().rstrip("/")
            if not ep:
                raise AnkiError("Enter the AnkiConnect URL")
            if not ENDPOINT_RE.match(ep):
                raise AnkiError("AnkiConnect URL must start with http:// or https://")
            new["endpoint"] = ep[:512]
        if "apiKey" in values:
            new["apiKey"] = str(values.get("apiKey") or "").strip()[:512]
        if "deck" in values:
            deck = str(values.get("deck") or "").strip()
            if len(deck) > 255:
                raise AnkiError("Deck name is too long")
            new["deck"] = deck
        for key in SETTING_BOOLS:
            if key in values:
                fallback = _as_bool(old_entry.get(key), True)
                new[key] = _as_bool(values.get(key), fallback)
        for key, (default, low, high) in SETTING_INTS.items():
            if key in values:
                new[key] = _as_int(values.get(key), _as_int(old_entry.get(key), default, low, high), low, high)

        # Keep the canonical key order and plugin id.
        ordered = {"id": PLUGIN_ID}
        for key in ("endpoint", "apiKey", "deck", "showCount", "autoSync", "syncOnClose",
                    "syncIdleSeconds", "activePollSeconds", "idlePollSeconds"):
            if key in new:
                ordered[key] = new[key]
        for key, value in new.items():
            if key not in ordered:
                ordered[key] = value
        entry.clear()
        entry.update(ordered)
        try:
            self._write_json(self.shell_path, doc)
        except Exception as exc:  # noqa: BLE001
            raise AnkiError(f"Could not save shell.json: {exc}") from exc

        # A newly chosen default deck should take effect on the next refresh,
        # even if an older remembered deck from the picker was stored.
        old_deck = str(old_entry.get("deck") or "").strip()
        if "deck" in values and ordered.get("deck", "") != old_deck:
            state = self._read_state()
            if "deck" in state:
                state.pop("deck", None)
                self._write_state(state)
            # Let the next refresh resolve the newly chosen default deck.
            self.deck = None

        self._load_cfg()
        self.client = AnkiConnect(self.cfg["endpoint"], self.cfg["apiKey"])
        return {
            "entry": dict(ordered),
            "config": self._config_payload(),
            "settings": self._settings_payload(),
        }
