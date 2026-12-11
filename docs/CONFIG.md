# edition.yaml

An edition directory holds `edition.yaml`, the edition's data and its reading order. Paths under `paper:` and `lean:`
are relative to `root:`, which is itself relative to the edition directory. Every other path is relative to the edition
directory. Absolute paths work everywhere. `editions init DIR` writes a commented starting file.

## Identity and output

| Key | Default | |
|---|---|---|
| `id` | the directory name | the short name used by `editions` |
| `title` | `<id> reading edition` | the page title |
| `root` | `.` | the repository holding the paper and the Lean project |
| `output` | `out/page` | the built page, `paper.pdf` and `crops/`. The page holds absolute local paths, so keep this directory out of version control. |
| `edition_commit` | | shown in the page's release notice as `{edition_commit}` |

## The paper and the Lean project

| Key | |
|---|---|
| `paper.dir`, `paper.tex` | the paper's directory and TeX file (default `main.tex`) |
| (no `paper:`) | an edition of a Lean library with no paper of its own: each statement faces the published results it formalizes (`published` in [DATA.md](DATA.md)); there are no crops or PDF links |
| (no `lean:`) | an edition of proof claims: a paper with no formalization, read one numbered result at a time with the paper's proof (`data.claims`; [DATA.md](DATA.md#editionclaimsjson-an-edition-of-proof-claims)) |
| `paper.pdf` | the tracked PDF (optional). With it the page shows typeset crops and PDF links. |
| `paper.pdf_pin` | the key of the PDF's pin in `statements.json`; the build fails if the PDF differs |
| `lean.root` | the Lean project. Definition files (`statements.json` → `definitions`) and proofs are relative to it. |
| `lean.solution_dir` | the directory of the proved theorems; the page links each frozen theorem to its proof and to the core lemma it hands off to (`exact name`) |
| `lean.solution_glob` | the files searched in each solution directory (default `*.lean`; `**/*.lean` searches subdirectories). `solution_dir` may also be a list of directories, searched in order; the first declaration of a name wins. An entry that names a `.lean` file is read as itself. |

## Data

