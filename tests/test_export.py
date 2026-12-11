"""The public read-only export, on a copy of the toy edition: what it keeps, what it leaves out, and the controls that
must make it refuse (each is checked to fail below)."""
import json
import re
import shutil
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO))

from reading_edition import export as ex  # noqa: E402
from reading_edition.build import build  # noqa: E402
from reading_edition.config import Edition  # noqa: E402

NOTE = "PLANTED-NOTE-7731"
REPO_URL = "https://repo.example/lean"   # a test parameter: the engine and the settings never hold an address


def ledger(toy, status="checked", skip=()):
    build(Edition(toy), reports=False)
    fps = json.loads(re.search(r'id="edition-data">(.*?)</script>', (toy / "out/page/index.html").read_text(), re.S).group(1))["fingerprints"]
    items = {i: {"status": status, "fp": fps[i]["fp"], "fp_parts": fps[i]["parts"], "at": "2026-10-22T10:00:00-07:00",
                 "by": "author", "basis": "guided", "read_proof": i == "S02", "note": NOTE,
                 "log": [{"at": "2026-10-21T09:00:00-07:00", "status": "checked", "kind": "note", "text": NOTE, "fp": fps[i]["fp"]}]}
             for i in fps if i not in skip}
    (toy / "ledgers").mkdir(exist_ok=True)
    (toy / "ledgers/author.json").write_text(json.dumps({"about": "t", "reviewer": "author", "edition": "toy", "items": items}))


@pytest.fixture
def toy(tmp_path):
    d = tmp_path / "toy"
    shutil.copytree(REPO / "examples/toy", d, ignore=shutil.ignore_patterns("out", "ledgers", "notes.json"))
    tree = tmp_path / "tree"
    shutil.copytree(d / "lean", tree)
    ledger(d)
    return d


@pytest.fixture
def settings(toy, tmp_path):
    return {"reader": {"label": "the author", "name": None}, "paper": {"url": "../paper.pdf"},
            "lean": {"tag": "v1", "tree": str(tmp_path / "tree"), "prefix_map": {"lean/": ""}},
            "text_gate": {"internal": [r"\bpackets?\b"]}}


def run(toy, out, settings, **kw):
    return ex.export(Edition(toy), out, "author", settings, repo_url=REPO_URL, **kw)


def tree_text(out):
    return "\n".join(p.read_text(errors="ignore") for p in Path(out).rglob("*") if p.is_file() and p.suffix in (".html", ".json", ".js", ".css"))


def manifest_of(out):
    return json.loads((out / "EXPORT.json").read_text())


def data_of(out):
    html = (Path(out) / "index.html").read_text()
    return json.loads(re.search(r'id="edition-data">(.*?)</script>', html, re.S).group(1))


def test_export_is_static_read_only_and_keeps_the_marks(toy, settings, tmp_path):
    out = tmp_path / "out"
    r = run(toy, out, settings)
    assert r["mode"] == "preview" and r["gate_hits"] == 0 and r["certified"]
    D = data_of(out)
    pub = D["public"]
    assert pub["marks"]["S02"] == {"status": "checked", "read_proof": True, "at": "2026-10-22T10:00:00-07:00", "current": True}
    assert D["parent_notes"] == {} and D["changelog"] == [] and "paths" not in D and D["fingerprints"] == {}
    text = tree_text(out)
    assert NOTE not in text                                  # the log and the draft stay in the ledger
    for bad in ("vscode://", "api/checks", "api/ledgers", "api/playgrounds", "api/snapshot", "fonts.googleapis", "live.js"):
        assert bad not in text
    assert "Preview" in pub["banner"] and (out / "katex/LICENSE").is_file()
    assert json.loads((out / "EXPORT.json").read_text())["totals"]["checked"] == 3
    # Lean references are public files at lines of the published tree
    st = next(s for s in D["statements"] if s["id"] == "S02")
    assert st["lean"]["file"] == "Challenge/Toy.lean" and st["lean"]["line_start"] == 7
    assert not (tmp_path / "out.work").exists() and not (tmp_path / "out.tmp").exists()


def test_stale_and_unchecked_marks_say_so(toy, settings, tmp_path):
    ledger(toy, skip=("UF-INJ",))
    led = json.loads((toy / "ledgers/author.json").read_text())
    led["items"]["S01"]["fp"] = "0" * 16
    (toy / "ledgers/author.json").write_text(json.dumps(led))
    r = run(toy, tmp_path / "out", settings)
    m = data_of(tmp_path / "out")["public"]["marks"]
    assert m["UF-INJ"] == {"status": "open"} and m["S01"]["current"] is False and m["S02"]["current"] is True
    assert not r["certified"] and r["totals"]["stale"] == 1 and r["totals"]["open"] == 1


def test_control_editor_link_or_home_path_in_a_record_stops_the_export(toy, settings, tmp_path):
    for planted in ("vscode://file/x/y.lean:3:1", "/ho" + "me/someone/projects/x"):
        d = tmp_path / "t2"
        shutil.rmtree(d, ignore_errors=True)
        shutil.copytree(toy, d)
        f = d / "edition/statements.json"
        st = json.loads(f.read_text())
        st["statements"][1]["watch_for"] = [f"see {planted}"]
        f.write_text(json.dumps(st, indent=1))
        ledger(d)
        with pytest.raises(ex.ExportError, match="text gate"):
            run(d, tmp_path / "o2", settings)
        assert not (tmp_path / "o2").exists()


