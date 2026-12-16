# Narrated pages

The engine hosts narrated comparisons, and ships a narration player (`reading_edition/narrated/`): the script, its
two stylesheets, the shell of an item's own page, and KaTeX. A producer writes each item's page data (`data.js`), a
live figure page that answers the player's messages, and, if it wants sound, the audio; `narrated.player` places the
player where the pages look for it (*The engine's player*, below). It does not ship a page generator, voices or a
figure pipeline. A page can also use any other implementation that meets the interfaces below.

The [synthetic example](../examples/narrated/README.md) uses the engine's player, with silent beats and a small
figure. It needs neither audio nor a model service.

This contract was read from `load_narrated()` in [build.py](../reading_edition/build.py), the `NR` and `NI` closures
in [template.html](../reading_edition/template.html), and the player, [player.js](../reading_edition/narrated/player.js)
(`mount`, `tellHost`, `playTrack`, `rowHold`, `countdown`, `destroy`, and `inline`).

## Configuration and item index

Paths below are relative to the edition's `root`, not necessarily to `edition.yaml`:

```yaml
narrated:
  title: Narrated comparison
  intro: A reading aid for the comparisons below.
  copy: [narration]
  items_file: narration/items.json
  player:
    at: narration/player     # the engine's player, written into the copy here
  inline:
    items: [INT1]            # the player defaults to the one placed at narration/player
```

`items_file` is JSON with an `items` object keyed by engine item ID:

```json
{
  "items": {
    "S01": {"page": "narration/S01/index.html", "label": "The defining equation", "seconds": 11},
    "INT1": {
      "page": "narration/INT1/index.html",
      "label": "Two and three groups",
      "seconds": 8,
      "rows": ["Toy.twice", "Toy.thrice"]
    }
  }
}
```

`page` is required and must be a file inside a copied directory. `label` defaults to the item ID. `seconds` is an
optional displayed duration; `base` is an optional display label for the item this one varies. Neither controls
playback. An optional `narrated.items` mapping overlays index entries by ID, replacing the whole entry for that ID.
Out-of-scope items are ignored; unknown in-scope items fail the build. `rows`, when present, must be a nonempty list
of nonempty declaration-name strings. This list orders engine comparison rows, not individual audio files or beats.

Leave `inline` out for panel-only narration. With `inline`, omitting its `items` list selects all eligible narrated
items (`inline: true` selects them all, with the placed player). `inline.player` names another player inside the
copied folders; with `player.at`, it defaults to the engine's. `NI.has()` restricts inline rendering to statement, interface, hypothesis and proof-claim items; other item types retain
the panel. An explicitly selected item must have a narrated page.

## Panel page and message protocol

`NR.load()` loads the copied page in an iframe using `?embed=1`, optionally followed by `&play=<track>`.
An embedded page should remove its standalone navigation and unnecessary surrounding layout. Support these query
parameters:

| Parameter | Meaning |
|---|---|
| `embed=1` | Embedded presentation inside the edition |
| `play=<track>` | Start that named track, for example `compare`, `math` or `lean` |
| `play=all` | Play all tracks in the player's chosen order |

Without `play`, display a useful initial frame and await user action. The sitting page requests `all` or `compare`.
The reference `playTrack()` treats an unrecognized track as all tracks; producers can support the same fallback.

The page posts playback state to its parent only in embed mode, using the same origin as the target:

```js
parent.postMessage({kind: "nr-state", item: "S01", playing: false, ended: true, track: "compare"}, location.origin);
```

Send `ended: true` when the requested track or full queue ends, not whenever a beat ends. `NR` accepts a message
only if its source is the current iframe, its origin equals the edition's origin, its kind is `nr-state`, and the
ending item matches the loaded item. With **Go on** selected, it advances in sitting order and passes the track to
the next page. **Wait for my check** can hold the advance at the item boundary.

A hosting edition can also send these commands, supported by the reference player's message listener:

```js
frame.contentWindow.postMessage({kind: "nr-cmd", play: "compare"}, location.origin);
frame.contentWindow.postMessage({kind: "nr-cmd", pause: true}, location.origin);
```

Accept commands only while embedded, from `parent`, with `event.origin === location.origin` and
`event.data.kind === "nr-cmd"`. Never use a wildcard target origin. The current engine's `NR` selects playback
through iframe URLs; it does not currently send `nr-cmd`. The command protocol is the player's supported host
interface. Use HTTP on the same origin; opening local files does not provide this origin relationship.

## Inline player

The copied script defines `window.NarratedPlayer.inline(host, options)`. `NI.player()` loads it lazily, and
`NI.section()` calls it as follows:

```js
const api = await NarratedPlayer.inline(host, {page, play, onState, left, public});
// api: {playTrack(track), pause(), countdown(options), destroy(), ...}
```

`page` identifies the item's copied page. `play` is a requested starting track or null. `public` is true on a
public export's page. `onState` receives the same
state object as `nr-state`, including `item`, `playing`, `ended` and `track`; use this callback instead of iframe
messages when mounted inline. Fill a shadow root on `host` to isolate the player's styles. The reference
`inline()` fetches a JSON assignment from `data.js` beside `page`, builds its shell and calls `mount()`; an alternative
can fetch any page/data format it controls. The synthetic example reads JSON embedded in the HTML instead.

Return an API (or a promise resolving to it) with:

- `playTrack(track)`: select and start a track, or all tracks.
- `pause()`: pause playback and cancel pending automatic transitions.
- `destroy()`: stop playback, timers, observers and event handlers owned by the mount. `NI.leave()` calls it on
  navigation; a late mount result is also destroyed if the reader has moved away.
- `countdown({label, seconds, pause})`: optional, but supported by the reference player. Return a promise resolving
  true to advance, false to stay. Provide **Go now** and **Stay here** controls. `NI.heard()` requests a two-second
  pause followed by five seconds before the next item, unless an outstanding item check must hold immediately.

Other reference API members such as `show`, `drive`, `paint`, `wiggle`, `seekTo`, `position` and `timeline` are
player-specific. The edition does not require them.

## Row-by-row comparisons and checks

`NI.rows()` enables row-by-row mode only when the index entry has `rows`, the item has `data.pairs` comparison
rows, and their form is not `binders`. Currently these comparison rows belong to interface or hypothesis items.
Without that combination, the item keeps its ordinary inline layout. The presence of narrated beats alone is
insufficient. A producer must also make its player aware of the row data; the reference `inline()` passes the
edition's `left` only when its own page data has `rows`.

`NI.leftRows()` builds the actual comparison rows in index order and `NI.section()` passes:

```js
left = {
  root,                 // existing DOM element, slot="left"; preserve its checkboxes and links
  row(name),            // {row, written, lean} DOM elements, or null if the declaration is absent
  held(name, track)     // null, or Promise<boolean>
};
```

Slot `left.root` into the player's left column; do not replace it with an unconnected copy. Rows carry declaration
names in `data-decls`. `row(name)` locates the comparison containing the declaration. A player can add `nr-on` to
the active row, scroll it into view while the explainer stays beside it, and set `left.root.dataset.track` for the
engine's math-only or Lean-only presentation. Typeset mathematics retains source text in `data-tex`.

As a beat ends and the next beat moves to another row, call `left.held(previousRowName, currentTrack)` before
advancing. In the reference player this is `rowHold()`:

- Null means continue immediately.
- A promise means pause at the next beat. Resume only when it resolves true, provided the reader has not played,
  paused, navigated, changed tracks or destroyed the player in the meantime. False cancels that continuation.

`NI.holdRow()` checks **Wait for my check** and the row's outstanding Lean block ticks. Ticking the last owed block,
turning that option off, or choosing **Go on anyway** resolves true via `NI.freeRow()` and `NI.marked()`.
The math track does not wait for Lean ticks. An item already checked does not hold; an item with a single Lean block
uses its item-level check at the end. The player must guard asynchronous callbacks so an old hold cannot restart a
new playback or a destroyed mount. The final beat ends the item normally; the edition handles its item-level wait.

## The engine's player

**Placing it.** `narrated.player.at` names a folder (relative to `root`, inside it). The build writes the engine's
player into the copy there: `player.js`, `inline.css`, `player.css`, `page.html` and `katex/` (KaTeX's stylesheet,
fonts and licence). A file the copied folders hold at one of those names gives way to the engine's, and the files
count in the copy's digest. The build fails on an `at` with no folder, or outside `root`.

`editions player DIR` writes the same files into a folder of the producer's, so its pages also open outside an
edition; `--link` writes links to the engine's own files instead, and `--force` replaces files that are not the
engine's. A producer that keeps links there can name the same folder as `player.at`, and the copy holds the files,
not the links.

**An item's page.** `page.html` is the shell of an item's own narrated page, with `{player}` (the player folder,
relative to the page, ending in `/`), `{title}`, `{sitting}` and `{sitting_lc}` to fill. Beside it, `data.js` assigns
the page data: `window.NARRATION = {...};` (`window.PILOT` is read too). Inside an edition, `inline()` fetches the same
`data.js` beside the page and parses what follows the first `=` as JSON, so the file holds that one assignment of a
JSON object. `reading_edition.build.narrated_page(player, title, sitting)` returns the shell filled in.

**The page data.**

| Field | Meaning |
|---|---|
| `item`, `title`, `sitting` | The item's ID, its title, and a label shown beside the tracks |
| `written`, `written_tag`, `written_note` | The written statement (HTML, typeset), its tag line, and a note shown behind an ⓘ |
| `lean`, `lean_tag`, `lean_where`, `lean_note` | The Lean statement (text), its tag line (default "Lean"), where it is, and a note |
| `defs` | `{name: {file, line, text}}`: definitions a beat can show beside the Lean |
| `tracks` | `[{id, label, goal, beats}]`; `goal` is the button's title |
| `explainer`, `scene` | The figure page (relative to the page) and the scene it opens at (`#scene=`) |
| `mode`, `initial`, `sliders`, `scenes` | The figure's state (*The figure*, below) |
| `rows` | Row by row: `[{label, written, lean: [{name, where, code}]}]`, drawn on a page of its own |
| `base` | The item this one is a variant of, named in the first track's title when there is no `math` track |
| `music` | `{pieces: [{n, audio, seconds}], duck_db, credit, label}`: music under the voice, optional |
| `voice` | `{credit}`: the voice's credit, shown beside the music's when a beat has audio |

The player lays the Lean text out for the width of its pane (`leanLayout`): a declaration with a line too long for the
pane, or packed flat at one or two indents, is broken at its outermost operators and binders and indented by nesting.
Only white space changes, the character offsets below stay those of `lean` as written, and a text that fits is shown as
written.

Three track IDs have a meaning: `math` shows only the written statement, `lean` only the Lean, and `compare` both;
inside an edition, `compare` is cued first. Other IDs show both sides.

**A beat:** `say` (the caption), `seconds`, `audio` (relative to the page; optional), `written` (the keys of the
written spans to box: elements `.wseg[data-k=KEY]` or `.wk-KEY` in `written`), `lean` (`[start, end]` character
offsets in `lean`), `defs` (names in `defs`), `pairs` (box `written[i]` with `lean[i]`, one colour and number per pair), `alone`
(`{written, lean}` boxed on their own), and `drive`, `expect`, `wiggle` for the figure. Row by row, a beat names its `row` (a Lean
name in it), and its `written` and `lean` are `[text, occurrence]` spans found in that row's text.

A beat with no `audio` is a **silent beat**: its caption shows for its `seconds`. A page with no voiced beat has no
Voice option, and one with no `music` no music option.

**The figure.** The page's `explainer` is loaded in a frame, at `#scene=<scene>`. The player drives it by message,
and the figure answers to the player's window:

```js
// the player, to the figure (a beat, a sweep step, or a request for the lit box again); only a beat has steps
{kind: "cp-drive", id, scene, set, steps, light}
// the figure's answer, to e.source; error is "" or why the drive was refused; replayed is true if it took the steps
{kind: "cp-state", id, scene, state, lit: {x, y, width, height} | null, error, replayed}
// the figure, to its parent, when the reader moves one of its own controls
{kind: "cp-changed", scene}
```

`set` is the state to take, `light` the producer's own name for what to box (`null` for nothing), and `lit` that
thing's rectangle in the frame's CSS pixels. The player waits 3 seconds for an answer. On `cp-changed`, it asks
for the beat's `light` again with an empty `set`.

- **The state model.** In the general model (`mode: "sliders"`), a scene's state is a flat object: the page's
  `initial`, and each beat's `drive.set` applied over the state its track has reached (`set.initial` returns to
  `initial` first). Each beat sends that whole state, so a beat reached by skipping shows what it describes.
