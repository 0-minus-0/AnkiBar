# Styling: how AnkiBar renders cards

Anki stores styling in the **note type** (its *Styling* box), not in the deck,
and a deck can mix note types. AnkiBar receives that CSS with every card from
AnkiConnect and renders it through one generic CSS pipeline — no per-deck
configuration and no hand-written per-note-type adapters.

## Pipeline

1. **CSS cascade and extraction — `bin/anki_lib/generic_style.py`.**
   Parses the note CSS: element/class/id selectors, descendant/child/sibling
   combinators, specificity, inheritance, scoped custom properties, inline
   `style=` attributes and Anki's `.nightMode` rules. Shared colour and length
   helpers live in `bin/anki_lib/style.py`.
2. **Block building — `bin/anki_lib/render.py`.**
   Computes light and dark styles for every HTML element and emits native
   blocks: boxes (`type: "section"`), label chips, text blocks, images and
   audio attachments. It also detects label chips inside transparent header
   wrappers, handles inline bold/italic/colour, and maps Anki's
   `[anki:play:q|a:n]` audio placeholders back to the note's template fields.
3. **Drawing — `lib/CardSection.qml` and `lib/CardFace.qml`.**
   `CardSection.qml` draws styled boxes (accent bar, uniform border, radius,
   padding, label chip, speaker buttons, text/image blocks, adaptive colour).
   `CardFace.qml` dispatches between boxes and flat text/image blocks and
   switches light/dark values.

Editing the note type's Styling in Anki immediately changes the next rendered
card — no plugin code or settings are tied to a deck.

## What is supported

- Element, class and id selectors; descendant, child and sibling combinators;
  `:first-child`; selector lists; specificity and inheritance.
- CSS custom properties scoped on `.card`, `:root`, `.nightMode` and elements.
- Inline `style=` attributes.
- `.nightMode` rules, with separate light and dark values computed per element.
- Backgrounds, left/uniform borders (rendered as accent bars), radius,
  padding, text size/weight/italic/colour/alignment/letter-spacing/uppercase.
- Label chips inside transparent header wrappers (for example a label next to
  an audio speaker button).
- Inline bold, italic and colour; colour/weight changes relative to the parent
  (so a heavier child inside a lighter block becomes bold in Qt rich text).
- Local images (fetched through AnkiConnect and cached under
  `~/.cache/omarchy-anki/media/`).
- Recorded audio fields (`[sound:...]` / `[anki:play:q|a:n]`) attached to the
  styled box that contains the placeholder.
- `display: none` and hidden elements.
- Plain notes with only the stock Basic/Cloze `.card` rule fall back to a
  neutral Omarchy light/dark look.
- Light-only CSS text placed directly on a dark Omarchy surface adapts to the
  theme foreground so it stays readable.

## Examples

**KOReader English** — its own CSS defines the palette variables, `.ko-block`
boxes, accent bars, `.ko-label` chips inside `.ko-block-head` (next to the
audio button), `.ko-sentence b` target-word colour/weight, image borders and
`.nightMode` overrides. It goes through the same generic cascade as every other
note type.

**Canadian Citizenship** — its `.cc-*` and `.question-*` classes use the same
cascade: `.question-number` / `.cc-label` become label chips,
`.question-text`, `.answer-option` and `.cc-answer-block` become tinted boxes,
`.cc-back .answer-option { display: none }` hides options on the answer side,
and `.nightMode .card` switches the variables to the dark palette.

**Plain Basic/Cloze** — stylesheets that only contain the stock `.card` rule
are treated as plain and use the neutral Omarchy light/dark theme instead of
Anki's hard-coded black-on-white.

## What is approximated or ignored

- Complex grid/flex positioning (other than label/audio rows built into a box).
- Pseudo-elements (`::before`, `::after`), `:hover`, attribute selectors and
  other interactive/advanced selectors.
- Shadows, gradients, transitions, animations, transforms and custom web fonts.
- JavaScript, iframes, remote images and remote stylesheets — blocked for
  safety.
- Native TTS placeholders (`{{tts ...}}`) are hidden; recorded audio works.

Heavy layouts remain readable even when they are not pixel-identical to Anki's
web view.

## Extending the renderer

There is no per-deck style editor in settings. Most personal styles work by
using Anki's own CSS; if a note type uses something the native boxes cannot
express, the generic renderer can be extended in code:

- CSS cascade / extraction: `bin/anki_lib/generic_style.py` (selectors,
  variables, text/box/image tokens); shared helpers in `bin/anki_lib/style.py`.
- Block building: `bin/anki_lib/render.py` (`_GenericRenderer` and
  `_GenericCollector`, chip detection, inline formatting, audio attachment).
- Drawing: `lib/CardSection.qml` for styled boxes and `lib/CardFace.qml` for
  plain text/image blocks.
- Add a fixture test in `tests/test_backend.py`.

For unusual note types, rely on the generic renderer or contribute a renderer
extension for the specific CSS feature that is missing.