def test_control_internal_word_in_an_included_field_is_caught_with_its_record(toy, settings, tmp_path):
    f = toy / "edition/statements.json"
    st = json.loads(f.read_text())
    st["statements"][1]["watch_for"] = ["a packet of work"]
    f.write_text(json.dumps(st, indent=1))
    ledger(toy)
    with pytest.raises(ex.ExportError) as e:
        run(toy, tmp_path / "o", settings)
    assert "S02" in str(e.value) and "packet" in str(e.value)
    settings["drop"] = [{"path": "statements/id:S02/watch_for", "reason": "test"}]   # a field may be left out
    assert run(toy, tmp_path / "o", settings)["gate_hits"] == 0


def test_control_third_party_crop_is_caught(toy, settings, tmp_path):
    ledger(toy)
    page = toy / "out/page"
    (page / "crops/src").mkdir(parents=True)
    (page / "crops/src/x.png").write_bytes(b"\x89PNG-third-party")
    (page / "source_crops.json").write_text(json.dumps({"crops": {"k": {"file": "crops/src/x.png", "lines": 1}}, "figures": []}))
    (page / "crops.json").write_text(json.dumps({"L11-13": {"pages": [1], "files": ["crops/src/x.png"]}}))
    with pytest.raises(ex.ExportError, match="cropped from a cited paper"):
        run(toy, tmp_path / "o", settings)
    # the same bytes under another name are caught by their hash
    (page / "crops/y.png").write_bytes(b"\x89PNG-third-party")
    (page / "crops.json").write_text(json.dumps({"L11-13": {"pages": [1], "files": ["crops/y.png"]}}))
    with pytest.raises(ex.ExportError, match="cited paper"):
        run(toy, tmp_path / "o", settings)


def test_control_a_declaration_missing_from_the_published_tree_stops_it(toy, settings, tmp_path):
    f = tmp_path / "tree/Challenge/Toy.lean"
    f.write_text(f.read_text().replace("double_even", "renamed_theorem"))
    with pytest.raises(ex.ExportError, match="Lean location"):
        run(toy, tmp_path / "o", settings)
    (tmp_path / "tree/Challenge/Toy.lean").unlink()
    with pytest.raises(ex.ExportError, match="not in the published tree"):
        run(toy, tmp_path / "o", settings)


def test_control_require_certified_refuses_an_unchecked_item(toy, settings, tmp_path):
    ledger(toy, skip=("UF-INJ",))
    with pytest.raises(ex.ExportError, match="does not certify"):
        run(toy, tmp_path / "o", settings, require_certified=True, paper_pdf=toy / "paper/main.tex")
    assert not (tmp_path / "o").exists()


def test_release_mode_needs_the_address_and_the_pinned_paper(toy, settings, tmp_path):
    with pytest.raises(ex.ExportError, match="repository"):
        ex.export(Edition(toy), tmp_path / "o", "author", settings, require_certified=True)
    ed = Edition(toy)
    assert ed.get("paper", "pdf") is None   # the toy has no PDF: no served-paper check applies
    r = run(toy, tmp_path / "o", settings, require_certified=True)
    assert r["mode"] == "release" and data_of(tmp_path / "o")["public"]["banner"] == ""


PENDING = "Internal certification pending. The author's check of these statements against their Lean text is in progress."


def test_control_a_release_of_an_uncertified_edition_needs_its_label(toy, settings, tmp_path):
    """A site may carry the latest version before certification (2026-11-22); the page then says where its check
    stands, on every page. Without the label the release is refused and nothing is written."""
    ledger(toy, skip=("UF-INJ",))
    with pytest.raises(ex.ExportError, match="label"):
        run(toy, tmp_path / "o", settings, release=True)
    assert not (tmp_path / "o").exists()
    r = run(toy, tmp_path / "o", dict(settings, label=PENDING), release=True)
    D = data_of(tmp_path / "o")
    assert r["mode"] == "release" and not r["certified"] and D["public"]["mode"] == "release"
    assert D["public"]["banner"] == PENDING                 # the label alone: no preview line
    with pytest.raises(ex.ExportError, match="repository"):  # still a release: the address is needed
        ex.export(Edition(toy), tmp_path / "o2", "author", dict(settings, label=PENDING), release=True)


def test_a_label_leads_the_banner_in_either_mode(toy, settings, tmp_path):
    run(toy, tmp_path / "c", dict(settings, label="Internally certified."), require_certified=True)
    assert data_of(tmp_path / "c")["public"]["banner"] == "Internally certified."
    run(toy, tmp_path / "p", dict(settings, label=PENDING))
    assert data_of(tmp_path / "p")["public"]["banner"].startswith(PENDING + " Preview: this page is a preview")


def test_control_an_internal_word_in_the_label_is_caught(toy, settings, tmp_path):
    ledger(toy, skip=("UF-INJ",))
    with pytest.raises(ex.ExportError, match="packet"):
        run(toy, tmp_path / "o", dict(settings, label=PENDING + " See the packet."), release=True)
    assert not (tmp_path / "o").exists()


