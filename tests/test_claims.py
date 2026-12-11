"""Editions of proof claims (data.claims): a paper with no formalization, read one numbered result at a time."""
import gzip
import hashlib
import json
import re
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO))

from reading_edition import crops  # noqa: E402

TEX = r"""\documentclass{article}
\usepackage{amsmath,amsthm}
\newtheorem{theorem}{Theorem}
\newtheorem{lemma}{Lemma}
\newtheorem{conjecture}{Conjecture}
\begin{document}
\section{Doubling}
\begin{lemma}[Twice]\label{lem:twice}
For every natural number $n$, $2n = n + n$.
\end{lemma}
\begin{proof}
By the distributive law.
\end{proof}
\begin{theorem}\label{thm:even}
For every natural number $n$, the number $n + n$ is even.
\end{theorem}
\begin{proof}
By Lemma~\ref{lem:twice}, $n + n = 2n$.
\end{proof}
\begin{conjecture}\label{conj:odd}
Every odd number is $2n + 1$ for some $n$.
\end{conjecture}
\subsection{Proof of Theorem~\ref{thm:even}, again}
A second proof: induction on $n$.
\end{document}
"""

CONFIG = r"""id: toyclaims
title: Toy Claims Edition
root: .
output: out/page
paper:
  dir: paper
  tex: main.tex
data:
  claims: edition/claims.json
sittings:
  also_pattern: \b(?:thm|lem|conj)-[a-z0-9-]+\b
ledgers:
  default_reviewer: author
  dir: ledgers
page:
  subtitle_html: The numbered results of a toy paper, each with its proof.
"""

ORDER = """# Reading order

## Sitting 1 (about 5 minutes): the lemma and the theorem

Also: lem-twice (Lemma 1), thm-even (Theorem 1)

What to do:
1. Read each statement, then its proof.

## Sitting 2 (about 5 minutes): the conjecture

Also: conj-odd (Conjecture 1)
"""


def claims_data(tex_sha):
    item = lambda i, kind, n, title, st, proofs, uses, rows=(): {  # noqa: E731
        "id": i, "label": i.replace("-", ":", 1), "kind": kind, "number": n, "title": title,
        "statement": {"line_start": st[0], "line_end": st[1], "pages": "1"},
        "proofs": [{"title": t, "line_start": a, "line_end": b, "pages": "1"} for t, a, b in proofs],
        "uses": uses, "claims": [{"row": r, "status": s} for r, s in rows]}
    return {"title": "Proof claims", "pins": {"main_tex": {"path": "paper/main.tex", "sha256": tex_sha}},
            "items": [item("lem-twice", "lemma", "1", "Twice", (8, 10), [("Proof", 11, 13)], []),
                      item("thm-even", "theorem", "1", "", (14, 16),
                           [("Proof", 17, 19), ("Proof of Theorem 1, again", 23, 24)], ["lem-twice"],
                           [("T-1", "PROVED_DRAFT")]),
                      item("conj-odd", "conjecture", "1", "", (20, 22), [], [])]}


@pytest.fixture
def claims_toy(tmp_path):
    d = tmp_path / "toyclaims"
    (d / "paper").mkdir(parents=True)
    (d / "edition").mkdir()
    (d / "paper/main.tex").write_text(TEX)
    (d / "edition.yaml").write_text(CONFIG)
    (d / "READING_ORDER.md").write_text(ORDER)
    write_claims(d, claims_data(hashlib.sha256(TEX.encode()).hexdigest()))
    return d


def write_claims(d, data):
    (d / "edition/claims.json").write_text(json.dumps(data, indent=1))


def edit_claims(d, fn):
    data = json.loads((d / "edition/claims.json").read_text())
    fn(data)
    write_claims(d, data)


def item(data, iid):
    return next(x for x in data["items"] if x["id"] == iid)


