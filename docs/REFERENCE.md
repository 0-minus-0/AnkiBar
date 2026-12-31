# Ankibar reference

Detailed settings, behaviour, troubleshooting and security notes. For install
and everyday keys see the [README](../README.md).

## Settings

Open settings inside the plugin with `s` or the gear icon. Values are stored on
the plugin's bar entry in `~/.config/omarchy/shell.json`; the bridge reads them
fresh on every call. `omarchy restart shell` reloads QML changes.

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

Example bar entry:

```json
{
  "id": "0m0.ankibar",
  "endpoint": "http://<anki-host>:8765",
  "apiKey": "",
  "deck": "",
  "showCount": true,
  "autoSync": true,
  "syncOnClose": true,
  "syncIdleSeconds": 60,
  "activePollSeconds": 30,
  "idlePollSeconds": 60
}
```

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

## Anki in Docker or another machine

Install AnkiConnect in that Anki instance, expose its port (`8765`), and point
Ankibar's endpoint at it: `http://127.0.0.1:8765` if the container runs on this
PC, or `http://<anki-host>:8765` for a remote host. For a containerized Anki
desktop, see
[mlcivilengineer/anki-desktop-docker](https://github.com/mlcivilengineer/anki-desktop-docker).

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

## Not included yet

- Natural-voice TTS bridges (`{{tts ...}}` placeholders are still hidden);
  recorded `[sound:]` fields are mapped and playable.
- Full Anki HTML/CSS fidelity (flex/grid layout, pseudo-elements, exact
  shadows/gradients, custom web fonts, animations).
- Add-card / browse / stats views, image-occlusion interactive rendering.
- Translations (English strings are inline).

## Security and privacy

- Bridge: `bin/anki_backend.py` + `bin/anki_lib/` — stdlib only, no server,
  no telemetry, no network calls except to the configured AnkiConnect URL.
- Per-card media cache: `~/.cache/omarchy-anki/media/` (0600 files, 0700 dir);
  media names are restricted to plain filenames, fetched via
  `retrieveMediaFile`.
- Last chosen deck and surface handoff: `~/.local/state/omarchy/anki/`.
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

## Removal details

```bash
omarchy plugin disable 0m0.ankibar    # hide the widget and overlay
omarchy plugin remove 0m0.ankibar     # if installed with `omarchy plugin add`
```

If you copied the folder manually, delete
`~/.config/omarchy/plugins/0m0.ankibar/` and remove the keybinding from
`~/.config/hypr/bindings.lua`. Optional leftovers you can delete:
`~/.cache/omarchy-anki/` (cached card media) and
`~/.local/state/omarchy/anki/` (last deck and handoff state). Your Anki
collection is never touched by removal.