def test_the_working_edition_is_not_written(toy, settings, tmp_path):
    before = {p: p.read_bytes() for p in toy.rglob("*") if p.is_file()}
    run(toy, tmp_path / "o", settings)
    after = {p: p.read_bytes() for p in toy.rglob("*") if p.is_file()}
    assert before == after


def test_template_regions_and_comment_stripping():
    assert "vscode://" not in ex.public_template((REPO / "reading_edition/template.html").read_text())
    assert ex.code_of("def a := 1 -- x\n/- n /- m -/ -/ def b := \"--\"") == 'def a := 1 def b := "--"'


def test_select_and_drop_paths():
    d = {"a": [{"id": "X", "b": 1}, {"id": "Y", "b": 2}], "c": {"tex_file": 3, "k": {"tex_file": 4}}}
    assert ex.drop_path(d, "**/tex_file") == 2 and d["c"] == {"k": {}}
    assert ex.drop_path(d, "a/id:Y") == 1 and d["a"] == [{"id": "X", "b": 1}]


REVIEW = {"note": "This edition was reviewed internally before its release.",
          "external_none": "External review is pending; reviews received will be noted here."}


def test_review_note_replaces_every_mark(toy, settings, tmp_path):
    """With `review` in the settings the page carries no mark, date, count, reviewer or ledger, and shows the note."""
    s = dict(settings, review=REVIEW, reader={"label": "the author", "name": "Reader Name"})
    out = tmp_path / "out"
    run(toy, out, s)
    d = data_of(out)
    assert d["public"]["marks"] == {} and d["public"]["reader"]["label"] == "" and d["public"]["reader"]["name"] is None
    assert d["public"]["review"]["note"] == REVIEW["note"] and d["public"]["review"]["external"] == []
    assert "provenance" not in d["public"] and "ledger_sha256" not in manifest_of(out)
    for gone in ("2026-10-22T10:00:00", "2026-10-21T09:00:00", NOTE, "Reader Name"):
        assert gone not in tree_text(out), gone          # nowhere in any file
    data_text = json.dumps(d)
    for gone in ("2026-10-22", "guided", '"read_proof": true'):
        assert gone not in data_text, gone                # nowhere in the page's data (the template's own code may say them)
    manifest = json.loads((out / "EXPORT.json").read_text())
    assert not {"reader", "ledger_sha256", "problems"} & set(manifest)
    assert manifest["totals"] == {"items": sum(len(s["items"]) for s in d["sittings"])}
    assert manifest["review"]["note"] == REVIEW["note"]


def test_review_note_settings_are_checked(toy, settings, tmp_path):
    with pytest.raises(ex.ExportError, match="review.note"):
        run(toy, tmp_path / "a", dict(settings, review={"external_none": "x"}))
    with pytest.raises(ex.ExportError, match="external_none"):
        run(toy, tmp_path / "b", dict(settings, review={"note": "x"}))
    with pytest.raises(ex.ExportError, match=r"external\[0\]"):
        run(toy, tmp_path / "c", dict(settings, review={"note": "x", "external": [{"by": "Someone"}]}))
    out = tmp_path / "d"
    run(toy, out, dict(settings, review={"note": "x", "external": [{"by": "A Reviewer", "date": "2027-01-05", "summary": "read sections 1-3"}]}))
    assert data_of(out)["public"]["review"]["external"] == [{"by": "A Reviewer", "date": "2027-01-05", "summary": "read sections 1-3"}]


def test_review_note_still_needs_certification_in_release_mode(toy, settings, tmp_path):
    ledger(toy, skip=("S01",))
    with pytest.raises(ex.ExportError, match="does not certify"):
        run(toy, tmp_path / "out", dict(settings, review=REVIEW), require_certified=True, paper_pdf=toy / "paper.pdf")


def with_paper_source(toy, settings, tmp_path, text=None):
    """The settings with the paper's source in the published tree, as the toy's own file or as `text`."""
    src = tmp_path / "tree/papers/toy/main.tex"
    src.parent.mkdir(parents=True, exist_ok=True)
    src.write_bytes((toy / "paper/main.tex").read_bytes() if text is None else text.encode())
    return {**settings, "paper": {**settings["paper"], "source": "papers/toy/main.tex"}}


def test_paper_source_in_the_published_tree_is_linked(toy, settings, tmp_path):
    out = tmp_path / "out"
    run(toy, out, with_paper_source(toy, settings, tmp_path))
    pub = data_of(out)["public"]
    assert pub["paper_source"] == "papers/toy/main.tex" and pub["repo"]["url"] == REPO_URL
    assert manifest_of(out)["paper"]["tex"]["published"] == "papers/toy/main.tex"
    assert json.loads((out / "EXPORT.json").read_text())["paper_source_linked"] is True
    html = (out / "index.html").read_text()
    assert "function texLink" in html and "vscode://" not in html