def run_build(d):
    return subprocess.run([sys.executable, "-B", "-m", "reading_edition.build", str(d)], cwd=REPO,
                          capture_output=True, text=True)


def page_data(d):
    html = (d / "out/page/index.html").read_text()
    return json.loads(re.search(r'id="edition-data">(.*?)</script>', html, re.S).group(1))


def test_claims_build(claims_toy):
    r = run_build(claims_toy)
    assert r.returncode == 0, r.stdout + r.stderr
    data = page_data(claims_toy)
    assert [x["id"] for x in data["claims"]] == ["lem-twice", "thm-even", "conj-odd"]
    assert data["statements"] == []
    thm = next(x for x in data["claims"] if x["id"] == "thm-even")
    assert thm["statement"]["text"].startswith("\\begin{theorem}\\label{thm:even}")
    assert thm["proofs"][1]["text"].startswith("\\subsection{Proof of")
    assert [s["items"] for s in data["sittings"]] == [["lem-twice", "thm-even"], ["conj-odd"]]
    fp = data["fingerprints"]
    assert set(fp["thm-even"]["parts"]) == {"the statement", "proof 1", "proof 2", "the item's record"}
    assert set(fp["lem-twice"]["parts"]) == {"the statement", "the proof", "the item's record"}
    assert set(fp["conj-odd"]["parts"]) == {"the statement", "the item's record"}


def test_claim_fingerprint_ignores_locations_number_and_claims_rows(claims_toy):
    assert run_build(claims_toy).returncode == 0
    before = page_data(claims_toy)["fingerprints"]

    def relocate(data):
        x = item(data, "thm-even")
        x["number"], x["statement"]["pages"], x["claims"] = "2", "3", [{"row": "T-1", "status": "OPEN"}]
    edit_claims(claims_toy, relocate)
    assert run_build(claims_toy).returncode == 0
    assert page_data(claims_toy)["fingerprints"] == before

    # an edit of a proof changes that proof's part, and nothing else of the item
    tex = TEX.replace("By the distributive law.", "By distributivity.")
    (claims_toy / "paper/main.tex").write_text(tex)
    edit_claims(claims_toy, lambda d: d["pins"]["main_tex"].update(sha256=hashlib.sha256(tex.encode()).hexdigest()))
    r = run_build(claims_toy)
    assert r.returncode == 0, r.stdout
    after = page_data(claims_toy)["fingerprints"]
    changed = {k for k in before["lem-twice"]["parts"] if before["lem-twice"]["parts"][k] != after["lem-twice"]["parts"][k]}
    assert changed == {"the proof"}
    assert after["thm-even"] == before["thm-even"]


@pytest.mark.parametrize("edit, message", [
    (lambda d: item(d, "lem-twice")["statement"].update(line_start=9), "do not open \\begin{lemma}"),
    (lambda d: item(d, "lem-twice").update(label="lem:other"), "with \\label{lem:other}"),
    (lambda d: item(d, "lem-twice")["proofs"][0].update(line_start=12), "open no proof"),
    (lambda d: item(d, "thm-even")["proofs"][1].update(line_start=24), "open no proof"),
    (lambda d: item(d, "thm-even").update(uses=["lem-nope"]), "uses lem-nope, which is no claim"),
    (lambda d: item(d, "conj-odd").update(kind="remark"), "kind 'remark' is none of"),
    (lambda d: item(d, "conj-odd")["statement"].update(line_end=99), "outside the paper"),
])
def test_bad_claim_records_fail(claims_toy, edit, message):
    edit_claims(claims_toy, edit)
    r = run_build(claims_toy)
    assert r.returncode == 1 and message in r.stdout, r.stdout + r.stderr


def test_claims_pin_is_checked(claims_toy):
    (claims_toy / "paper/main.tex").write_text(TEX.replace("induction on $n$", "induction"))
    r = run_build(claims_toy)
    assert r.returncode == 1 and "pin main_tex" in r.stdout


