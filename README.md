# reading-edition

**Human review for formalized mathematics.** A Lean proof certifies a Lean statement. Whether that statement is the
theorem a paper means is a question about interpretation, and only a person can settle it: that the definitions encode
the paper's objects, that the hypotheses say what the cited results say, that nothing the paper proves by hand was
silently assumed. As more mathematics is formalized, much of it with machine help, that human reading becomes the
part that needs tools.

A reading edition is such a tool. It puts every formal statement of a paper beside its frozen Lean counterpart, with
the definitions it uses, worked examples computed by Lean, and the assumptions that connect the two. Each reviewer
marks every item checked or questioned in a versioned **review ledger**, which records what each person actually
checked and flags a check as stale when the text it was made against changes. A finished edition can be exported as a
static, read-only page for the public.

![Synthetic comparison: narration beneath the check, statements on the left and an explainer beside them](docs/screenshot.png)

The screenshot uses only the synthetic narrated example below.

## What a reviewer sees

One page per edition, served locally. Items are grouped into sittings of about an hour, in dependency order: no
statement appears before the definitions it uses. Each item shows:

- the paper's passage, as typeset (cropped from the PDF) with its LaTeX source, and the frozen Lean text, on facing
  pages, both verbatim and hash-pinned;
- the definitions it uses, a readable restatement tied to the proved theorem by the kernel, and diagrams and examples
  computed by Lean on the paper's own instances;
- where a mis-formalization would hide, and what the statement rests on (interface readings, hypotheses taken from
  published results, steps not formalized);
- the reviewer's check: **Not yet / Checked / Question**, "I also read the proof", whether they read it independently
  or with the edition's reading aids. Notes already in a ledger's log stay on the page with their answers; the page no
  longer takes new ones (the author asks by message instead).
- **Narrated comparisons:** caption or audio beats beneath the check box, with written and Lean statements on the
  left and an explainer beside them. Row-by-row playback can wait for each Lean block to be checked. An iframe panel
  is also available. The engine ships the narration player; the edition supplies each item's page data, a live figure
  and any audio. See [the contract](docs/NARRATED.md) and the [synthetic example](examples/narrated/README.md).
- **Related material:** chapters of exposition videos (played inline at the chapter) and other links, per item.
- **Copy as image / Save as image:** the whole item, with the check and notes, as one PNG (rendered by the local server
  in a headless Chromium-based browser; needs `pip install playwright`).

## The ledger

Every reviewer keeps a separate ledger (`ledgers/<handle>.json`). Each mark carries a **fingerprint** of what was judged:
the frozen statement, the text of every definition it uses, and the paper passage. Proofs are not fingerprinted. If any
of these changes, the mark is shown as stale, with what changed, until the reviewer re-checks it. `editions ledger` sets the
reviewers side by side.

`editions ledger ED --json` exports the combined record: per item and reviewer, the status, the time, whether the proof
was read, the basis of the reading, staleness, and the counts of notes and simplifications. Reviewers appear by handle.
See [docs/LEDGER.md](docs/LEDGER.md).

## Quickstart

```sh
pip install -e .                                 # or run bin/editions from a checkout (needs PyYAML)
export READING_EDITION_PATH=$PWD/examples        # where editions live (or list roots in ~/.config/reading-edition/roots)
editions rebuild toy                             # build the toy edition's page
editions serve toy                               # http://127.0.0.1:8765/  (reviewer "author")
editions serve toy --reviewer bob --port 8766    # a second reviewer, with a separate ledger
editions serve toy --host 0.0.0.0                # read on a phone or another machine (private networks only)
editions list                                    # marks, unanswered notes, pins, servers
editions ledger toy                              # reviewers side by side
```

The toy edition (`examples/toy/`) has one definition, one theorem and one unformalized remark. Its `extract.py` stands in
for the extraction step.

## Setting up an edition for a paper