def test_control_a_paper_source_that_is_not_the_pinned_one_is_not_linked(toy, settings, tmp_path):
    s = with_paper_source(toy, settings, tmp_path, (toy / "paper/main.tex").read_text() + "% one more line\n")
    r = run(toy, tmp_path / "o", s)
    assert data_of(tmp_path / "o")["public"]["paper_source"] is None
    assert any("not the pinned source" in w for w in r["warnings"])
    with pytest.raises(ex.ExportError, match="not the pinned source"):
        run(toy, tmp_path / "o2", s, require_certified=True)


def test_control_a_paper_source_missing_from_the_tree_stops_it(toy, settings, tmp_path):
    s = {**settings, "paper": {**settings["paper"], "source": "papers/toy/main.tex"}}
    with pytest.raises(ex.ExportError, match="paper.source papers/toy/main.tex: not in the published tree"):
        run(toy, tmp_path / "o", s)


APPENDIX = "\\begin{theorem}\\label{thm:app}\nEvery $d(n)$ is even.\n\\end{theorem}\n"


def with_input_passage(toy):
    """The toy with an appendix in its own file that the paper inputs, cited by S02 (as in the engine's build test),
    and the author's ledger re-marked against the new fingerprints."""
    (toy / "paper/appendix.tex").write_text(APPENDIX)
    st_f = toy / "edition/statements.json"
    st = json.loads(st_f.read_text())
    st["anchors"]["A900"] = {"kind": "lines", "label": "thm:app", "tex_file": "paper/appendix.tex", "line_start": 1,
                             "line_end": 3, "text": APPENDIX.rstrip("\n"), "page": 1, "page_end": 1}
    next(s for s in st["statements"] if s["id"] == "S02")["paper_anchors"].append(
        {"anchor": "A900", "role": "Appendix theorem", "page": 1})
    st_f.write_text(json.dumps(st))
    ledger(toy)


def test_a_passage_in_an_input_file_is_pinned_and_unlinked_without_a_paper_source(toy, settings, tmp_path):
    with_input_passage(toy)
    r = run(toy, tmp_path / "o", settings)
    assert r["gate_hits"] == 0 and not any("input" in w for w in r["warnings"])
    D = data_of(tmp_path / "o")
    assert D["anchors"]["A900"]["input"] == "appendix.tex" and D["public"]["paper_inputs"] == {}
    pin = manifest_of(tmp_path / "o")["paper"]["inputs"]
    assert pin == [{"name": pin[0]["name"], "file": "appendix.tex",
                    "sha256": ex.sha_bytes(APPENDIX.encode())}] and pin[0]["name"].endswith("appendix.tex")
    assert json.loads((tmp_path / "o/EXPORT.json").read_text())["paper_inputs_linked"] == []


def test_a_passage_in_an_input_file_is_linked_beside_the_paper_source(toy, settings, tmp_path):
    with_input_passage(toy)
    s = with_paper_source(toy, settings, tmp_path)
    (tmp_path / "tree/papers/toy/appendix.tex").write_text(APPENDIX)
    r = run(toy, tmp_path / "o", s, require_certified=True)
    assert r["mode"] == "release" and r["warnings"] == []
    pub = data_of(tmp_path / "o")["public"]
    assert pub["paper_inputs"] == {"appendix.tex": "papers/toy/appendix.tex"}
    assert manifest_of(tmp_path / "o")["paper"]["inputs"][0]["published"] == "papers/toy/appendix.tex"
    assert json.loads((tmp_path / "o/EXPORT.json").read_text())["paper_inputs_linked"] == ["appendix.tex"]
    html = (tmp_path / "o/index.html").read_text()
    assert "PUB.paper_inputs" in html and "vscode://" not in html


@pytest.mark.parametrize("copy, why", [("% changed\n" + APPENDIX, "holds a copy that is not the pinned file"),
                                       (None, "does not hold it")])
def test_control_an_input_file_the_tree_does_not_hold_as_pinned_is_not_linked(toy, settings, tmp_path, copy, why):
    with_input_passage(toy)
    s = with_paper_source(toy, settings, tmp_path)
    if copy is not None:
        (tmp_path / "tree/papers/toy/appendix.tex").write_text(copy)
    r = run(toy, tmp_path / "o", s)
    assert data_of(tmp_path / "o")["public"]["paper_inputs"] == {}
    assert any(why in w and "papers/toy/appendix.tex" in w for w in r["warnings"])
    with pytest.raises(ex.ExportError, match=why):
        run(toy, tmp_path / "o2", s, require_certified=True)


def test_a_public_page_keeps_only_the_definitions_and_symbols_it_shows(toy, settings, tmp_path):
    # a scoped edition's data holds the whole data set's tables; the page reaches them only through its items
    st_f = toy / "edition/statements.json"
    st = json.loads(st_f.read_text())
    st["definitions"]["Other.unused"] = dict(st["definitions"]["double"])
    st["symbol_table"]["u"] = {"paper": "u", "lean_defined": "Other.unused", "paper_defined": "elsewhere"}
    st_f.write_text(json.dumps(st))
    ledger(toy)
    working = json.loads(re.search(r'id="edition-data">(.*?)</script>', (toy / "out/page/index.html").read_text(),
                                   re.S).group(1))
    assert "Other.unused" in working["definitions"] and "u" in working["symbols"]   # the working page holds both
    r = run(toy, tmp_path / "o", settings)
    D = data_of(tmp_path / "o")
    assert sorted(D["definitions"]) == ["double"] and sorted(D["symbols"]) == ["double"]
    assert r["left_out"] == {"definitions": 1, "symbols": 1} and "Other.unused" not in tree_text(tmp_path / "o")