LEAN = """namespace Toy

/-- The lemma, as a proposition. -/
def twice : Prop := ∀ n : Nat, 2 * n = n + n

theorem twice_holds : twice := by
  intro n; omega

theorem even_of_twice : twice → ∀ n : Nat, (n + n) % 2 = 0 := sorry

end Toy
"""


def bridged_claims(d, lean=LEAN):
    (d / "lean").mkdir(exist_ok=True)
    (d / "lean/Toy.lean").write_text(lean)
    bridge = {"title": "In Lean", "intro": "Each result's Lean statement.",
              "items": {"lem-twice": [{"role": "transcription", "file": "lean/Toy.lean", "decls": ["twice"],
                                       "label": "The Lean statement"},
                                      {"role": "theorem", "file": "lean/Toy.lean", "decls": ["twice_holds"]}],
                        "thm-even": [{"role": "theorem", "file": "lean/Toy.lean", "decls": ["even_of_twice"],
                                      "note": "From `twice`, the Lean statement of Lemma 1."},
                                     {"role": "transcription", "file": "lean/Toy.lean", "decls": ["twice"],
                                      "label": "Lemma 1, in Lean", "group": "Definitions it uses"}]},
              "status": {"lem-twice": {"level": "Lean", "date": "2026-12-02", "text": "Proved in Lean."}},
              "pins": {"lean/Toy.lean": hashlib.sha256(LEAN.encode()).hexdigest()}}
    (d / "edition/lean_bridge.json").write_text(json.dumps(bridge, indent=1))
    cfg = (d / "edition.yaml").read_text()
    if "bridges:" not in cfg:
        (d / "edition.yaml").write_text(cfg + "bridges:\n  file: edition/lean_bridge.json\n")


def test_a_claim_bridge_from_a_file_faces_the_statement_and_joins_its_fingerprint(claims_toy):
    assert run_build(claims_toy).returncode == 0
    before = page_data(claims_toy)["fingerprints"]
    bridged_claims(claims_toy)
    r = run_build(claims_toy)
    assert r.returncode == 0, r.stdout + r.stderr
    data = page_data(claims_toy)
    blocks = data["bridges"]["items"]["lem-twice"]
    assert blocks[0]["decls"][0]["text"].startswith("/-- The lemma, as a proposition. -/\ndef twice : Prop")
    assert blocks[1]["decls"][0]["text"] == "theorem twice_holds : twice"          # the proof is cut
    even = data["bridges"]["items"]["thm-even"][0]["decls"][0]["text"]
    assert even == "theorem even_of_twice : twice → ∀ n : Nat, (n + n) % 2 = 0"   # so is a challenge's placeholder
    fp = data["fingerprints"]
    assert {"bridge twice", "bridge twice_holds"} <= set(fp["lem-twice"]["parts"])
    assert fp["lem-twice"]["fp"] != before["lem-twice"]["fp"] and fp["conj-odd"] == before["conj-odd"]
    assert data["bridges"]["status"]["lem-twice"]["text"] == "Proved in Lean."
    # a changed Lean file fails its pin
    (claims_toy / "lean/Toy.lean").write_text(LEAN.replace("2 * n", "n * 2"))
    r = run_build(claims_toy)
    assert r.returncode == 1 and "bridge file lean/Toy.lean does not match its pin" in r.stdout


