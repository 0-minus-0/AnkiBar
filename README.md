<h1 align="center">Ankibar</h1>

<p align="center">
  Review your <strong>real Anki decks</strong> from the Omarchy bar or a fullscreen overlay —
  Anki scheduling, AnkiWeb sync and your cards' own styling, over AnkiConnect.
</p>

Ankibar is not another flashcard app. Your collection stays in Anki: cards, due
counts, the scheduler (SM-2 / FSRS), undo and sync all happen inside Anki,
reached through [AnkiConnect](https://foosoft.net/projects/anki-connect/).
Ankibar is just a fast, native Omarchy front end for it.

```
QML surfaces (bar panel + fullscreen overlay)
  └─ stdio JSON-RPC ─ Python bridge (stdlib only) ─ HTTP ─ AnkiConnect ─ Anki ─ AnkiWeb
```

## Why Ankibar

- **Your real Anki, not a copy.** Reviews call Anki's `answerCards`, so every
  rating uses your decks, note types, learning steps, leech settings and daily
  limits. `u` calls Anki's own undo. `y` calls Anki's own AnkiWeb sync.
- **Your cards look like your cards.** Every note type is styled from its own
  Anki CSS — colours, accent bars, labels, dark palette, images and audio — not
  plain-text extraction. See [Styling](#styling).
- **Two surfaces, one session.** A compact bar popup for clearing a few cards
  and a fullscreen overlay (`Super + Ctrl + J`) for sitting down with a deck.
  Press `f` to swap between them without losing the card or answer state.
- **Works with Anki anywhere.** Local Anki, a remote machine on your LAN, or
  Anki in Docker — just point the endpoint at port `8765`. Optional API key.
- **Real deck switching and controls.** Deck picker with due counts, undo,
  manual and automatic AnkiWeb sync, adjustable polling, in-plugin settings
  with a connection test.
- **Long cards stay readable.** Keyboard scrolling (`↑`/`↓`, `PgUp`/`PgDn`,
  `Home`/`End`, `j`/`k`), a scrollbar and a bottom fade.

Compared with other Omarchy flashcard plugins: [omanki](https://github.com/yamz8/omanki)
keeps its own local deck instead of using Anki's scheduler, and
[Anki Review](https://github.com/eludif/omarchy-anki-review) is a local-only bar
popup with plain-text cards. Ankibar talks to real Anki, supports remote/Docker
AnkiConnect, and renders styled cards with images and audio in both surfaces.

## Requirements

- **Omarchy** 4.5+ with its Quickshell bar (shell plugins supported).
- **Python 3** — stdlib only; nothing to install, no pip packages, no server.
- **Anki Desktop** running with
  [AnkiConnect](https://ankiweb.net/shared/info/2055492159) installed.
  In Anki: **Tools → Add-ons → Get Add-ons**, enter `2055492159`, restart Anki.
- Network access from Omarchy to AnkiConnect's port (default `8765`).
- For sync: the Anki profile behind AnkiConnect logged into AnkiWeb.

## Install

Clone straight into the plugin folder with Omarchy's plugin manager:

```bash
omarchy plugin add https://github.com/0-minus-0/ankibar.git --enable
```

Or install a local checkout manually:

```bash
git clone https://github.com/0-minus-0/ankibar.git ~/.config/omarchy/plugins/0m.ankibar
omarchy plugin validate ~/.config/omarchy/plugins/0m.ankibar
omarchy plugin enable 0m.ankibar --section right
omarchy restart shell        # needed once after adding a new plugin folder
```

The plugin folder must be named `0m.ankibar` (matching the manifest id).

Bind the fullscreen overlay in `~/.config/hypr/bindings.lua`:

```lua
o.bind("SUPER + CTRL + J", "Ankibar", "omarchy-shell shell toggle 0m.ankibar")
```

Click the flashcard glyph + due count in the bar to open the compact panel.
Run `omarchy-shell shell toggle 0m.ankibar` to toggle the overlay from a
terminal or another keybinding.

## Quick start

1. Make sure Anki is running with AnkiConnect installed.
2. Open Ankibar (bar glyph or `Super + Ctrl + J`).
3. Press `s` (or click the gear) and set **AnkiConnect URL** —
   `http://127.0.0.1:8765` for Anki on this PC, or your Anki host's address.
   Press **Test connection**, then **Save**.

### Anki in Docker or another machine?

Install AnkiConnect in that Anki instance, expose its port (`8765`), and point
Ankibar's endpoint at it: `http://127.0.0.1:8765` if the container runs on this
PC, or `http://<anki-host>:8765` for a remote host. For a containerized Anki
desktop, see
[mlcivilengineer/anki-desktop-docker](https://github.com/mlcivilengineer/anki-desktop-docker).

## Keys (both surfaces)

| Key | Action |
| --- | --- |
| `↓` / `↑` (or `j` / `k`) | Scroll the card down / up one step |
| `PgDn` / `PgUp` | Scroll the card one page |
| `Home` / `End` | Jump to the top / bottom of the card |
| `space` / `enter` | Reveal the answer, then grade **Good** |
| `1` `2` `3` `4` | Again / Hard / Good / Easy (labels show Anki's real next intervals) |
| `u` | Undo the last answer through Anki |
| `d` | Deck picker: `↑`/`↓` (or `j`/`k`) choose, `enter` switch, `esc` back |
| `y` | Sync with AnkiWeb now |
| `r` | Reload settings, counts and queue from Anki |
| `p` | Replay the current face's audio (if any) |
| `f` | Swap between the bar panel and the fullscreen overlay |
| `s` | Open settings (endpoint, API key, test connection) |
| `esc` | Close settings/picker, then the surface |

Scrolling resets to the top whenever the card changes or is revealed. While
the deck picker is open, arrows and `j`/`k` move its highlight instead. Click
the **Show answer** button, a grade button, a section's round speaker button,
or use the mouse wheel/drag if you prefer the mouse.

Audio is manual: opening or revealing a card does not auto-play; click the
speaker button next to a section or press `p` to replay the whole face. Audio
fields (`[sound:...]`, delivered by Anki as `[anki:play:q|a:n]` placeholders) are
mapped back to the note's template fields and attached to the styled box that
contains them.

## Settings

Open settings inside the plugin with `s` or the gear icon. Ankibar draws its
own settings view with **Test connection** and fresh-install help. Values are
stored on the plugin's bar entry in `~/.config/omarchy/shell.json`; the bridge
reads them fresh on every call.

| Setting | Default | Meaning |
| --- | --- | --- |
| `endpoint` | `http://127.0.0.1:8765` | AnkiConnect URL (local Anki, or a remote/Docker host such as `http://<anki-host>:8765`) |
| `apiKey` | empty | AnkiConnect `apiKey`, if configured (sent as `key`) |
| `deck` | empty | Default deck when none was picked yet; blank picks the deck with the most due cards; `__all__` = all decks |
| `showCount` | `true` | Show the waiting count beside the bar glyph |
| `autoSync` | `true` | Debounced auto-sync after answers + sync on close; manual `y` always works |
| `syncOnClose` | `true` | With auto-sync on, also sync as soon as a surface closes |
| `syncIdleSeconds` | `60` | Delay after the last answer before auto-sync runs |
| `activePollSeconds` | `30` | How often an open surface rechecks Anki |
| `idlePollSeconds` | `60` | How often the closed bar widget refreshes its badge |

`omarchy restart shell` is the reliable way to reload QML changes in the
loaded overlay.

## Sync and connection behaviour

`answerCards` writes straight into Anki's collection, so progress is saved the
moment you grade — sync only propagates it to AnkiWeb (and pulls remote changes).
`y` calls AnkiConnect's `sync` action:

- works when the Anki profile behind AnkiConnect is logged into AnkiWeb;
- errors are shown as notices (`sync: auth not configured`, full-sync/conflict
  states, network failures) and the header shows *Sync failed*; resolve a
  conflict once in Anki itself;
- automatic sync runs `syncIdleSeconds` after the last answer and again when
  the overlay/panel closes (if `autoSync` and `syncOnClose` are on and you
  answered something).

How often Ankibar talks to Anki:

- **Closed bar widget**: one `getDeckStats` poll per `idlePollSeconds` (60s).
- **On open**: full queue rebuild (`open_session`).
- **While open**: recheck every `activePollSeconds` (30s) for learning cards
  that came due or changes made in Anki elsewhere; the current card stays put
  if it is still due.
- **After each answer**: answer + fresh counts + next card, immediately.
- **Unreachable Anki**: the badge dims, the surface shows *Cannot reach Anki*
  with the reason; `r` retries.

## Styling

Anki stores styling in the **note type** (its *Styling* box), not in the deck,
and a deck can mix note types. Ankibar receives that CSS with every card from
AnkiConnect and renders it through one generic CSS pipeline — no per-deck
configuration and no hand-written adapters:

- element/class/id selectors, combinators, specificity, inheritance, scoped
  CSS variables, inline `style=` and Anki's `.nightMode` rules;
- boxes with background, accent/uniform borders, radius and padding, label
  chips, text styles, inline bold/italic/colour, local images and audio
  buttons;
- plain notes with only the stock Basic/Cloze CSS fall back to a neutral
  Omarchy light/dark look;
- scripts, iframes, remote images/fonts and other remote content are stripped.

Editing the note type's Styling in Anki immediately changes the next rendered
card. Complex grid/flex layouts, pseudo-elements, shadows, gradients, custom
web fonts and animations are approximated or ignored, so heavy custom templates
stay readable without matching Anki's web view pixel for pixel.

See **[docs/STYLING.md](docs/STYLING.md)** for the full cascade details,
limitations and how to extend the renderer.

## Not included yet

- Natural-voice TTS bridges (`{{tts ...}}` placeholders are still hidden);
  recorded `[sound:]` fields are mapped and playable.
- Full Anki HTML/CSS fidelity (flex/grid layout, pseudo-elements, exact
  shadows/gradients, custom web fonts, animations).
- Add-card / browse / stats views, image-occlusion interactive rendering.
- Translations (English strings are inline).

## Troubleshooting

- **“Cannot reach Anki”** — is Anki running? Is AnkiConnect installed and
  enabled in that profile? Can this machine reach port `8765`? For remote or
  Docker Anki, make sure AnkiConnect binds to `0.0.0.0` and the port is
  published/reachable.
- **AnkiConnect asks for a key** — enter the same `apiKey` in Ankibar's
  settings.
- **Sync fails** — log the Anki profile into AnkiWeb, or resolve a full-sync
  conflict in Anki Desktop first. Reviews themselves are already saved locally.
- **Wrong deck** — press `d` to pick another deck, or clear `deck` in settings
  so Ankibar chooses the deck with the most due cards.
- **Settings saved but values look old** — run `omarchy restart shell` after
  changing QML, or press `r` to reload from Anki.

## Security and privacy

- Bridge: `bin/anki_backend.py` + `bin/anki_lib/` — stdlib only, no server,
  no telemetry, no network calls except to the configured AnkiConnect URL.
- Per-card media cache: `~/.cache/omarchy-anki/media/` (0600 files, 0700 dir);
  media names are restricted to plain filenames, fetched via
  `retrieveMediaFile`.
- Last chosen deck: `~/.local/state/omarchy/anki/state.json`.
- Card HTML is sanitised by `anki_lib/render.py` into a whitelist of tags and
  shown as Qt rich text; images are local cached files; raw card text is never
  handed to `Text.AutoText` or interpolated into a shell.
- `anki_lib/generic_style.py` parses a bounded subset of the note's CSS
  (selectors, variables, inline styles, `.nightMode`) for boxes, text, borders,
  padding and light/dark palettes; `anki_lib/style.py` holds shared colour and
  length helpers. Neither executes scripts or loads remote stylesheets/fonts.
- Every AnkiConnect call sends `{"action", "version": 6, "params": {...}}`.
- Ankibar runs as an Omarchy shell plugin with your user's permissions. If
  AnkiConnect is exposed beyond `localhost`, protect port `8765` with a
  firewall and/or an AnkiConnect API key.

## Remove

```bash
omarchy plugin disable 0m.ankibar    # hide the widget and overlay
omarchy plugin remove 0m.ankibar     # if installed with `omarchy plugin add`
```

If you copied the folder manually, delete
`~/.config/omarchy/plugins/0m.ankibar/` and remove the keybinding from
`~/.config/hypr/bindings.lua`. Optional leftovers you can delete:
`~/.cache/omarchy-anki/` (cached card media) and
`~/.local/state/omarchy/anki/` (last deck and handoff state). Your Anki
collection is never touched by removal.

## Development and tests

```bash
cd ~/.config/omarchy/plugins/0m.ankibar
python3 -m unittest discover -s tests -v
omarchy plugin validate .
```

The suite runs the real `Service` against a fake AnkiConnect HTTP server and
covers sanitising, the generic CSS cascade (selectors, specificity, CSS
variables, `.nightMode`, inline styles, hidden elements, malformed CSS),
KOReader-style coloured boxes/label chips/target-word weight/audio placeholders,
Canadian Citizenship-style boxes/labels/images, plain Basic fallback, adaptive
text on dark surfaces, queue building, new-card limits, answering, undo, deck
persistence, media validation, surface handoff, test connection, saving
settings, sync success/failure and offline reporting. `omarchy agent look
plugin` renders the bar widget offscreen.

## Project layout

```
manifest.json              plugin metadata (id: 0m.ankibar)
Panel.qml                  bar widget + compact popup panel
Overlay.qml                fullscreen review overlay
GradeButtons.qml           shared rating buttons
lib/                       QML bridge, card renderer, audio, picker, settings
bin/anki_backend.py        stdio JSON-RPC bridge entry point
bin/anki_lib/              service, generic CSS cascade, HTML renderer, helpers
tests/test_backend.py      unit + fake AnkiConnect integration tests
docs/STYLING.md            styling pipeline, limitations, extending
```

## License

[MIT](LICENSE) © 0-minus-0. Anki and AnkiConnect are separate projects by
their respective authors; Ankibar only talks to them over AnkiConnect.