def test_sources_map_a_working_source_to_its_public_citation(toy, settings, tmp_path):
    st_f = toy / "edition/statements.json"
    st = json.loads(st_f.read_text())
    next(s for s in st["statements"] if s["id"] == "S02").setdefault("published", []).append(
        {"source": "lean/NOTES-7731.md", "number": "item 1", "quotation": "The library's own account."})
    st_f.write_text(json.dumps(st))
    ledger(toy)
    r = run(toy, tmp_path / "plain", settings)                        # control: unmapped, the working path is published
    assert "lean/NOTES-7731.md" in tree_text(tmp_path / "plain") and r["sources_mapped"] == {}
    s = {**settings, "sources": [{"from": "lean/NOTES-7731.md", "to": "Library README", "reason": "not published"},
                                 {"from": "lean/NONE.md", "to": "x", "reason": "matches nothing"}]}
    r = run(toy, tmp_path / "o", s)
    pub = next(x for x in data_of(tmp_path / "o")["statements"] if x["id"] == "S02")["published"]
    assert pub[-1]["source"] == "Library README" and "NOTES-7731" not in tree_text(tmp_path / "o")
    assert r["sources_mapped"] == {"lean/NOTES-7731.md": 1, "lean/NONE.md": 0}
    assert any("sources lean/NONE.md" in w for w in r["warnings"])
    with pytest.raises(ex.ExportError, match="needs from, to and a reason"):
        run(toy, tmp_path / "o2", {**settings, "sources": [{"from": "lean/NOTES-7731.md", "to": "Library README"}]})


def test_a_cited_span_whose_comments_were_reworded_is_shown_as_published(toy, settings, tmp_path):
    f = tmp_path / "tree/Challenge/Toy.lean"
    f.write_text(f.read_text().replace("2 ∣ double n := by\n", "2 ∣ double n := by -- worded for release\n"))
    r = run(toy, tmp_path / "o", settings)
    st = next(s for s in data_of(tmp_path / "o")["statements"] if s["id"] == "S02")
    assert st["lean"]["text"].startswith("theorem double_even (n : Nat) : 2 ∣ double n := by -- worded for release")
    assert (st["lean"]["line_start"], st["lean"]["line_end"]) == (7, 8)
    assert r["lean_relations"]["comments_only"] == 1 and len(r["comment_edited_spans"]) == 1


def test_control_a_cited_span_whose_code_changed_still_stops_it(toy, settings, tmp_path):
    f = tmp_path / "tree/Challenge/Toy.lean"
    f.write_text(f.read_text().replace("  sorry", "  exact ⟨n, rfl⟩"))
    with pytest.raises(ex.ExportError, match="cannot locate"):
        run(toy, tmp_path / "o", settings)


def test_a_reviewed_code_edit_outside_the_cited_spans_is_accepted_only_at_its_hash(toy, settings, tmp_path):
    f = tmp_path / "tree/Toy/Defs.lean"
    f.write_text(f.read_text() + "\ntheorem released_name : True := trivial\n")
    with pytest.raises(ex.ExportError, match="code differs"):                      # control: not reviewed
        run(toy, tmp_path / "o0", settings)
    review = {"file": "Toy/Defs.lean", "sha256": ex.sha_bytes(f.read_bytes()), "reason": "a lemma renamed for release"}
    s = {**settings, "lean": {**settings["lean"], "code_edits": [review]}}
    r = run(toy, tmp_path / "o", s)
    assert r["lean_relations"]["code_edited"] == 1
    files = {x["path"]: x for x in manifest_of(tmp_path / "o")["lean"]["files"]}
    assert files["Toy/Defs.lean"]["relation"] == "code_edited" and files["Toy/Defs.lean"]["reason"] == review["reason"]
    f.write_text(f.read_text() + "-- changed after the review\n")                # control: another version
    with pytest.raises(ex.ExportError, match="reviews another version"):
        run(toy, tmp_path / "o2", s)


def explore_cfg(toy, public):
    app = toy / "app"
    app.mkdir()
    (app / "index.html").write_text("<!doctype html><title>app</title>")
    cfg = (toy / "edition.yaml").read_text() + ("explore:\n  dir: app\n" + ("  public: true\n" if public else "")
                                                + "  items:\n    S01:\n      - {scene: s1}\n")
    (toy / "edition.yaml").write_text(cfg)


def test_explore_is_left_out_of_a_public_page_unless_marked_public(toy, settings, tmp_path):
    explore_cfg(toy, public=False)
    run(toy, tmp_path / "pub", settings)
    assert data_of(tmp_path / "pub")["explore"] is None and not (tmp_path / "pub/explore").exists()


