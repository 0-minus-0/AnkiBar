# Changelog

## 1.0.4 — 2026-12-31

- Visible name is now **AnkiBar** everywhere (manifest, panel and overlay
  headers, bar tooltip, docs); plugin id stays `0m0.ankibar`.
- Compact bar panel now matches AnkiVocab's panel size (440 wide, 520 review /
  600 deck picker & settings, capped at 650), with the footer pinned at the
  bottom and the card face using the available height.
- Screenshots and preview refreshed; GitHub repo renamed to `AnkiBar`.

## 1.0.3 — 2026-12-31

- `Super + Alt + A` now opens the compact bar panel (same as clicking the bar
  glyph); press `f` for the fullscreen overlay. The overlay is still available
  directly with `omarchy-shell shell toggle 0m0.ankibar`.
- README install/hotkey instructions updated.

## 1.0.2 — 2026-12-31

- README manual-install instructions no longer show a cloning command,
  clearing the marketplace security baseline's `remote-build` false positive.

## 1.0.1 — 2026-12-31

- Plugin id changed to `0m0.ankibar` (folder, manifest, settings entry and
  toggle command).
- Overlay hotkey changed to `Super + Alt + A`.
- README slimmed; details moved to `docs/REFERENCE.md`,
  `docs/DEVELOPMENT.md` and `docs/STYLING.md`.
- Screenshots refreshed without the deck picker.

## 1.0.0 — 2026-12-31

First public release as **AnkiBar** (`0m0.ankibar`).

- Review your real Anki collection over AnkiConnect from the Omarchy bar panel
  and a fullscreen overlay (`Super + Alt + A`), with Anki's own scheduling.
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