def test_a_claim_bridge_renders_facing_the_paper(claims_toy):
    pytest.importorskip("playwright")
    from playwright.sync_api import sync_playwright
    from reading_edition.snapshot import ARGS, find_browser
    bridged_claims(claims_toy)
    r = run_build(claims_toy)
    assert r.returncode == 0, r.stdout + r.stderr
    with sync_playwright() as p:
        exe = find_browser()
        try:
            b = p.chromium.launch(executable_path=exe, headless=True, args=ARGS) if exe else p.chromium.launch()
        except Exception as e:  # noqa: BLE001 - no usable browser on this machine
            pytest.skip(f"no browser: {e}")
        pg = b.new_page()
        errors = []
        pg.on("pageerror", lambda e: errors.append(str(e)))
        pg.goto((claims_toy / "out/page/index.html").as_uri() + "#lem-twice")
        pg.wait_for_selector(".facing .page.lean")
        sides = pg.eval_on_selector_all(".facing .page-head .side", "els => els.map(e => e.textContent)")
        lean = pg.inner_text(".facing .page.lean")
        status = pg.inner_text("body")
        pg.goto((claims_toy / "out/page/index.html").as_uri() + "#thm-even")
        pg.wait_for_selector(".facing .page.lean")
        folded = pg.eval_on_selector_all(".facing .page.lean details.more", "els => els.map(e => [e.open, e.querySelector('summary').textContent])")
        pg.goto((claims_toy / "out/page/index.html").as_uri() + "#conj-odd")
        pg.wait_for_selector("h3.sub")
        plain = pg.eval_on_selector_all(".facing", "els => els.length")
        b.close()
    assert not errors, errors
    assert sides == ["The paper", "In Lean"]
    assert "def twice : Prop" in lean and "theorem twice_holds : twice" in lean and "intro n" not in lean
    assert "Proved in Lean." in status
    assert plain == 0      # an item with no bridge keeps its plain statement panel
    assert folded == [[False, "Definitions it uses"]]


# --- crops ---

def bp(x):
    return int(x * crops.SP_PER_BP)


def hbox(line, top, height=8.0, depth=2.0):
    """An hbox record of main.tex's `line` whose baseline is at `top` + `height` bp from the page's top."""
    return [f"(1,{line}:0,{bp(top + height)}:{bp(400)},{bp(height)},{bp(depth)}", ")"]


def test_shipping_line_keeps_its_text_and_drops_the_running_head(tmp_path, monkeypatch):
    # Page 1 is shipped out while TeX reads line 40, whose own text runs onto the page's foot; the running head is
    # filed under line 40 too. Page 2 holds only line 41, its shipping line, which is kept whole.
    recs = ["SyncTeX Version:1", "Input:1:/work/./main.tex", "Content:",
            "{1", "[1,40:0,0:0,0,0", *hbox(40, 52), *hbox(10, 92), *hbox(11, 682), *hbox(40, 697), "]", "}1",
            "{2", "[1,41:0,0:0,0,0", *hbox(41, 92), "]", "}2", "Postamble:"]
    with gzip.open(tmp_path / "main.synctex.gz", "wt") as f:
        f.write("\n".join(recs) + "\n")
    monkeypatch.setattr(crops, "WORK", tmp_path)
    monkeypatch.setattr(crops, "JOB", "main")
    monkeypatch.setattr(crops, "PAPER_TEX", Path("/work/main.tex"))
    lines = crops.parse_synctex()
    assert [(p, round(t), round(b)) for p, t, b in lines[40]] == [(1, 697, 707)]
    assert [p for p, _, _ in lines[10]] == [1] and [p for p, _, _ in lines[41]] == [2]