def test_explore_marked_public_is_copied_and_gated(toy, settings, tmp_path):
    explore_cfg(toy, public=True)
    run(toy, tmp_path / "pub", settings)
    assert data_of(tmp_path / "pub")["explore"]["items"]["S01"][0]["scene"] == "s1"
    assert "sha256" not in data_of(tmp_path / "pub")["explore"]      # public pages carry no digest
    assert (tmp_path / "pub/explore/index.html").is_file()
    (toy / "app/index.html").write_text("<!doctype html><title>the packet's app</title>")   # an internal word
    with pytest.raises(ex.ExportError):
        run(toy, tmp_path / "pub2", settings)


def test_export_of_an_edition_with_a_check_set(toy, settings, tmp_path):
    """The check set goes to the public page (the overview's line, the lists, the definitions at public lines), the
    closure file only by its hash; certification is on the check set, so an unmarked reading aid does not stop it."""
    import hashlib
    import yaml
    lean = toy / "lean"
    def span(f, a, b):
        return "\n".join((lean / f).read_text().split("\n")[a - 1:b])
    def sha(t):
        return hashlib.sha256(t if isinstance(t, bytes) else t.encode()).hexdigest()
    (toy / "check_set").mkdir()
    (toy / "check_set/closure.json").write_text(json.dumps({
        "schema": "reading-edition/closure/v1",
        "files": {f: sha((lean / f).read_bytes()) for f in ("Toy/Defs.lean", "Challenge/Toy.lean")},
        "definitions": [{"name": "double", "file": "Toy/Defs.lean", "line_start": 4, "line_end": 4,
                         "text_sha256": sha(span("Toy/Defs.lean", 4, 4))}],
        "statements": [{"item": "S02", "name": "Toy.double_even", "file": "Challenge/Toy.lean", "line_start": 7,
                        "line_end": 8, "text_sha256": sha(span("Challenge/Toy.lean", 7, 8)), "closure": ["double"]}]}))
    cfg = yaml.safe_load((toy / "edition.yaml").read_text())
    cfg["check_set"] = {"headlines": ["S02"], "closure": "lean", "closure_file": "check_set/closure.json"}
    (toy / "edition.yaml").write_text(yaml.safe_dump(cfg))
    ledger(toy, skip=("UF-INJ",))
    out = tmp_path / "out"
    r = run(toy, out, settings, require_certified=True, paper_pdf=None)
    assert r["certified"] and r["gate_hits"] == 0, r
    cs = data_of(out)["check_set"]
    assert cs["items"] == ["S02"] and cs["closure"]["file"] == "" and cs["closure"]["sha256"]
    assert cs["definitions"][0]["file"] == "Toy/Defs.lean" and cs["definitions"][0]["line_start"] == 4
    assert cs["sentence"].startswith("To certify this release, check one statement")


def with_export_data(toy, spec):
    # the edition's own export data: a second unformalized file, named only by `export.data` in edition.yaml
    src = json.loads((toy / "edition/unformalized.json").read_text())
    src["items"][0]["note"] = "PUBLIC-ONLY-NOTE-4417"
    (toy / "edition/unformalized.public.json").write_text(json.dumps(src))
    cfg = (toy / "edition.yaml").read_text() + "export:\n  data:\n    unformalized:\n" + "".join(f"      {k}: {v}\n" for k, v in spec.items())
    (toy / "edition.yaml").write_text(cfg)


def test_export_data_replaces_a_data_file_in_the_export_only(toy, settings, tmp_path):
    with_export_data(toy, {"file": "edition/unformalized.public.json", "reason": "the public version of the remark"})
    r = run(toy, tmp_path / "o", settings)
    assert r["data_overrides"] == [{"data": "unformalized", "file": "edition/unformalized.public.json",
                                    "reason": "the public version of the remark"}]
    assert "PUBLIC-ONLY-NOTE-4417" in tree_text(tmp_path / "o")
    build(Edition(toy), reports=False)   # the served page still reads data.unformalized
    assert "PUBLIC-ONLY-NOTE-4417" not in (toy / "out/page/index.html").read_text()


@pytest.mark.parametrize("spec, why", [({"file": "edition/unformalized.public.json"}, "are required"),
                                       ({"file": "edition/absent.json", "reason": "r"}, "is not a file")])
def test_control_export_data_without_a_reason_or_a_file_stops_it(toy, settings, tmp_path, spec, why):
    with_export_data(toy, spec)
    with pytest.raises(ex.ExportError, match=why):
        run(toy, tmp_path / "o", settings)
    assert not (tmp_path / "o").exists()


def with_export_edits(toy, edits):
    # the edition's own text edits for its exports: `export.edits` in edition.yaml
    import yaml as _yaml
    cfg = _yaml.safe_load((toy / "edition.yaml").read_text())
    (toy / "edition.yaml").write_text((toy / "edition.yaml").read_text() + _yaml.safe_dump({"export": {"edits": edits}}))
    assert "export" not in cfg


