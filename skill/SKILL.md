---
name: reading-edition
description: Use for reading editions, the local pages that put each formal statement of a paper beside its frozen Lean text with a review ledger per reviewer. Use it whenever someone mentions a reading edition, sends a question about one of its items (usually by message, often with a screenshot), asks you to answer it, rebuild, serve or refresh an edition, add a reviewer, export a ledger, or set up an edition for another paper with a Lean formalization.
---

# Reading editions

A reading edition is one paper's formal statements, each shown beside its frozen Lean text. Every extract is verbatim
and hash-pinned; readable restatements are tied to the proved theorems by the kernel; examples and diagrams are computed
by Lean. Reviewers work through it in sittings and mark each item **Checked**. The page no longer takes notes
or questions; those already in a ledger
stay on their items with their answers. Reviewers say whether they also read the proof and whether they read the item
independently or with the edition's reading aids.

The engine is the `reading_edition` package (this repository); `editions` is its command. An edition is a directory with
`edition.yaml` ([config reference](https://github.com/LearnedResponseLabs/reading-edition/blob/main/docs/CONFIG.md)), its data ([data reference](https://github.com/LearnedResponseLabs/reading-edition/blob/main/docs/DATA.md)), `READING_ORDER.md`, `notes.json` (answers) and
`ledgers/<handle>.json` (one per reviewer; [ledger reference](https://github.com/LearnedResponseLabs/reading-edition/blob/main/docs/LEDGER.md)). Editions are found under the roots in
`$READING_EDITION_PATH` or `~/.config/reading-edition/roots`.

| Command | What it does |
|---|---|
| `editions list` | Every edition: items, each reviewer's marks, unanswered notes, pin status, running servers. |
| `editions export ED --out DIR [--public FILE] [--release \| --require-certified]` | A static, read-only public copy of the page with the reviewer's marks baked in and no log, server or editor links ([config reference](https://github.com/LearnedResponseLabs/reading-edition/blob/main/docs/CONFIG.md), Public export). |
| `editions questions [ED] [--all]` | Every logged note with no answer yet, oldest first, with its item and reviewer, plus unsent drafts. A note counts as answered when an answer quotes it verbatim; answers pair one to one, as on the page. Each is a **question** (logged with status question, or reads as one), a **simplification** (logged as one) or a **comment**. |
| `editions show ED ITEM` | The item's Lean text and location, paper anchors, reading aid, definitions, what it rests on, its watch-for list, every reviewer's mark and log, and the answers. |
| `editions answer ED ITEM --question Q --text-file F` | Appends an answer to `notes.json`, refusing any change to existing lines, then rebuilds. Pass the logged note verbatim as `Q`; that is how it is paired. |
| `editions stale [ED]` | Marks made against an earlier version of an item, with what changed, and whether the pins still hold. |
| `editions ledger ED [--json]` | Every reviewer's marks side by side, disagreements first; `--json` for the exportable record. |
| `editions receipt ED [--reviewer R] [--reader-name N] [--read-proof] [--out F] [--release-tag T] [--released L=P]` | The release receipt (JSON plus a Markdown summary): each item's mark, the fingerprint it was given against and whether that is current, the pinned paper and every Lean file an item cites, the reader, the time and the ledger's SHA-256. `--release-tag` checks those Lean files against a tag; `--released` records the shipped files, with the source's diff from the checked text. No notes. Exit 0 iff certified. |
| `editions rebuild ED [--crops]` | Rebuilds the page; `--crops` remakes the typeset crops first (needed after the paper changes). |
| `editions serve ED [--reviewer R] [--port P] [--host H]` | Starts the server for a reviewer if it is not running, and prints the URL. It listens on 127.0.0.1 unless `--host` says otherwise (0.0.0.0, or a tailnet address, to read on a phone). |
| `editions snapshot ED ITEM [--out F] [--reviewer R]` | The whole item, with the reviewer's check and notes, as one PNG (the page's **Copy as image** and **Save as image** buttons do the same). Uses the reviewer's running server, or a temporary one. |
| `editions playground ED [NAME ...] [--reset [--all]]` | The Lean playgrounds the page opens, each original, edited by the reader, or not installed here. `--reset NAME` copies the original back over the reader's copy (the edited one is kept as `NAME.bak`); `--reset --all` resets every edited one. The served page has the same "Reset to the original" button. |
| `editions init DIR` | Writes a commented `edition.yaml`. |

## Answering reviewers' notes

Questions now arrive by message, often with a screenshot. Older ledgers still hold logged notes, so look there too when
one is mentioned. To keep an answer on its item, record it with `editions answer`.

1. **Find it:** `editions questions`. Comments matter too. A comment like "the filtered map appears to correspond" may
   deserve a one-line confirmation. A proposed simplification deserves a check: is it equivalent, and is it simpler?
2. **Read the item:** `editions show ED ITEM`, then the Lean itself: the frozen statement, the definitions (unfolded),
   and the proved theorem with its uses (grep the project for the definition's name). Read the paper passage too.
3. **Settle it by computation, not from memory.**
   - An exhaustive small-case check in Python for "is X equivalent to Y?" and "is this condition redundant?".
   - `#eval` in Lean for what a definition computes.
   - Counterexamples with concrete numbers.
   - Before stating what Lean covers, find the theorem.
4. **If the answer is a small lemma** (an equivalent form, a sharper reading), you may prove it in a **new standalone
   module**. Never edit the frozen statements or the definitions. Compile it without disturbing a reviewer's open
   editor (a scratch copy against a built library of the same commit), and check `#print axioms`.
5. **If the note shows a real gap** (the Lean statement does not say what the paper says, or an interface claim is
   unproved), it is a finding. Say so plainly to the paper's author.
6. **Write the answer** in a text file, then run `editions answer`.
   - Lead with the direct answer, then the reason, then a concrete instance with numbers.
   - Name every Lean lemma with its file, and say which facts are kernel-checked and which are only checked by script.
   - For a defining equation proved by `rfl`, explain the modelling claim the line displays, not the tautology.
7. **Tell the reviewer** the same answer, shorter, and that a reload shows it.

## Reviewers

Each reviewer gets their own server and ledger: `editions serve ED --reviewer HANDLE` (a free port is chosen). Use
handles, not names, in any ledger that may be published. The page shows other reviewers' marks on each item; 
`editions ledger` shows coverage and disagreements. Never write in another reviewer's ledger.

A release ships the reader's **receipt** (`editions receipt`, [ledger reference](https://github.com/LearnedResponseLabs/reading-edition/blob/main/docs/LEDGER.md)). It is certified when the pins are current, every item is marked checked, no mark is stale and no question is unanswered. It carries marks, times and the ledger's hash, never notes. The reader's display name comes from `ledgers.names.<handle>` or `--reader-name`, only with the reader's consent; otherwise the handle. Its paths are public: `receipt.paths` maps internal prefixes to the release bundle's names, and a receipt that still holds internal text is refused unless `--draft`.

## When the paper or the Lean changes (refresh)

`editions list` and `editions stale` report `pins: CHANGED` when a pinned file moved. The page cannot rebuild then, and
the server keeps showing the last good build. Tell the reviewers before they read on. Then:
1. Rerun the extraction for the changed records.
2. Rerun the edition's check script; every control must still fail.
3. Audit the changed records.
4. `editions rebuild ED`. Running servers pick up the rebuilt page on their next request, with no restart: they read
   the page's items and fingerprints again whenever the page file changes.
5. Run `editions stale ED` and tell each reviewer which items need re-checking. Marks on items whose fingerprint did not
   change stay valid; a change confined to proofs touches no fingerprint.

Never edit a pin to make a build pass.

## When a formal bridge lands for an item

A later Lean result can settle part of an interface item, hypothesis or unformalized step: a transcription of the cited
source's definitions, and a theorem tying the item to it. Add it under `bridges` in `edition.yaml` ([config reference](https://github.com/LearnedResponseLabs/reading-edition/blob/main/docs/CONFIG.md)),
with a pin per file and, for a non-interface item, a dated `status`. Do not edit the extracted records.
- The bridge's text enters the item's fingerprint, so earlier marks on that item go stale. Say so to the reviewers
  before rebuilding, and let them decide.
- Update the item's dated interface status too, so the page says what is left to read.

## Setting up an edition for a new paper

1. **Confirm the prerequisites:**
   - the paper's TeX and tracked PDF, and the paper's own mapping of formal statements, if it has one;
   - the Lean project's frozen statement modules, the definitions they import, and the permitted axioms;
   - cached copies of the published sources the hypotheses cite, outside the repository.
2. `editions init editions/<paper>` and fill in `edition.yaml`.
3. **Extract the data** with [edition_worker_prompt.md](edition_worker_prompt.md), filling every placeholder. This is careful,
   long work; give it to an agent, then audit:
   - rerun its check script, and confirm that every control fails;
   - with your own script, find every Lean extract verbatim in its file and every paper extract in the TeX;
   - read the readable restatements: each must be a single term applying the proved theorem.
4. **Build:** `editions rebuild ED --crops`, then `editions serve ED`. The build fails if an item is in no sitting, or if
   a statement comes before the defining equation of a definition it uses; reorder the sittings then. Check one desktop
   render and no horizontal overflow at 390 px.
5. **Layout that worked:** statements (paper beside Lean) directly under the check box, and reading aids below; a
   classification of the frozen theorems on the overview (`theorem_classes`); typeset crops with the LaTeX underneath,
   PDF and `vscode://` links.
6. **Optional additions:**
   - related material per item (`related`): chapters of exposition videos, named by chapter title so a retimed
     video fails the build, and other links;
   - a framing panel for every defining equation (`framing`);
   - diagrams drawn from Lean's own evaluations (`diagrams`), including redraws of a cited paper's figure or definition,
     with `cites`;
   - links to cited papers (`sources`);
   - the semantic dependency report (`semantic`).

## A minimal edition

When a paper is new and its Lean formalization has not started, a minimal edition is enough to read it result by
result. It has three parts.

- **Items are the paper's main results.** Supporting lemmas stay in the PDF.
- **A Lean statement matching each result; a proof is optional.**
  - Write one proposition per result (`def name : Prop`) with the definitions it needs, compiled against Mathlib with
    no message, no `sorry` and no axiom.
  - List the choices each statement makes where the paper leaves one open, and say what part of the result it does
    not state. Show it facing the paper's statement (`bridges`).
  - Prove one small fact that exercises the definitions on a concrete case. With nothing else proved, a sign error in
    a definition gives no error from Lean.
  - Say on the overview that the statements are not proved.
- **An interactive figure for each result** (`explore`), led by a plot or geometric figure that a continuous slider
  visibly moves, with its controls on screen and no inner scroll.
  - A figure shows samples. Label ranges and maxima as sampled and name the grid.
  - Never read exactness off a drawing: a blank chart, or a number below a display threshold, is not a zero, and one
    entry on one slice is not a statement about all of them. State the threshold the drawing uses.
  - Say that a figure does not establish the result.
- **A main results section:** `page.main_results` (grouped links to the items) and an overview summary that states
  each result in plain words, hypotheses included, with a link to its item.

Left out unless asked for: supporting results as items, Lean proofs, narrated comparisons, playgrounds and a public
export. Have someone other than the writer compare each Lean statement with the paper before the edition is relied on.

## Rules

- **An edition is a reading aid.** It changes no claim in the paper. Findings go to the paper's author.
- **An answer is visibly an answer.** Never rewrite the extracted records to absorb one.
- **Diagrams are drawn only from values Lean printed**, by a script that also checks the convention it shows.
- **Mathematics in prose is typeset.** Anything that is not Lean code or LaTeX source shows its mathematics through
  KaTeX: write new prose with `$…$` and Lean names in backticks, and give audited records typeset versions in the
  typeset table instead of editing them. Run `editions mathcheck ED` after every change to an edition's prose: no
  KaTeX error, no stale entry, and every remaining candidate either typeset or listed as `plain`.
- **Cited papers stay outside the repository.** The server serves the cached copy; never commit third-party full text.
- **Ledgers belong to their reviewers.** Commit or publish one only when its reviewer agrees.
- **Playgrounds are the reader's to play with.** The page opens a copy outside the repository; what a reader types
  there is never tracked or committed, and the tracked source stays the original. Never commit, copy back or "fix" a
  reader's edits, and never reset their copy unasked: they reset it themselves from the page, or ask.
- **The servers belong to the reviewers.** `editions serve` only starts a missing one. Restart a running
  server only when its code changed. A rebuild needs no restart.
- **A server has no login.** Anyone who can reach its port reads the page and the cached papers and writes that
  reviewer's ledger. Listen beyond 127.0.0.1 (`--host`) only when the reviewer asks, and only on a private network.