def test_claim_spans_are_cropped_on_their_known_pages(tmp_path, monkeypatch):
    # Lines 8-10 have a record at the foot of page 1 (a section heading SyncTeX files under the result's first line)
    # and print on page 2. Known pages crop page 2 only; a known page with nothing to crop makes the span weak.
    tex = TEX.splitlines()
    lines = {8: [(1, 700.0, 712.0), (2, 100.0, 112.0)], 9: [(2, 114.0, 126.0)], 10: [(2, 128.0, 140.0)]}
    for k, v in {"MARGIN": 72.0, "OUTDIR": tmp_path, "TRACKED": tmp_path / "paper.pdf", "DPI": 72, "FIGURES": {}}.items():
        monkeypatch.setattr(crops, k, v)
    monkeypatch.setattr(crops, "run", lambda cmd, **kw: SimpleNamespace(stdout="for every natural number twice"))
    monkeypatch.setattr(crops, "trim_blank_rows", lambda *a, **kw: None)
    out, weak = crops.crop_spans({(8, 10)}, lines, {}, tex, 612.0, 792.0)
    assert out["L8-10"]["pages"] == [1, 2] and not weak
    out, weak = crops.crop_spans({(8, 10)}, lines, {}, tex, 612.0, 792.0, pages_of={(8, 10): {2}})
    assert out["L8-10"]["pages"] == [2] and not weak
    out, weak = crops.crop_spans({(8, 10)}, lines, {}, tex, 612.0, 792.0, pages_of={(8, 10): {2, 3}})
    assert out["L8-10"]["pages"] == [2] and [w[0] for w in weak] == ["L8-10"]


@pytest.mark.parametrize("opening, ok", [
    ("This subsection proves Theorem~\\ref{thm:even}, by induction on $n$.", True),
    ("This subsection gives the proof of Theorem~\\ref{thm:even}, by induction.", True),
    ("This subsection is about induction on $n$.", False),
])
def test_subsection_that_says_it_proves(claims_toy, opening, ok):
    # a subsection with its own title proves an item when its first line says so (a subsection titled "Parity limits", say)
    tex = TEX.replace("\\subsection{Proof of Theorem~\\ref{thm:even}, again}\nA second proof: induction on $n$.",
                      "\\subsection{Induction}\n" + opening)
    assert tex != TEX
    (claims_toy / "paper/main.tex").write_text(tex)
    edit_claims(claims_toy, lambda d: d["pins"]["main_tex"].update(sha256=hashlib.sha256(tex.encode()).hexdigest()))
    r = run_build(claims_toy)
    if ok:
        assert r.returncode == 0, r.stdout + r.stderr
    else:
        assert r.returncode == 1 and "open no proof" in r.stdout, r.stdout + r.stderr


def test_a_narrated_claim_plays_in_its_page_above_the_paper_and_lean(claims_toy):
    """A proof-claim item with a narrated page mounts the inline player in the claim page itself, before the paper's
    statement and its Lean statement, as a statement item does; an item with no narration keeps its page as it was."""
    pytest.importorskip("playwright")
    import shutil
    import threading
    from functools import partial
    from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
    from playwright.sync_api import sync_playwright
    from reading_edition.snapshot import ARGS, find_browser
    bridged_claims(claims_toy)
    nar = claims_toy / "narration"
    shutil.copytree(REPO / "examples/narrated/narration/S01", nar / "lem-twice")
    shutil.copytree(REPO / "examples/narrated/narration/figure", nar / "figure")
    (nar / "items.json").write_text(json.dumps({"items": {"lem-twice": {"page": "narration/lem-twice/index.html",
                                                                         "label": "Twice", "seconds": 11}}}))
    (claims_toy / "edition.yaml").write_text((claims_toy / "edition.yaml").read_text() + (
        "narrated:\n  title: Narrated comparison\n  copy: [narration]\n  items_file: narration/items.json\n"
        "  player:\n    at: narration/player\n  inline: true\n"))
    r = run_build(claims_toy)
    assert r.returncode == 0, r.stdout + r.stderr
    server = ThreadingHTTPServer(("127.0.0.1", 0), partial(SimpleHTTPRequestHandler, directory=str(claims_toy / "out/page")))
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        with sync_playwright() as p:
            exe = find_browser()
            try:
                b = p.chromium.launch(executable_path=exe, headless=True, args=ARGS) if exe else p.chromium.launch()
            except Exception as e:  # noqa: BLE001 - no usable browser on this machine
                pytest.skip(f"no browser: {e}")
            pg = b.new_page()
            errors = []
            pg.on("pageerror", lambda e: errors.append(str(e)))
            base = f"http://127.0.0.1:{server.server_port}/index.html"
            pg.goto(base + "#lem-twice")
            pg.wait_for_selector(".nr-inline .nr-host")
            pg.wait_for_function("() => { const h = document.querySelector('.nr-inline .nr-host'); return h && h.shadowRoot && h.shadowRoot.childElementCount > 0; }", timeout=20000)
            order = pg.evaluate("() => { const n = document.querySelector('.nr-inline'), f = document.querySelector('.facing');"
                                " return !!(n && f && (n.compareDocumentPosition(f) & Node.DOCUMENT_POSITION_FOLLOWING)); }")
            pg.goto(base + "#thm-even")
            pg.wait_for_selector(".facing .page.lean")
            others = pg.eval_on_selector_all(".nr-inline", "els => els.length")
            b.close()
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)
    assert not errors, errors
    assert order            # the narration comes first; the paper and Lean statements follow it
    assert others == 0      # an item with no narration has no player


