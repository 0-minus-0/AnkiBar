#!/usr/bin/env python3
"""AnkiConnect bridge for the Omarchy Anki plugin.

JSON-RPC over stdio, one long-lived process per surface:
  request : {"id": "<str>", "method": "<name>", "params": {...}}
  response: {"id": "<str>", "result": <json>}
          | {"id": "<str>", "error": {"message": "<text>"}}

Stdlib only. No server, no sudo, no shell interpolation.
"""

from __future__ import annotations

import json
import sys
import traceback
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from anki_lib.service import AnkiError, Service  # noqa: E402


def dispatch(service: Service, method: str, params: dict):
    if method == "ping":
        return {"ok": True}
    if method == "summary":
        return service.summary()
    if method == "open_session":
        return service.open_session()
    if method == "state":
        return service.state()
    if method == "refresh":
        return service.refresh()
    if method == "answer":
        return service.answer(int(params.get("ease", 0)))
    if method == "undo":
        return service.undo()
    if method == "select_deck":
        return service.select_deck(str(params.get("deck", "")))
    if method == "sync":
        return service.sync()
    if method == "handoff":
        return service.set_handoff(params.get("cardId"), bool(params.get("revealed")))
    if method == "test_connection":
        return service.test_connection(params.get("endpoint"), params.get("apiKey"))
    if method == "save_settings":
        return service.save_settings(params.get("values") or {})
    raise AnkiError(f"Unknown method: {method}")


def main() -> int:
    service = Service()
    for raw in sys.stdin:
        line = raw.strip()
        if not line:
            continue
        rid = None
        try:
            request = json.loads(line)
            if not isinstance(request, dict):
                raise AnkiError("Request must be a JSON object")
            rid = request.get("id")
            method = str(request.get("method", ""))
            params = request.get("params") or {}
            if not isinstance(params, dict):
                raise AnkiError("params must be an object")
            result = dispatch(service, method, params)
            response = {"id": rid, "result": result}
        except AnkiError as exc:
            response = {"id": rid, "error": {"message": str(exc)}}
        except Exception as exc:  # noqa: BLE001 - one bad card must not kill the bridge
            traceback.print_exc(file=sys.stderr)
            response = {"id": rid, "error": {"message": f"Internal error: {exc}"}}
        try:
            sys.stdout.write(json.dumps(response, ensure_ascii=False) + "\n")
            sys.stdout.flush()
        except BrokenPipeError:
            return 0
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
