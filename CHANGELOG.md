# Changelog

## 1.0.0 — 2026-12-31

First public release as **Ankibar** (`0m.ankibar`).

- Review your real Anki collection over AnkiConnect from the Omarchy bar panel
  and a fullscreen overlay (`Super + Ctrl + J`), with Anki's own scheduling.
- Real due counts, deck picker, undo, AnkiWeb sync (manual and automatic) and
  in-plugin connection settings with a test button.
- One generic CSS renderer for every styled note type: reads the note type's
  own CSS (selectors, variables, `.nightMode`), label chips, boxes, images and
  audio buttons; plain Basic/Cloze falls back to a neutral theme look.
- Keyboard scrolling (`↑`/`↓`, `PgUp`/`PgDn`, `Home`/`End`, `j`/`k`) with
  scrollbar and bottom fade.
- Manual audio playback: per-section speaker buttons and `p` to replay the
  face; no auto-play on open or reveal.
- Surface handoff with `f` preserves the current card and revealed state.
- Works with local Anki, remote AnkiConnect hosts, Dockerized Anki and an
  optional AnkiConnect API key.