- **Steps.** A beat's drive also carries `steps`: the sets its track has applied to that scene since the track's start
  or its last `set.initial`, in order. Each is a beat's own `set` (without `initial`; an empty one is left out) or a
  sweep's end, `{key: to}`. A figure whose sliders move one another (one slider's rule sets another, as a position on
  a path sets its angles) replays them from `initial`, each through its rule, and answers `replayed: true`; the beat's
  own keys must then hold at their values, and the other keys are what the rule made them. A figure that ignores
  `steps` must answer with every key at the flat value sent. A sweep's or a wiggle's step, and a request for the light
  again, have no steps and apply to the figure's current state. `sliders` lists the
  scene's `[key, label, min, max, step]` (`step` a number or `"any"`), which rounds sweeps and wiggles. A beat may name
  another scene of the same figure page (`drive.scene`), whose `initial` and `sliders` are in `scenes`; it holds until
  another beat names one.
- **`mode: "sitting1"`** is one figure's own model (`n`, `k`, `t`, the turned column and its angles), kept for the
  pages written for it. A new page uses `sliders`.
- **Moving.** `drive.sweep: {key, from, to}` moves one key at the beat's start (over at most 2.4 s), boxing as it
  goes.
  `wiggle: {key, to}` moves one out and back while the voice speaks, and ends where it began.
