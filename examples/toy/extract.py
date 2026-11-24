#!/usr/bin/env python3
"""Extract the toy edition's data (edition/*.json) from the paper and the Lean files.

For a real paper this step is the reading-edition worker's job (skill/edition_worker_prompt.md); here it is a short
deterministic script, so the example can be rebuilt after any edit:  python3 extract.py
"""
import hashlib
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
NOTICE = "READING AID. Not part of the trusted text; the Lean text is authoritative."


def sha(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()


def span(path, first, last=None):
    """Lines [first, last] of a file (1-based), the last defaulting to the end of the first's block."""
    lines = path.read_text().splitlines()
    i = next(k for k, l in enumerate(lines) if l.startswith(first)) + 1
    j = i if last is None else next(k for k, l in enumerate(lines) if k + 1 >= i and l.startswith(last)) + 1
    return i, j, "\n".join(lines[i - 1:j])


def main():
    tex = HERE / "paper/main.tex"
    defs = HERE / "lean/Toy/Defs.lean"
    chal = HERE / "lean/Challenge/Toy.lean"
    rel = lambda p: str(p.relative_to(HERE))
    anchors = {}
    for key, first, last in [("A001", r"\begin{definition}", r"\end{definition}"),
                             ("A002", r"\begin{theorem}", r"\end{theorem}"),
                             ("A003", r"\begin{remark}", r"\end{remark}")]:
        a, b, text = span(tex, first, last)
        anchors[key] = {"kind": "lines", "label": None, "tex_file": rel(tex), "line_start": a, "line_end": b,
                        "tex_sha256": sha(tex), "text": text, "page": 1, "page_end": 1}
    d0, d1, dtext = span(defs, "def double")
    e0, e1, etext = span(chal, "example (n : Nat) : double n")
    t0, t1, ttext = span(chal, "theorem double_even", "  sorry")

    def lean(a, b, text):
        return {"file": "Challenge/Toy.lean", "line_start": a, "line_end": b, "file_sha256": sha(chal), "text": text}
    statements = [
        {"id": "S01", "order": 1, "kind": "example", "lean_name": "example #1 (defining equation of double)",
         "appendix_paragraph": "Definition 1", "lean": lean(e0, e1, etext),
         "paper_anchors": [{"anchor": "A001", "role": "Definition 1", "page": 1}],
         "reading": {"text": "double n is 2n.", "is_reading_aid": True, "notice": NOTICE},
         "symbols": ["double"], "definitions_used": ["double"], "mathlib_used": [],
         "rests_on": {"summary": "Nothing beyond the definition.", "hypotheses": [], "interface": [], "unformalized": []},
         "examples": [], "watch_for": ["Lean's 2 * n and the paper's 2n are the same natural number."]},
        {"id": "S02", "order": 2, "kind": "theorem", "lean_name": "Toy.double_even",
         "appendix_paragraph": "Theorem 1", "lean": lean(t0, t1, ttext),
         "paper_anchors": [{"anchor": "A002", "role": "Theorem 1", "page": 1}],
         "reading": {"text": "2 divides d(n), i.e. d(n) is even.", "is_reading_aid": True, "notice": NOTICE},
         "symbols": ["double"], "definitions_used": ["double"], "mathlib_used": [],
         "rests_on": {"summary": "Nothing outside Lean.", "hypotheses": [], "interface": [], "unformalized": []},
         "examples": [], "watch_for": ["Evenness is stated as divisibility by 2."]},
    ]
    st = {"title": "Toy reading edition", "reading_aid_notice": NOTICE, "schema": "reading-edition/statements/v1",
          "pins": {"challenge": {"path": rel(chal), "sha256": sha(chal)},
                   "defs": {"path": rel(defs), "sha256": sha(defs)},
                   "main_tex": {"path": rel(tex), "sha256": sha(tex)}},
          "counts": {"theorems": 1, "examples": 1, "records": 2},
          "examples": {}, "anchors": anchors,
          "definitions": {"double": {"kind": "def", "file": "Toy/Defs.lean", "line_start": d0, "line_end": d1,
                                     "file_sha256": sha(defs)}},
          "mathlib_notions": {}, "symbol_table": {"double": {"paper": "d", "lean_defined": "Defs.lean def double",
                                                            "paper_defined": "Definition 1"}},
          "statements": statements}
    uf = {"title": "Not formalized", "reading_aid_notice": NOTICE, "pins": {}, "items": [
        {"id": "UF-INJ", "item": "Remark 1: the map d is injective.",
         "proved_in_paper": [{"label": "rem:injective", "pages": "1", "line_start": anchors["A003"]["line_start"],
                              "line_end": anchors["A003"]["line_end"]}],
         "thm_main_depends": "No: Theorem 1 does not use it.", "position": "off", "note": ""}]}
    (HERE / "edition").mkdir(exist_ok=True)
    (HERE / "edition/statements.json").write_text(json.dumps(st, indent=1, ensure_ascii=False) + "\n")
    (HERE / "edition/unformalized.json").write_text(json.dumps(uf, indent=1, ensure_ascii=False) + "\n")
    print("wrote edition/statements.json and edition/unformalized.json")


if __name__ == "__main__":
    main()
