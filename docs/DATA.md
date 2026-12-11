# Edition data

The data is extracted once per edition, by hand or by an agent with
[skill/edition_worker_prompt.md](../skill/edition_worker_prompt.md), and audited. Every extract is verbatim and every
source file is pinned by its SHA-256, so the build can refuse a page whose text has drifted from the repository.
`examples/toy/extract.py` produces a complete minimal set.

## edition/statements.json

```text
{
  "title", "reading_aid_notice", "schema",
  "pins": {key: {"path", "sha256"}},          # path relative to root (or to the edition); checked at every build
  "counts": {...},
  "anchors": {Axxx: {"tex_file", "tex_sha256", "line_start", "line_end", "text", "page", "page_end", "label"}},
  "definitions": {name: {"kind", "file", "line_start", "line_end", "file_sha256"}},   # file relative to lean.root
  "examples": {EXnn: {"title", "paper_value", "lean_output": [lines]}},
  "mathlib_notions": {name: plain sentence},
  "symbol_table": {lean name: {"paper", "lean_defined", "paper_defined"}},
  "statements": [record, ...]                  # in the paper's order
}
```

**An anchor in a file the paper inputs.** `tex_file` is a path relative to `root`. It is normally the paper's TeX file.
It may instead name another file in the paper's directory that the paper inputs, such as an appendix written to its
own file. The build then requires the anchor's `text` to equal exactly those lines of that file, and the page opens
that file at the anchor's lines. `editions rebuild --crops` crops those lines through SyncTeX, so list the file under
`crops.copy`. The public export pins the file by its hash, as it pins the paper's own file, and links its lines
only when `paper.source` is set and the published tree holds the file beside it, byte-identical.


A statement record:

| Field | |
|---|---|
| `id` | `S01`, `S02`, … |
| `kind` | `theorem`; `fixture`, a frozen theorem about a named instance, treated as a theorem; `control`, a frozen theorem that refutes a tempting variant (often a negated universal statement), also treated as a theorem; or `example` for a defining equation proved by `rfl` |
| `status` | optional: `proved_compared`, `proved_kernel`, `open`, `false` or `not_claimed`. The last three skip the proof lookup and show a notice in place of the placeholder note; absent means proved, as before. |
| `status_note`, `counterexample` | optional: a note replacing the default status notice, and for a `false` record the pinned counterexample (`{name, file, line_start, line_end, file_sha256, text}`), shown verbatim. |
| `lean_name` | the declaration name; for a defining equation, `example #k (defining equation of NAME)` |
| `appendix_paragraph` | where the paper maps it |
| `lean` | `{file, line_start, line_end, file_sha256, text}`, the frozen text, verbatim |
| `paper_anchors` | `[{anchor, role, page}]`, references into `anchors` |
| `published` | optional `[{source, number, page, quotation, note}]`: the published results the statement formalizes, quoted from the source (`$…$` in a quotation is typeset). In an edition without a paper they take the paper's column, and every statement needs one. Covered by the fingerprint (source, number and quotation). |
| `definitions_used` | the non-library definitions it uses, transitively |
| `rests_on` | `{summary, hypotheses: [H…], interface: [INT…], unformalized: [UF-…], see_also}`. The optional `see_also: [INT…]` lists related items the record links beyond what it rests on. The page shows them on a separate line, and the check set does not count them. |
| `reading` | `{text}`: the statement in the paper's notation, a reading aid |
| `readable_restatement` | `{text, line_start}` when a readable form is tied to the proved theorem by the kernel, else `{reason}` |
| `symbols`, `mathlib_used`, `examples` | keys into the tables above |
| `watch_for` | where a mis-formalization would hide in this statement |
| `solution` | optional `{file, line}`, the proved declaration (file relative to `lean.root`). Without it the proof is looked up by the theorem's short name, which is ambiguous when two namespaces share one. |

The fingerprint of a statement covers `lean.text`, the text of each definition in `definitions_used`, the text of
each anchor, and each published statement. The reading aids are not covered.

## edition/interface.json, hypotheses.json, unformalized.json

Each is `{title, reading_aid_notice, pins, items: [...]}`. Item ids must be unique across the edition.

- **Interface items** (`INT1`, …) are definitions whose match with the paper is checked by hand:
  - `{id, title, lean: [{name, file, line_start, line_end, text}], paper: [anchor], <published>: [{source, number, page,
    quotation, note}]}`;
  - `worked_comparisons: [{example, title, comparison}]`;
  - `author_must_check_by_hand: [text]`.
  - `definition_names: [name]`, optional: the definitions the item reads. A statement's definitions panel, and its
    symbols table where a symbol names a definition, link each definition to the items where it is read and their
    sittings: its defining equation (an example whose Lean name is "defining equation of X"), every interface item that
    lists it here, and every interface item whose `lean` quotes it by name. Most editions need no list: the quotes give
    the links.

  The published-sources field is named by `page.interface_published_field`.