def test_export_edits_change_the_export_only_and_keep_the_marks(toy, settings, tmp_path):
    with_export_edits(toy, [{"path": "unformalized/id:UF-INJ/item", "old": "is injective", "new": "is one-to-one",
                             "reason": "the public wording"},
                            {"path": "unformalized/id:UF-INJ/thm_main_depends", "pattern": r":\s.*$", "new": ".",
                             "reason": "the public form"}])
    r = run(toy, tmp_path / "o", settings)
    assert r["edits"] == [{"path": "unformalized/id:UF-INJ/item", "reason": "the public wording", "values": 1},
                          {"path": "unformalized/id:UF-INJ/thm_main_depends", "reason": "the public form", "values": 1}]
    rec = next(x for x in data_of(tmp_path / "o")["unformalized"] if x["id"] == "UF-INJ")
    assert rec["item"] == "Remark 1: the map d is one-to-one." and rec["thm_main_depends"] == "No."
    assert data_of(tmp_path / "o")["public"]["marks"]["UF-INJ"]["current"]   # the mark keeps the record's fingerprint
    build(Edition(toy), reports=False)              # the served page keeps the record as it is
    assert "is one-to-one" not in (toy / "out/page/index.html").read_text()


def test_contrast_export_data_on_a_reviewed_record_leaves_its_mark_stale(toy, settings, tmp_path):
    # why the edits apply after the marks: a data file changes the record's fingerprint, and the reviewer's mark lapses
    with_export_data(toy, {"file": "edition/unformalized.public.json", "reason": "the public version of the remark"})
    run(toy, tmp_path / "o", settings)
    assert not data_of(tmp_path / "o")["public"]["marks"]["UF-INJ"]["current"]


@pytest.mark.parametrize("edit, why", [
    ({"path": "unformalized/id:UF-INJ/item", "old": "injective", "new": "x"}, "are required"),
    ({"path": "unformalized/id:UF-INJ/item", "old": "injective", "pattern": "d", "new": "x", "reason": "r"}, "are required"),
    ({"path": "unformalized/id:UF-INJ/item", "old": "injective", "reason": "r"}, "are required"),
    ({"path": "unformalized/id:UF-NONE/item", "old": "injective", "new": "x", "reason": "r"}, "names nothing"),
    ({"path": "unformalized/id:UF-INJ/proved_in_paper", "old": "1", "new": "x", "reason": "r"}, "not text"),
    ({"path": "unformalized/id:UF-INJ/item", "old": "surjective", "new": "x", "reason": "r"}, "occurs 0 times"),
    ({"path": "unformalized/id:UF-INJ/item", "pattern": "e", "new": "x", "reason": "r"}, "times, not once"),
])
def test_control_export_edits_that_do_not_match_once_stop_it(toy, settings, tmp_path, edit, why):
    with_export_edits(toy, [edit])
    with pytest.raises(ex.ExportError, match=why):
        run(toy, tmp_path / "o", settings)
    assert not (tmp_path / "o").exists()


def _overview(out):
    """The public page's overview as a browser draws it: whether the banner shows, its text, the overview's top-level
    blocks in order (class names) and the review panel's text."""
    pytest.importorskip("playwright")
    from playwright.sync_api import sync_playwright
    from reading_edition.snapshot import ARGS, find_browser
    with sync_playwright() as p:
        exe = find_browser()
        try:
            b = p.chromium.launch(executable_path=exe, headless=True, args=ARGS) if exe else p.chromium.launch()
        except Exception as e:  # noqa: BLE001 - no usable browser on this machine
            pytest.skip(f"no browser: {e}")
        pg = b.new_page()
        pg.goto((Path(out) / "index.html").as_uri())
        pg.wait_for_selector("#view .cards")
        got = pg.evaluate("""() => ({
          banner: !document.getElementById("previewBanner").hidden, text: document.getElementById("previewBanner").textContent,
          blocks: [...document.getElementById("view").children].map((c) => c.className),
          review: [...document.querySelectorAll("#view section")].filter((s) => /What has been checked|Review/.test(s.querySelector("h3")?.textContent || "")).map((s) => s.innerText).join("\\n")})""")
        b.close()
    return got


def test_a_release_overview_opens_on_its_counts_with_the_check_set_last_and_no_banner(toy, settings, tmp_path):
    """The overview comes first, with no banner above it; the check set sits at the bottom; the release label opens
    the review panel. A preview keeps its banner (the control below)."""
    import yaml
    cfg = yaml.safe_load((toy / "edition.yaml").read_text())
    cfg["check_set"] = {"headlines": ["S02"]}
    (toy / "edition.yaml").write_text(yaml.safe_dump(cfg, sort_keys=False))
    ledger(toy, skip=("UF-INJ",))
    run(toy, tmp_path / "rel", dict(settings, label=PENDING), release=True)
    got = _overview(tmp_path / "rel")
    assert not got["banner"]
    assert "cs-panel" in got["blocks"][-1] and not any("cs-panel" in c for c in got["blocks"][:-1])
    assert got["blocks"].index("cards") < len(got["blocks"]) - 1
    assert got["review"].count(PENDING) == 1


def test_control_a_preview_keeps_its_banner(toy, settings, tmp_path):
    ledger(toy, skip=("UF-INJ",))
    run(toy, tmp_path / "pre", dict(settings, label=PENDING))
    got = _overview(tmp_path / "pre")
    assert got["banner"] and got["text"].startswith(PENDING + " Preview: this page is a preview")


UNPUBLISHED = "The Lean library of these statements is not published yet; this page shows each statement's checked text."