WRITTEN = {"note": "The paper's statement in its own words.",
           "items": {"lem-twice": {"tag": "Written statement · Lemma 1",
                                   "blocks": [{"p": [["t", "For every "], ["m", "n"], ["t", ", "], ["em", [["t", "twice"]]]]},
                                              {"display": "2n = n + n", "tag": "(1)"},
                                              {"list": [{"label": "(a)", "blocks": [{"p": [["t", "even"]]}]}]}]}}}


def written_claims(d, data=WRITTEN, pair=True):
    """A written statement for Lemma 1, and its Lean statement marked as the block shown beside it."""
    bridged_claims(d)
    (d / "edition/written.json").write_text(json.dumps(data, indent=1))
    br = json.loads((d / "edition/lean_bridge.json").read_text())
    br["items"]["lem-twice"][0]["pair"] = pair
    br["items"]["lem-twice"][0]["note"] = "1. A choice the Lean statement makes."
    (d / "edition/lean_bridge.json").write_text(json.dumps(br, indent=1))
    cfg = (d / "edition.yaml").read_text()
    if "written:" not in cfg:
        (d / "edition.yaml").write_text(cfg + "written:\n  file: edition/written.json\n")


def test_a_written_statement_joins_the_claims_fingerprint(claims_toy):
    bridged_claims(claims_toy)
    assert run_build(claims_toy).returncode == 0
    before = page_data(claims_toy)["fingerprints"]
    written_claims(claims_toy)
    r = run_build(claims_toy)
    assert r.returncode == 0, r.stdout + r.stderr
    data = page_data(claims_toy)
    assert data["written"]["items"]["lem-twice"]["tag"] == "Written statement · Lemma 1"
    assert data["bridges"]["items"]["lem-twice"][0]["pair"] is True
    fp = data["fingerprints"]
    assert "the written statement" in fp["lem-twice"]["parts"]
    assert fp["lem-twice"]["fp"] != before["lem-twice"]["fp"] and fp["thm-even"] == before["thm-even"]


@pytest.mark.parametrize("change, why", [
    (lambda w: w["items"].__setitem__("conj-even", w["items"]["lem-twice"]), "written statement for conj-even, which is no proof claim"),
    (lambda w: w["items"]["lem-twice"]["blocks"].append({"q": "?"}), "a block is a paragraph, a display or a list"),
    (lambda w: w["items"]["lem-twice"]["blocks"][0]["p"].append(["x", "?"]), "a segment is"),
    (lambda w: w["items"]["lem-twice"].__setitem__("blocks", []), "blocks are a nonempty list"),
])
def test_control_a_malformed_written_statement_fails_the_build(claims_toy, change, why):
    data = json.loads(json.dumps(WRITTEN))
    change(data)
    written_claims(claims_toy, data)
    r = run_build(claims_toy)
    assert r.returncode == 1 and why in r.stdout, r.stdout