`data.statements`, `data.interface`, `data.hypotheses`, `data.unformalized`, `data.claims` (defaults `edition/<name>.json`),
`data.reading_order` (`READING_ORDER.md`), `data.notes` (`notes.json`, the answers to reviewers' notes),
`data.explanations` (`explanations.json`, plain-language explanations; see [DATA.md](DATA.md)), `data.changelog` (`changelog.json`, what editors changed; see [LEDGER.md](LEDGER.md)) and
`data.abbreviations` (`{file, until}`: the head of a Lean file shown as "the readable abbreviations") and
`data.edition_files` (default `.`: the directory that the data's edition-relative files, `Reading/…`, live in, when the
data is another edition's; see `scope` below). See [DATA.md](DATA.md).

`data.extra_definitions` (optional) names a JSON file, `{"definitions": {NAME: {kind, file, line_start, line_end,
file_sha256, why}}}`, of Lean declarations outside the records' closure that a reading aid shows: for example one a
lecture compares with written text, which then gets a comparison row (`pairs.json`). The file is the editor's, beside
the records, which it never changes. Each entry is pinned by its file's hash and says why it is shown. The build fails
on a stale hash, a missing `why`, or a name the records already have. An extra definition enters no fingerprint unless
a record uses it.

## Sittings

`READING_ORDER.md` has one `## Sitting N (about M minutes): title` section per sitting, with lines `Records: …`,
`Also: …`, `Read: …` and a numbered list after `What to do:`.

- `sittings.record_pattern` (default `\bS\d+\b`) finds statement ids on the `Records:` line.
- `sittings.also_pattern` (default `\b(?:INT\d+|H\d+)\b`) finds the other ids on the `Also:` line.
- `UF-*` on the `Also:` line adds every unformalized item, in data order.

The build fails if an item is in no sitting, or if a statement comes before the defining equation of a definition it
uses.

## Part of the data (`scope`)

One set of audited records can be split between two editions, each with its own page, ledgers and certification: for
example a library whose published results and whose own new results are read, and released, separately.

| Key | |
|---|---|
| `scope.include` | the items this edition shows: item ids and ranges (`S173..S239`, `UF-10..UF-15`, `INT8..INT9`; a range keeps its start's width), several to an entry if separated by spaces or commas |
| `scope.exclude` | or the items it leaves to another edition (give one of the two) |
| `scope.note` | free text, for the reader of the configuration |

Items out of scope are dropped where the data is read, so the records, their fingerprints and every mark on them are
the whole data's. Whatever else names an out-of-scope item skips it: sittings (a sitting left with no item is dropped,
its number kept, so a shared learning file's sittings still match), notes, explanations, changelog entries (an entry
keeps its in-scope items), learning aids, bridges, related links, explorer links, cited figures, diagrams and live
outputs. A definition whose defining item is out of scope is taken as read in the other edition. The build fails if the
scope names an id the data lacks, so a typo can neither drop nor keep an item silently. Give each edition a reading
order of its own (`data.reading_order`) when a sitting's text should change with its items.

## The check set (`check_set`)

What a reader checks to certify a release, when that is less than every item: the headline statements, the definitions
they reach and what they rest on. Every other item is a **reading aid**: it keeps its page, its check box and its marks,
and certification does not count it (a question on it still holds the release; see [LEDGER.md](LEDGER.md)).

```yaml
check_set:
  headlines: [S66, S59, S60]        # item ids: the results the release claims on its own
  claimed: [S71]                    # other items presented as results on their own, kept in the check set
  rests_on: auto                    # auto (default): add the H, INT and UF items their records cite in rests_on; or none
  companions: [tp]                  # editions over the same data whose certified items may be cited
  closure: lean                     # the definition list is the Lean closure, from closure_file
  closure_file: check_set/closure.json
  note: Confirmed by the author on 2026-10-29.
```

| Key | |
|---|---|
| `check_set.headlines` | item ids, at least one. An id the edition does not have fails the build, as in `scope` (an item out of scope is not an item of this edition). |
| `check_set.claimed` | item ids presented as formalized results elsewhere (the paper, its claims, a README) and kept in the check set; an unknown id fails the build. An id may not be both a headline and claimed. |
| `check_set.rests_on` | `auto` (the default): the hypothesis, interface and unformalized items that the headlines' and claimed items' records cite in `rests_on` (`hypotheses`, `interface`, `unformalized`) join the check set. `none`: they do not. An id cited there that is not an item of this edition is shown on the check set's page, and certification refuses until it is one, or an item certified in a companion edition (below). |
| `check_set.companions` | with `rests_on: auto`: a list of edition ids over the same data (for example the parts of one library). A cited id that is not an item of this edition counts when it is an item of a companion, the first that has it, and is certified there: the same reviewer has checked it, the mark is current, the companion's pins are current and no question of that reviewer is open on it. The receipt lists each such item with its companion, fingerprint and the companion ledger's hash. It is not an item of this edition and is not read twice. |
| `check_set.closure` | `lean`: the check set's definitions are each statement's Lean closure, read from `closure_file`. Without it, they are the statements' recorded `definitions_used`. |
| `check_set.closure_file` | with `closure: lean` (required then): the closure file below, relative to the edition directory. |
| `check_set.note` | a sentence shown under the check set's first line (who confirmed the list, and when). |

A headline or claimed item that is a closing item (`page.conclusion`, `page.added`) brings in the statement items its
`lean` entries name (`statement: <id>`), and with `rests_on: auto` their `rests_on` too. Unknown keys, and malformed
values, fail the build.

**The page.** The check set has its own page (`#check-set`, linked from the contents, the top bar's count and each
item's check-set chip; the published page also shows it on its overview): "To certify this release, check N statements[, the R items they
rest on] and the M definitions they use (L lines of Lean); the other K items are reading aids.", then the note, the
marks on the check set, the headlines (each linked to its item, with its mark), the claimed items, the statements a
headline shows, what they rest on, and the definitions with their spans and their text. L counts the statements' lines
and the definitions' distinct source lines. Each check-set item carries a "check set" chip in its header. Each other
item carries the band "Reading aid: not needed to certify this release", with the reason (it is proved, so a headline's
proof that uses it is checked through it by the kernel; or nothing in the check set rests on it), and keeps its check
box. A sitting with no check-set item is labelled "reading aids only", in the contents and on its page; sittings keep
their order. The top bar counts the check set's marks. With `closure: lean`, a check-set statement's "Definitions used"
lists its closure, and flags a definition missing from its record ("not in its record") or a recorded one outside the
closure. Templates may use `{check_set}` and `{reading_aids}` (counts) in `page.overview` texts.

### The closure file (`closure: lean`)

The edition's builder writes it from a Lean dump: for each check-set statement, every project definition its
elaborated statement reaches, through its type and the bodies of the definitions named there, instances, abbreviations
and structure fields included. The engine never computes a closure; it compares. JSON, schema
`reading-edition/closure/v1`:

```text
{
  "schema": "reading-edition/closure/v1",
  "made_by": free text: the tool and the dump it read (optional, not checked),
  "files": {path: sha256, ...},             # every file a row below names; path relative to lean.root
  "definitions": [                          # one row per definition any closure names
    {"name": Lean name, "edition_name": the key in statements.json `definitions` (optional; default name),
     "kind": "def" | "abbrev" | "instance" | "structure" | ..., "file": path relative to lean.root,
     "line_start": n, "line_end": m,        # the span statements.json records for it, doc comment included
     "text_sha256": SHA-256 of the span's text,
     ...}                                   # other fields (lines, doc_lines, flags, type_only) are kept, not checked
  ],
  "statements": [                           # one row per check-set statement item
    {"item": the item id, "name": Lean name, "file": path relative to lean.root,
     "line_start": n, "line_end": m,        # the frozen statement's span, as the item records it
     "text_sha256": SHA-256 of that span's text,
     "closure": [Lean names, each a row of `definitions`],   # theorems and auxiliary proof constants (._proof_N) left out
     "proof_constants": [...]}              # optional, not checked
  ]
}
```

A span's text is lines `line_start`..`line_end` (1-based, inclusive) of the file's text split at `\n` and joined with
`\n`, without a final newline, hashed as UTF-8: in Python,
`sha256("\n".join(text.split("\n")[a - 1:b]).encode())`. Each file's hash is the SHA-256 of its bytes. Write the file
hashes from the files the dump read, so that a later edit anywhere in them (a new instance, say) shows.

A malformed file (wrong schema, a row without its fields, a closure naming a definition with no row, a file with no
hash, an item with two rows) fails the build. The rest is checked by the build, shown on the overview, and refused by
certification until it holds (the check set's page shows it):

1. **current:** every file has the hash `files` records, and every row's span has its `text_sha256`;
2. **complete:** every check-set statement item has a row, computed for the span the item shows; a check-set closing
   item whose `lean` entries name a declaration by `file` rather than a statement item cannot be covered, and is
   refused;
3. **equal:** each check-set statement's `definitions_used` equals its closure as a set (closure names mapped through
   `edition_name`); and every closure definition has a record in statements.json `definitions` at the closure's file
   and span. Then the statement's fingerprint, which hashes the text of each definition in `definitions_used`, covers
   every definition the statement reaches, and a change to any of them makes its marks stale.

## Reviewers

| Key | Default | |
|---|---|---|
| `ledgers.default_reviewer` | `author` | the handle `editions serve` uses without `--reviewer` |
| `ledgers.dir` | `ledgers` | one `<handle>.json` per reviewer |
| `ledgers.files` | | `{handle: path}` for ledgers kept elsewhere |
| `ledgers.names` | | `{handle: display name}` for receipts (`editions receipt`), set with the reader's consent |
| `receipt.paths` | `page.pin_strip_prefix` stripped | `{prefix: public prefix}` for every path in a receipt, longest prefix first: name files as the release bundles do |
| `receipt.internal` | | regular expressions for text that must not appear in a published receipt (absolute and home paths always count) |

Handles are lower-case letters, digits, `-` and `_`. Use handles, not names, in any ledger that will be published. A receipt names the reader only through `ledgers.names` or `--reader-name`.

## Crops of the typeset paper

`editions rebuild ED --crops` rebuilds the paper with SyncTeX in `crops.work` (default `out/synctex`). It requires the
rebuild's text layer to equal the tracked PDF's, then crops every quoted passage from the tracked PDF.

Two SyncTeX habits are corrected. TeX ships a page out while reading some line, and the running head carries that
line, so on each page the shipping line's records count only within the band of the page's other lines (two lines of
slack below, none above). And a proof claim's statement and proofs are cropped on the pages their record gives, and
fail the crop step if one of those pages has nothing to crop: SyncTeX files a section heading set just before a result
under the result's first line, and vertical glue at a page break with the page before.

| Key | Default | |
|---|---|---|
| `crops.copy` | `[figures]` | files and directories copied beside the TeX file for the rebuild |
| `crops.jobname` | the id | |
| `crops.dpi` | 180 | |
| `crops.margin_bp` | 72 | the text block's side margin |
| `figures` | | `[{label, lines: [first, last], title, items, note}]`: the paper's figure environments, cropped and shown beside the items listed (`overview` for the overview). `note` is the chip under the figure (default "schematic: positions illustrative"; `''` shows none) |

## Cited papers

`sources.papers` maps an arXiv id (`arXiv:2102.13339v2`, or an old-style one such as `arXiv:math/0609764v2`) to `{key, cache, url, short, title?}`. Every citation of that id in the
data gets two links: the cached copy at the cited page (`sources/<key>.pdf#page=N`, served from `sources.cache`, which
stays outside the repository) and arXiv.

**The table of papers.** The overview of an edition without a paper of its own shows every paper its items cite, from
their published entries (a statement's and an interface item's `published`, a hypothesis's `published_results`, and
the results an unformalized item names in `proved_in_paper`, matched to a paper by its short name). By paper, each
cited result is listed with its page and the items standing beside it, and the library's own steps
(`page.library_source_pattern`) come last; by item, each item lists its papers and results, and a paper's name opens
its results. Papers are named by `short` and `title`: from `sources.papers`, from `local_papers` (`short` defaults to
the file's name), and from `sources.cited`, which maps any other source text, as the entries cite it (a book, say), to
`{short, title?}`. Titles take `$…$`. An edition with a paper shows the table only with `page.overview.papers: true`.

## Crops of the cited papers

`editions rebuild ED --crops` also crops the cited papers, from their cached PDFs (module `sourcecrops`; poppler's
`pdftotext` and `pdftoppm`). Each quotation from a configured paper (statements' `published`, interface items'
published field, hypotheses' `published_results`) is found on its page from the text layer's word boxes and cropped
across the text block. The page shows the crop with the quotation as text beneath; a quotation not found is shown as
text, and the command lists it. `source_figures: [{source, page, bbox: [x0, y0, x1, y1], number, title, items,
note}]` crops figures (bbox in PDF points from the top left of the page) and shows them on the items listed. The crops
are reading aids, outside every fingerprint, and stay in the output directory: third-party text is never tracked.

## Diagrams

`diagrams.packets` lists directories of diagrams drawn from Lean's output: `[{dir, output}]`, where `output` is the Lean
output file the diagrams were drawn from. Each directory has a `diagrams.json` with `source_output_sha256` (checked
against `output`) and `diagrams: [{id, file, caption, items, example, lean_lines, cites?}]`. Each `file` is a plain SVG
(no scripts). `cites` is `[{source, number, page}]`; diagrams with citations are shown first. `diagrams.notes` (`{id:
text}`) and `diagrams.cites` (`{id: [...]}`) add notes and citations to diagrams that predate those fields.

## Formal bridges

An interface item (or a hypothesis, or an unformalized step) can come to rest on Lean statements proved after the
extraction: a transcription of the cited source's definitions, and a theorem tying the item to it. `bridges` shows them
on the item verbatim, beside its own statements, without editing the extracted records.

```yaml
bridges:
  title: Formal bridge                # optional
  intro: What is proved, and what is left to read.
  items:
    INT3:
      - role: transcription           # the source's definitions as Lean states them: the reader checks these
        file: lean/Conj43/InterfaceRefinedDefs.lean        # relative to root
        decls: [galashinMisUD, galashinMisDU, galashinExponent]
        note: Read against the source's Section 5.4.        # optional
      - role: theorem                 # the proved statement (its frozen challenge text)
        file: lean/Challenge/InterfaceExponent.lean
        decls: [pairExponent_eq_galashin]
        label: Proved and Comparator-checked                # optional; replaces the role's default heading
  status:                             # dated statuses for items that are not interface items
    UF-COUNT: {level: Lean, date: '2026-10-15', text: Now a theorem, partition_card.}
  pins:                               # every file a block names, by SHA-256; a mismatch fails the build
    lean/Conj43/InterfaceRefinedDefs.lean: 0123…
```

- **Each declaration is shown with the doc comment just above it,** up to the next top-level command. A dotted name
  (`DecPerm.CrossEdge`) must match exactly. A theorem block shows the statement only, up to `:= by`.
- **The text of every bridge declaration is part of the item's fingerprint.** Adding or changing a bridge makes earlier
  marks on that item stale, so reviewers re-confirm what they are now asked to check.
- **An unformalized step with a status** is headed "Formalized since" its date.
- **A theorem block of a frozen challenge** shows its statement up to `:= sorry`, as a proved one shows it up to
  `:= by`.
- **Folded blocks.** Consecutive blocks with the same `group` (a string) are shown in one closed section headed by it,
  for example the definitions a statement uses, one block each with its own label.
- **From a file.** `bridges: {file: edition/lean_bridge.json}` reads the same keys (`title`, `intro`, `items`, `status`,
  `pins`) from a JSON file of the edition, for a bridge a script generates; keys also given in `edition.yaml` win.
- **On a proof claim** (an edition of `claims`), the paper's statement faces the bridge, as a statement item's faces
  its Lean statement, and the bridge's `title` heads the Lean side (default "In Lean"). Its text joins the claim's
  fingerprint, as on any item. A status is shown above the facing pages.
- **A claim's written statement beside its Lean statement.** Mark one transcription block of a claim, with one
  declaration and no `group`, `pair: true`, and give the claim a written statement (`written`, below). The page then
  shows, as a narrated comparison does: the written statement in the narration player's serif beside that declaration
  (its doc comment left out, the line range from the shown text on, its `note` behind an ⓘ), headed by `pair_tag`
  (default "Lean · the Lean statement"); then the paper's statement as typeset; then the rest of the bridge folded in
  one section (`more`, or a summary naming what it holds). A narrated claim shows its narration in place of the pair.

## Written statements of proof claims

`written: {file: edition/written.json}` gives proof claims a written statement set for the page: the statement in
the paper's words, from its source, which a reader compares with the Lean statement. The file has `note` (behind the
ⓘ beside each tag) and `items: {ID: {tag, blocks}}`. A block is `{"p": segments}`, `{"display": TEX, "tag": "(4.1)"}`
or `{"list": [{"label": "(a)", "blocks": [...]}]}`; a segment is `["t", text]`, `["m", TEX]` (inline KaTeX) or
`["em", segments]`. The producer sets and checks the text (for example, a script of the edition's own that checks words and
mathematics against the source by a second route); the build checks the shape, refuses an id that is not a proof
claim, and adds the blocks to the claim's fingerprint.

## Related material (exposition videos, notes, pages)

`related` adds an "In the exposition series" panel (or whatever `related.title` says) to items:

```yaml
related:
  title: In the exposition series
  intro: Chapters that show the same object; reading aids, not part of the checked text.
  media:
    ep04:                                   # served at media/ep04.mp4, with byte ranges for seeking
      title: "A Convex Bowl 4: The measurement is a gradient"
      path: exposition/series/out/ep04.mp4  # relative to root; the file may be absent on other machines
      chapters: exposition/series/ep04/release/RELEASE.json   # {"chapters": [{"t": seconds, "title": ...}]}; "start" also works
      url: https://example.org/watch?v=...  # optional, once published
  items:
    INT1:
      - {media: ep04, chapter: What Mis means, note: optional one line}
      - {url: https://example.org/lab.html, label: The lab page}
  sittings:
    4: ep04                                 # a sitting's whole lecture, shown on the sitting's page from its start
```

A link names a chapter by its title. The build looks the time up in the chapters file and fails on a title it does not
find, so a renamed or retimed chapter cannot point at the wrong moment. On the page, "Play here" opens the video
inline at the chapter, and "Open in a new tab" opens `media/<key>.mp4#t=…`. `sittings` names the video that covers a
whole sitting; its page shows a "Lecture" panel with the title and, when the chapters file has a `duration`, the length.
A sitting with no entry shows nothing, and an unknown sitting or media key fails the build.

`watch_along: true` (under `related`) plays a sitting's lecture beside the items. "Watch along" on an item, or on the
sitting's Lecture panel, opens the lecture in a dock at the corner of the page, at that item's chapter. Each chapter
names its items, by an `items` list in the chapters file or else by the id its title starts with (`S001 · name`):
- when the video enters an item's chapter, the page goes to that item; when the reader goes to an item, the video goes
  to its chapter;
- with "Wait for my check" on, the video stops at the end of a chapter whose items are not all marked checked, says
  which, and goes on to the next item once they are ("Go on anyway" skips the wait). Only "checked" counts. Inside a
  chapter it also stops at the end of each timed Lean block (see `blocks`) of an item with two or more blocks, until
  that block is ticked or its item is marked checked;
- "Pop out" moves the dock into a window that stays on top (Document Picture-in-Picture, in desktop Chromium
  browsers), or else into the browser's own picture-in-picture, where the page still drives it. Where the browser has
  neither, the button reads "Full screen" and the page still follows the video. A touch screen gets no such button: the
  dock is already the floating player there, and the phone's own picture-in-picture left the dock's empty frame beside
  the small window. Whether that
  window stays above other applications is the window system's choice: on a Wayland desktop it may not;
- "‹ Previous" and "Next ›" go to the timed Lean block or item before or after, across sittings in order, without
  waiting for a check. The dock's heading names the block as well as the item;
- `blocks` (under `related`) names a JSON file beside `edition.yaml`, `{"media": {key: {item: [{"t": seconds, "name": declaration}]}}}`,
  giving when each of an item's separate Lean blocks comes on screen. Each block then carries "▶ m:ss", which plays
  the lecture from it, and while the item plays the page scrolls to each block as the video reaches it. The item's
  rows, its Lean blocks and its formal bridge's declarations are laid out in the order the lecture shows them; one
  with no time stays right after the one before it. A time outside the item's chapters fails the build; a name that is
  not one of the item's blocks shows nothing.
The choice of waiting is kept per edition in the browser. Nothing plays or moves until the reader presses "Watch along".

## An interactive explorer (`explore`)

`explore` shows a static web app, such as a viewer of the paper's objects, inside the items it names, each at its own
scene:

```yaml
explore:
  title: In the viewer
  intro: The paper's own instance in the interactive viewer; a reading aid, not part of the checked text.
  dir: exposition/viewer          # relative to root: the app, copied into the page at explore/ on every build
  entry: index.html               # default
  embed: embed=1                  # default: the query the in-page frame adds, for the app's compact mode
  height: 560                     # default: the frame's height in px
  items_file: exposition/viewer/edition_index.json   # optional: {"items": {ID: [{scene, label, note}]}}
  items:                          # optional, added to items_file's
    S093:
      - {scene: pocket-hexagon, label: The pocket of Figure 1, note: optional one line}
    UF-28:
      - {label: The Fisher flow}  # no scene: the app opens at #item=UF-28
```

- **On the page.** The item gets a panel with one row per link. "Show here" opens
  `explore/<entry>?<embed>#scene=<scene>` (or `#item=<id>`) in a frame, and "Open in a new tab" opens the app whole at
  the same anchor. The app reads its anchor itself; the engine knows nothing of scenes beyond their names.
- **The copy.** Files matching `include` (default: html, js, css, json, svg, png, jpg, woff2) and not `exclude`
  (default: `check_*`, `*.cjs`, `*.py`, `README*`) are copied, so the page is packaged with the app it shows. The panel
  shows the SHA-256 of the copy (paths and bytes), so a reader can tell which version they used.
- **On the overview.** A panel under `title` links the whole app in a new tab and lists the items that open it at
  their own scene. `overview` (optional) is its paragraph; it takes `$…$`. A public page shows it only with `public`.
- **The build fails** on a link to an unknown item, a scene name other than letters, digits and `_ . : -`, or a
  missing entry.
- **Outside the fingerprints.** A new version of the app never makes a mark stale.
- **Public pages** leave the explorer out unless `public: true`. The copy is then exported and passes the same text
  gate as every other file. `code` lists globs (inside the explorer's folder) of its own scripts, gated as the page's
  own code is, so the settings' `code_exempt` patterns apply to them; a glob that matches nothing stops the export.


## Narrated comparisons (`narrated`)

The engine ships a narration player (`reading_edition/narrated/`), which `player` places. See
[NARRATED.md](NARRATED.md) for the page data, the figure's messages, the player contract, row holds, copy rules and a
working synthetic example.

`narrated` plays an item's narrated page (voiced beats that compare its written statement with its Lean text) in a
panel on the right of the page, the page staying beside it with its contents and reference material:

```yaml
narrated:
  title: Narrated comparison
  intro: One line on the sitting page; it takes $…$.
  none: One line on a sitting with no narrated item (optional; left out, such a sitting shows nothing).
  copy:                           # relative to root; each copied to narrated/<the same path> on every build
  - exposition/browser_lectures   # the pages, their shared player and voice
  - exposition/viewer             # anything the pages link to by a relative path, such as an explainer they embed
  items_file: exposition/browser_lectures/ed/edition_index.json   # {"items": {ID: {page, label, seconds, base}}}
  items: {}                       # optional, added to items_file's
  player:
    at: exposition/browser_lectures/player   # optional: the engine's player, written into the copy here
```

- **The engine's player** (`player.at`, relative to root). The build writes the engine's `player.js`, `inline.css`,
  `player.css`, `page.html` and `katex/` into the copy at that folder, the one the pages link to; a file the copied
  folders hold at one of those names gives way. `inline.player` then defaults to it. `editions player DIR [--link]`
  writes the same files (or links to them) into a folder of the producer's, for pages opened outside an edition. The
  build fails on an `at` with no folder, or outside root.

- **On an item.** A "Narrated ▶" chip opens the panel at the item's page, `narrated/<page>?embed=1`. The panel follows
  the page: going to another item loads its narration, or says there is none yet. Previous and Next go through the
  narrated items in the sittings' order. The panel's left edge resizes it (kept in the browser); on a narrow screen it
  covers the page, and "Show the page" shrinks it to a bar while it plays on.
- **Going on.** A page in the panel posts `{kind: "nr-state", item, playing, ended, track}` to its parent. When a
  narration ends with "Go on" ticked, the panel opens the next narrated item with `&play=<track>`, so a reader who
  chose one track (the comparison alone, say) keeps it. "Wait for my check" holds until the item is marked checked,
  with "Go on anyway". Only messages from the panel's own frame, at the page's origin, count.
- **On a sitting.** A panel lists the sitting's narrated items, with "Play the sitting" (`play=all`) and
  "Comparisons only" (`play=compare`). A sitting with none shows `none` under the same title, when it is given.
- **The copy.** Files matching `include` (default: the explorer's, plus opus, ogg and mp3) and not `exclude` (the
  explorer's, plus `*.md`) are copied, keeping their paths under root, so a page's relative links to a shared player
  or an explainer hold. The data carry the copy's file count and SHA-256.
- **The build fails** on a page for an unknown item, or a page that is missing or outside the copied folders.
- **Outside the fingerprints.** A new narration never makes a mark stale.
- **Public pages** carry no narration unless the edition names a public narration tree (`export.narrated`, below).
  With one, the panel and the inline player run on the public page with "Go on" and without "Wait for my check",
  since a public reader has no marks.
- **In the page** (`inline`). An item narrated in its own page plays there, under the check box, instead of in the
  panel:

  ```yaml
  narrated:
    inline:
      player: exposition/browser_lectures/player/player.js   # relative to root, inside a copied folder; with
                                                             # player.at, optional (the placed player)
      items: [S01, S43]                                      # optional; left out, every narrated item
  ```

  The player script defines `NarratedPlayer.inline(host, {page, play, onState})`, which fills a shadow root on `host`
  from the item's narrated page and resolves to `{playTrack(track), pause(), destroy()}`; `onState` hears the same
  `{item, playing, ended, track}` as the panel's messages. The page then shows, in order: the narration; "What the Lean
  states, in the paper's notation"; the paper's statement; and the frozen Lean statement with its file, note and links,
  folded. Going on, "Wait for my check" and the sitting's "Play the sitting" work as in the panel, which hands such an
  item to the page and closes. Leaving the item stops its narration. The build fails on a player outside the copied
  folders, or an `items` entry with no narrated page.
- **Row by row.** An items-file entry may list `rows`, definition names in the order its narration first reaches
  them. For an item with written-and-Lean rows (`pairs`, not the binders form), the page then builds those rows (check
  boxes, lecture times, editor links, the paper's passages) as the narration's left column, in that order, with each
  row naming its declarations in `data-decls`, and passes `left: {root, row(name), held(name, track)}` to `inline`. The player marks the
  narrated row (`nr-on`), scrolls to it while the explainer stays fixed, and sets `data-track` on the rows so the
  "learn the math" track shows only the written column and "learn the Lean" only the Lean. The item's separate
  comparison is then left out, and its related passages and notes follow the narration. The build fails on `rows`
  that is not a non-empty list of names. Typeset mathematics carries its source in `data-tex`, so a narration can find
  the words it names.
- **Holding at a row.** With "Wait for my check" on, a row-by-row narration also holds where it leaves a row whose Lean
  blocks are not all ticked, as the lectures hold at each Lean block. As a beat on the row naming `name` ends and the
  next is on another row, the player calls `left.held(name, track)`: null goes on; a promise holds, the player pausing
  as its own Pause does, and plays on from the next beat when it resolves true. The page's note names the blocks still
  open, with "Go on anyway"; ticking the last of them plays on, and so does the player's Play. The math track, which
  shows no Lean, never holds, nor does an item marked checked; an item with one Lean block holds at its end only.
## Learning aids (why it is true, and a Lean playground)

`learning.file` (relative to the edition directory) names a JSON file of learning aids: for an item, why it is true,
where the paper and the Lean proof do it, notes on reading its Lean, and exercises in its sitting's playground, a Lean
file the reader edits and evaluates. They are reading aids for understanding, not part of the checked text.

```json
{
  "title": "Why it is true",
  "notice": "A learning aid; the Lean text is authoritative.",
  "sittings": {
    "3": {
      "intro": "What the playground covers.",
      "lean_notes": [{"code": "List.Perm l₁ l₂", "text": "the same entries with the same multiplicities"}],
      "playground": {
        "source": "path/to/playground/Sitting3.lean",
        "installed": "~/somewhere/built/Study/Sitting3.lean",
        "install": "the command that installs it"
      }
    }
  },
  "items": {
    "S39": {
      "why": ["paragraph", "paragraph"],
      "paper": [{"text": "where the paper does it", "line": 432}],
      "lean": [{"file": "lean/Conj43/Delta.lean", "decl": "cycle_wrap_sum_core", "text": "what this step does"}],
      "lean_notes": [{"code": "(1 : ℝ)", "text": "how to read it"}],
      "try": [{"find": "Try 2.1", "text": "the exercise"}]
    }
  }
}
```

- **Paths.** `lean[].file` and `playground.source` are relative to `root`; `installed` may start with `~`. The page
  links each declaration, paper line and exercise into VS Code.
- **Everything must resolve.** The build fails on a declaration not found in its file, a paper line outside the
  source, an exercise whose `find` text is not in its sitting's playground source, or an unknown item or sitting. The
  exercise links go to the line of the installed copy where the source has that text; a playground not installed on
  this machine is shown as such, with its install command.
- **`open_in`** (`{"from": "lean/", "to": "~/built/copy/"}`) opens the Lean files under `from` in a built copy of the
  project instead, where the editor can show the proof state at each step, but only while the copy holds the same
  file byte for byte; otherwise the link opens the repository's file.
- **Outside the fingerprints.** Adding or changing a learning aid never makes a mark stale.
- **`playgrounds: false`** keeps the aids and drops the Lean playgrounds: each sitting's playground and its intro, and
  the items' exercises (which are not resolved). The sitting page keeps the sitting's notes on reading the Lean.
- **`title`, `notice`** (in `edition.yaml`) replace the file's panel title and notice; `''` clears the notice.
- The item panel follows the reading aid; the sitting page shows the playground and its notes after *What to do*.
- **The reader's copy is theirs, and never tracked.** `installed` is a file outside the repository; the page opens only
  that copy, never `source`, which stays the original. A served page marks each playground "original" or "edited by
  you" and offers "Reset to the original": the server copies `source` back over the copy, keeps the edited one as
  `<name>.bak` (the last only) and updates a `<stem>.installed.sha256` stamp beside it if there is one (an installer's
  record of what it installed). `editions playground ED` lists the playgrounds the reader has edited and resets them
  from the command line (`--reset NAME`, or `--reset --all`). An installer should likewise leave an
  edited copy alone and replace it only when asked.

## Cited papers tracked in the repository (`local_papers`)

| Key | Default | |
|---|---|---|
| `local_papers` | none | a list of `{source, pdf, jobname?, copy?, inputs?, margin_bp?, short?, title?}` (`short` and `title` name it in the table of papers): a LaTeX paper in the repository that published entries cite by `source` (its .tex path) with `line_start` and `line_end`. `inputs` lists files the paper `\input`s once (repository paths, each also in `copy`), such as an appendix in its own file; entries cite those by their own path and lines, and they share the paper's PDF and names. `editions rebuild ED --crops` rebuilds it with SyncTeX (its text layer must equal the tracked PDF's), checks that every cited span still holds its quotation, and crops each span as typeset; the page shows the crop, PDF page links and a VS Code link, with the LaTeX source folded beneath. |

## The left page

An item's left page opens with its statement, as the paper or a cited source typesets it, and then the explanation
in plain words. In order of preference:
1. the paper's passages (crops of the edition's own paper), then its published statements;
2. the published statements that can be shown (cropped, or quoted when no crop was found), with bare citations after
   them;
3. the explanation's cited passages, when they are cropped and nothing above is;
4. the statement's reading aid (`reading.text`), stated as text when there is nothing to show as typeset; the
   "In the paper's notation" panel is then not repeated below;
5. otherwise a line saying there is no published statement.

The library's own account of a step (`page.library_source_pattern`) stays folded at the bottom.

## Mathematics in prose (`typeset`)

| Key | Default | |
|---|---|---|
| `typeset.file` | none | one typeset table or a list of them: typeset versions of audited prose, keyed by a hash of the string they replace (see [DATA.md](DATA.md)). A key in two files fails the build. |
| `typeset.borrow` | none | another edition's tables (one sharing this edition's data through `scope`): applied here, owned there, so an entry for that edition's strings is never stale here. A key both owned and borrowed fails the build. |

`editions mathcheck ED` builds the page into a scratch directory (`out/../mathcheck`, or `--out`), renders every view
headless and lists: KaTeX errors; prose that still carries mathematics outside `$…$` (a heuristic: subscripts, powers,
Greek letters and operator symbols, ASCII operators, function notation, lone one-letter variables, Lean names outside
backticks); and the table's stale entries and entries whose words outside the mathematics differ from the record's.
`--typeset F ...` checks candidate tables in place of the configured ones, `--dump F` writes the candidates as JSON
lines for whoever writes the typeset versions, `--list` prints everything. Exit 1 on a KaTeX error or a stale entry.

## Snapshots

`editions snapshot ED ITEM` and the page's **Copy as image / Save as image** buttons render one item as a single PNG:
the whole item, with the reviewer's check and notes, without the side list, every crop loaded and the definitions
opened. A caption names the edition, the item, the time, the reviewer and the engine version. They need Playwright
(`pip install playwright`) and a Chromium-based browser.

| Key | Default | |
|---|---|---|
| `snapshot.browser` | found automatically | a Chromium, Chrome or Brave executable (`$READING_EDITION_BROWSER` also works); without one, Playwright's own Chromium (`playwright install chromium`) |
| `snapshot.width` | 1280 | the page width in CSS pixels |
| `snapshot.scale` | 2 | pixel density: 2 gives an image 2560 pixels wide, as on a high-density screen. It backs off for an item so tall that the image would pass 32,000 pixels. |

## Optional analyses

- **`framing.file`:** for each defining equation, what the line displays, the claim behind it and what checks the claim
  (`{items: {id: {displays, claim, coverage, gap}}}`). It must cover exactly the defining equations.
- **`theorem_classes`:** `{intro, classes: [{name, items, what, elsewhere?}], note}`, a classification of the frozen
  theorems. It must cover each theorem exactly once.
- **`semantic`:** the report of what reading each theorem as the paper's statement depends on.
  - `interface_status` (`{id: {level, date, text}}`) and `hypothesis_sources` (`{id: text}`);
  - `partial` (`{id: {unless_uses: [defs], level}}`): an interface item bridged in Lean except for a residue that only
    some definitions touch;
  - `pending_resolved` and `pending_labels`;
  - `tiers`, `lean_line`, `hypotheses_phrase` and `about`;
  - `report`: a path to write the report to as JSON.

## Page strings (`page:`)

| Key | |
|---|---|
| `subtitle_html` | under the title (trusted HTML) |
| `lean_name_prefix` | stripped from theorem names in labels (`MyPaper.`) |
| `display_strip_prefix`, `pin_strip_prefix` | stripped from file paths as displayed |
| `repo_relative_prefixes` | file paths in the data with these prefixes are relative to `root` (default: relative to `lean.root`) |
| `edition_relative_prefixes` | ... relative to the edition directory (default `["Reading/"]`) |
| `definitions_label`, `readable_file` | the definitions module's name; the readable restatements' file |
| `comparator_labels` | `{key: label, default: label}` for Lean theorems checked by a comparator |
| `sources_panel_title`, `interface_published_field` | the heading and data field of an interface item's published sources |
| `answer_label` | how answers are attributed (default "editor's note") |
| `storage_key` | the browser key that remembers the last item |
| `semantic_intro`, `release_notice` | texts on the overview |
| `placeholder_note` | the note under a frozen statement whose text contains `sorry` (the challenge's placeholder); a default explains that the proof is separate and checked by the Comparator |
| `claims_kicker` | the label above a proof claim's title (default "Proof claim") |
| `math` | `titles: auto` (default), `explicit` or `off`: how item titles, side-list labels, sitting titles and the text of unformalized items are typeset (KaTeX, shipped with the engine and copied beside the page, so it works offline). `$…$` is typeset as written. With `auto`, a word is also typeset when it has `^`, braces with `_`, only one-character subscripts (`s_p`, `M_N`), or a form like `5p+1` or `n-1`; Greek names inside it (`theta_j`) become symbols and longer names before a sub- or superscript (`Gr_{>0}`) upright. Lean names (`wedge_line_rigid`, `lemma_16_2`) and theorem labels stay as written. |
| `overview` | `cards: [{n, l}]`, `summary: {h, p}` (the paragraphs under the counts: what the paper is, how much of it Lean covers, and how the Lean is built; `h` defaults to "The paper and its Lean", or "The paper" in an edition of proof claims), `sections: [{h, p}]`, `local_note`, `questions_title`, `questions`. Texts take `{theorems}`, `{examples}`, `{items}`, `{sittings}`, `{sittings_word}` and `{edition_commit}`, and `[[ID]]` becomes a link to that item. `papers`: the table of papers (below), `false` to hide it, `true` to show it, or `{title, intro, library}` to set its heading, its first paragraph and the name of the library's group |

Unknown keys under `page:` fail the build.

`page.conclusion`: the closing item (`id`, default `THM`), in a sitting of its own after the reading order. It is
checked like any item, on facing pages: `paper` (`label`, or `contains` for a passage with no `\label`; `lines`,
`title`, `group`), cropped as prose; `lean`
(`statement: <item id>`, or `file` + `name`, shown to its statement); then `intro`, figures and diagrams attached to its
id (`open_figures` and `open_diagrams` shown in place, the rest in a closed section), `ledger` (id patterns by part),
`callout`, and `closing`. `#conclusion` redirects to it.

`page.added`: statements the paper gained after the edition's data was audited, each an item of its own in the same
layout, placed right after the item its `after` names. Each takes `id`, `title`, `kicker`, `after`, `paper` and `lean`
as for the conclusion. A `lean` entry may also name `proof: {file, name}`, linked (useful when the statement shown is
a frozen one, whose body `sorry` is then shown whole), and `readable: {file, name}`, a restatement tied to it by the
kernel and shown under it. Also `comparator` (a chip), `intro`, and `open_figures` and `open_diagrams`. A receipt lists
such an item as kind `added_statement`. Its fingerprint follows its texts and prose, not line numbers. A missing
`after` item, or paper lines without their label, fail the build.

`page.library_source_pattern`: a regular expression on a published entry's `source`. Matching entries are the
library's own account of a step (its README, a pull request): provenance, not published statements. They are folded
into a closed "Where it comes from in the library" box below the published sources. In an edition without a paper,
an item with an explanation shows it at the top of its left page, then its published sources; an interface item or
hypothesis without a paper anchor shows its published sources there instead of in the apparatus.

`learning.file` may be a list of files, merged (for instance a hand-written pilot beside generated playgrounds); a
sitting or an item defined in two files fails the build. An exercise (`try` entry) may name a playground of its own,
`{"text", "find", "playground": {"source", "installed", "install"}}`, instead of its sitting's.

`diagrams.playground: {source, installed, install}`: a Lean file that draws the diagrams live (ProofWidgets `#html`).
A diagram whose id heads a section of it (a line starting `/-! ## <id>`) links to that line ("Live in <file>").

## In-page Lean playgrounds (`live`, `links`)

Every item with an anchored section in a `learning` playground or a diagram playground gets a closed **Lean
playground** dropdown. It shows the tracked source, read-only, alongside the existing VS Code link. The installed
reader copy is never read for evaluation and never changed. Items with no section keep their existing view.

`links.file` points to a precomputed Lean resolution table (see DATA.md). Source hashes and occurrence text are checked
at build time. Clicking a resolved name navigates to its target item and opens that item's dropdown. No Lean process
is needed for links or source display. Comments, strings and local variables do not become links.

`live.file` points to trusted declarations, controls and pinned default outputs (see DATA.md). A build requires every
pilot's precomputed default; it refuses a changed source, helper, control declaration or expression. Precompute with
the same source and the bundled driver before building, with a generator kept beside the edition's data. Live
configuration is optional; editions that omit it need no Lean installation to build or serve.

`live.notices` corrects a pilot's notice without touching the declarations: `{pilot: {was, now}}`. `was` must equal the
record's text, so a changed record stops the build. A notice is outside the recipe hash, so no pinned output moves.

`live.evaluate: false` drops the playground and keeps the pinned outputs: each item shows a **Lean output** panel with
its pilots' titles, notices and precomputed defaults (and its presets' pinned outputs), and the server starts no Lean.
The build still checks every pin. A public export drops `live` either way.

`live.project` names a **built**, read-only Lean project providing the imports. It may use a home-directory shorthand;
it is not sent to the browser. The server starts `lake env lean --run` with the bundled driver on the first valid
request. It never invokes a build or installs a playground. Generated concatenated source and diagnostic/command logs
stay under the edition's output directory, in `live/`.

`live.idle_seconds` defaults to 120. One evaluator serializes requests; the latest pending request from the same browser
control panel and item replaces its predecessor. The queue is limited to 64 pending entries. A crash causes one restart;
a further failure returns an offline response. Idle shutdown and server termination stop the evaluator and its Lake
parent. Separate edition servers each own their evaluator: configure only one live edition when the machine permits
only one persistent Lean process.

`live.warm: true` starts Lean when the server starts, never stops it for idleness, and restarts it within seconds if it
dies (after a failed start, once a minute). Use it for the edition being read, so a reader never waits for the load
(about a minute on a quiet machine, several on a busy one). The first answer has its own timeout of nine minutes; later
ones three.

`live.ssh: LABEL` runs Lean on another machine over ssh. LABEL is a host label: `~/.config/reading-edition/hosts.json`
(or the file `READING_EDITION_HOSTS` names) maps labels to ssh destinations, `{"box": "user@box"}`, so the tracked
configuration names a host and never a login; a label not in the file is used as the destination. ssh runs in batch
mode, so the key must already be accepted. The remote machine needs the same toolchain under `~/.elan` and a copy of
the built project at `live.remote_project` (default: the same path as `live.project`). Before each start the server
compares a fingerprint of both copies (`lean-toolchain`, `lake-manifest.json` and every `.olean` of the project's own
build) and refuses a remote copy that differs, so the answers are the local build's. Copy the project again (for
example `rsync -a PROJECT/ HOST:PROJECT/`) after reinstalling a playground. The driver and the concatenated original go
to `~/.cache/reading-edition/live/<hash>/` on the remote; stopping the server stops the remote Lean too.

`GET /api/live/status` gives `state` (`off`, `starting`, `ready`, `busy` or `failed`), `seconds` in that state,
`queued`, `where` (the host label, or `local`), `warm` and the last `problem`. While a request waits, the page asks it
every second and says **Starting Lean on HOST** with the seconds so far during a load, or how many requests are queued.

The page initially shows the pinned default and says **Live evaluation is off**. Opening the dropdown starts a request.
Changing controls shows **Computing…** while retaining the previous output, labelled as such. A failed request restores
the default with the offline notice; control values may differ from that default, so the notice explicitly says which
output is shown. Older responses cannot replace newer ones. The page requests only declared control values, never
arbitrary Lean text. The original source hash and Lean evaluation time accompany every answer.

The extra `live.js` file is copied beside the page. The DOM builder accepts only a small set of ordinary HTML/SVG tags,
attributes and style-object properties, maps React SVG attribute names, scopes marker ids per picture, and rejects
components, event handlers, external URLs and style strings. Pictures, tables and numbers are entirely Lean outputs.
Angle pictures retain the original playground's floating-point-mirror qualification.

### Item-only live outputs and label controls

A live pilot may omit `section` (or set it to null) when it has no source heading.
It still renders in each attached item's Lean playground. A supplied section must exist.
`subset` and `labels` accept a `count` (integer or a Nat control name), `min_size`,
optional `max_size` (default count), and a default list of distinct labels in 1..count.
Subset literals are sorted; labels preserve order. Both produce `List Nat` with
1-based labels; the trusted helper translates to Fin indices. Repeated labels,
booleans, out-of-range values and source text are rejected before queueing.
Checkboxes add/remove labels; ordered lists also have move-earlier/later buttons.
The minimum size must fit every allowed count; counts are limited to 1..64.

## Public export (`editions export`)

`editions export ED --out DIR [--reviewer R] [--public FILE] [--release | --require-certified] [--repo-url U] [--paper-pdf F]`
writes a static, read-only copy of the page for a public site: `index.html` (the data inline), the crops of the
edition's own paper, KaTeX with its licence notice, and `EXPORT.json` (what the marks were made against). It needs no
server and makes no request to one. The edition itself is only read: the build runs in `DIR.work`, removed afterwards
(`--keep-work` keeps it), and nothing is left in `DIR` when the export is refused.

- **Kept:** each statement beside its frozen Lean text, explanations, definitions, diagrams, and for every item the
  reviewer's mark: checked, question or not yet, its date, and "read the proof". A mark made against an earlier version
  of the item says so. Sittings become "parts": their reading plans are left out.
- **Left out:** the log (notes, questions, proposed simplifications), the answers and the changelog, the basis of a
  reading, fingerprints, check boxes, the reviewer switch, playgrounds, live Lean, snapshots, `vscode://` links, every
  local path, the exposition videos, the web fonts and the live script. The definitions and symbol tables keep only
  the entries the page shows: those its statements, check-set closures and interface items name. A scoped edition's
  data holds the whole data set's tables, so the rest belong to its other editions.
- **Cited papers:** crops of a cited paper are replaced by the quotation as text with its citation; a cropped figure
  by its citation and the edition's note. A crop file listed in the edition's `source_crops.json`, or with the same
  bytes as one, stops the export.
- **The paper's source** (`paper.source`, a path in the published tree): the paper's line chips open the repository's
  copy when it is byte-identical to the pinned file. A file the paper inputs that passages cite (an appendix in its
  own file) is pinned in the provenance by its hash, and its lines are linked when the tree holds it beside
  `paper.source`, byte-identical. Otherwise its passages show their pages and crops, unlinked; a release refuses a
  missing or differing copy when `paper.source` is set.
- **The edition's own export data** (`export.data` in `edition.yaml`, not in the settings): `{KEY: {file, reason}}`
  makes the export read `file` in place of `data.KEY`, for content the edition shows its reviewers but not the public.
  The served page is unchanged; a missing `file`
  or `reason` stops the export, and the report lists each override (`data_overrides`). The marks are compared as
  usual, so a file that changes a fingerprinted item shows that item's mark as made against an earlier version.
- **The edition's own export edits** (`export.edits` in `edition.yaml`): a list of `{path, old | pattern, new,
  reason}`. Each path (the settings' path syntax, `id:X` for a list entry) must name at least one text value, and in
  each `old` (literal) or `pattern` (a regular expression, `.` matching newlines) must occur exactly once; it becomes
  `new` (empty deletes it). They apply to the page data after the marks are baked, before the settings' `drop` and
  `set`, so a mark keeps the fingerprint of the record the reviewer read; use them for a reviewed record's public
  wording, and `export.data` for reading aids. Anything else stops the export; the report lists each (`edits`).
  First use: tp3, the author's card "Name none" (2026-11-23).
- **The edition's public narrations** (`export.narrated` in `edition.yaml`): `{root, reason, items_file, inline:
  {player}, code, title, intro, include, exclude, at}`. `root` (relative to `edition.yaml`) is a folder the producer built for
  the public, holding its pages, player and audio under the paths they should have there. Without it, a public page
  has no narration. `items_file` (default `items.json`) and `inline.player` are named inside the folder, and so must
  every page be. The export copies every file of the folder except the default excludes (`include` and `exclude`
  replace them) to `narrated/<its path inside root>`, so no path above the folder reaches the page, and gates each file
  as it gates every other. The items must be the edition's own narrated items, and an edition that plays inline must
  name the public player. `code` lists globs of the producer's own scripts, which are gated as the page's own code
  is, so the settings' `code_exempt` applies to them (a browser property such as `window.parent`); each glob must match
  a file, and every other file, the pages' data among them, is gated as text. `title` and `intro` default to
  `narrated`'s. `at` is the address the producer serves the same folder from, on the page's origin (an `https://`
  address, or a path from the site's root, ending in `/`): nothing is copied, the page names its pages and player at
  that address, and every file is still gated, where it is. A missing `root` or `reason`, or an `at` that is not such an
  address, stops the export; the report lists the copy (`narrated`, with `at`). The contract is in [NARRATED.md](NARRATED.md).
- **Comments worded for release:** a cited span whose published copy is the same code with other comments, over
  as many lines, is located by its code and shown as published; the report lists each (`comment_edited_spans`).
- **Links:** the paper's pages go to `paper.url#page=N`; Lean files go to `<repo-url>/blob/<tag>/<file>#L<line>`, the
  file and line located in the published tree (`lean.tree`) by the extract's text, else the declaration's name, else an
  unchanged line. A file the tree does not hold, or a declaration it cannot place, stops the export, unless the file is
  listed in `lean.unlinked` with a reason (it is then named, not linked). Each published file is compared with the
  copy the marks were made against: identical, or the same code with other comments (`comments_only`), else refused.
- **A library not yet published** (`lean.unpublished`, one line giving the reason): no repository, tag or tree. Every
  Lean file the page cites is named by its place in the library (`prefix_map`, else its path from `lean.root`), shown
  with the reason and linked nowhere; the page still shows each statement's checked text. The setting refuses `tag`,
  `tree`, `map`, `unlinked`, `code_edits` and a repository address beside it.
- **A review note instead of the marks** (`review`): the page then carries no mark, date, count, reviewer or ledger hash. Its overview
  shows `review.note`, then the external reviews listed in `review.external` (`by`, `date`, optional `summary` and
  `url`) or, while there are none, `review.external_none`. The sidebar shows `review.short` (default "Reviewed
  internally · external review pending"), the closing page's table drops its column of marks
  (`conclusion.public_ledger_title` and `public_ledger_intro` replace its heading and intro), and `EXPORT.json` keeps
  only the item count. Release mode still requires certification.
- **Modes:** with `--release` the export is a release: the repository address must be given (or `lean.unpublished`)
  and `--paper-pdf` (the file the site serves) must be the pinned PDF. `--require-certified` is a release that also refuses unless
  `receipt.certify` passes. A release the ledger does not certify (a site may carry the latest version of an edition
  before it is certified) needs `label` in the settings: one line saying where the check stands, shown in the
  overview's review panel. Without either flag the export is a preview (a banner on every page, `noindex`).
- **Label** (`label`): one line, such as "Internally certified." or "Internal certification pending.". A release
  shows no banner: the label opens the overview's review panel, unless the panel's note already says it. A preview
  shows it in its banner at the top of every page, followed by the preview's own line. It passes the text gate.
- **Overview order** (public page): the counts and summary come first; the check set is the last panel.
- **Text gate:** every string and key of the data, then every file written, is checked for absolute and home paths,
  the edition's `receipt.internal` patterns, `vscode://`, `file://` and `api/…` addresses and, when `text_gate.site_gate`
  names the site's `site_gate.py`, its rules. A hit stops the export and is reported with its record. Audited records
  are never edited; a field is left out by `drop` (always) or `drop_if_hit` (only where it hits), each with a reason.

Settings (YAML or JSON; paths relative to `root`): `reader` (`label`, `name`), `paper.url`, `lean` (`tag`, `tree`, `map`:
a JSON `{files: {public path: {source: development path}}}`, `prefix_map`, `repo_url`, `unlinked`, `unpublished`, `code_edits`: `{file, sha256, reason}` for a published file whose code was
edited for release outside the spans the page cites, accepted only at that SHA-256), `page` (replaces
strings of the page configuration), `set` and `drop` and `drop_if_hit` (path syntax: keys, indices, `*`, `id:X`, and
`**/key`), `sources` (`from`, `to`, `reason`, optional `name`: a working source, such as a repository path, replaced by
its public citation in every `source` field and as a `paper_names` key), `pending_labels`, `receipt_config` (the receipts file: `paths` and `internal`), `text_gate` (`site_gate`,
`site_content`, `slugs_dir`, `internal`, `allow`, `code_exempt`), `review` (`note`, `external`, `external_none`,
`short`, `title`, `notice`). The repository address is only ever a parameter.


## Private claims navigator

`navigator: {file: page/claim_coverage.json}` loads a `claims-edition-coverage/v1` map.
It records `edition`, `paper`, `statements_sha256`, `paper_claims_sha256` and `pairs`
(`item_id`, `claim_id`, `coverage`, `reason`). Unknown items and a stale statements hash
fail the build, including when the machine has no navigator configuration. The map's
producer validates that hash (its paper's claims: id, statement, location) and the reviewed
pairings against the registry. Refresh the map when either moves: re-read the pairs of a changed
statement, then update the hash. A claim's status or another paper's edit does not stale a map.

The optional, untracked `~/.config/reading-edition/navigator.json` contains
`{"port": 8780, "path": "/res/site-preview/claims/"}`. Tests or alternate installations
can select a file with `READING_EDITION_NAVIGATOR`, like `READING_EDITION_HOSTS`.
No configuration means no panel. The browser supplies its own protocol and host name.
This panel is a reading aid outside fingerprints, absent from snapshots and public
exports; it changes no claim status or support relation.


### Main-result navigation

`page.main_results` optionally adds grouped shortcuts above the sittings. Each
entry has a `title` and nonempty `links`, each with an existing item `id` and a
plain-text `label`. For example:

```yaml
page:
  main_results:
    - title: Limit laws
      links:
        - {id: thm-limit, label: The limit theorem}
```

A link may also carry a `number` (for example `Theorem 1`), shown before the
label when the item's record has no result number of its own; an edition of proof
claims takes the number from the record.

Groups are numbered, show completion counts and start collapsed. Selecting an
item opens its group. Links display the existing item's
number and share its route, current state and review mark with the sitting link.
The groups do not add items to the reading order, totals or check set, and do not
change item fingerprints. Unknown or repeated shortcut IDs fail the build.

`page.sittings_heading` optionally replaces the default numbered sittings heading
(for example, `Detailed sittings`); it does not change the sittings themselves.