- **Hypotheses** (`H1`, …) are hypotheses of the formal statements that stand for published results:
  `{id, name, lean, paper, published_results: [{source, number, page, quotation}], where_the_paper_use_differs_in_form,
  author_must_check}`.
- **Unformalized items** (`UF-…`) are steps the paper proves and the formalization does not:
  `{id, item, proved_in_paper: [{label, pages, line_start, line_end}], thm_main_depends, position, note}`.

The fingerprint of these items is the whole record without its location fields: line spans and a label's line, pages and page checks, file hashes and the record's own digest (`LOCATION_KEYS` in
`build.py`), so a revision that only moves the paper leaves it unchanged.

## edition/claims.json (an edition of proof claims)

An edition of a paper with no formalization reads the paper's numbered results one at a time, each with the paper's
own proof: a proof claim. Such an edition needs no `statements.json` and no `lean:` (the build reads an empty
statements file when `data.statements` is unset and the claims file exists), but it needs the paper.

`{title, about, pins: {key: {path, sha256, ...}}, counts, items: [...]}`, each item:

`{id, label, kind, number, title, statement: {line_start, line_end, pages}, proofs: [{title, line_start, line_end,
pages}], uses: [id], claims: [{row, status}]}`

- `kind` is `theorem`, `proposition`, `lemma`, `corollary`, `conjecture`, `hypothesis` or `claim`. A conjecture or a
  hypothesis has no proofs, and the page says so.
- **Spans are checked at every build.** The statement span must open `\begin{<kind>}` and hold `\label{<label>}`; each
  proof span must open `\begin{proof}` or a heading `\section{Proof…}` (or `\subsection`, `\subsubsection`). A
  revision that moves the paper therefore fails the build until the spans are redone. Every id in `uses` must be an
  item of the edition.
