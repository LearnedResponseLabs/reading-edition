<!--
Template for the prompt that extracts a new reading edition's data. Copy it, replace every <ANGLE> placeholder from the
paper and its Lean project, and delete this comment. The result is audited before the page is built.
-->
# <PAPER SHORT NAME> reading edition: the paper's formal statements, matched to the Lean, for a human check

Use the system date.
- **Your directory:** `<EDITION DIR>` (it holds `edition.yaml`). Write only there.
- **What this is:** a reading aid. It proves nothing about the mathematics and changes nothing in the paper.
- **Envelope:** about 8 hours of work. Run Lean builds at low priority, at most 2 Lean processes at once, and stop every
  process you start.

## The request

> <the words asking for this edition, verbatim, with the date>

**What reviewers will do with it:** read, in sittings of about an hour, every definition and frozen statement of the
<PAPER> Lean project side by side with the paper. They check that the two say the same thing, check each hypothesis
against the published result it stands for, and keep a ledger of what was checked. The editor turns your data into a
page with that ledger. Your job is the content, and it must be exactly right. Every extract is verbatim and
pinned, every reading aid is marked as one, and every claim that two things agree is checked by a machine where it can
be.

## Established (checked by the editor)

- **The paper:** `<paper dir>` (`main.tex`, the tracked PDF, any claims table).
  <Where the paper maps formal statements to its text (an appendix or remark), with line ranges. The interface items a
  reader must check by hand, as the paper names them. Its "what is not formalized" list.>
- **The Lean project:** `<lean project dir>`.
  - **The trusted text.** <The challenge module(s) named in `comparator.json` (for each: file, line count, number of
    frozen theorems and `example`s), the definitions module(s) they import, and the permitted axioms.> These lines are
    what a reader must trust. The proofs are checked by the kernel and the Comparator.
  - **The headline theorem(s):** <name, file and lines; whether the statement inlines definitions as anonymous
    functions, which makes it hard to read>.
  - **Executable semantics:** <a module that evaluates statement-level definitions on concrete instances, if any>.
  - **Build:** <the README section, or the replay script that builds it>.
- <Where the paper names the declarations behind each claim, if it does.>
- **Cached third-party sources** (outside the repository; never copy them into it): <paths>. Confirm that these are the
  papers the bibliography cites before using them.

## What to build (all inside your directory; the schema is docs/DATA.md of the reading-edition repository)

