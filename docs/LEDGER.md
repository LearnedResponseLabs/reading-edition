# The review ledger

A ledger records what one reviewer checked, against which version of the text, and what they asked or proposed. It is
the edition's output, in the way the Lean proof is the formalization's output. It can grow over months without the paper
changing.

## What is reviewed

Three different activities, recorded separately:

- **a definition:** a defining equation (an `example … := rfl` item), checked against the paper's definition;
- **a statement:** a frozen theorem, checked against the paper's statement, together with the definitions it uses and
  what it rests on (interface readings, hypotheses, unformalized steps);
- **a proof:** "I also read the proof" on the item.

A reviewer can check the first two without reading the proofs; the kernel checks the proofs.

## One reviewer's ledger

`ledgers/<handle>.json`:

```text
{
  "about": ..., "reviewer": handle, "edition": id,
  "items": {
    item id: {
      "status": "open" | "checked" | "question",
      "read_proof": true,                       # present when set
      "basis": "independent" | "guided",        # independent: read before the edition's reading aids
      "note": the unsent draft,
      "log": [{"at", "status", "kind": "note" | "simplification" | "change", "text", "fp"}],   # append-only
      "fp", "fp_parts", "fp_at",                # the fingerprint the current status was given against, and when
      "parts": {lean name: hash},               # ticks on the item's separate Lean blocks, each with a hash of the
                                                # text ticked; progress through the item, never its status,
                                                # except that the page marks an open item checked when the
                                                # reviewer ticks its last block
      "by": handle, "at": time
    }
  }
}
```

The server writes the file atomically and accepts only the edition's item ids and the values above.

## Fingerprints and staleness

At every build the engine hashes what is judged on each item:

- for a statement: the frozen Lean statement, the text of every definition it uses, and each paper passage;
- for an interface, hypothesis or unformalized item: the whole record without its location fields: line spans and a label's line, pages and page checks, file hashes and the record's own digest.

Proofs are never hashed. A status change, a logged note or a re-check stamps the item with the current fingerprint
and its parts: the server reads the page's fingerprints again whenever the page file changes, so a rebuild under a
running server is stamped correctly.

A mark whose fingerprint differs from the built page's is **stale**. The page says what changed (for example
"definition double") and offers "I re-checked it". `editions stale` lists every stale mark. A change confined to
proofs leaves every mark valid.

**The changelog.** An editor who changes an item records why with `editions changelog ED ITEM … --text "…"`. That
rebuilds, stamps each item's new fingerprint, appends the entry to the edition's changelog (`data.changelog`) and
rebuilds again. The re-check box of a stale mark lists the entries the mark has not seen: entries naming the item, not
made before the mark was stamped (`fp_at`; a mark from before that field sees them all), except one stamped at the
marked version. "I re-checked it" then appends a log entry of kind `change`. It names the parts that changed and quotes
those entries, so the item's history stays in the log after the box is gone. Change entries are not notes: they wait
for no answer and are not counted as notes. `editions stale` shows each stale mark's pending entries, or says it has
none.

Before a refresh, `editions list` reports whether the pins still hold. If a pinned file changed, the build refuses, and
the last good page keeps being served.

## Several reviewers

Each reviewer runs their own server (`editions serve ED --reviewer HANDLE`) and writes only their own ledger. The page
shows the other reviewers' marks on each item, and `editions ledger` tabulates every reviewer. A
question where another reviewer marked the item checked is the most informative entry in the ledger.

Reviews are not automatically independent. Reviewers who all relied on the edition's reading aids may share its
mistakes. The `basis` field records which reviews were reconstructed independently.

## Publishing

`editions ledger ED --json` exports the combined record. For each item marked by anyone, it gives each reviewer's
status, time, `read_proof`, `basis`, staleness, and counts of notes and simplifications. Notes themselves are not
exported; publish them only with the reviewer's consent. Reviewers appear by handle.

A paper can then say what was checked, without overstating it. For example:

