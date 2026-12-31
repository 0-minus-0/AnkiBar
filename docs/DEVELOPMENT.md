# Development

## Validation and tests

```bash
cd ~/.config/omarchy/plugins/0m0.ankibar
python3 -m unittest discover -s tests -v
omarchy plugin validate .
omarchy agent look plugin .
```

The suite runs the real `Service` against a fake AnkiConnect HTTP server and
covers:

- card HTML sanitising and the generic CSS cascade (selectors, specificity,
  CSS variables, `.nightMode`, inline styles, hidden elements, malformed CSS);
- styled boxes, label chips, target-word weight, audio placeholders and dark
  palettes;
- plain Basic fallback and adaptive text on dark surfaces;
- queue building, new-card limits, answering, undo, deck persistence, media
  validation and surface handoff;
- test connection, saving settings, sync success/failure and offline reporting.

`omarchy agent look plugin` renders the bar widget offscreen.

## Project layout

```
manifest.json              plugin metadata (id: 0m0.ankibar)
Panel.qml                  bar widget + compact popup panel
Overlay.qml                fullscreen review overlay
GradeButtons.qml           shared rating buttons
lib/                       QML bridge, card renderer, audio, picker, settings
bin/anki_backend.py        stdio JSON-RPC bridge entry point
bin/anki_lib/              service, generic CSS cascade, HTML renderer, helpers
tests/test_backend.py      unit + fake AnkiConnect integration tests
assets/                    README screenshots
docs/STYLING.md            styling pipeline, limitations, extending
docs/REFERENCE.md          settings, sync, troubleshooting, security
```

## How the pieces connect

```
QML surfaces (bar panel + fullscreen overlay)
  └─ stdio JSON-RPC ─ Python bridge (stdlib only) ─ HTTP ─ AnkiConnect ─ Anki ─ AnkiWeb
```

- `lib/AnkiSession.qml` owns the bridge RPC, polling, reveal/answer state and
  settings calls.
- `lib/AnkiAudio.qml` + `lib/CardAudio.qml` handle manual audio playback.
- `bin/anki_lib/service.py` implements the AnkiConnect client, queue/session
  logic, settings, sync, media cache and surface handoff.
- `bin/anki_lib/generic_style.py` + `bin/anki_lib/render.py` style and render
  cards; see [STYLING.md](STYLING.md) for details and extension notes.

## Releasing

Update `manifest.json` `version` and `CHANGELOG.md`, run the tests and
`omarchy plugin validate .`, commit, then tag/push and update the GitHub
release.