def test_control_a_paired_block_must_be_one_transcription(claims_toy):
    written_claims(claims_toy)
    br = json.loads((claims_toy / "edition/lean_bridge.json").read_text())
    br["items"]["lem-twice"][1]["pair"] = True          # a second paired block, and a theorem
    (claims_toy / "edition/lean_bridge.json").write_text(json.dumps(br, indent=1))
    r = run_build(claims_toy)
    assert r.returncode == 1 and "is one transcribed declaration" in r.stdout, r.stdout
    br["items"]["lem-twice"][1]["pair"] = False
    br["items"]["lem-twice"].append(dict(br["items"]["lem-twice"][0]))
    (claims_toy / "edition/lean_bridge.json").write_text(json.dumps(br, indent=1))
    r = run_build(claims_toy)
    assert r.returncode == 1 and "more than one bridge block is marked `pair`" in r.stdout, r.stdout


def test_a_written_claim_shows_its_statement_beside_the_lean_then_the_paper_then_the_rest(claims_toy):
    pytest.importorskip("playwright")
    from playwright.sync_api import sync_playwright
    from reading_edition.snapshot import ARGS, find_browser
    written_claims(claims_toy)
    r = run_build(claims_toy)
    assert r.returncode == 0, r.stdout + r.stderr
    with sync_playwright() as p:
        exe = find_browser()
        try:
            b = p.chromium.launch(executable_path=exe, headless=True, args=ARGS) if exe else p.chromium.launch()
        except Exception as e:  # noqa: BLE001 - no usable browser on this machine
            pytest.skip(f"no browser: {e}")
        pg = b.new_page()
        errors = []
        pg.on("pageerror", lambda e: errors.append(str(e)))
        pg.goto((claims_toy / "out/page/index.html").as_uri() + "#lem-twice")
        pg.wait_for_selector(".claim-pair .cp-text")
        got = pg.evaluate("""() => {
          const q = (s) => document.querySelector(s);
          const order = [...document.querySelectorAll('.claim-pair, .claim-paper, details.panel')].map(e => e.className);
          return {tag: q('.cp-written .cp-tag').firstChild.textContent, katex: document.querySelectorAll('.cp-text .katex').length,
            display: !!q('.cp-text .katex-display'), eqno: q('.cp-eqno').textContent, em: q('.cp-text em').textContent,
            label: q('.cp-list .cp-label').textContent, lean: q('.cp-lean pre').textContent,
            where: q('.cp-where').textContent, noteHidden: q('.cp-lean .cp-note').hidden, order,
            summary: q('details.panel summary').textContent, intro: !!q('.claim-pair .aid-note')};
        }""")
        pg.click(".cp-lean .cp-i")
        shown = pg.evaluate("() => !document.querySelector('.cp-lean .cp-note').hidden")
        pg.goto((claims_toy / "out/page/index.html").as_uri() + "#thm-even")
        pg.wait_for_selector("h3.sub")
        unpaired = pg.eval_on_selector_all(".claim-pair", "els => els.length")
        b.close()
    assert not errors, errors
    assert got["tag"] == "Written statement · Lemma 1" and got["katex"] >= 2 and got["display"] and got["eqno"] == "(1)"
    assert got["em"] == "twice" and got["label"] == "(a)"
    assert got["lean"].startswith("def twice : Prop") and "/--" not in got["lean"]   # the comment is not shown
    assert got["where"].startswith("lean/Toy.lean, lines 4–") , got["where"]          # from the shown line on
    assert got["noteHidden"] and shown                                                  # the choices sit behind the ⓘ
    assert [c.split()[1] for c in got["order"][:2]] == ["claim-pair", "claim-paper"] and got["order"][2] == "panel"
    assert got["summary"] == "The Lean statement in its file, with its choices and what is proved about it"
    assert not got["intro"]
    assert unpaired == 0      # an item with neither keeps its earlier layout
