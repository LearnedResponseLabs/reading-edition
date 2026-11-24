# Synthetic narrated edition

All content is synthetic. The narrations play in the engine's own player (`reading_edition/narrated/`), with silent
beats: each caption shows for its `seconds`, with no audio, voice service or model calls. The figure is a small page of
its own that answers the player's figure messages. This folder is what an author of a narrated edition writes; the
player comes from the engine.

From the repository root, after installing the package:

```sh
export READING_EDITION_PATH="$PWD/examples"
editions rebuild narrated
editions serve narrated
```

Open `INT1`: the narration sits under the check box, the comparison rows are on the left, and the figure is on the
right. Select a reading basis in **How I read it** before starting playback (see the
[known first-save limitation](../../docs/VALIDATION.md#existing-limits)). Turn on **Wait for my check**, then
**Compare**: playback holds before the second row until the first row's Lean block is ticked. The page's **Go on
anyway** also releases it. **Math** does not wait for Lean checks. Open `S01`, then **Narrated ▶**, to use the panel.
Each item's own page (`narrated/narration/S01/index.html` in the built page) also plays when served over HTTP.

## What is here

| Path | What it is |
|---|---|
| `narration/items.json` | The narrated items: each one's page, its label and length, and for a row-by-row item its row order |
| `narration/S01/data.js`, `INT1/data.js` | Each item's narration: tracks of beats, the statements, the figure's state and sliders (`window.NARRATION = {...};`) |
| `narration/S01/index.html`, `INT1/index.html` | The engine's page shell, filled in by `reading_edition.build.narrated_page("../player/", title, sitting)` |
| `narration/figure/index.html` | The figure: `groups` rows of `each` objects, driven by the player and lit by name |

`edition.yaml` copies `narration/` and places the engine's player at `narration/player/` (`narrated.player.at`), where
the pages look for it; nothing of the player is kept here. [The narration doc](../../docs/NARRATED.md) describes the
page data, the beats and the figure's messages.

S01's narration states the numbers it expects of the figure at three beats (`expect`), which the player checks each
time it shows them. INT1's beats name their rows, so the edition highlights each row as its beats play.

## Checks

After `editions rebuild narrated`:

```sh
python3 tools/check_drives.py examples/narrated/out/page/narrated            # every beat's drive, light and expect
python3 tools/check_drives.py examples/narrated/out/page/narrated --control  # each lit beat must miss
```

`tools/check_narrated.py URL` checks the row hold and the panel's messages on a page served by `editions serve`.
`tests/test_narrated_example.py` runs both on a copy of this folder, with controls: a light no figure has, a number the
figure does not show, and a player that does not hold must each fail.

For an edition with every narration in the panel, remove `narrated.inline` from a copy of `edition.yaml` and rebuild.

Preview the static public export (which omits narration):

```sh
editions export narrated --reviewer preview --out /tmp/narrated-public --public examples/narrated/public.yaml --paper-pdf examples/narrated/paper/main.pdf
cp examples/narrated/paper/main.pdf /tmp/narrated-public/paper.pdf
```

The bundled `preview-ledger.json` has no marks. This export is a preview: the example has no completed review ledger or
publication certification. A public export that carries narrations names a public folder of them (`export.narrated`,
in [the narration doc](../../docs/NARRATED.md)).

The synthetic paper PDF was built from `paper/main.tex` with `pdflatex`; it is included so the example needs no TeX
installation.