- **Checking.** `expect` states what the beat's state must show, against `state.numbers`: `near: {name: value}`
  (with `tol`), `less: [[a, b]]` and `equal: [[a, b]]`. A miss shows in the status line.
- **Sizing.** Inside an edition, the frame's height follows the figure if the figure's visible
  `#episodes > section` holds `.cp-picture > svg`, `.cp-metrics` and `.cp-controls`; otherwise it keeps its default.

**Checking a narration.** `tools/check_drives.py FOLDER [PAGE ...]` serves a folder of narrated pages (a built
edition's `narrated/`, or a public folder) and replays every beat through the page's own player, silently: a drive the
figure refuses, a `light` that comes back empty, or an `expect` its numbers miss is a miss. `--control` asks every lit
beat for a target no figure has, and each must miss. `tools/check_narrated.py URL` checks the row hold and the panel's
messages on the synthetic example served by `editions serve`.

**Sound.** All the narrations in an edition's page share one voice element and one music element, so that a phone,
which lets a media element play only once a tap has started that element, plays every item after the first tap.
A voice the browser still refuses stops at its beat and asks for Play. The music, one piece chosen at random, follows
the narration's time line, and its volume drops by `duck_db` while the voice speaks.

**On a phone.** The caption and every control but Pause are hidden while a narration plays. "Pop out figure" pins the
figure above the caption on a narrow screen, but not on a touch screen, where the reader scrolls between the
statements and the figure.

## Copying, hashing and public export

`load_narrated()` replaces the built `narrated/` directory on each build. It visits `copy` directories in configured
order and matching files in sorted order within each directory. Relative paths under the edition's root are
preserved. Relative links between pages, scripts, figures and audio must therefore stay inside the copied tree.
Use directories below `root` and avoid overlapping copy roots.

Default includes are `*.html`, `*.js`, `*.css`, `*.json`, `*.svg`, `*.png`, `*.jpg`, `*.woff2`, `*.opus`, `*.ogg` and
`*.mp3`. Default excludes are `check_*`, `*.cjs`, `*.py`, `README*` and `*.md`. Explicit `include` or `exclude`
lists replace those defaults. Ensure they retain every page, script and relative dependency: file-existence checks
on the input do not prove that an overridden filter copied everything a browser needs.

The SHA-256 is computed incrementally from each relative path encoded as UTF-8, a NUL byte, its file bytes and a
second NUL byte. The build records the file count and digest. The inline player's URL gets `?v=` with the first
12 digest characters; relative styles or fetched assets should propagate that version or use an appropriate cache
policy. This is a cache/version identity for a reading aid, outside review fingerprints; changing narration does
not make a mathematical review mark stale.

A public export carries no narration by default. The working copy can hold other editions' pages, authoring
records and paths that name the producer's own tree, none of which a public page should carry. An edition that
publishes its narrations names a folder its producer built for the public, `export.narrated` (see
[CONFIG.md](CONFIG.md)):

```yaml
export:
  narrated:
    root: ../public_narration     # relative to edition.yaml
    items_file: items.json        # inside root; pages relative to root
    inline: {player: player/player.js}
    code: [player/*.js]
    reason: the narrations, with public paths and audio every browser plays
```

The export copies the folder to `narrated/` with paths relative to `root`. With `at`, the producer serves the same
folder itself, at that address (an `https://` address, or a path from the site's root, ending in `/`): nothing is
copied, the page names its pages and player there, and every file is gated where it is, as it would be in the copy.
A page and its narrations must then share an origin, since the player fetches each item's `data.js` and reads the
figure's frame. Its items file must list the edition's
own narrated items, each page inside the folder. The page's `narrated` data then carries `public: true`, page
paths under `narrated/`, and a `?v=` version over the copied files, written in base 32 so that no hexadecimal id
appears on the public page. Every copied file passes the export's text gate. The producer's own scripts, listed by
`code` globs, are gated as the page's script is, so a browser property such as `window.parent` can be exempted
there by the settings' `code_exempt` without exempting the narrations' text.

On the public page, `NR` and `NI` run as on the working page, with "Go on" and without "Wait for my check": the reader
has no marks, so `left.held()` is always null and nothing holds at an item's end. `NarratedPlayer.inline()` also
receives `public: true` among its options, so a player can leave out anything that addresses a reviewer. The
reference player needs nothing from it.