An edition is a directory with an `edition.yaml` and its data. It can live beside the paper (`editions/<paper>/` in the
paper's repository, with this package installed by pip or as a git submodule), or in a separate collection of editions.

1. `editions init editions/mypaper` writes a commented `edition.yaml`. Point it at the paper's TeX and PDF and the Lean
   project.
2. **Extract the data** (`edition/statements.json`, `interface.json`, `hypotheses.json`, `unformalized.json`) and write
   `READING_ORDER.md`. This is careful work, best given to an agent with the extraction prompt in
   [skill/edition_worker_prompt.md](skill/edition_worker_prompt.md) and then audited. Every extract is verbatim and
   hash-pinned; [docs/DATA.md](docs/DATA.md) has the schema.
3. `editions rebuild mypaper --crops` checks every pin and the dependency order, crops the typeset passages
   (`pdflatex`, `pdftoppm`, `pdftotext`, Pillow), and builds the page. Then run `editions serve mypaper`.

Install the general [reading-edition skill](skill/SKILL.md) for Claude Code or Codex:

```sh
editions install-skill --client claude --project /path/to/project
editions install-skill --client codex --project /path/to/project
editions install-skill --client codex --user
```

Project installs go to `.claude/skills/reading-edition` or `.agents/skills/reading-edition`. User installs go to
`~/.claude/skills/reading-edition` or `${CODEX_HOME:-~/.codex}/skills/reading-edition`. Omitting both scope flags uses
the current project. Existing skills are refused unless `--force` is given, and every written file is printed.
The skill helps an agent set up editions, find logged questions, answer them and refresh changed sources.

## Commands

| Command | |
|---|---|
| `editions list` | every edition: items, each reviewer's marks, unanswered notes, pin status, servers |
| `editions questions [ED] [--all]` | reviewers' notes with no answer yet |
| `editions show ED ITEM` | one item's context, marks and answers |
| `editions answer ED ITEM (--question Q \| --note-at T) --text-file F` | record an answer beside a reviewer's note, then rebuild. `--note-at` names the note by its timestamp (from `editions questions`), so the answer file carries no copy of the note; use it when the note holds text that must not be committed |
| `editions stale [ED]` | marks made against an earlier version of an item, and what changed |
| `editions ledger ED [--json]` | every reviewer's marks side by side; disagreements first |
| `editions rebuild ED [--crops]` | rebuild the page |
| `editions mathcheck ED [--typeset F ...] [--list] [--dump F]` | prose with untypeset mathematics, KaTeX errors and the typeset table's state, from every view rendered headless (a scratch build) |
| `editions serve ED [--reviewer R] [--port P] [--host H]` | serve the page for one reviewer; on 127.0.0.1 unless `--host` names another address (the server has no login) |
| `editions snapshot ED ITEM [--out F] [--reviewer R]` | the whole item, with the reviewer's check and notes, as one PNG |
| `editions changelog ED [ITEM ...] --text T --commit C` | record what changed in an item and why; the re-check box shows it, and a re-check copies it into the reviewer's log |
| `editions playground ED [NAME ...] [--reset] [--all]` | the Lean playgrounds the page opens and whether the reader has edited them; `--reset` copies an original back (the edit is kept as `.bak`) |
| `editions receipt ED [--reviewer R] [--read-proof] [--release-tag T]` | what one reader checked, against which text, for a release, and whether that certifies the edition (see `receipt.py`) |
| `editions export ED --out DIR [--release \| --require-certified] [--repo-url U] [--paper-pdf F]` | a static, read-only page for a public site: statements beside their Lean, links to the public repository; no notes, log or local paths |
| `editions init DIR` | write a starting `edition.yaml` |
| `editions install-skill --client {claude,codex} [--project DIR \| --user] [--force]` | install the general agent skill |

## Status

Version 0.1. The working edition is served locally, one server per reviewer, and links to files in the local checkout
(editor links, the PDF). `editions export` writes the public form: static files, no server, with links to the paper's
public copy and to the Lean repository at its tag. Hosting a working edition for outside reviewers is not built yet.

A public export carries narrated comparisons only from a folder the edition built for the public
(`export.narrated`), copied into the export or served from an address of its own. Narration is a reading aid,
separate from review certification. Try it with `editions rebuild narrated` and `editions serve narrated`
using the same example root as the quickstart; open `INT1` for rows or `S01` for the panel.

Companion tool: [**kwisatz-skills**](https://github.com/LearnedResponseLabs/kwisatz-skills) — briefs, work lanes and release checklists.

See [SECURITY.md](SECURITY.md) for private vulnerability reporting and the local server's trust model.
[Validation notes](docs/VALIDATION.md) record the checks, reproduction commands and remaining limits.

## License

Apache-2.0. See [LICENSE](LICENSE).