def test_an_unpublished_library_is_released_with_its_files_named_not_linked(toy, settings, tmp_path):
    """A library not yet published (2026-12-02): a release needs no address, and every Lean file the page cites is
    named by its place in the library, with the reason, and linked nowhere."""
    s = dict(settings, lean={"unpublished": UNPUBLISHED, "prefix_map": {"lean/": ""}})
    r = ex.export(Edition(toy), tmp_path / "o", "author", s, require_certified=True)
    D = data_of(tmp_path / "o")
    assert r["mode"] == "release" and D["public"]["repo"] is None and D["public"]["unpublished"] == UNPUBLISHED
    files = manifest_of(tmp_path / "o")["lean"]["files"]
    assert files and {f["relation"] for f in files} == {"unpublished"} and all(f["sha256"] is None for f in files)
    assert all(not f["path"].startswith("lean/") for f in files)
    assert sorted(D["public"]["unlinked"]) == sorted(f["path"] for f in files)
    text = tree_text(tmp_path / "o")
    # the template's own code builds repository links (`/blob/`), but no address reaches the page to build one from
    assert REPO_URL not in text and not re.search(r"https?://[^\s\"']*/blob/", text)


def test_control_an_unpublished_library_with_an_address_or_a_tree_is_refused(toy, settings, tmp_path):
    s = dict(settings, lean={"unpublished": UNPUBLISHED, "prefix_map": {"lean/": ""}})
    with pytest.raises(ex.ExportError, match="no address"):
        run(toy, tmp_path / "o", s, require_certified=True)
    with pytest.raises(ex.ExportError, match="no tree"):
        ex.export(Edition(toy), tmp_path / "o", "author", dict(s, lean=dict(s["lean"], tree=str(tmp_path / "tree"))))
    assert not (tmp_path / "o").exists()
    with pytest.raises(ex.ExportError, match="unpublished"):   # neither: a release still needs one or the other
        ex.export(Edition(toy), tmp_path / "o", "author", settings, require_certified=True)


def test_explore_code_takes_the_code_exemptions_and_nothing_else_does(toy, settings, tmp_path):
    """`explore.code` (2026-12-02): the explorer's own scripts are gated as page code, so `code_exempt` applies to
    them (a browser property such as `window.parent`); without it they are gated as text, and a glob that matches
    nothing stops the export."""
    explore_cfg(toy, public=True)
    (toy / "app/app.js").write_text("window.parent.postMessage({kind: 'x'}, location.origin);\n")
    s = dict(settings, text_gate={"internal": [r"\bpackets?\b", r"\bparent\b"], "code_exempt": [r"\bparent\b"]})
    with pytest.raises(ex.ExportError, match="text gate"):
        run(toy, tmp_path / "a", s)
    cfg = (toy / "edition.yaml").read_text()
    (toy / "edition.yaml").write_text(cfg.replace("  public: true\n", "  public: true\n  code: ['*.js']\n"))
    run(toy, tmp_path / "b", s)
    assert (tmp_path / "b/explore/app.js").is_file()
    (toy / "edition.yaml").write_text(cfg.replace("  public: true\n", "  public: true\n  code: ['*.mjs']\n"))
    with pytest.raises(ex.ExportError, match="matches no file"):
        run(toy, tmp_path / "c", s)


def test_public_page_carries_no_digest(toy, settings, tmp_path):
    """A public page shows no build panel and carries no digest of the Lean files or the paper's PDF, in its view or
    its data; EXPORT.json keeps them. (The anchors keep their passages' text digests, which no view shows.)"""
    out = tmp_path / "out"
    run(toy, out, settings)
    m, html = manifest_of(out), (out / "index.html").read_text()
    digests = [f["sha256"] for f in m["lean"]["files"] if f.get("sha256")]
    digests += [m["paper"]["pdf"]["sha256"]] if (m["paper"].get("pdf") or {}).get("sha256") else []
    assert digests and all(len(x) == 64 for x in digests)
    for x in digests:
        assert x not in html, x
    assert "provenance" not in data_of(out)["public"]
    for gone in ("What this edition was built from", "What the marks were made against", "pubProvenancePanel"):
        assert gone not in html, gone
    assert not keys_named(data_of(out), "file_sha256")


def keys_named(node, key, path=""):
    """The paths in node where a dict has the key."""
    if isinstance(node, dict):
        return [path] * (key in node) + [p for k, v in node.items() for p in keys_named(v, key, f"{path}/{k}")]
    if isinstance(node, list):
        return [p for i, v in enumerate(node) for p in keys_named(v, key, f"{path}/{i}")]
    return []


def test_an_unlisted_lean_file_keeps_no_digest_on_the_page(toy, settings, tmp_path):
    """A Lean location outside the published tree, listed as unlinked, shows its bare name and carries no digest
    (2026-12-03: such locations kept their file_sha256, because the unlinked branch returned before the pop)."""
    digest = json.loads((toy / "edition/statements.json").read_text())["definitions"]["double"]["file_sha256"]
    out = tmp_path / "out"
    run(toy, out, {**settings, "lean": {**settings["lean"],
                                        "unlinked": [{"file": "Toy/Defs.lean", "reason": "not in the release"}]}})
    data, html = data_of(out), (out / "index.html").read_text()
    assert '"Toy/Defs.lean"' in html
    assert digest not in html
    assert not keys_named(data, "file_sha256")
