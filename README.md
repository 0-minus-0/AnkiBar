<p align="center">
  <img src="preview.png" alt="AnkiBar showing a styled flashcard in the overlay" width="820">
</p>

<h1 align="center">AnkiBar</h1>

<p align="center">
  Review your <strong>real Anki decks</strong> from the Omarchy bar or fullscreen overlay —
  real scheduling, AnkiWeb sync and your cards' own styling, over AnkiConnect.
</p>

AnkiBar is a native Omarchy front end for Anki. Your collection stays in Anki:
cards, due counts, the scheduler (SM-2 / FSRS), undo and sync all happen inside
Anki, reached through [AnkiConnect](https://foosoft.net/projects/anki-connect/).

## Features

- **Real Anki** — `answerCards` writes to your collection with Anki's own
  scheduling and daily limits; `u` is Anki's undo; `y` is Anki's AnkiWeb sync.
- **Two surfaces** — bar glyph or `Super + Alt + A` opens the compact bar
  panel; `f` swaps to the fullscreen overlay and back, keeping the card and
  answer.
- **Your card styling** — each note type renders from its own Anki CSS:
  colours, accent bars, labels, dark palette, images and audio buttons.
- **Deck picker, settings, sync** — choose decks with due counts, adjust the
  endpoint/API key in-plugin, manual or automatic AnkiWeb sync.
- **Long cards scroll** with `↑`/`↓`, `PgUp`/`PgDn`, `Home`/`End`, `j`/`k`.

| Fullscreen overlay | Bar panel |
| --- | --- |
| ![Overlay showing a question card](assets/overlay-question.png) | ![Bar panel with a question card](assets/panel.png) |
| ![Overlay showing a styled answer card](assets/overlay-answer.png) | ![Bar panel with a revealed answer](assets/panel-answer.png) |

## Requirements

- Omarchy 4.5+ with shell plugins
- Python 3 (stdlib only — nothing to install)
- Anki Desktop running with [AnkiConnect](https://ankiweb.net/shared/info/2055492159):
  **Tools → Add-ons → Get Add-ons** → `2055492159`, then restart Anki
- Network access to AnkiConnect's port (default `8765`)

## Install

```bash
omarchy plugin add https://github.com/0-minus-0/AnkiBar.git --enable
```

Manual install: copy this repository checkout into
`~/.config/omarchy/plugins/0m0.ankibar/`, then run:

```bash
omarchy plugin validate ~/.config/omarchy/plugins/0m0.ankibar
omarchy plugin enable 0m0.ankibar --section right
omarchy restart shell
```

The plugin folder must be named `0m0.ankibar`. Bind the compact panel in
`~/.config/hypr/bindings.lua`:

```lua
o.bind("SUPER + ALT + A", "AnkiBar", "omarchy-shell 0m0.ankibar toggle")
```

Click the bar glyph or press `Super + Alt + A` to open the bar panel; press `f`
inside it for the fullscreen overlay (or run
`omarchy-shell shell toggle 0m0.ankibar` directly to open the overlay).
**Anki in Docker or another machine?**
Install AnkiConnect there, expose port `8765`, and set the endpoint to
`http://127.0.0.1:8765` (same PC) or `http://<anki-host>:8765` (remote). For a
containerized Anki desktop see
[mlcivilengineer/anki-desktop-docker](https://github.com/mlcivilengineer/anki-desktop-docker).

## Quick start

1. Start Anki with AnkiConnect installed.
2. Open AnkiBar (bar glyph or `Super + Alt + A`).
3. Press `s`, set the AnkiConnect URL, **Test connection**, **Save**.

## Keys

| Key | Action |
| --- | --- |
| `↓` / `↑`, `j` / `k` | Scroll the card |
| `PgDn` / `PgUp`, `Home` / `End` | Page / jump in the card |
| `space` / `enter` | Reveal, then grade **Good** |
| `1` `2` `3` `4` | Again / Hard / Good / Easy |
| `u` | Undo through Anki |
| `d` | Deck picker |
| `y` | Sync with AnkiWeb now |
| `r` | Reload from Anki |
| `p` | Replay the face's audio |
| `f` | Swap panel ↔ overlay |
| `s` | Settings |
| `esc` | Close settings/picker, then the surface |

Audio never auto-plays: click a section's speaker button or press `p`.

## Remove

```bash
omarchy plugin disable 0m0.ankibar
omarchy plugin remove 0m0.ankibar
```

For manual installs, delete `~/.config/omarchy/plugins/0m0.ankibar/` and the
keybinding. Your Anki collection is never touched.

## More documentation

- **[docs/REFERENCE.md](docs/REFERENCE.md)** — all settings, sync/polling
  behaviour, troubleshooting, security, removal details, current limitations.
- **[docs/STYLING.md](docs/STYLING.md)** — how Anki CSS is rendered, what is
  supported/ignored, extending the renderer.
- **[docs/DEVELOPMENT.md](docs/DEVELOPMENT.md)** — tests, validation, project
  layout.

## License

[MIT](LICENSE) © 0-minus-0. Anki and AnkiConnect are separate projects by their
respective authors.