> The formal results were checked by the Lean kernel. Whether each frozen statement says what the paper says was
> reviewed item by item in a reading edition, which sets the paper's statements beside the frozen Lean text, the
> definitions it uses and the assumptions connecting them. The versioned review ledger records which items have been
> checked and by whom, which remain open, and the questions raised. Machine checking alone is not presented as evidence
> that a formal statement captures its intended meaning.

State the ledger's actual coverage (for example "12 of 86 items checked by one reviewer") next to the claim.

## The receipt (for a release)

`editions receipt ED [--reviewer R] [--reader-name N] [--read-proof] [--out F] [--release-tag T] [--released L=P]` writes what a release ships beside the
paper: `<id>_receipt.json` (schema `reading-edition/receipt/v1`) and a Markdown summary with the same stem.

- **The record:** the edition, the pinned paper (tex, pdf) and Lean files with their SHA-256, the engine, the
  repository commit, the reader (handle and display name), `generated_at` (UTC) and the SHA-256 of the reader's ledger.
- **Per item:** id, kind, label, where it is in the paper (anchor, lines, pages) and in Lean (name, file, lines), its
  current fingerprint, and the reader's mark: `status`, `read_proof`, `basis`, `marked_at`, the fingerprint the mark was
  given against and whether that is still current. Unmarked items have `mark: null`.
- **Certification** (`certified`, `problems`): the pins are current, every item is marked `checked`, no mark is stale
  and no question is unanswered; `--read-proof` also asks for "read the proof" on every statement. The command exits 0
  only when certified, but writes the receipt either way, marked as a draft when not.
- **Certification on the check set**, when edition.yaml declares `check_set` ([CONFIG.md](CONFIG.md)): the pins are
  current; every **check-set item** is marked `checked` and none of those marks is stale; no question is unanswered on
  **any** item, reading aids included (a question on a reading aid can still point at a real problem); with
  `closure: lean`, the closure file is current and each check-set statement's `definitions_used` is its closure;
  `--read-proof` asks for "read the proof" on the **headlines** only. Marks on reading aids are kept and recorded, and
  not required. The check set is recomputed from edition.yaml and the built page when certifying, and the closure
  file is read again, so a file changed since the build is seen; a page built with another check set must be rebuilt.
  The receipt then carries `check_set` (after `rule`): the item ids by role (`items`, `headlines`, `claimed`, `shown`,
  `rests_on`), `closure_file` (its public path and SHA-256) and `totals` over the check set; every item keeps its mark
  and gains `in_check_set`. The summary adds a check-set row and column. An edition without `check_set` is certified,
  and its receipt written, exactly as before.
- **Against the release** (both optional):
  - `--release-tag T` checks every Lean file an item cites (the edition's pins plus each item's own Lean file) against
    the same path at git tag `T`, blob for blob, and records `release_tag` (`tag`, `commit`, `identical`,
    `differing`). A differing file, or a tag that does not exist, is a problem: the release would ship a text the reader
    did not check.
  - `--released LABEL=PATH` (repeatable) records a file the release ships, such as the paper with its DOI filled in,
    with its SHA-256. For `tex`, the receipt also carries its line diff from the checked source, so anyone can see what
    the release changed. A checked source that is not the pinned one is a problem.
- **No notes, questions, answers or log text.** The ledger keeps them; the hash ties the receipt to it.
- **Public paths.** A receipt ships with the release, so its paths are the release's: `receipt.paths` maps each internal prefix to the name the release bundle uses (longest first; without it, `page.pin_strip_prefix` is stripped). If any text still looks internal (an absolute or home path, or a `receipt.internal` pattern), the receipt is not written; `--draft` writes a preview marked as a draft.
- **The reader's name** comes from `ledgers.names.<handle>` in edition.yaml, else `--reader-name`, else the handle. Name
  a reader only with their consent.
- **Room for external review.** `status` is `checked` or `question` today; a later public ledger may add values such as
  rejected or unsure, which certification does not count as checked.