**Prose is typeset.** Every field that is prose rather than Lean code or LaTeX source (`reading`, the symbols'
paper notation, `watch_for`, examples' titles and paper values, the interface, hypothesis and unformalized
records' text, sitting plans) writes its mathematics in `$…$`, in standard KaTeX with no paper macros
(`\operatorname{Gr}`), and Lean names and Lean terms in backticks. Item ids, LaTeX labels, page numbers and counts
stay plain. `editions mathcheck ED` lists what is left.

1. **`edition/statements.json`,** one record per frozen theorem and per `example`, in the order of the paper's
   mapping. Each record has an `id` (S01, S02, …), `kind` and:
   - `lean_name` and the Lean text **verbatim**, with file, line span and the file's SHA-256;
   - `paper_anchors`: label, the LaTeX source **verbatim** with line span and `main.tex`'s SHA-256, and the page in the
     tracked PDF (check with `pdftotext`);
   - `reading`: the statement in the paper's notation, **marked as a reading aid**; the Lean text is authoritative;
   - `symbols`: each Lean name or expression, its paper notation, and where each side is defined;
   - `definitions_used`: the non-Mathlib definitions it uses, transitively, with line spans;
   - `mathlib_used`: the Mathlib notions it uses, each with one plain sentence of meaning;
   - `rests_on`: which hypotheses, interface items or unformalized steps of the paper it relies on, or "nothing";
   - `examples`: where a definition can be evaluated, a worked instance computed by Lean, its output, and the paper's
     value for the same instance;
   - `watch_for`: the places a mis-formalization would hide in this statement (indexing from 0 versus 1, half-open
     versus closed conventions, cyclic wraps, strict versus weak inequalities, a hypothesis that could be vacuous).
     Be concrete, and do not speculate past what you can point to.
   - **For a definitional `example` proved by `rfl`:** say what modelling claim the line displays. The line itself is a
     tautology; the claim it exposes is what the author checks.
2. **`Reading/` (Lean), the machine-checked bridge.** For each headline theorem, and every frozen statement whose
   challenge form inlines its definitions:
   - write a readable restatement with named abbreviations;
   - prove it by a single term (the proved theorem applied to its arguments), or `simpa only` with no lemmas beyond
     unfolding your own abbreviations, so that the kernel checks the readable statement against the proved one;
   - compile it against a private built copy of the project under `out/`, never writing in the project itself, and
     record how;
   - put the edition's `#eval` examples here too, with their outputs captured to a file.

   If a restatement cannot be tied this way, say why. Never weaken it to make it compile.
3. **`edition/interface.json` and `INTERFACE.md`:** the interface items above. For each:
   - the Lean definition, verbatim;
   - the paper's definition and the published source's (section and statement numbers, quoted in at most a sentence or
     two);
   - a worked comparison on at least one instance the paper itself draws or computes, computed in Lean, with the paper's
     value beside it;
   - exactly what the author must check by hand.
4. **`edition/hypotheses.json` and `HYPOTHESES.md`:** each hypothesis of the formal statements, verbatim, beside the
   paper's account of it and the published result it stands for (number, page, a short quotation). Name any difference
   in form (domain, closure, sign convention).
5. **`edition/unformalized.json` and `UNFORMALIZED.md`:** every step the paper proves but Lean does not, where it is
   proved, and whether the headline depends on it and through which step.
6. **`READING_ORDER.md`:** a suggested order in sittings of about an hour (format: docs/CONFIG.md, *Sittings*). Every
   item must belong to some sitting, and no statement may come before the defining equation of a definition it uses.
7. **`scripts/check_edition.py`,** fail-closed. It re-extracts every verbatim span from the pinned files and compares
   it with the edition. It also checks:
   - the file hashes;
   - that `Reading/` compiles against the solution module and, with `sorryAx`, against the frozen challenge module;
   - the readable theorems' axioms;
   - that every `#eval` output matches the recorded one.

   It has controls that must fail:
   - a changed character in one Lean extract;
   - a changed inequality in one readable restatement (it must not compile);
   - a stale file hash;
   - an `#eval` output edited by hand.

## Findings

If anything you build shows the paper and the Lean disagree, **stop that item and record it first in `REPORT.md`**, with
both sides verbatim. Examples:
- a definition that computes a different value from the paper's on the paper's own instance;
- a statement whose readable form needed a change to compile;
- a hypothesis whose form differs from the published result in a way the paper does not mention.

That is the most useful thing this work can find. Do not judge whether the proofs are right; the kernel does that.

## Rules

- **Git is read-only.** Write only inside your directory. Never write in the Lean project or the paper.
- **No personal identifier, home path, model name or vendor name** in any file you write, apart from the citations of
  published papers.
- **Size:** bulk output goes under `out/` (ignored by version control).
- **Third-party text:** quotations of at most a sentence or two, with citation. Never copy cached sources into the
  directory.
- **No HTML.** The page is built from your JSON by the reading-edition engine.

## Prior work (required section in `REPORT.md`: use, extend, supersede or set aside each)

- The paper's mapping of formal statements, and the Lean project's README.
- The reading-edition schema (docs/DATA.md) and the toy example's `extract.py`. Use the schema's field names exactly;
  the engine reads them.

## Deliverables

- Everything above, and a hashed file list.
- `REPORT.md`, first line
  `<SHORT>_READING_EDITION__<DONE|PARTIAL>__STATEMENTS_<k>_OF_<N>__BRIDGED_<b>__FINDINGS_<f>`. Here k counts the
  complete theorem and `example` records, b the readable restatements tied by the kernel, and f the disagreements
  found. Then the findings first, the check script's output and controls, the Prior work section, and questions for the
  paper's author.