- **Pins** are checked like the statements' pins; record the paper's TeX file, its PDF and anything else the records
  come from. Extra keys in a pin (the paper's own path, a commit) are kept and not read.
- `pages` ("10" or "10-11") are the printed pages. The crop step crops a claim span on those pages only (see
  [CONFIG.md](CONFIG.md#crops-of-the-typeset-paper)), so get them from the printed text, not from SyncTeX alone.
- `uses` are the items the statement and proofs cite, in order of first mention: the page lists them as "Results it
  cites", and the reverse as "Results that cite it".
- `claims` are rows of the paper's claims table that name the result, with their status, shown on the item.
- `number` is the paper's number; ids should be the paper's labels (`thm:scale` → `thm-scale`), so a draft that
  renumbers the paper keeps every mark on its result.

**What the reader judges.** The fingerprint's parts are "the statement" (its text), "the proof" (or "proof 1",
"proof 2", …: each proof's text) and "the item's record" (`id`, `label`, `kind`, `title`, `uses`). Locations, the
number and the claims rows are left out, so a draft that only moves or renumbers results leaves the marks standing,
and a status change in the claims table does not ask for a re-check. A formal bridge on the claim (`bridges` in
[CONFIG.md](CONFIG.md#formal-bridges)) adds a part for each Lean declaration it shows. "I also read the proof" on a
proof claim means the paper's proof.

## changelog.json

`{"entries": [{id, at, items, text, commit, fp}]}`, written by `editions changelog`: what an editor changed, in which
items, when and in which commit, with each item's fingerprint after the change. The page shows a stale mark the
entries it has not seen, and a re-check copies them into the reviewer's log ([LEDGER.md](LEDGER.md)). Outside every
fingerprint.

## READING_ORDER.md

See [CONFIG.md](CONFIG.md#sittings).

## notes.json

`{"notes": {item: [{date, question, text}]}}`, written by `editions answer`. An answer is shown beside the reviewer's
logged note whose text equals `question` (ignoring case and spacing), one answer per note.

## pairs.json

`{"title", "notice", "items": {ID: {"rows": [...], "unplaced": {NUMBER: WHY}}}}`, optional (`data.pairs`), for interface and
hypothesis items whose written and Lean sides would not otherwise line up. The item's page then shows one row per written
statement, in place of its two facing pages. A row is:

- `label`, and `written`: a string or a list of paragraphs, with `$...$` mathematics and `code` spans;
- `lean`: a list of `{"name": DEFINITION}` or `{"statement": ID}`, each with optional `"marks": [TEXT]`. The text shown comes
  from the records. A statement may be out of the edition's scope. Each mark must occur in the text verbatim, and is boxed;
- `also` (optional): further statements in the row's form, `{ID: MARK}` with MARK verbatim in that statement's Lean, or
  `{ID: {"none": WHY}}` when its own text holds no such clause. They are listed under the row's Lean, in a closed box;
- where it stands, at least one of `paper` (in an edition with a paper: the item's own paper passages the row reads, 1-based in
  record order, shown as the left page shows them), `published` (`number`s of the item's own published entries; entries sharing a number
  are `NUMBER #1`, `NUMBER #2`, in record order), `sources` (further passages,
  in the form of a statement's `published` entries, cropped like them) or `no_published` (why there is none).
- `elsewhere` (optional, `true`): the row is not part of the item's comparison. An item that is a class of statements keeps on
  its rows what its own sitting reads, and marks the rest of the class. Such a row shows in a closed box in the item's related
  section, by statement and clause, with its passages. Its marks, its statements and its passages are checked like any row's, and
  it counts toward the coverage rule below. An item must keep at least one row that is not `elsewhere`.
- `relation` (optional): how the row's Lean stands to each of its passages, one `{"passage", "kind", "note"}` per passage in
  the order shown, `published` first and then `sources`. `passage` is the entry's `number`. `kind` is `whole`, `more general`,
  `part`, `special case`, `related` or `not compared`, and any kind but `whole` needs a `note` saying what. An item that uses it
  uses it on every row with a passage. The build checks the form only: the comparison itself is a reader's.
  A row keeps only the passages it compares (`whole`, `more general`, `part`, `special case`). `related` and `not compared` passages, and the record notes of kept passages, go to the item's numbered section of related passages and notes, and the row links to them by number.

An item may set `"form": "binders"` (default `"rows"`), for an item that is one condition, such as a hypothesis: the comparison checks the condition against its source, rather than the whole statement containing it. Each row then shows its passages open on the left with its `written` text below them as the discussion, and on the right only the marked clauses, each under a link to its statement; a definition is shown whole. Each such row needs a passage (`paper`, `published` or `sources`), and each statement on it at least one mark.

An item's paper passages that no row reads go in `unplaced_paper`, `{N: WHY}`. The build fails on a Lean definition of the item with no row, a paper passage neither in a row nor in `unplaced_paper`, a statement the record's `author_must_check` names or whose
`rests_on` lists the item with no row, a published entry neither in a row nor in `unplaced`, or a row that does not say where it stands. Reading aids, outside
every fingerprint.

An item's `left_out`, `{STATEMENT: WHY}`, names statements that rule would require and that its rows deliberately leave
out: a public version's rows, which leave out comparisons the edition's own page keeps (tp3's `pairs.public.json`,
named for exports by `export.data`, 2026-11-23). Each must be one the rule requires and shown by no row, with a reason;
the page does not show the field.

## explanations.json

`{"title", "notice", "items": {ID: {"says", "lean", "background", "sources", "base"}}}` (`data.explanations`): plain-language
explanations, shown at the top of an item's left page, facing the Lean. `says` (required), `lean` (how to read the Lean
text) and `background` (where the result comes from, what uses it, what to check by hand) are a string or a list of
paragraphs, with `$…$` mathematics and `` `code` `` spans. `sources` are published passages in the form of a
statement's `published` entries; `editions rebuild --crops` crops them like the others. `base` (optional) names the item a
variant lightly modifies: its `says` refers to the base and gives only the difference, and the page folds the variant's
`watch_for` notes that repeat the base's word for word under one line naming the base. Reading aids, outside every
fingerprint: adding or changing one never makes a mark stale.

## Mathematics in prose, and the typeset table

Every string the page shows as prose (anything outside Lean code, LaTeX source and quotations) is typeset where it
carries `$…$` (inline KaTeX) or `` `code` `` spans. New prose is written that way: mathematics in `$…$` with standard
KaTeX commands (no paper macros: `\operatorname{Gr}`, not `\Gr`), Lean names and Lean terms in backticks, item ids,
LaTeX labels, page and section numbers as plain text.

Records already audited keep their text. Their typeset versions live in a **typeset table** (`typeset.file`, one file
or a list): `{"entries": {KEY: TEXT}, "plain": [KEY, ...]}`. `KEY` is the first 16 hex digits of the SHA-256 of the
string as the records hold it (`build.text_key`); `TEXT` is the same words with the notation typeset. `plain` lists
strings reviewed and found to need nothing. The build replaces each string that has an entry, after the fingerprints
are computed, so a typeset version changes no mark. An entry applies only while its record reads exactly as when it
was typeset: a changed record shows as it now reads, and `editions mathcheck` lists the entry as stale. Quotations,
paths, Lean names and code fields are never replaced.

## Live declarations and defaults (`live.file`, schema 1)

The JSON has `source` (relative to the edition's repository root), `source_sha256`, `helper` (relative to this JSON),
`helper_sha256`, `pilots`, and `attachments` (item id to a list of pilot keys). Source and helper are trusted edition
files. The server concatenates their pinned bytes in its output directory; it never imports the reader's installed
copy. Each pilot has:

- `title`, `notice`, `section`: the source heading beginning `/-! ## <section>`, and visible prose;
- `expression`: a Lean expression returning JSON, with named placeholders `{control}`;
- `controls`: typed controls, keyed by placeholder name;
- `precomputed`: `{output, source_sha256, recipe_sha256, evaluation_ms}` at the declared defaults.

A control has `label`, `type`, and `default`. Supported types:

| Type | Required declaration | Accepted request value |
|---|---|---|
| `number` | `lean_type`: `Nat`, `Int`, `Float` or `ℚ`; `min`, `max`, positive `step` | finite JSON number, in range and on the step grid; naturals must be nonnegative integers |
| `numbers` | the numeric fields above and fixed `count` | list of exactly that many valid numbers |
| `permutation` | `count`: a fixed integer or the name of a `Nat` control | integer list containing exactly 1 through the count, each once |
| `choice` | `options`: `[{id, label, literal}]` | one of the listed ids; only the edition's trusted Lean literal is inserted |

Booleans, strings in numeric controls, nonfinite numbers, extra or missing controls, and malformed permutations are
rejected before queuing or command recording. Numeric literals are written by the server with type annotations;
rationals use an exact numerator and denominator. The recipe hash is SHA-256 of canonical sorted compact JSON holding
`source_sha256`, `helper_sha256`, `expression` and `controls`. The default output is required and remains outside item
fingerprints. The client also checks source and recipe hashes on live replies.

A pilot may also have `presets`, a choice of starting examples on one pilot: a list of at least two
`{label, values, precomputed}`, where `values` names every control. Exactly one preset has the declared defaults and
omits `precomputed`, using the pilot's own default. Each other one pins `{output, source_sha256, recipe_sha256,
evaluation_ms}`, with `recipe_sha256` the SHA-256 of canonical JSON holding the pilot's recipe hash as `recipe_sha256`
and the preset's `values` (`live.preset_hash`), computed by Lean as the default is. A build refuses a missing, stale or
malformed preset. The page shows the presets as buttons above the controls: a button sets every control and shows that
preset's pinned output, with no Lean call; changing a control afterwards evaluates live as usual. Presets are outside
the recipe hash, so adding one leaves the pilot's default pinned, and they stay outside item fingerprints.

`output` is a tagged object:

- `{"kind":"html","value":…}`: a string text node, or `{t: tag, a: attributes, c: children}` recursively, serialized
  from a ProofWidgets `Html` value;
- `{"kind":"table","value":[{title, columns, labels, rows}],"equal":…}`: tables of scalar cells, optional Boolean check;
- `{"kind":"text","value":"…"}`: a number or message computed by Lean.

`POST api/live` accepts `{item, pilot, values, client?}`. It returns the answer envelope above; status 400 refuses values,
409 means a newer request superseded a pending one, and 503 means live evaluation is off. Requests are at most 16 KiB.
`evaluation_ms` measures elaboration/evaluation inside Lean, excluding cold process startup and queue/network time.
The separate source dropdown always displays exact tracked text; generated expressions are shown separately.

## Lean-resolved links (`links.file`, schema 1)

`files` maps repository-relative source paths to `{sha256, occurrences}`. Each occurrence has Unicode code-point
`start` and `end` offsets in that exact file, `text`, `status`, and, for constants, `constant` (fully qualified).
An optional `item` names the chosen edition item. The builder checks the source pin, spelling, range and target.
The renderer preserves the exact code text, converting code-point offsets correctly even for supplementary Unicode.

A generator should use Lean's parsed identifier spans and elaboration info trees, exclude zero-width synthetic spans,
and count unique source occurrences in the displayed sections. Local names and same-file helper definitions stay
unlinked. Exact-span resolutions that are unavailable remain explicitly unresolved. A defining-equation or `#print`
section takes priority over a statement's `lean_name` or an interface declaration name; ties use reading order.
`ambiguous` lists all multiple-item candidates and the chosen target; `unresolved` and `unmapped_constants` list what
remains unlinked. The source table and all reading aids stay outside the review fingerprints.

Live pilots can be attached without a source `section`. The attachment and output
remain outside item fingerprints. `subset` / `labels` controls use integer arrays
of distinct 1-based labels; subsets canonicalize order, labels retain it.
