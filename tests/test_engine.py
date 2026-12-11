"""End-to-end tests on a copy of the toy edition: build, pins, dependency order, ledgers, fingerprints, answers."""
import hashlib
import json
import re
import shutil
import subprocess
import sys
import threading
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO))

from reading_edition import cli, serve  # noqa: E402
from reading_edition.build import build  # noqa: E402
from reading_edition.config import Edition  # noqa: E402


@pytest.fixture
def toy(tmp_path):
    d = tmp_path / "toy"
    shutil.copytree(REPO / "examples/toy", d, ignore=shutil.ignore_patterns("out", "ledgers", "notes.json"))
    return d


def run_build(d, *args):
    return subprocess.run([sys.executable, "-B", "-m", "reading_edition.build", str(d), *args], cwd=REPO,
                          capture_output=True, text=True)


def page_data(d):
    html = (d / "out/page/index.html").read_text()
    return json.loads(re.search(r'id="edition-data">(.*?)</script>', html, re.S).group(1))


def test_build_and_fingerprints(toy):
    r = run_build(toy)
    assert r.returncode == 0, r.stdout + r.stderr
    data = page_data(toy)
    assert set(data["fingerprints"]) == {"S01", "S02", "UF-INJ"}
    assert set(data["fingerprints"]["S02"]["parts"]) == {"the Lean statement", "definition double",
                                                         "paper passage A002"}
    assert [s["items"] for s in data["sittings"]] == [["S01"], ["S02", "UF-INJ"]]
    assert data["proofs"]["Toy.double_even"]["core"]["name"] == "double_even_core"
    assert "PINS OK" in run_build(toy, "--check-pins").stdout


def test_changed_pinned_file_fails(toy):
    defs = toy / "lean/Toy/Defs.lean"
    defs.write_text(defs.read_text().replace("2 * n", "n + n"))
    r = run_build(toy, "--check-pins")
    assert r.returncode == 1 and "pin defs" in r.stdout


def test_user_root_pins_resolve_under_home(toy, tmp_path, monkeypatch):
    home = tmp_path / "home"
    (home / ".cache/src").mkdir(parents=True)
    f = home / ".cache/src/paper.pdf"
    f.write_bytes(b"cached source")
    monkeypatch.setenv("HOME", str(home))
    st_path = toy / "edition/statements.json"
    st = json.loads(st_path.read_text())
    import hashlib
    st["pins"]["external"] = {"path": "<user-root>/.cache/src/paper.pdf",
                              "sha256": hashlib.sha256(b"cached source").hexdigest()}
    st_path.write_text(json.dumps(st))
    assert "PINS OK" in run_build(toy, "--check-pins").stdout
    f.write_bytes(b"changed")
    r = run_build(toy, "--check-pins")
    assert r.returncode == 1 and "pin external" in r.stdout


def test_solution_dirs_list_and_glob(toy):
    import yaml
    sub = toy / "lean/Toy/Sub"
    sub.mkdir(parents=True)
    src = toy / "lean/Toy"
    cfgf = toy / "edition.yaml"
    cfg = yaml.safe_load(cfgf.read_text())
    sol = cfg["lean"]["solution_dir"]
    moved = [f for f in sorted((toy / "lean" / sol).glob("*.lean")) if "double_even" in f.read_text()
             and "theorem double_even" in f.read_text()]
    assert moved
    for f in moved:
        f.rename(sub / f.name)
    assert run_build(toy).returncode == 0
    assert "Toy.double_even" not in page_data(toy)["proofs"]   # not found in the top level alone
    cfg["lean"]["solution_dir"] = [sol]
    cfg["lean"]["solution_glob"] = "**/*.lean"
    cfgf.write_text(yaml.safe_dump(cfg, sort_keys=False))
    r = run_build(toy)
    assert r.returncode == 0, r.stdout + r.stderr
    proof = page_data(toy)["proofs"]["Toy.double_even"]
    assert proof["file"] == "Toy/Sub/Solution.lean" and proof["core"]["name"] == "double_even_core"


def test_solution_dir_entry_may_name_a_file(toy):
    import yaml
    sub = toy / "lean/Toy/Sub"
    sub.mkdir(parents=True)
    cfgf = toy / "edition.yaml"
    cfg = yaml.safe_load(cfgf.read_text())
    sol = cfg["lean"]["solution_dir"]
    moved = [f for f in sorted((toy / "lean" / sol).glob("*.lean")) if "theorem double_even" in f.read_text()]
    assert moved
    for f in moved:
        f.rename(sub / f.name)
    cfg["lean"]["solution_dir"] = [sol, *(sol + "/Sub/" + f.name for f in moved)]
    cfgf.write_text(yaml.safe_dump(cfg, sort_keys=False))
    r = run_build(toy)
    assert r.returncode == 0, r.stdout + r.stderr
    assert page_data(toy)["proofs"]["Toy.double_even"]["file"] == "Toy/Sub/Solution.lean"


def test_unproved_status_skips_the_proof_lookup(toy):
    st_path = toy / "edition/statements.json"
    st = json.loads(st_path.read_text())
    sol = toy / "lean/Toy/Solution.lean"
    sol.write_text(sol.read_text().replace("theorem double_even ", "theorem double_even_renamed "))
    r = run_build(toy)
    assert r.returncode == 1 and "no solution declaration for double_even" in r.stdout
    rec = next(x for x in st["statements"] if x["lean_name"].endswith("double_even"))
    rec["status"] = "open"
    st_path.write_text(json.dumps(st))
    r = run_build(toy)
    assert r.returncode == 0, r.stdout + r.stderr
    assert "Toy.double_even" not in page_data(toy)["proofs"]


def test_recorded_solution_location_beats_the_short_name(toy):
    # another namespace's `double_even`, in a file sorted first, would win a lookup by short name
    (toy / "lean/Toy/AOther.lean").write_text("namespace Other\n\ntheorem double_even : True := trivial\n\nend Other\n")
    r = run_build(toy)
    assert r.returncode == 0, r.stdout + r.stderr
    assert page_data(toy)["proofs"]["Toy.double_even"]["file"] == "Toy/AOther.lean"
    st_path = toy / "edition/statements.json"
    st = json.loads(st_path.read_text())
    rec = next(x for x in st["statements"] if x["lean_name"] == "Toy.double_even")
    line = (toy / "lean/Toy/Solution.lean").read_text().splitlines().index(
        next(l for l in (toy / "lean/Toy/Solution.lean").read_text().splitlines() if l.startswith("theorem double_even "))) + 1
    rec["solution"] = {"file": "Toy/Solution.lean", "line": line}
    st_path.write_text(json.dumps(st))
    r = run_build(toy)
    assert r.returncode == 0, r.stdout + r.stderr
    proof = page_data(toy)["proofs"]["Toy.double_even"]
    assert proof["file"] == "Toy/Solution.lean" and proof["line"] == line and proof["core"]["name"] == "double_even_core"
    rec["solution"]["line"] = line + 1   # a recorded location with no declaration fails
    st_path.write_text(json.dumps(st))
    r = run_build(toy)
    assert r.returncode == 1 and "no declaration at its recorded solution" in r.stdout


def test_fixture_kind_is_a_theorem(toy):
    st_path = toy / "edition/statements.json"
    st = json.loads(st_path.read_text())
    next(x for x in st["statements"] if x["lean_name"] == "Toy.double_even")["kind"] = "fixture"
    st_path.write_text(json.dumps(st))
    r = run_build(toy)
    assert r.returncode == 0, r.stdout + r.stderr
    assert "Toy.double_even" in page_data(toy)["proofs"]


def test_control_kind_is_a_theorem(toy):
    st_path = toy / "edition/statements.json"
    st = json.loads(st_path.read_text())
    next(x for x in st["statements"] if x["lean_name"] == "Toy.double_even")["kind"] = "control"
    st_path.write_text(json.dumps(st))
    r = run_build(toy)
    assert r.returncode == 0, r.stdout + r.stderr
    assert "Toy.double_even" in page_data(toy)["proofs"]


def test_statement_before_its_definition_fails(toy):
    ro = toy / "READING_ORDER.md"
    text = ro.read_text().replace("Records: S01 (double).", "Records: S02 (double_even).", 1)
    text = text.replace("Records: S02 (double_even).\nAlso", "Records: S01 (double).\nAlso", 1)
    ro.write_text(text)
    r = run_build(toy)
    assert r.returncode == 1 and "uses double, whose defining equation S01 comes later" in r.stdout


def test_item_in_no_sitting_fails(toy):
    ro = toy / "READING_ORDER.md"
    ro.write_text(ro.read_text().replace("Also: UF-*\n", ""))
    r = run_build(toy)
    assert r.returncode == 1 and "items in no sitting: ['UF-INJ']" in r.stdout


def test_scope_include_shows_part_of_the_data(toy):
    """An edition of part of its data (`scope`): the other items, and whatever names them, are left out; the records
    and fingerprints are the whole data's, and a definition defined by the other edition's item is read there."""
    assert run_build(toy).returncode == 0
    whole = page_data(toy)["fingerprints"]
    (toy / "notes.json").write_text(json.dumps({"notes": {"S01": [{"at": "2026-10-27T00:00:00", "text": "a note"}]}}))
    (toy / "changelog.json").write_text(json.dumps({"entries": [
        {"id": "C001", "at": "2026-10-27T00:00:00", "items": ["S01"], "text": "S01 only", "commit": "abc", "fp": {}},
        {"id": "C002", "at": "2026-10-27T00:00:00", "items": ["S01", "S02"], "text": "both", "commit": "abc",
         "fp": {"S01": "x", "S02": "y"}}]}))
    cfg = toy / "edition.yaml"
    cfg.write_text(cfg.read_text() + "scope:\n  include: [S02, UF-INJ]\n")
    r = run_build(toy)
    assert r.returncode == 0, r.stdout + r.stderr
    data = page_data(toy)
    assert set(data["fingerprints"]) == {"S02", "UF-INJ"}
    assert data["fingerprints"]["S02"] == whole["S02"]
    assert [s["n"] for s in data["sittings"]] == [2] and data["sittings"][0]["items"] == ["S02", "UF-INJ"]
    assert data["parent_notes"] == {}
    assert [(e["id"], e["items"], e["fp"]) for e in data["changelog"]] == [("C002", ["S02"], {"S02": "y"})]


def test_scope_exclude_and_its_errors(toy):
    cfg = toy / "edition.yaml"
    base = cfg.read_text()
    cfg.write_text(base + "scope:\n  exclude: [UF-INJ]\n")
    r = run_build(toy)
    assert r.returncode == 0, r.stdout + r.stderr
    assert [s["items"] for s in page_data(toy)["sittings"]] == [["S01"], ["S02"]]
    # an id the data lacks fails, whichever way the scope is given
    cfg.write_text(base + "scope:\n  include: ['S01..S03']\n")
    r = run_build(toy)
    assert r.returncode != 0 and "not in the data: ['S03']" in r.stdout + r.stderr
    cfg.write_text(base + "scope:\n  include: [S01]\n  exclude: [S02]\n")
    r = run_build(toy)
    assert r.returncode != 0 and "not both" in r.stdout + r.stderr


def test_scope_ranges():
    from reading_edition.config import EditionError, expand_ids
    assert expand_ids(["S008..S010", "UF-9..UF-11 INT8..INT9, H2"]) == {
        "S008", "S009", "S010", "UF-9", "UF-10", "UF-11", "INT8", "INT9", "H2"}
    for bad in ("S5..S3", "S1..T3", "S1..."):
        with pytest.raises(EditionError):
            expand_ids([bad])


def test_borrowed_typeset_table_is_applied_but_never_stale(toy):
    from reading_edition.build import text_key
    was = "2 divides d(n), i.e. d(n) is even."
    now = "$2$ divides $d(n)$, i.e. $d(n)$ is even."
    (toy / "other.json").write_text(json.dumps({"entries": {text_key(was): now, "0123456789abcdef": "theirs"}}))
    (toy / "own.json").write_text(json.dumps({"entries": {"fedcba9876543210": "ours, stale"}}))
    cfg = toy / "edition.yaml"
    cfg.write_text(cfg.read_text() + "typeset:\n  file: own.json\n  borrow: other.json\n")
    r = run_build(toy)
    assert r.returncode == 0, r.stdout + r.stderr
    assert "typeset 1 strings, 1 stale entries" in r.stdout
    assert next(s for s in page_data(toy)["statements"] if s["id"] == "S02")["reading"]["text"] == now
    # a key both owned and borrowed fails
    (toy / "own.json").write_text(json.dumps({"entries": {text_key(was): now}}))
    r = run_build(toy)
    assert r.returncode != 0 and "both owned and borrowed" in r.stdout + r.stderr


@pytest.fixture
def servers(toy):
    assert run_build(toy).returncode == 0
    ed = Edition(toy)
    out = {}
    for who in ("alice", "bob"):
        led = serve.Ledgers(ed, who, serve.Page(ed))
        srv = ThreadingHTTPServer(("127.0.0.1", 0), serve.make_handler(ed, led, {}))
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        out[who] = (srv, f"http://127.0.0.1:{srv.server_address[1]}/")
    yield toy, {k: v[1] for k, v in out.items()}
    for srv, _ in out.values():
        srv.shutdown()


def post(url, body):
    req = urllib.request.Request(url + "api/checks", data=json.dumps(body).encode(),
                                 headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req) as r:
            return r.status, json.loads(r.read())
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read())


def get(url, path):
    with urllib.request.urlopen(url + path) as r:
        return json.loads(r.read())


def test_ledgers_are_per_reviewer(servers):
    toy, url = servers
    assert post(url["alice"], {"id": "S02", "status": "checked", "read_proof": True, "basis": "independent"})[0] == 200
    code, body = post(url["bob"], {"id": "S02", "status": "question", "add": "Why divisibility?", "kind": "note"})
    assert code == 200 and body["item"]["log"][0]["fp"] == page_data(toy)["fingerprints"]["S02"]["fp"]
    post(url["bob"], {"id": "S01", "status": "checked", "add": "State it as n + n?", "kind": "simplification"})
    a = json.loads((toy / "ledgers/alice.json").read_text())
    b = json.loads((toy / "ledgers/bob.json").read_text())
    assert a["reviewer"] == "alice" and set(a["items"]) == {"S02"} and a["items"]["S02"]["read_proof"] is True
    assert b["reviewer"] == "bob" and set(b["items"]) == {"S01", "S02"}
    assert set(get(url["alice"], "api/ledgers")["reviewers"]) == {"alice", "bob"}
    assert get(url["alice"], "api/checks")["reviewer"] == "alice"
    rep = cli.ledger_report(Edition(toy))
    s02 = next(i for i in rep["items"] if i["id"] == "S02")
    assert s02["disagree"] and s02["reviews"]["alice"]["basis"] == "independent"
    kinds = {r["kind"] for r in cli.classify(Edition(toy))}
    assert kinds == {"question", "simplification"}


@pytest.mark.parametrize("body", [{"id": "S02", "status": "done"}, {"id": "S99", "status": "checked"},
                                  {"id": "S02", "status": "checked", "basis": "sideways"},
                                  {"id": "S02", "status": "checked", "add": "x", "kind": "essay"}])
def test_bad_marks_are_refused(servers, body):
    toy, url = servers
    assert post(url["alice"], body)[0] == 400
    assert not (toy / "ledgers/alice.json").exists()


def test_block_ticks_are_kept_beside_the_status(servers):
    toy, url = servers
    code, body = post(url["alice"], {"id": "S02", "status": "open", "parts": {"Toy.double": "0a1b2c3d"}})
    assert code == 200 and body["item"]["parts"] == {"Toy.double": "0a1b2c3d"}
    # a post without parts (a status change, a note) keeps the ticks; an empty map clears them
    assert post(url["alice"], {"id": "S02", "status": "checked"})[1]["item"]["parts"] == {"Toy.double": "0a1b2c3d"}
    assert "parts" not in post(url["alice"], {"id": "S02", "status": "checked", "parts": {}})[1]["item"]
    a = json.loads((toy / "ledgers/alice.json").read_text())
    assert a["items"]["S02"]["status"] == "checked" and "parts" not in a["items"]["S02"]


@pytest.mark.parametrize("parts", [["Toy.double"], {"Toy.double": "not a hash"}, {"": "0a"}, {"Toy.double": 5}])
def test_bad_block_ticks_are_refused(servers, parts):
    toy, url = servers
    assert post(url["alice"], {"id": "S02", "status": "open", "parts": parts})[0] == 400
    assert not (toy / "ledgers/alice.json").exists()


def test_a_changed_definition_makes_marks_stale(servers):
    toy, url = servers
    post(url["alice"], {"id": "S02", "status": "checked"})
    post(url["alice"], {"id": "UF-INJ", "status": "checked"})
    assert cli.stale_marks(Edition(toy)) == {}
    defs = toy / "lean/Toy/Defs.lean"
    defs.write_text(defs.read_text().replace("2 * n", "n + n"))
    subprocess.run([sys.executable, "-B", str(toy / "extract.py")], check=True, capture_output=True)
    assert run_build(toy).returncode == 0
    assert cli.stale_marks(Edition(toy)) == {("alice", "S02"): ["definition double"]}
    # re-checking through the server that ran across the rebuild re-stamps the mark with the rebuilt page's fingerprint
    code, body = post(url["alice"], {"id": "S02", "status": "checked", "reconfirm": True})
    assert code == 200 and body["item"]["fp"] == page_data(toy)["fingerprints"]["S02"]["fp"]
    assert cli.stale_marks(Edition(toy)) == {}


def test_answer_is_recorded_once(toy, tmp_path, monkeypatch):
    assert run_build(toy).returncode == 0
    monkeypatch.setenv("READING_EDITION_PATH", str(toy.parent))
    monkeypatch.setattr(cli, "ROOTS_FILE", tmp_path / "no-roots")
    f = tmp_path / "answer.txt"
    f.write_text("Divisibility by 2 is how Lean states evenness.")
    cli.main(["answer", "toy", "S02", "--question", "Why divisibility?", "--text-file", str(f), "--no-rebuild"])
    notes = json.loads((toy / "notes.json").read_text())["notes"]["S02"]
    assert notes[0]["question"] == "Why divisibility?"
    with pytest.raises(SystemExit):
        cli.main(["answer", "toy", "S02", "--question", "Why divisibility?", "--text-file", str(f), "--no-rebuild"])


def test_answer_by_timestamp_pairs_without_quoting(servers, tmp_path, monkeypatch):
    toy, url = servers
    post(url["alice"], {"id": "S02", "status": "question", "add": "Why divisibility? (pasted: acct-123)", "kind": "note"})
    monkeypatch.setenv("READING_EDITION_PATH", str(toy.parent))
    monkeypatch.setattr(cli, "ROOTS_FILE", tmp_path / "no-roots")
    ed = Edition(toy)
    at = [r for r in cli.classify(ed) if r["item"] == "S02"][0]["at"]
    f = tmp_path / "answer.txt"
    f.write_text("Divisibility by 2 is how Lean states evenness.")
    with pytest.raises(SystemExit):
        cli.main(["answer", "toy", "S02", "--note-at", "1999-01-01T00:00:00", "--text-file", str(f), "--no-rebuild"])
    cli.main(["answer", "toy", "S02", "--note-at", at, "--text-file", str(f), "--no-rebuild"])
    raw = (toy / "notes.json").read_text()
    assert "acct-123" not in raw and json.loads(raw)["notes"]["S02"][0]["note_at"] == at
    assert [r["kind"] for r in cli.classify(Edition(toy)) if r["item"] == "S02"] == ["answered"]


def test_record_fingerprint_ignores_location():
    from reading_edition.build import fingerprints
    st = {"statements": [], "anchors": {}}
    rec = {"id": "INT1", "paper": [{"text": "x in I_r iff r in A_x", "line_start": 709, "line_end": 711, "page": 12,
                                    "tex_sha256": "aaa", "page_checks": [{"page": 12, "snippet": "(3)"}], "label_line": 709}],
           "lean": {"file_sha256": "bbb", "text": "def necklace ..."}, "record_sha256": "eee"}
    moved = {"id": "INT1", "paper": [{"text": "x in I_r iff r in A_x", "line_start": 726, "line_end": 728, "page": 13,
                                      "tex_sha256": "ccc", "page_checks": [{"page": 13, "snippet": "(3)"}], "label_line": 726}],
             "lean": {"file_sha256": "ddd", "text": "def necklace ..."}, "record_sha256": "fff"}
    changed = {"id": "INT1", "paper": [{"text": "x in I_r iff r in B_x", "line_start": 709, "line_end": 711, "page": 12,
                                        "tex_sha256": "aaa", "page_checks": [{"page": 12, "snippet": "(3)"}]}],
               "lean": {"file_sha256": "bbb", "text": "def necklace ..."}}
    fp = lambda r: fingerprints(st, {}, [r])["INT1"]["fp"]
    # moved in the paper, re-hashed files: the same content. A label's line and a record's own digest (which covers its
    # locations) are locations too: the laminar edition's records carry both, and every revision of its paper moved them.
    assert fp(rec) == fp(moved)
    assert fp(rec) != fp(changed)        # a changed passage: a different fingerprint


def test_handoff_stays_inside_its_declaration():
    from reading_edition.build import handoff
    decls = {"a_proof": ("A.lean", 1, "", True), "b_core": ("A.lean", 9, "", True), "c_core": ("A.lean", 12, "", True)}
    assert handoff("\n  exact a_proof n F", True, decls) == "a_proof"
    assert handoff("\n  exact ⟨(b_core x).hasDerivAt, b_core x⟩", True, decls) == "b_core"
    assert handoff("\n  (c_core F r p).mpr h", False, decls) == "c_core"
    assert handoff("\n  simp", True, decls) is None          # no hand-off; never the next declaration's


def test_snapshot_renders_the_whole_item(servers, tmp_path):
    pytest.importorskip("playwright")
    from reading_edition.snapshot import find_browser, snapshot
    toy, url = servers
    post(url["alice"], {"id": "S02", "status": "question", "add": "Why divisibility?", "kind": "note"})
    try:
        out = snapshot(url["alice"], "S02", tmp_path / "s02.png", browser=find_browser())
    except Exception as e:  # noqa: BLE001 - no usable browser on this machine
        pytest.skip(f"no browser for snapshots: {e}")
    data = out.read_bytes()
    assert data[:8] == b"\x89PNG\r\n\x1a\n"
    width = int.from_bytes(data[16:20], "big")
    height = int.from_bytes(data[20:24], "big")
    assert width == 2560 and height > 1800         # the whole item, not one screen, at the default scale 2
    from reading_edition.snapshot import SnapshotError
    with pytest.raises(SnapshotError):
        snapshot(url["alice"], "S99", tmp_path / "bad.png", browser=find_browser())


def test_an_open_page_offers_a_reload_after_a_rebuild(servers):
    """A page left open across a rebuild runs the code it was loaded with. It offers a reload once build.json names
    another build; a rebuild
    that changes nothing keeps the id, so it offers nothing."""
    pytest.importorskip("playwright")
    from playwright.sync_api import sync_playwright
    from reading_edition.snapshot import ARGS, find_browser
    toy, url = servers
    out = toy / "out/page"
    build_id = lambda: json.loads((out / "build.json").read_text())["build"]
    first = build_id()
    assert re.fullmatch(r"[0-9a-f]{16}", first) and f'const BUILD = "{first}"' in (out / "index.html").read_text()
    assert run_build(toy).returncode == 0 and build_id() == first
    with sync_playwright() as p:
        exe = find_browser()
        try:
            b = p.chromium.launch(executable_path=exe, headless=True, args=ARGS) if exe else p.chromium.launch()
        except Exception as e:  # noqa: BLE001 - no usable browser on this machine
            pytest.skip(f"no browser: {e}")
        pg = b.new_page()
        ready = "document.getElementById('saveState') && /Reviewing as/.test(document.getElementById('saveState').textContent)"
        pg.goto(url["alice"] + "#S02")
        pg.wait_for_function(ready)
        def bar():   # the page looks on coming back to the tab, as it does each minute
            pg.evaluate("document.dispatchEvent(new Event('visibilitychange'))")
            pg.wait_for_timeout(400)
            return pg.evaluate("document.querySelector('.rebuilt') ? document.querySelector('.rebuilt').textContent : null")
        assert bar() is None
        y = toy / "edition.yaml"
        y.write_text(y.read_text().replace("title: Toy Reading Edition", "title: Toy Reading Edition, rebuilt", 1))
        assert run_build(toy).returncode == 0 and build_id() != first
        assert "rebuilt after this page was opened" in (bar() or "")
        pg.click(".rebuilt button:text('Later')")
        assert bar() is None                       # put off until a further build
        y.write_text(y.read_text().replace(", rebuilt", ", rebuilt twice", 1))
        assert run_build(toy).returncode == 0
        assert bar() is not None
        pg.click(".rebuilt button:text('Reload')")
        pg.wait_for_function(ready)
        assert bar() is None and pg.evaluate("document.title").endswith("rebuilt twice")
        b.close()


def related_toy(toy, chapter="The definition"):
    (toy / "media").mkdir()
    (toy / "media/ep1.mp4").write_bytes(bytes(range(256)) * 4)
    (toy / "media/ep1.json").write_text(json.dumps({"chapters": [{"t": 0, "title": "Opening"},
                                                                  {"t": 12.5, "title": "The definition"}]}))
    cfg = (toy / "edition.yaml").read_text()
    cfg += ("related:\n  title: In the videos\n  media:\n    ep1: {path: media/ep1.mp4, chapters: media/ep1.json, "
            "title: Episode 1}\n  items:\n    S01:\n      - {media: ep1, chapter: " + chapter + "}\n"
            "    S02:\n      - {url: 'https://example.org/notes', label: Notes}\n")
    (toy / "edition.yaml").write_text(cfg)


def test_related_links_resolve_chapters(toy):
    related_toy(toy)
    assert run_build(toy).returncode == 0
    rel = page_data(toy)["related"]
    assert rel["items"]["S01"] == [{"media": "ep1", "chapter": "The definition", "t": 12.5, "note": None}]
    assert rel["media"]["ep1"]["available"] and rel["items"]["S02"][0]["label"] == "Notes"


def test_sitting_lecture_is_resolved(toy):
    related_toy(toy)
    n = page_data(toy)["sittings"][0]["n"] if run_build(toy).returncode == 0 else None
    (toy / "media/ep1.json").write_text(json.dumps({"duration": 95.5, "chapters": [{"t": 12.5, "title": "The definition"}]}))
    (toy / "edition.yaml").write_text((toy / "edition.yaml").read_text() + f"  sittings:\n    {n}: ep1\n")
    assert run_build(toy).returncode == 0
    rel = page_data(toy)["related"]
    assert rel["sittings"] == {str(n): "ep1"} and rel["media"]["ep1"]["duration"] == 95.5


def test_sitting_lecture_needs_known_sitting_and_media(toy):
    related_toy(toy)
    base = (toy / "edition.yaml").read_text()
    (toy / "edition.yaml").write_text(base + "  sittings:\n    99: ep1\n")
    r = run_build(toy)
    assert r.returncode == 1 and "related lecture for unknown sitting 99" in r.stdout
    n = page_data(toy)["sittings"][0]["n"] if (toy / "edition.yaml").write_text(base) and run_build(toy).returncode == 0 else None
    (toy / "edition.yaml").write_text(base + f"  sittings:\n    {n}: ep9\n")
    r = run_build(toy)
    assert r.returncode == 1 and f"sitting {n}: unknown related media ep9" in r.stdout


def test_watch_along_timeline_names_each_chapters_items(toy):
    related_toy(toy)
    (toy / "media/ep1.json").write_text(json.dumps({"chapters": [
        {"t": 0, "title": "Opening"}, {"t": 12.5, "title": "The definition", "items": ["S01", "S99"]},
        {"t": 40, "title": "S02 \u00b7 the second statement"}]}))
    assert run_build(toy).returncode == 0
    assert "timeline" not in page_data(toy)["related"]["media"]["ep1"]            # off unless asked for
    (toy / "edition.yaml").write_text((toy / "edition.yaml").read_text() + "  watch_along: true\n")
    assert run_build(toy).returncode == 0
    rel = page_data(toy)["related"]
    assert rel["watch_along"] is True
    assert rel["media"]["ep1"]["timeline"] == [{"t": 0, "items": []}, {"t": 12.5, "items": ["S01"]},
                                               {"t": 40, "items": ["S02"]}]


def test_watch_along_blocks_must_fall_in_their_items_chapters(toy):
    related_toy(toy)
    (toy / "media/ep1.json").write_text(json.dumps({"chapters": [
        {"t": 0, "title": "Opening"}, {"t": 12.5, "title": "The definition", "items": ["S01"]},
        {"t": 40, "title": "S02 \u00b7 the second statement"}]}))
    (toy / "blocks.json").write_text(json.dumps({"media": {"ep1": {"S01": [{"t": 30, "name": "B"}, {"t": 20, "name": "A"}]}}}))
    (toy / "edition.yaml").write_text((toy / "edition.yaml").read_text() + "  watch_along: true\n  blocks: blocks.json\n")
    assert run_build(toy).returncode == 0
    assert page_data(toy)["related"]["media"]["ep1"]["blocks"] == {"S01": [{"t": 20, "name": "A"}, {"t": 30, "name": "B"}]}
    (toy / "blocks.json").write_text(json.dumps({"media": {"ep1": {"S01": [{"t": 41, "name": "A"}]}}}))
    r = run_build(toy)
    assert r.returncode == 1 and "S01 A at 41 s is outside its chapters in ep1" in r.stdout


def test_extra_definitions_are_pinned_and_never_shadow_the_records(toy):
    f = toy / "lean/Toy/Defs.lean"
    def write(name, digest, why="a lecture shows it"):
        (toy / "extra.json").write_text(json.dumps({"definitions": {name: {
            "kind": "def", "file": "Toy/Defs.lean", "line_start": 4, "line_end": 4, "file_sha256": digest, "why": why}}}))
    digest = hashlib.sha256(f.read_bytes()).hexdigest()
    y = (toy / "edition.yaml").read_text()
    (toy / "edition.yaml").write_text(y.replace("data:\n", "data:\n  extra_definitions: extra.json\n", 1) if "\ndata:\n" in y
                                      else y + "data:\n  extra_definitions: extra.json\n")
    write("Toy.twice", digest)
    assert run_build(toy).returncode == 0
    d = page_data(toy)["definitions"]["Toy.twice"]
    assert d["extra"] and d["text"].startswith("def double")
    write("double", digest)
    r = run_build(toy)
    assert r.returncode == 1 and "extra definition double is already in the records" in r.stdout
    write("Toy.twice", "0" * 64)
    r = run_build(toy)
    assert r.returncode == 1 and "extra definition Toy.twice: stale hash" in r.stdout
    write("Toy.twice", digest, why="")
    assert run_build(toy).returncode == 1


def test_unknown_chapter_fails(toy):
    related_toy(toy, chapter="A renamed chapter")
    r = run_build(toy)
    assert r.returncode == 1 and "no chapter 'A renamed chapter' in ep1" in r.stdout


def test_media_is_served_by_range(toy):
    related_toy(toy)
    assert run_build(toy).returncode == 0
    ed = Edition(toy)
    led = serve.Ledgers(ed, "alice", serve.Page(ed))
    srv = ThreadingHTTPServer(("127.0.0.1", 0), serve.make_handler(ed, led, {}, serve.media_files(ed)))
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{srv.server_address[1]}/media/ep1.mp4"
    try:
        req = urllib.request.Request(base, headers={"Range": "bytes=10-19"})
        with urllib.request.urlopen(req) as r:
            assert r.status == 206 and r.read() == bytes(range(10, 20))
            assert r.headers["Content-Range"] == "bytes 10-19/1024"
        with urllib.request.urlopen(base) as r:
            assert r.status == 200 and len(r.read()) == 1024
        with pytest.raises(urllib.error.HTTPError):
            urllib.request.urlopen(base.replace("ep1", "ep9"))
    finally:
        srv.shutdown()


def test_media_follow_a_rebuild(toy):
    """The server's media map is read again with the page: a key pointed at a new cut serves the new file."""
    related_toy(toy)
    assert run_build(toy).returncode == 0
    ed = Edition(toy)
    led = serve.Ledgers(ed, "alice", serve.Page(ed))
    srv = ThreadingHTTPServer(("127.0.0.1", 0), serve.make_handler(ed, led, {}))
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{srv.server_address[1]}/media/ep1.mp4"
    try:
        with urllib.request.urlopen(base) as r:
            assert len(r.read()) == 1024
        (toy / "media/ep1_v2.mp4").write_bytes(b"v2" * 100)
        (toy / "edition.yaml").write_text((toy / "edition.yaml").read_text().replace("media/ep1.mp4", "media/ep1_v2.mp4"))
        assert run_build(toy).returncode == 0
        with urllib.request.urlopen(base) as r:
            assert r.read() == b"v2" * 100
    finally:
        srv.shutdown()


def bridged_toy(d, edit=None):
    sol = d / "lean/Toy/Solution.lean"
    import hashlib
    pin = hashlib.sha256(sol.read_bytes()).hexdigest()
    if edit:
        sol.write_text(sol.read_text().replace("by\n  exact", edit))
    cfg = (d / "edition.yaml").read_text() + (
        "bridges:\n  items:\n    UF-INJ:\n      - role: theorem\n        file: lean/Toy/Solution.lean\n"
        "        decls: [double_even]\n  status:\n    UF-INJ: {level: Lean, date: '2026-10-15', text: Proved.}\n"
        f"  pins:\n    lean/Toy/Solution.lean: {pin}\n")
    (d / "edition.yaml").write_text(cfg)


def test_bridges_are_shown_pinned_and_fingerprinted(toy):
    r = run_build(toy)
    assert r.returncode == 0, r.stdout + r.stderr
    before = page_data(toy)["fingerprints"]["UF-INJ"]["fp"]
    bridged_toy(toy)
    r = run_build(toy)
    assert r.returncode == 0, r.stdout + r.stderr
    data = page_data(toy)
    block = data["bridges"]["items"]["UF-INJ"][0]
    assert block["role"] == "theorem" and block["decls"][0]["line_start"] == 5
    assert block["decls"][0]["text"].startswith("theorem double_even (n : Nat)")
    assert "bridge double_even" in data["fingerprints"]["UF-INJ"]["parts"]
    assert data["fingerprints"]["UF-INJ"]["fp"] != before
    assert data["bridges"]["status"]["UF-INJ"]["level"] == "Lean"


def test_item_ids_in_a_bridge_link_to_their_items(toy):
    """A bridge's status, block labels and notes may name the items that now hold what it showed (a theorem the
    bridge displayed that became an item of its own): each id of an item of the edition links to that item, and an
    id that is not an item stays text."""
    pytest.importorskip("playwright")
    from playwright.sync_api import sync_playwright
    from reading_edition.snapshot import ARGS, find_browser
    bridged_toy(toy)
    cfg = (toy / "edition.yaml").read_text()
    cfg = cfg.replace("text: Proved.}", "text: 'Proved; S02 states it, and S99 is no item.'}")
    cfg = cfg.replace("decls: [double_even]\n", "decls: [double_even]\n        label: Proved, as S01 says\n")
    (toy / "edition.yaml").write_text(cfg)
    r = run_build(toy)
    assert r.returncode == 0, r.stdout + r.stderr
    with sync_playwright() as p:
        exe = find_browser()
        try:
            b = p.chromium.launch(executable_path=exe, headless=True, args=ARGS) if exe else p.chromium.launch()
        except Exception as e:  # noqa: BLE001 - no usable browser on this machine
            pytest.skip(f"no browser: {e}")
        pg = b.new_page()
        pg.goto((toy / "out/page/index.html").as_uri() + "#UF-INJ")
        pg.wait_for_function("() => [...document.querySelectorAll('#view h3')].some((h) => /^Status/.test(h.textContent))")
        got = pg.evaluate("""() => [...document.querySelectorAll('#view section')]
          .filter((s) => /^(Status|Formal bridge)/.test(s.querySelector('h3')?.textContent || ''))
          .map((s) => ({head: s.querySelector('h3').textContent,
                        links: [...s.querySelectorAll('a')].map((a) => a.getAttribute('href')).filter((h) => h.startsWith('#'))}))""")
        b.close()
    links = {g["head"].split(" ")[0]: g["links"] for g in got}
    assert links.get("Status") == ["#S02"], got
    assert links.get("Formal") == ["#S01"], got


def test_a_changed_bridge_file_fails(toy):
    bridged_toy(toy, edit="by\n  apply")
    r = run_build(toy)
    assert r.returncode == 1 and "bridge file lean/Toy/Solution.lean does not match its pin" in r.stdout


def test_serve_listens_on_the_host_it_is_given(toy):
    # 127.0.0.2 is a loopback address on Linux; the server must answer there and not on 127.0.0.1
    import socket
    import time
    assert run_build(toy).returncode == 0
    s = socket.socket()
    try:
        s.bind(("127.0.0.2", 0))
    except OSError:
        pytest.skip("no second loopback address here")
    port = s.getsockname()[1]
    s.close()
    proc = subprocess.Popen(cli.module("serve", toy, "--port", port, "--reviewer", "alice", "--host", "127.0.0.2"),
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, env=cli.run_env())
    try:
        url = serve.local_url("127.0.0.2", port)
        for _ in range(50):
            try:
                assert get(url, "api/checks")["reviewer"] == "alice"
                break
            except OSError:
                time.sleep(0.2)
        else:
            pytest.fail("the server did not answer on 127.0.0.2")
        with pytest.raises(OSError):
            urllib.request.urlopen(f"http://127.0.0.1:{port}/api/checks", timeout=1)
        assert cli.servers()[(toy.resolve(), "alice")] == (proc.pid, port, "127.0.0.2")
    finally:
        proc.terminate()
        proc.wait()
    assert serve.local_url("0.0.0.0", 8765) == "http://127.0.0.1:8765/"


def test_crop_words_skip_includegraphics_arguments():
    from reading_edition.crops import plain_words
    src = ("\\begin{figure}\n\\includegraphics[width=\\linewidth]{figures/toy_matrix_small.pdf}\n"
           "\\includegraphics*{figures/other_picture.pdf}\n\\caption{The row-difference identity.}\\end{figure}")
    assert plain_words(src) == ["difference", "identity"]
    # ordinary prose that merely resembles a file name is still counted
    assert "matrix" in plain_words("The matrix figures here.")


def test_crop_figures_drawn_in_an_input_file():
    from reading_edition.crops import input_records, plain_words
    src = "\\begin{figure}\n\\input{figures/fig_pocket}\n\\caption{A pocket that no split avoids.}\\end{figure}"
    assert plain_words(src) == ["pocket", "split", "avoids"]
    inputs = {"/work/out/synctex/./figures/fig_pocket.tex": [(7, 100.0, 300.0)],
              "/work/out/synctex/figures/fig_pocket_old.tex": [(8, 1.0, 2.0)], "/usr/share/tex/pgf.sty": [(7, 0.0, 9.0)]}
    assert input_records("\\input{figures/fig_pocket}", inputs) == [(7, 100.0, 300.0)]
    assert input_records("\\input{figures/fig_pocket.tex}", inputs) == [(7, 100.0, 300.0)]
    assert input_records("prose with no input", inputs) == []


def test_learning_aids_resolve_and_stay_out_of_fingerprints(toy):
    assert run_build(toy).returncode == 0
    before = page_data(toy)["fingerprints"]
    installed = toy / "installed/Play.lean"
    installed.parent.mkdir()
    installed.write_text("-- the reader's copy\n")
    aids = {"title": "Why it is true", "notice": "A learning aid.",
            "sittings": {"2": {"intro": "Play.", "lean_notes": [{"code": "2 ∣ m", "text": "m is even."}],
                               "playground": {"source": "lean/Toy/Solution.lean", "installed": str(installed),
                                              "install": "make play"}}},
            "items": {"S02": {"why": ["double n = n + n."], "paper": [{"text": "Theorem 1.", "line": 1}],
                              "lean": [{"file": "lean/Toy/Solution.lean", "decl": "double_even_core", "text": "The witness is n."}],
                              "lean_notes": [{"code": "⟨n, rfl⟩", "text": "A witness and a proof."}],
                              "try": [{"find": "theorem double_even (", "text": "Change the witness."}]}}}
    (toy / "learning.json").write_text(json.dumps(aids))
    cfgf = toy / "edition.yaml"
    cfgf.write_text(cfgf.read_text() + "learning:\n  file: learning.json\n")
    r = run_build(toy)
    assert r.returncode == 0, r.stdout + r.stderr
    data = page_data(toy)
    assert data["fingerprints"] == before
    item = data["learning"]["items"]["S02"]
    assert item["lean"][0]["line"] == 3 and item["lean"][0]["abs"].endswith("lean/Toy/Solution.lean")
    assert item["try"] == [{"text": "Change the witness.", "line": 5}]
    assert data["learning"]["sittings"]["2"]["playground"]["available"] is True

    copy = toy / "built/Toy"
    copy.mkdir(parents=True)
    shutil.copy(toy / "lean/Toy/Solution.lean", copy / "Solution.lean")
    (toy / "learning.json").write_text(json.dumps({**aids, "open_in": {"from": "lean/", "to": str(toy / "built")}}))
    assert run_build(toy).returncode == 0
    assert page_data(toy)["learning"]["items"]["S02"]["lean"][0]["abs"] == str(copy / "Solution.lean")
    (copy / "Solution.lean").write_text("-- edited in the copy\n")
    assert run_build(toy).returncode == 0
    assert page_data(toy)["learning"]["items"]["S02"]["lean"][0]["abs"] == str(toy / "lean/Toy/Solution.lean")

    for bad, msg in [({"lean": [{"file": "lean/Toy/Solution.lean", "decl": "no_such_lemma"}]}, "no declaration no_such_lemma"),
                     ({"try": [{"find": "not in the file", "text": "x"}]}, "is not in the playground"),
                     ({"paper": [{"text": "x", "line": 10 ** 6}]}, "is outside")]:
        (toy / "learning.json").write_text(json.dumps({**aids, "items": {"S02": bad}}))
        r = run_build(toy)
        assert r.returncode != 0 and msg in r.stdout + r.stderr, (bad, r.stdout + r.stderr)
    (toy / "learning.json").write_text(json.dumps({**aids, "items": {"S99": {}}}))
    r = run_build(toy)
    assert r.returncode != 0 and "unknown item S99" in r.stdout + r.stderr



def test_learning_without_playgrounds_keeps_the_aids(toy):
    aids = {"title": "Why it is true",
            "sittings": {"2": {"intro": "Play.", "lean_notes": [{"code": "2 ∣ m", "text": "m is even."}],
                               "playground": {"source": "lean/Toy/NoSuchPlayground.lean", "installed": "/nowhere/Play.lean"}}},
            "items": {"S02": {"why": ["double n = n + n."], "try": [{"find": "not anywhere", "text": "Change the witness."}]}}}
    (toy / "learning.json").write_text(json.dumps(aids))
    cfgf = toy / "edition.yaml"
    cfgf.write_text(cfgf.read_text() + "learning:\n  file: learning.json\n  playgrounds: false\n  title: How it is proved\n  notice: ''\n")
    r = run_build(toy)
    assert r.returncode == 0, r.stdout + r.stderr
    lr = page_data(toy)["learning"]
    assert lr["items"]["S02"]["why"] == ["double n = n + n."] and lr["items"]["S02"]["try"] == []
    assert lr["title"] == "How it is proved" and lr["notice"] == ""
    assert lr["sittings"]["2"] == {"intro": "", "lean_notes": [{"code": "2 ∣ m", "text": "m is even."}], "playground": None}

def test_katex_is_copied_beside_the_page_and_math_is_configurable(toy):
    assert run_build(toy).returncode == 0
    page = toy / "out/index.html"
    if not page.exists():
        page = next(toy.rglob("index.html"))
    html = page.read_text()
    assert '<script src="katex/katex.min.js"></script>' in html and "function mathNodes" in html
    assert (page.parent / "katex/katex.min.js").is_file()
    assert (page.parent / "katex/fonts/KaTeX_Main-Regular.woff2").is_file()
    cfgf = toy / "edition.yaml"
    cfgf.write_text(cfgf.read_text() + "page:\n  math:\n    titles: explicit\n"
                    if "\npage:" not in cfgf.read_text() else cfgf.read_text().replace("\npage:\n", "\npage:\n  math:\n    titles: explicit\n", 1))
    r = run_build(toy)
    assert r.returncode == 0, r.stdout + r.stderr
    assert page_data(toy)["config"]["math"] == {"titles": "explicit"}


def test_edition_without_a_paper_sets_statements_beside_published_results(toy):
    assert run_build(toy).returncode == 0
    before = page_data(toy)["fingerprints"]
    stf = toy / "edition/statements.json"
    st = json.loads(stf.read_text())
    pub = [{"source": "Postnikov, arXiv:math/0609764v1", "number": "Lemma 16.3", "page": 60,
            "quotation": "For a matroid $M$, the bases $I_1, \\dots, I_n$ form a necklace."}]
    st["statements"][1]["published"] = pub
    stf.write_text(json.dumps(st))
    assert run_build(toy).returncode == 0
    after = page_data(toy)["fingerprints"]
    sid = st["statements"][1]["id"]
    assert after[sid]["fp"] != before[sid]["fp"] and "published statement 1" in after[sid]["parts"]
    assert {k: v for k, v in after.items() if k != sid} == {k: v for k, v in before.items() if k != sid}

    cfgf = toy / "edition.yaml"
    cfgf.write_text(re.sub(r"paper:\n  dir: paper\n  tex: main.tex\n", "", cfgf.read_text()))
    st["statements"][0]["paper_anchors"] = []
    stf.write_text(json.dumps(st))
    r = run_build(toy)
    assert r.returncode != 0 and "needs a published statement" in r.stdout + r.stderr
    for s in st["statements"]:
        s["paper_anchors"] = []
        s["published"] = pub
    stf.write_text(json.dumps(st))
    r = run_build(toy)
    assert r.returncode == 0, r.stdout + r.stderr
    data = page_data(toy)
    assert data["config"]["tex_name"] == "" and data["paths"]["main_tex"] == ""


def test_changelog_shows_in_the_recheck_and_goes_to_the_log(servers, tmp_path, monkeypatch):
    toy, url = servers
    monkeypatch.setenv("READING_EDITION_PATH", str(toy.parent))
    monkeypatch.setattr(cli, "ROOTS_FILE", tmp_path / "no-roots")
    post(url["alice"], {"id": "S02", "status": "checked"})
    mark = json.loads((toy / "ledgers/alice.json").read_text())["items"]["S02"]
    assert mark.get("fp_at")
    defs = toy / "lean/Toy/Defs.lean"
    defs.write_text(defs.read_text().replace("2 * n", "n + n"))
    subprocess.run([sys.executable, "-B", str(toy / "extract.py")], check=True, capture_output=True)
    cli.main(["changelog", "toy", "S02", "--text", "double is now n + n, not 2 * n.", "--commit", "abc1234"])
    log = page_data(toy)["changelog"]
    assert [e["id"] for e in log] == ["C001"] and log[0]["fp"]["S02"] == page_data(toy)["fingerprints"]["S02"]["fp"]
    assert [e["id"] for e in serve.pending_changes("S02", mark, log)] == ["C001"]
    # an entry stamped at the marked version, or made before the mark, is not pending
    assert serve.pending_changes("S02", {**mark, "fp": log[0]["fp"]["S02"]}, log) == []
    assert serve.pending_changes("S02", {**mark, "fp_at": "2999-01-01T00:00:00+00:00"}, log) == []
    code, body = post(url["alice"], {"id": "S02", "status": "checked", "reconfirm": True})
    entry = body["item"]["log"][-1]
    assert code == 200 and entry["kind"] == "change" and entry["changes"] == ["C001"]
    assert entry["parts"] == ["definition double"] and "C001" in entry["text"] and entry["fp_from"] == mark["fp"]
    assert cli.stale_marks(Edition(toy)) == {}
    # a re-check entry is history, not a note awaiting an answer
    assert all(r["item"] != "S02" for r in cli.classify(Edition(toy)))
    # an unknown item in the changelog fails the build
    (toy / "changelog.json").write_text(json.dumps({"entries": [{**log[0], "items": ["S99"]}]}))
    r = run_build(toy)
    assert r.returncode != 0 and "unknown items" in r.stdout + r.stderr


def test_source_quotations_are_located_in_word_boxes():
    from reading_edition.sourcecrops import locate
    ws = [(w, li, (0, 0, 1, 1)) for li, line in enumerate(["Lemma 1. A minor of the weight", "matrix of a planar net-",
                                                            "work is equal to the sum."]) for w in line.split()]
    assert locate(ws, "A minor of the weight matrix") == (2, 7)
    assert locate(ws, "planar network is equal") == (10, 14)          # hyphenated across a line break
    assert locate(ws, "the sum of all paths") is None
    # an opening found once, extended by the quotation's length, when the end is printed out of order
    assert locate(ws, "Lemma 1. A minor of the weight ZZZZZZ")[0] == 0
    assert locate(ws, "Lemma 1. A minor ofXX") is None                 # too short for the fallback


def test_explanations_are_reading_aids_outside_fingerprints(toy):
    assert run_build(toy).returncode == 0
    before = page_data(toy)["fingerprints"]
    (toy / "explanations.json").write_text(json.dumps({"items": {"S02": {
        "says": "Twice $n$ is $2n$.", "lean": "`double n` is `2 * n`.",
        "sources": [{"source": "a book", "number": "1.1", "quotation": "Doubling."}]}}}))
    assert run_build(toy).returncode == 0
    data = page_data(toy)
    assert data["explanations"]["items"]["S02"]["says"] == "Twice $n$ is $2n$."
    assert data["fingerprints"] == before
    # an unknown item, a missing `says` or an unknown field fails the build
    for bad in ({"S99": {"says": "x"}}, {"S02": {"lean": "x"}}, {"S02": {"says": "x", "proof": "y"}}):
        (toy / "explanations.json").write_text(json.dumps({"items": bad}))
        assert run_build(toy).returncode != 0


def test_pairs_fail_closed(tmp_path):
    """A row's Lean comes from the records, and nothing the item names can drop out unseen."""
    from reading_edition import build as B

    class Ed:
        cfg = {}
        def path(self, p): return tmp_path / p
        def get(self, *a, default=None): return default
        def out_of_scope(self, k): return False
        def whole_statements(self): return st
    st = [{"id": "S01", "lean_name": "one", "lean": {"file": "F.lean", "line_start": 1, "line_end": 2, "text": "theorem one (h : 0 < a) : b"}}]
    defs = {"d": {"file": "F.lean", "line_start": 3, "line_end": 3, "text": "def d := 1"}}
    interface = [{"id": "INT1", "lean": [{"name": "e", "file": "F.lean", "line_start": 4, "line_end": 4, "text": "def e := 2"}],
                  "published": [{"source": "a book", "number": "1.1", "quotation": "Q."}]}]
    hypotheses = [{"id": "H1", "lean": "See S01.", "author_must_check": ["S01 and S02–S03."], "published_results": []}]
    known = {"INT1", "H1"}

    def load(items):
        (tmp_path / "pairs.json").write_text(json.dumps({"items": items}))
        return B.load_pairs(Ed(), known, defs, interface, hypotheses)
    row = {"label": "E", "written": "$e=2$", "lean": [{"name": "e"}], "published": ["1.1"]}
    got = load({"INT1": {"rows": [row]}})["items"]["INT1"]
    assert got["rows"][0]["lean"][0]["code"] == "def e := 2" and got["rows"][0]["sources"][0]["number"] == "1.1"
    assert not got["unplaced"]
    # the mark is found, and the hypothesis item's named statements are expanded and required
    st += [dict(st[0], id=i) for i in ("S02", "S03")]
    h = {"label": "H", "written": "x", "no_published": "library", "lean": [{"statement": i} for i in ("S01", "S02", "S03")]}
    h["lean"][0]["marks"] = ["h : 0 < a"]
    assert load({"H1": {"rows": [h]}})["items"]["H1"]["rows"][0]["lean"][0]["marks"] == ["h : 0 < a"]
    # a statement resting on the item is shown or listed, with its own clause checked
    st.append(dict(st[0], id="S04", rests_on={"hypotheses": ["H1"]}))
    listed = load({"H1": {"rows": [dict(h, also={"S04": "h : 0 < a"})]}})["items"]["H1"]["rows"][0]["also"]
    assert listed == [{"id": "S04", "name": "one", "mark": "h : 0 < a", "why": None}]
    assert load({"H1": {"rows": [dict(h, also={"S04": {"none": "through a definition"}})]}})["items"]["H1"]["rows"][0]["also"][0]["why"]
    bad = [
        {"INT1": {"rows": []}},                                                             # a definition with no row
        {"INT1": {"rows": [dict(row, published=[], no_published="x")]}},                    # a published entry dropped
        {"INT1": {"rows": [dict(row, published=[])]}},                                      # a row silent about its source
        {"INT1": {"rows": [dict(row, published=["9.9"])]}},                                 # no such published entry
        {"INT1": {"rows": [dict(row, lean=[{"name": "e"}, {"name": "nope"}])]}},            # no such definition
        {"INT1": {"rows": [row], "unplaced": {"1.1": "why"}}},                              # both placed and unplaced
        {"H1": {"rows": [dict(h, lean=h["lean"][:2])]}},                                    # a named statement with no row
        {"H1": {"rows": [dict(h, lean=[{"statement": "S01", "marks": ["h : 1 < a"]}, *h["lean"][1:]])]}},  # a mark not in the Lean
        {"S01": {"rows": [row]}},                                                           # not an item in `known`
        {"H1": {"rows": [h]}},                                                              # a statement rests on it, in no row
        {"H1": {"rows": [dict(h, also={"S04": "h : 1 < a"})]}},                             # a listed clause not in its Lean
        {"H1": {"rows": [dict(h, also={"S04": {}})]}},                                      # listed with no clause and no reason
        {"H1": {"rows": [dict(h, also={"S09": "h"})]}},                                     # no such statement
    ]
    for items in bad:
        with pytest.raises(SystemExit):
            load(items)
    # entries sharing a number are told apart by their place in the record, and the bare number no longer names one
    interface[0]["published"] = [{"source": "a book", "number": "1.1", "quotation": q} for q in ("P.", "Q.")]
    two = load({"INT1": {"rows": [dict(row, published=["1.1 #2"])], "unplaced": {"1.1 #1": "why"}}})["items"]["INT1"]
    assert two["rows"][0]["sources"][0]["quotation"] == "Q." and two["unplaced"][0]["entry"]["quotation"] == "P."
    for items in ({"INT1": {"rows": [row]}},                                                 # the bare number
                  {"INT1": {"rows": [dict(row, published=["1.1 #1"])]}},                     # the second entry dropped
                  {"INT1": {"rows": [dict(row, published=["1.1 #1", "1.1 #3"])]}}):          # no third entry
        with pytest.raises(SystemExit):
            load(items)


def test_pairs_elsewhere_rows(tmp_path, capsys):
    """A row marked elsewhere leaves the comparison, keeps its checks and still counts toward coverage."""
    from reading_edition import build as B

    class Ed:
        cfg = {}
        def path(self, p): return tmp_path / p
        def get(self, *a, default=None): return default
        def out_of_scope(self, k): return False
        def whole_statements(self): return st
    st = [{"id": i, "lean_name": i.lower(), "lean": {"file": "F.lean", "line_start": 1, "line_end": 2, "text": "theorem t (h : 0 < a) : b"}, "rests_on": {"hypotheses": ["H1"]}} for i in ("S01", "S02")]
    hypotheses = [{"id": "H1", "lean": "See.", "author_must_check": ["S01."], "published_results": [{"source": "a book", "number": "2.1", "quotation": "Q."}]}]

    def load(rows):
        (tmp_path / "pairs.json").write_text(json.dumps({"items": {"H1": {"rows": rows}}}))
        return B.load_pairs(Ed(), {"H1"}, {}, [], hypotheses)["items"]["H1"]
    here = {"label": "A", "written": "x", "no_published": "library", "lean": [{"statement": "S01", "marks": ["h : 0 < a"]}]}
    away = {"label": "B", "written": "y", "published": ["2.1"], "lean": [{"statement": "S02", "marks": ["h : 0 < a"]}], "elsewhere": True}
    got = load([here, away])
    assert "code" in got["rows"][0]["lean"][0] and not got["rows"][0].get("elsewhere")
    assert got["rows"][1]["elsewhere"] and "code" not in got["rows"][1]["lean"][0] and got["rows"][1]["sources"][0]["number"] == "2.1"
    assert not got["background"]
    for rows, word in (([here], "with no row"), ([dict(here, elsewhere=True), away], "compares nothing"),
                       ([here, dict(away, lean=[{"statement": "S02", "marks": ["no such clause"]}])], "does not hold")):
        with pytest.raises(SystemExit):
            load(rows)
        assert word in capsys.readouterr().out


def test_pairs_left_out_statements(tmp_path, capsys):
    """`left_out` lets a public version's rows leave out a required statement, with its reason, and fails closed."""
    from reading_edition import build as B

    class Ed:
        cfg = {}
        def path(self, p): return tmp_path / p
        def get(self, *a, default=None): return default
        def out_of_scope(self, k): return False
        def whole_statements(self): return st
    st = [{"id": i, "lean_name": i.lower(), "lean": {"file": "F.lean", "line_start": 1, "line_end": 2, "text": "theorem t (h : 0 < a) : b"}, "rests_on": {"hypotheses": ["H1"]}} for i in ("S01", "S02")]
    hypotheses = [{"id": "H1", "lean": "See.", "author_must_check": ["S01."], "published_results": []}]

    def load(x):
        (tmp_path / "pairs.json").write_text(json.dumps({"items": {"H1": x}}))
        return B.load_pairs(Ed(), {"H1"}, {}, [], hypotheses)["items"]["H1"]
    one = {"label": "A", "written": "x", "no_published": "library", "lean": [{"statement": "S01", "marks": ["h : 0 < a"]}]}
    got = load({"rows": [one], "left_out": {"S02": "another project's statement"}})
    assert len(got["rows"]) == 1 and "left_out" not in got and "another project" not in json.dumps(got)
    for x, word in (({"rows": [one]}, "with no row"),                                             # S02 dropped unseen
                    ({"rows": [one], "left_out": {"S02": " "}}, "its reason"),                  # no reason
                    ({"rows": [one], "left_out": {"S02": "r", "S09": "r"}}, "does not require"),  # a stale entry
                    ({"rows": [one], "left_out": {"S01": "r", "S02": "r"}}, "still shows")):    # left out yet shown
        with pytest.raises(SystemExit):
            load(x)
        assert word in capsys.readouterr().out


def test_pair_relations_fail_closed():
    """Every passage of a related row says how the Lean stands to it, in order, and only `whole` may omit the note."""
    from reading_edition import build as B
    src = [{"number": "1.1", "quotation": "P."}, {"number": "1.1", "quotation": "Q."}]
    r = {"label": "E"}
    assert B._pair_relations("I", r, src) == src
    good = [{"passage": "1.1", "kind": "whole"}, {"passage": "1.1", "kind": "part", "note": "clause (ii)"}]
    got = B._pair_relations("I", dict(r, relation=good), src)
    assert got[0]["relation"] == {"kind": "whole", "note": None} and got[1]["relation"]["note"] == "clause (ii)"
    assert "relation" not in src[0]  # entries shared with other rows stay as they were
    for bad in (good[:1],                                                                    # a passage left out
                [dict(good[0], passage="9.9"), good[1]],                                     # no such passage
                [good[0], dict(good[1], kind="roughly")],                                    # no such kind
                [good[0], {"passage": "1.1", "kind": "part"}]):                              # part of what?
        with pytest.raises(SystemExit):
            B._pair_relations("I", dict(r, relation=bad), src)
    with pytest.raises(SystemExit):
        B._pair_relations("I", dict(r, relation=good), [])                                   # a relation with no source


def test_pairs_item_uses_relations_on_every_row(tmp_path):
    from reading_edition import build as B

    class Ed:
        cfg = {}
        def path(self, p): return tmp_path / p
        def get(self, *a, default=None): return default
        def out_of_scope(self, k): return False
        def whole_statements(self): return []
    interface = [{"id": "INT1", "lean": [], "published": [{"source": "a book", "number": "1.1", "quotation": "Q."}, {"source": "a book", "number": "1.2", "quotation": "R."}]}]
    defs = {"d": {"file": "F.lean", "line_start": 3, "line_end": 3, "text": "def d := 1"}}
    base = {"label": "E", "written": "x", "lean": [{"name": "d"}]}
    one = dict(base, published=["1.1"], relation=[{"passage": "1.1", "kind": "whole"}])
    two = dict(base, published=["1.2"])

    def load(rows):
        (tmp_path / "pairs.json").write_text(json.dumps({"items": {"INT1": {"rows": rows}}}))
        return B.load_pairs(Ed(), {"INT1"}, defs, interface, [])["items"]["INT1"]
    assert "relation" not in load([two | {"published": ["1.1", "1.2"]}])["rows"][0]["sources"][0]  # an item with none builds as before
    with pytest.raises(SystemExit):
        load([one, two])
    got = load([one, dict(two, relation=[{"passage": "1.2", "kind": "related", "note": "used, not stated"}])])
    assert got["rows"][1]["sources"] == [] and got["rows"][1]["refs"] == [1]  # off the row, and the row points at it
    assert got["background"] == [{"row": "E", "n": 1, "note": "used, not stated",
                                  "entry": {"source": "a book", "number": "1.2", "quotation": "R."}}]
    assert got["rows"][0]["sources"][0]["relation"]["kind"] == "whole" and got["rows"][0]["refs"] == []
    kept, notes = B._pair_sort("E", [{"number": "1.1", "note": "a fragment", "relation": {"kind": "part", "note": "clause (i)"}}])
    assert kept == [{"number": "1.1", "relation": {"kind": "part", "note": "clause (i)"}}]  # a record's note leaves the row
    assert notes == [{"row": "E", "number": "1.1", "note": "a fragment"}]
    assert B._pair_sort("E", [{"number": "1.1", "note": "kept"}]) == ([{"number": "1.1", "note": "kept"}], [])  # no relation: as before


def test_learning_files_merge_and_an_exercise_may_name_its_playground(toy):
    assert run_build(toy).returncode == 0
    other = toy / "installed/Other.lean"
    other.parent.mkdir()
    other.write_text("-- installed\n")
    pilot = {"items": {"S02": {"why": ["double n = n + n."], "try": []}}}
    gen = {"items": {"S01": {"try": [{"find": "theorem double_even (", "text": "Its section.",
                                      "playground": {"source": "lean/Toy/Solution.lean", "installed": str(other)}}]}}}
    (toy / "pilot.json").write_text(json.dumps(pilot))
    (toy / "gen.json").write_text(json.dumps(gen))
    cfgf = toy / "edition.yaml"
    cfgf.write_text(cfgf.read_text() + "learning:\n  file:\n  - pilot.json\n  - gen.json\n")
    r = run_build(toy)
    assert r.returncode == 0, r.stdout + r.stderr
    items = page_data(toy)["learning"]["items"]
    assert items["S02"]["why"] == ["double n = n + n."]
    t = items["S01"]["try"][0]
    assert t["line"] == 5 and t["playground"]["installed"] == str(other) and t["playground"]["available"] is True
    # the same item in two files fails the build
    (toy / "gen.json").write_text(json.dumps({"items": {"S02": {"why": ["again"]}}}))
    r = run_build(toy)
    assert r.returncode != 0 and "in more than one file" in r.stdout + r.stderr


def test_playground_reset_restores_the_original_and_keeps_the_readers_copy(toy, capsys, monkeypatch):
    """The reader edits an installed copy outside the repository; a reset copies the tracked original back, keeps the
    edited copy as .bak and updates an installer's stamp. Only copies the page names can be reset."""
    assert run_build(toy).returncode == 0
    src = toy / "lean/Toy/Solution.lean"
    installed = toy / "installed/Play.lean"
    installed.parent.mkdir()
    shutil.copy(src, installed)
    stamp = installed.with_suffix(".installed.sha256")
    stamp.write_text("stale\n")
    (toy / "learning.json").write_text(json.dumps({"sittings": {"2": {"playground": {
        "source": "lean/Toy/Solution.lean", "installed": str(installed), "install": "make play"}}}}))
    cfgf = toy / "edition.yaml"
    cfgf.write_text(cfgf.read_text() + "learning:\n  file: learning.json\n")
    assert run_build(toy).returncode == 0
    ed = Edition(toy)
    led = serve.Ledgers(ed, "alice", serve.Page(ed))
    srv = ThreadingHTTPServer(("127.0.0.1", 0), serve.make_handler(ed, led, {}))
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{srv.server_address[1]}/"

    def reset(path):
        req = urllib.request.Request(url + "api/playgrounds/reset", data=json.dumps({"installed": path}).encode(),
                                     headers={"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req) as r:
                return r.status, json.loads(r.read())
        except urllib.error.HTTPError as e:
            return e.code, json.loads(e.read())
    try:
        assert get(url, "api/playgrounds")["playgrounds"] == [
            {"name": "Play.lean", "source": "lean/Toy/Solution.lean", "installed": str(installed), "state": "original"}]
        installed.write_text(src.read_text() + "#eval double 21\n")
        assert get(url, "api/playgrounds")["playgrounds"][0]["state"] == "edited"
        # a file the page does not name as a playground is refused, the tracked original among them
        assert reset(str(src))[0] == 400 and reset(str(toy / "edition.yaml"))[0] == 400
        code, body = reset(str(installed))
        assert code == 200 and body["was"] == "edited" and body["backup"] == str(installed) + ".bak"
        assert installed.read_bytes() == src.read_bytes()
        assert Path(body["backup"]).read_text().endswith("#eval double 21\n")
        assert stamp.read_text().strip() == serve.playground.sha(src)
        assert get(url, "api/playgrounds")["playgrounds"][0]["state"] == "original"
        assert reset(str(installed))[1]["was"] == "original"
    finally:
        srv.shutdown()
    # the command line does the same
    monkeypatch.setenv("READING_EDITION_PATH", str(toy.parent))
    installed.write_text("-- edited again\n")
    cli.main(["playground", "toy"])
    assert "Play.lean: edited" in capsys.readouterr().out
    with pytest.raises(SystemExit):
        cli.main(["playground", "toy", "--reset"])      # a reset names its playgrounds, or says --all
    assert installed.read_text() == "-- edited again\n"
    cli.main(["playground", "toy", "Play", "--reset"])
    assert "reset to the original" in capsys.readouterr().out and installed.read_bytes() == src.read_bytes()


def test_typeset_table_replaces_prose_and_leaves_fingerprints(toy):
    from reading_edition.build import text_key
    assert run_build(toy).returncode == 0
    before = page_data(toy)
    was = "2 divides d(n), i.e. d(n) is even."
    now = "$2$ divides $d(n)$, i.e. $d(n)$ is even."
    (toy / "typeset.json").write_text(json.dumps({"entries": {text_key(was): now, "0123456789abcdef": "gone"},
                                                  "plain": []}))
    cfg = toy / "edition.yaml"
    cfg.write_text(cfg.read_text() + "typeset:\n  file: typeset.json\n")
    r = run_build(toy)
    assert r.returncode == 0, r.stdout + r.stderr
    assert "typeset 1 strings, 1 stale entries" in r.stdout
    data = page_data(toy)
    assert next(s for s in data["statements"] if s["id"] == "S02")["reading"]["text"] == now
    assert data["fingerprints"] == before["fingerprints"]
    # the same key in two files fails the build
    (toy / "typeset2.json").write_text(json.dumps({"entries": {text_key(was): now}}))
    cfg.write_text(cfg.read_text().replace("file: typeset.json", "file: [typeset.json, typeset2.json]"))
    r = run_build(toy)
    assert r.returncode != 0 and "more than one file" in r.stdout + r.stderr


def test_math_signs_and_wording():
    from reading_edition.mathcheck import signs, wording
    assert signs("For all theta and h: h . (B diag(w) B^T) h = sum over edges")
    assert signs("the coordinates of x are positive")                # a bare variable
    assert signs("computes it with realB_vecMul and dotProduct")      # Lean names outside `…`
    assert not signs("For all $\\theta$ and $h$, see `dotProduct` (p. 12) in arXiv:2102.13339v2.")
    assert not signs("A crossing of three labels, as in Section 4 of the paper.")
    assert wording("sum over edges of cot(delta)", "$\\sum$ over edges of $\\cot(\\delta)$") == ([], [])
    added, dropped = wording("the sum over edges", "the total over all edges")
    assert added == ["all", "total"] and dropped == ["sum"]


def test_page_wording_never_says_verified():
    # The page's own texts (defaults such as the placeholder note) say "proved" and "checked", never "verified".
    text = (REPO / "reading_edition/template.html").read_text()
    assert not re.search(r"\bverified\b", text, re.I)


def test_mathcheck_lists_untypeset_prose_and_katex_errors(toy, tmp_path):
    pytest.importorskip("playwright")
    from reading_edition.build import text_key
    from reading_edition.mathcheck import mathcheck
    from reading_edition.snapshot import find_browser
    try:
        r = mathcheck(Edition(toy), out=tmp_path / "mc", browser=find_browser())
    except Exception as e:  # noqa: BLE001 - no usable browser on this machine
        pytest.skip(f"no browser: {e}")
    texts = {c["text"] for c in r["candidates"]}
    assert "2 divides d(n), i.e. d(n) is even." in texts
    assert not r["katex_errors"]
    bad = tmp_path / "bad.json"
    bad.write_text(json.dumps({"entries": {text_key("2 divides d(n), i.e. d(n) is even."): "$2 \\divides d(n)$"}}))
    r = mathcheck(Edition(toy), typeset_files=[str(bad)], out=tmp_path / "mc2", browser=find_browser())
    assert r["typeset"]["applied"] == 1 and r["katex_errors"] and r["katex_errors"][0]["view"] == "S02"


def test_source_figure_words_follow_edition_yaml(toy):
    assert run_build(toy).returncode == 0
    fig = {"source": "arXiv:0000.00000v1", "page": 3, "bbox": [1.0, 2.0, 3.0, 4.0], "number": "Figure 1",
           "title": "old title", "items": ["S01"], "file": "crops/src/x.png"}
    (toy / "out/page/source_crops.json").write_text(json.dumps({"crops": {}, "figures": [fig]}))
    cfg = toy / "edition.yaml"
    cfg.write_text(cfg.read_text() + "source_figures:\n- {source: 'arXiv:0000.00000v1', page: 3, bbox: [1.0, 2.0, 3.0, 4.0], "
                   "number: 'Figure 1', title: 'the graph $G$', items: [S01, S02]}\n")
    r = run_build(toy)
    assert r.returncode == 0, r.stdout + r.stderr
    f = page_data(toy)["source_crops"]["figures"][0]
    assert f["title"] == "the graph $G$" and f["items"] == ["S01", "S02"] and f["file"] == "crops/src/x.png"


def test_quotation_found_by_its_letters_when_the_text_layer_writes_mathematics_its_own_way():
    from reading_edition.sourcecrops import locate
    # pdftotext writes the mapsto of '¯f ↦ f' as '7→' and puts the bar after its letter
    ws = [(w, 0, (0, 0, 1, 1)) for w in "Remark 1.1. There is a bijection f ¯ 7→ f between permutations f ¯ ∈ S n".split()]
    assert locate(ws, "There is a bijection ¯f↦→f between permutations ¯f∈Sn") == (2, 16)   # 'There' to 'n'
    # Short enough that only the letters can place it: found when they agree, not when one differs.
    assert locate(ws, "bijection ¯f↦→f between") == (5, 10)
    assert locate(ws, "bijection ¯g↦→f between") is None

# Live playgrounds: declared data, original sources, and offline output.
def live_fixture(toy):
    import hashlib
    from reading_edition.live import recipe_hash
    source=toy/'Play.lean'
    source.write_text('import Toy.Defs\n/-! ## S01 · First -/\n#eval double 2\n')
    helper=toy/'Output.lean';helper.write_text('-- helper\n')
    h=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
    decl={'title':'Count','notice':'Computed by Lean.','section':'S01',
        'expression':'f {n} {window} {angles} {mode}',
        'controls':{'n':{'type':'number','lean_type':'Nat','min':3,'max':8,'step':1,'default':3},
            'window':{'type':'permutation','count':'n','default':[3,1,2]},
            'angles':{'type':'numbers','lean_type':'Float','count':2,'min':-1,'max':2,'step':.01,'default':[0,.1]},
            'mode':{'type':'choice','default':'one','options':[{'id':'one','literal':'"one"'}]}}}
    decl['precomputed']={'source_sha256':h(source),'recipe_sha256':recipe_hash(decl,h(source),h(helper)),
        'evaluation_ms':1,'output':{'kind':'text','value':'3'}}
    doc={'schema':1,'source':'Play.lean','source_sha256':h(source),'helper':'Output.lean',
         'helper_sha256':h(helper),'pilots':{'count':decl},'attachments':{'S01':['count']}}
    (toy/'live.json').write_text(json.dumps(doc))
    cfg=toy/'edition.yaml';cfg.write_text(cfg.read_text()+'live:\n  file: live.json\n  idle_seconds: 0.05\n')
    return doc


@pytest.mark.parametrize('key,bad',[
    ('window',[1,1,3]),('window',[0,2,3]),('window',[True,2,3]),('window',[1,2]),
    ('angles',[0,2.01]),('angles',[0,'not a number']),('angles',[0,'0] ++ (#eval IO.Process.exit 0)']),
    ('angles',[0,float('nan')]),('angles',[0,float('inf')]),('angles',[0,.001]),
    ('n',True),('n',3.5),('n',9),('mode','"one"; #eval 0')])
def test_live_values_fail_before_queue_or_command(toy,key,bad):
    from reading_edition.live import defaults
    from reading_edition.live_runtime import Evaluator
    doc=live_fixture(toy)
    values=defaults(doc['pilots']['count']);values[key]=bad
    evaluator=Evaluator(Edition(toy))
    try:
        with pytest.raises(ValueError):evaluator.submit('S01','count',values)
        assert evaluator.thread is None and not evaluator.pending
        assert not (toy/'out/page/live/commands.jsonl').exists()
    finally:evaluator.close()


def test_live_literals_and_defaults_are_typed_and_independent(toy):
    from reading_edition.live import command,defaults,number
    doc=live_fixture(toy);decl=doc['pilots']['count']
    values=defaults(decl);values['window'][0]=1
    assert decl['controls']['window']['default']==[3,1,2]
    cmd=command(decl,defaults(decl))
    assert '(3 : Nat)' in cmd and ': List Nat)' in cmd and ': List Float)' in cmd
    assert '("one")' in cmd
    assert number(.1,{'min':0,'max':1,'step':.1,'lean_type':'ℚ'})=='((1 : ℚ) / 10)'
    with pytest.raises(ValueError):command(decl,{**defaults(decl),'code':'#eval 1'})


def test_live_fallback_is_pinned_and_outside_fingerprints(toy):
    assert run_build(toy).returncode==0
    before=page_data(toy)['fingerprints']
    doc=live_fixture(toy)
    assert run_build(toy).returncode==0
    data=page_data(toy)
    assert data['fingerprints']==before
    assert data['live']['pilots']['count']['precomputed']['output']=={'kind':'text','value':'3'}
    assert data['playground_sections']['S01'][0]['text'].endswith('#eval double 2\n')
    # Planted missing default and a changed original both fail closed.
    del doc['pilots']['count']['precomputed'];(toy/'live.json').write_text(json.dumps(doc))
    assert run_build(toy).returncode!=0
    live_fixture(toy)
    (toy/'Play.lean').write_text('-- changed\n')
    assert run_build(toy).returncode!=0


def test_live_changed_defaults_are_refused_at_build(toy):
    doc=live_fixture(toy)
    doc['pilots']['count']['controls']['angles']['default'][1]=.2
    (toy/'live.json').write_text(json.dumps(doc))
    r=run_build(toy)
    assert r.returncode!=0 and 'stale live default' in r.stderr+r.stdout


def test_live_section_extraction_uses_containing_heading():
    from reading_edition.live import section_at
    text='import X\n/-! ## A -/\n#check X\n\n/-! ## B -/\n#check Y\nend N\n'
    start,end,line=section_at(text,3)
    assert text[start:end]=='/-! ## A -/\n#check X\n' and line==2
    assert section_at(text,1) is None


def test_live_queue_supersedes_pending_and_stops_idle(toy):
    import time
    from reading_edition.live import defaults
    from reading_edition.live_runtime import Evaluator, Superseded
    doc=live_fixture(toy);ed=Edition(toy);ed.cfg['live']['project']=str(toy)
    entered=threading.Event();release=threading.Event();events=[]
    class FakeDriver:
        def __init__(self,*args):events.append('start')
        def evaluate(self,command):
            if not entered.is_set():entered.set();assert release.wait(5)
            return {'kind':'text','value':'3'},1
        def close(self):events.append('close')
    evaluator=Evaluator(ed,FakeDriver)
    try:
        first=evaluator.submit('S01','count',defaults(doc['pilots']['count']))
        assert entered.wait(2)
        second=evaluator.submit('S01','count',defaults(doc['pilots']['count']))
        third=evaluator.submit('S01','count',defaults(doc['pilots']['count']))
        with pytest.raises(Superseded):second.result(timeout=1)
        release.set();first.result(timeout=2);third.result(timeout=2)
        for _ in range(100):
            if events==['start','close']:break
            time.sleep(.01)
        assert events==['start','close']
        evaluator.submit('S01','count',defaults(doc['pilots']['count'])).result(timeout=2)
        assert events==['start','close','start']
    finally:
        release.set();evaluator.close()
    assert events[-1]=='close' and not evaluator.thread.is_alive()


def test_live_backend_crash_restarts_once(toy):
    from reading_edition.live import defaults
    from reading_edition.live_runtime import Evaluator, Offline
    doc=live_fixture(toy);ed=Edition(toy);ed.cfg['live']['project']=str(toy)
    events=[]
    class FakeDriver:
        def __init__(self,*args):events.append('start');self.fail=events.count('start')==1
        def evaluate(self,text):
            if self.fail:raise Offline('planted crash')
            return {'kind':'text','value':'3'},1
        def close(self):events.append('close')
    evaluator=Evaluator(ed,FakeDriver)
    try:
        result=evaluator.submit('S01','count',defaults(doc['pilots']['count'])).result(timeout=2)
        assert result['output']['value']=='3' and events==['start','close','start']
    finally:evaluator.close()
    assert events[-1]=='close'


def wait_for(cond, seconds=5):
    import time
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if cond():
            return True
        time.sleep(.01)
    return False


def test_live_warm_starts_without_request_never_idles_and_restarts_when_dead(toy):
    import time
    from reading_edition.live import defaults
    from reading_edition.live_runtime import Evaluator
    doc=live_fixture(toy);ed=Edition(toy);ed.cfg['live']['project']=str(toy);ed.cfg['live']['warm']=True
    events=[];gate=threading.Event()
    class FakeDriver:
        def __init__(self,*args):events.append('start');self.ready=False;self.dead=False
        def wait_ready(self):assert gate.wait(5);self.ready=True
        def alive(self):return not self.dead
        def evaluate(self,text):return {'kind':'text','value':'3'},1
        def close(self):events.append('close')
    evaluator=Evaluator(ed,FakeDriver)
    try:
        assert wait_for(lambda:evaluator.status()['state']=='starting')
        s=evaluator.status()
        assert events==['start'] and s['warm'] and s['where']=='local' and s['queued']==0
        future=evaluator.submit('S01','count',defaults(doc['pilots']['count']))
        assert wait_for(lambda:evaluator.status()['queued']==1)      # it waits behind the load, visibly
        gate.set()
        assert future.result(timeout=2)['output']['value']=='3'
        time.sleep(.3)                                               # six times idle_seconds: no idle stop
        assert events==['start'] and evaluator.status()['state']=='ready'
        evaluator.backend.dead=True
        with evaluator.condition:evaluator.condition.notify()
        assert wait_for(lambda:events==['start','close','start'] and evaluator.status()['state']=='ready')
    finally:
        gate.set();evaluator.close()
    assert events[-1]=='close'


def test_live_status_endpoint(toy):
    from reading_edition.live_runtime import Evaluator
    live_fixture(toy)
    assert run_build(toy).returncode==0
    ed=Edition(toy);ed.cfg['live']['project']=str(toy)
    led=serve.Ledgers(ed,'alice',serve.Page(ed))
    evaluator=Evaluator(ed)
    srv=ThreadingHTTPServer(('127.0.0.1',0),serve.make_handler(ed,led,{},None,evaluator))
    threading.Thread(target=srv.serve_forever,daemon=True).start()
    try:
        with urllib.request.urlopen(f'http://127.0.0.1:{srv.server_address[1]}/api/live/status') as r:
            body=json.loads(r.read())
        assert body['state']=='off' and body['where']=='local' and body['queued']==0 and body['warm'] is False
    finally:
        srv.shutdown();evaluator.close()


def test_live_remote_names_a_host_label_and_refuses_a_different_build(toy, tmp_path, monkeypatch):
    from reading_edition import live_runtime
    from reading_edition.live import defaults
    from reading_edition.live_runtime import Evaluator, Offline, remote_command, remote_destination, remote_dir
    hosts=tmp_path/'hosts.json';hosts.write_text(json.dumps({'box':'someone@box.example'}))
    monkeypatch.setenv('READING_EDITION_HOSTS',str(hosts))
    assert remote_destination('box')=='someone@box.example' and remote_destination('other')=='other'
    cmd=remote_command(Path('/p with space/proj'),remote_dir(tmp_path))
    assert cmd.startswith("cd '/p with space/proj' && ") and 'exec lake env lean --run' in cmd
    assert '"$HOME"/.cache/reading-edition/live/' in cmd and cmd.endswith('/Original.lean')
    doc=live_fixture(toy);ed=Edition(toy);ed.cfg['live']['project']=str(toy);ed.cfg['live']['ssh']='box'
    seen=[];prints={None:'local-build','someone@box.example':'remote-build'}
    monkeypatch.setattr(live_runtime,'project_fingerprint',lambda project,dest=None:prints[dest])
    class FakeDriver:
        def __init__(self,*args):seen.append(args)
        def evaluate(self,text):return {'kind':'text','value':'3'},1
        def close(self):pass
    evaluator=Evaluator(ed,FakeDriver)
    try:
        with pytest.raises(Offline,match='differs from the local build'):
            evaluator.submit('S01','count',defaults(doc['pilots']['count'])).result(timeout=2)
        assert seen==[] and evaluator.status()['state']=='failed'
        s=evaluator.status();assert s['where']=='box' and 'someone' not in json.dumps(s)
        prints['someone@box.example']='local-build'
        assert evaluator.submit('S01','count',defaults(doc['pilots']['count'])).result(timeout=2)['output']['value']=='3'
        assert seen[0][3]==('someone@box.example',Path(str(toy)))
    finally:
        evaluator.close()


def test_live_project_fingerprint_covers_build_pins_and_toolchain(tmp_path):
    from reading_edition.live_runtime import project_fingerprint
    lib=tmp_path/'.lake/build/lib/lean/A';lib.mkdir(parents=True)
    (tmp_path/'lean-toolchain').write_text('v1\n');(tmp_path/'lake-manifest.json').write_text('{}')
    (lib/'B.olean').write_bytes(b'one');(lib/'B.ilean').write_bytes(b'x')
    first=project_fingerprint(tmp_path)
    (lib/'B.ilean').write_bytes(b'y');assert project_fingerprint(tmp_path)==first
    (lib/'B.olean').write_bytes(b'two');second=project_fingerprint(tmp_path);assert second!=first
    (tmp_path/'lake-manifest.json').write_text('{"a":1}');third=project_fingerprint(tmp_path);assert third!=second
    (tmp_path/'lean-toolchain').write_text('v2\n');assert project_fingerprint(tmp_path)!=third


# --- the release receipt ---------------------------------------------------------------------------------------------

def write_ledger(toy, marks):
    (toy / "ledgers").mkdir(exist_ok=True)
    f = toy / "ledgers/author.json"
    f.write_text(json.dumps({"about": "test", "reviewer": "author", "edition": "toy", "items": marks}))
    return f


def full_marks(toy, note="PLANTED-NOTE-7731"):
    fps = page_data(toy)["fingerprints"]
    return {i: {"status": "checked", "fp": fps[i]["fp"], "fp_parts": fps[i]["parts"], "at": "2026-10-22T10:00:00-07:00",
                "by": "author", "basis": "guided", "read_proof": i == "S02", "note": note,
                "log": [{"at": "2026-10-21T09:00:00-07:00", "status": "checked", "kind": "note", "text": note,
                         "fp": fps[i]["fp"]}]}
            for i in fps}


def test_receipt_of_a_full_ledger_is_certified_and_carries_no_note(toy):
    import hashlib
    from reading_edition import receipt
    assert run_build(toy).returncode == 0
    f = write_ledger(toy, full_marks(toy))
    r = receipt.receipt(Edition(toy), "author", reader_name="A. Reader")
    assert r["certified"] and not r["problems"]
    assert [x["id"] for x in r["items"]] == ["S01", "S02", "UF-INJ"]
    assert all(x["mark"]["status"] == "checked" and x["mark"]["current"] for x in r["items"])
    assert r["totals"] == {"items": 3, "checked": 3, "stale": 0, "unmarked": 0, "other_status": 0, "read_proof": 1}
    assert r["ledger_sha256"] == hashlib.sha256(f.read_bytes()).hexdigest()
    assert r["reader"] == {"handle": "author", "name": "A. Reader"}
    assert r["paper"]["tex"]["path"] == "paper/main.tex" and set(r["lean_pins"]) == {"lean/Challenge/Toy.lean",
                                                                                    "lean/Toy/Defs.lean"}
    s02 = next(x for x in r["items"] if x["id"] == "S02")
    assert s02["mark"]["marked_at"] == "2026-10-22T10:00:00-07:00" and s02["paper"][0]["lines"] == [11, 13]
    assert s02["lean"][0]["file"] == "lean/Challenge/Toy.lean"   # named from the root, as the pins are
    out, md = receipt.write(r, toy / "out/receipt.json")
    for text in (out.read_text(), md.read_text()):
        assert "PLANTED-NOTE-7731" not in text
    assert "**Certified.**" in md.read_text()


@pytest.mark.parametrize("defect,problem", [("missing", "1 of 3 items not checked: UF-INJ"),
                                            ("stale", "stale marks: S02"),
                                            ("question", "unanswered questions on: S01")])
def test_receipt_is_not_certified_with_a_defect(toy, defect, problem):
    from reading_edition import receipt
    assert run_build(toy).returncode == 0
    marks = full_marks(toy)
    if defect == "missing":
        del marks["UF-INJ"]
    elif defect == "stale":
        marks["S02"]["fp"] = "0000000000000000"
    else:
        marks["S01"]["log"].append({"at": "2026-10-22T11:00:00-07:00", "status": "question", "kind": "note",
                                    "text": "Why is the doubling map named d here?", "fp": marks["S01"]["fp"]})
    write_ledger(toy, marks)
    r = receipt.receipt(Edition(toy), "author")
    assert not r["certified"] and problem in r["problems"]
    assert "named d here" not in json.dumps(r) and "named d here" not in receipt.markdown(r)
    if defect == "stale":
        assert next(x for x in r["items"] if x["id"] == "S02")["mark"]["current"] is False


def test_receipt_command_takes_the_name_from_the_config_first(toy, tmp_path, monkeypatch):
    import yaml
    assert run_build(toy).returncode == 0
    write_ledger(toy, full_marks(toy))
    cfg = yaml.safe_load((toy / "edition.yaml").read_text())
    cfg["ledgers"]["names"] = {"author": "Named In Config"}
    (toy / "edition.yaml").write_text(yaml.safe_dump(cfg))
    monkeypatch.setenv("READING_EDITION_PATH", str(toy.parent))
    out = tmp_path / "r/toy_receipt.json"
    with pytest.raises(SystemExit) as e:
        cli.main(["receipt", "toy", "--reader-name", "Flag Name", "--out", str(out)])
    assert e.value.code == 0
    r = json.loads(out.read_text())
    assert r["reader"]["name"] == "Named In Config" and r["certified"] and out.with_suffix(".md").exists()


ADDED = {"id": "S03", "title": "The doubling map is injective", "after": "S02",
         "paper": [{"label": "rem:injective", "lines": [17, 19], "title": "Remark"}],
         "lean": [{"file": "lean/Challenge/Toy.lean", "name": "double_even", "title": "A frozen statement",
                   "proof": {"file": "lean/Toy/Solution.lean"}},
                  {"file": "lean/Toy/Solution.lean", "name": "double_even_core"}],
         "intro": ["Added after the audit."]}


def test_an_added_statement_is_an_item_placed_after_its_neighbour(toy):
    from reading_edition import receipt
    set_config(toy, page__added=[ADDED])
    r = run_build(toy)
    assert r.returncode == 0, r.stderr
    d = page_data(toy)
    x = next(c for c in d["closing"] if c["id"] == "S03")
    assert x["role"] == "added" and x["paper"][0]["text"].startswith("\\begin{remark}")
    frozen, core = x["lean"]
    assert frozen["text"].rstrip().endswith("sorry")          # a frozen statement is shown whole
    assert frozen["proof"]["file"] == "lean/Toy/Solution.lean" and frozen["proof"]["line_start"] == 5
    order = [i for s in d["sittings"] for i in s["items"]]
    assert order[order.index("S02") + 1] == "S03" and "S03" in d["fingerprints"]
    write_ledger(toy, full_marks(toy))                          # every item checked, S03 included
    rc = receipt.receipt(Edition(toy), "author")
    assert rc["certified"] and next(i for i in rc["items"] if i["id"] == "S03")["kind"] == "added_statement"


@pytest.mark.parametrize("change,message", [({"after": "S99"}, "names no item in the reading order"),
                                            ({"paper": [{"label": "rem:injective", "lines": [8, 10]}]},
                                             "label{rem:injective}")])
def test_an_added_statement_must_name_a_neighbour_and_hold_its_label(toy, change, message):
    set_config(toy, page__added=[{**ADDED, **change}])
    r = run_build(toy)
    assert r.returncode != 0 and message in (r.stdout + r.stderr)


def _git_init(d):
    for args in (["init", "-q"], ["add", "-A"], ["-c", "user.name=t", "-c", "user.email=t@example.invalid",
                                                 "commit", "-q", "-m", "toy"], ["tag", "toy-v1"]):
        subprocess.run(["git", "-C", str(d), *args], check=True, capture_output=True)


def test_receipt_checks_lean_files_against_a_release_tag_and_records_released_files(toy, tmp_path):
    from reading_edition import receipt
    assert run_build(toy).returncode == 0
    write_ledger(toy, full_marks(toy))
    _git_init(toy)
    tex = toy / "paper/main.tex"
    rel = tmp_path / "release/paper.tex"
    rel.parent.mkdir()
    lines = tex.read_text().splitlines()
    lines[0] = lines[0] + " % DOI 10.0000/released"
    rel.write_text("\n".join(lines) + "\n")
    r = receipt.receipt(Edition(toy), "author", release_tag="toy-v1", released=[("tex", str(rel))])
    assert r["certified"] and not r["problems"]
    tg = r["release_tag"]
    assert tg["tag"] == "toy-v1" and tg["identical"] == tg["lean_files"] == len(r["lean_pins"]) > 0
    e = r["released"][0]
    assert e["name"] == "paper.tex" and e["checked_sha256"] == r["paper"]["tex"]["sha256"]
    changed = [x for x in e["diff_from_checked"] if x[:1] in "+-" and not x.startswith(("+++", "---"))]
    assert changed == ["-" + tex.read_text().splitlines()[0], "+" + lines[0]]
    assert "DOI 10.0000/released" in receipt.markdown(r)
    # controls: a Lean file changed after the tag, and a tag that does not exist, each stop certification
    f = toy / "lean/Toy/Defs.lean"
    f.write_text(f.read_text() + "\n-- changed after the tag\n")
    r2 = receipt.receipt(Edition(toy), "author", release_tag="toy-v1")
    assert not r2["certified"] and r2["release_tag"]["differing"] == ["lean/Toy/Defs.lean"]
    assert any("differ from release tag toy-v1" in p for p in r2["problems"])
    r3 = receipt.receipt(Edition(toy), "author", release_tag="no-such-tag")
    assert not r3["certified"] and "release tag no-such-tag not found" in r3["problems"]


def test_receipt_keeps_a_plain_string_pin_with_the_rest(toy):
    from reading_edition import receipt
    paper, lean, other = receipt._pin_paths(Edition(toy), {
        "main_tex": {"path": "paper/main.tex", "sha256": "a"}, "defs": {"path": "lean/Toy/Defs.lean", "sha256": "b"},
        "release_tag": "toy-v1 (commit 0123456789)"})
    assert paper == {"tex": {"path": "paper/main.tex", "sha256": "a"}} and lean == {"lean/Toy/Defs.lean": "b"}
    assert other == {"release_tag": "toy-v1 (commit 0123456789)"}


PRE = "private_workspace/papers/toy/"
INTERNAL_PATTERNS = ["private_workspace", "/home/", "private_runs", "papers"]


@pytest.fixture
def internal_toy(tmp_path):
    """The toy edition placed where its paths look internal: private_workspace/papers/toy, every pin and Lean file named
    from the repository root."""
    import yaml
    d = tmp_path / PRE.rstrip("/")
    shutil.copytree(REPO / "examples/toy", d, ignore=shutil.ignore_patterns("out", "ledgers", "notes.json"))
    cfg = yaml.safe_load((d / "edition.yaml").read_text())
    cfg.update(root="../../..")
    cfg["paper"]["dir"] = PRE + "paper"
    cfg["lean"].update(root=".", solution_dir=PRE + "lean/Toy")
    (d / "edition.yaml").write_text(yaml.safe_dump(cfg))
    st = json.loads((d / "edition/statements.json").read_text())
    for p in st["pins"].values():
        p["path"] = PRE + p["path"]
    for a in st["anchors"].values():
        a["tex_file"] = PRE + a["tex_file"]
    for x in st["definitions"].values():
        x["file"] = PRE + "lean/" + x["file"]
    for s in st["statements"]:
        s["lean"]["file"] = PRE + "lean/" + s["lean"]["file"]
    (d / "edition/statements.json").write_text(json.dumps(st))
    assert run_build(d).returncode == 0
    write_ledger(d, full_marks(d))
    return d


def set_config(d, **keys):
    import yaml
    cfg = yaml.safe_load((d / "edition.yaml").read_text())
    for k, v in keys.items():
        cfg.setdefault(k.split("__")[0], {})[k.split("__")[1]] = v
    (d / "edition.yaml").write_text(yaml.safe_dump(cfg))


def test_receipt_with_an_unmapped_internal_path_is_refused(internal_toy, tmp_path, monkeypatch):
    from reading_edition import receipt
    r = receipt.receipt(Edition(internal_toy), "author")
    assert r["certified"] and r["paper"]["tex"]["path"] == PRE + "paper/main.tex"
    with pytest.raises(receipt.ReceiptError, match="paper/tex/path"):
        receipt.write(r, tmp_path / "r.json", INTERNAL_PATTERNS)
    assert not (tmp_path / "r.json").exists()
    d = receipt.receipt(Edition(internal_toy), "author", draft=True)
    receipt.write(d, tmp_path / "d.json", INTERNAL_PATTERNS)   # a draft is written, and says so
    assert json.loads((tmp_path / "d.json").read_text())["draft"] and "**Draft.**" in (tmp_path / "d.md").read_text()
    set_config(internal_toy, receipt__internal=INTERNAL_PATTERNS)   # the command reads the edition's own patterns
    monkeypatch.setenv("READING_EDITION_PATH", str(internal_toy.parent))
    with pytest.raises(SystemExit) as e:
        cli.main(["receipt", "toy", "--out", str(tmp_path / "c.json")])
    assert e.value.code == 2 and not (tmp_path / "c.json").exists()


def test_mapped_receipt_names_no_internal_path(internal_toy, tmp_path):
    from reading_edition import receipt
    set_config(internal_toy, receipt__paths={PRE + "paper/": "", PRE: "src/", PRE + "lean/": "lean/"})
    r = receipt.receipt(Edition(internal_toy), "author")
    out, md = receipt.write(r, tmp_path / "r.json", INTERNAL_PATTERNS)
    text = out.read_text() + md.read_text()
    assert not [s for s in INTERNAL_PATTERNS if s in text]
    assert r["paper"]["tex"]["path"] == "main.tex"       # the longest prefix wins over PRE
    assert set(r["lean_pins"]) == {"lean/Challenge/Toy.lean", "lean/Toy/Defs.lean"}
    assert next(x for x in r["items"] if x["id"] == "S02")["lean"][0]["file"] == "lean/Challenge/Toy.lean"


def test_receipt_falls_back_to_the_pin_strip_prefix(internal_toy, tmp_path):
    from reading_edition import receipt
    set_config(internal_toy, page__pin_strip_prefix=PRE)
    r = receipt.receipt(Edition(internal_toy), "author")
    assert r["paper"]["tex"]["path"] == "paper/main.tex"
    receipt.write(r, tmp_path / "r.json", INTERNAL_PATTERNS)


def test_receipt_refuses_a_home_path_with_no_pattern_given(toy, tmp_path, monkeypatch):
    import hashlib
    from reading_edition import receipt
    home = tmp_path / "home"
    (home / ".cache/src").mkdir(parents=True)
    (home / ".cache/src/paper.pdf").write_bytes(b"cached source")
    monkeypatch.setenv("HOME", str(home))
    st_path = toy / "edition/statements.json"
    st = json.loads(st_path.read_text())
    st["pins"]["external"] = {"path": "<user-root>/.cache/src/paper.pdf",
                              "sha256": hashlib.sha256(b"cached source").hexdigest()}
    st_path.write_text(json.dumps(st))
    assert run_build(toy).returncode == 0
    write_ledger(toy, full_marks(toy))
    with pytest.raises(receipt.ReceiptError, match="user-root"):
        receipt.write(receipt.receipt(Edition(toy), "author"), tmp_path / "r.json")


def explore_toy(toy, items="    S01:\n      - {scene: s1, label: The doubling line, note: 'Drag $n$.'}\n    UF-INJ:\n      - {label: The whole app}\n",
                extra=""):
    app = toy / "app"
    app.mkdir()
    (app / "index.html").write_text("<!doctype html><title>app</title><script src=app.js></script>")
    (app / "app.js").write_text("window.SCENE = location.hash;")
    (app / "check_app.cjs").write_text("// a check, not part of the app")
    (app / "README.md").write_text("notes")
    cfg = (toy / "edition.yaml").read_text()
    cfg += "explore:\n  title: In the viewer\n  dir: app\n" + extra + "  items:\n" + items
    (toy / "edition.yaml").write_text(cfg)


def test_explore_copies_the_app_and_links_scenes(toy):
    explore_toy(toy)
    r = run_build(toy)
    assert r.returncode == 0, r.stdout + r.stderr
    x = page_data(toy)["explore"]
    assert x["items"]["S01"] == [{"scene": "s1", "label": "The doubling line", "note": "Drag $n$."}]
    assert x["items"]["UF-INJ"] == [{"scene": None, "label": "The whole app", "note": None}]
    assert x["entry"] == "index.html" and x["embed"] == "embed=1" and x["files"] == 2 and len(x["sha256"]) == 64
    copied = sorted(p.name for p in (toy / "out/page/explore").iterdir())
    assert copied == ["app.js", "index.html"]                 # checks and notes stay out of the page
    assert set(page_data(toy)["fingerprints"]) == {"S01", "S02", "UF-INJ"}
    before = page_data(toy)["fingerprints"]["S01"]["fp"]
    (toy / "app/app.js").write_text("window.SCENE = 2;")       # a new version of the app: a reading aid, so no mark
    assert run_build(toy).returncode == 0                       # goes stale, but the version shown changes
    assert page_data(toy)["fingerprints"]["S01"]["fp"] == before and page_data(toy)["explore"]["sha256"] != x["sha256"]


def narrated_toy(toy, items=None):
    """Two narrated pages sharing a player one folder up, and an explainer in a second copied folder."""
    for d in ("lectures/player", "lectures/ed/S01/audio", "viewer"):
        (toy / d).mkdir(parents=True)
    (toy / "lectures/player/player.js").write_text("// the shared player")
    (toy / "lectures/ed/S01/index.html").write_text("<!doctype html><script src=../../player/player.js></script>")
    (toy / "lectures/ed/S01/audio/a.opus").write_bytes(b"OggS")
    (toy / "lectures/ed/S01/build.py").write_text("# the builder, not part of the page")
    (toy / "lectures/ed/NOTES.md").write_text("notes")
    (toy / "viewer/index.html").write_text("<!doctype html><title>viewer</title>")
    (toy / "lectures/ed/index.json").write_text(json.dumps({"items": items or {
        "S01": {"page": "lectures/ed/S01/index.html", "label": "S01 · double", "seconds": 61.5}}}))
    cfg = (toy / "edition.yaml").read_text()
    cfg += "narrated:\n  title: Narrated\n  copy: [lectures, viewer]\n  items_file: lectures/ed/index.json\n"
    (toy / "edition.yaml").write_text(cfg)


def test_narrated_copies_the_pages_at_their_paths_and_links_items(toy):
    narrated_toy(toy)
    r = run_build(toy)
    assert r.returncode == 0, r.stdout + r.stderr
    x = page_data(toy)["narrated"]
    assert x["items"] == {"S01": {"page": "narrated/lectures/ed/S01/index.html", "label": "S01 · double", "seconds": 61.5, "base": None}}
    out = toy / "out/page/narrated"
    assert (out / "lectures/player/player.js").is_file() and (out / "viewer/index.html").is_file()   # the relative links hold
    assert (out / "lectures/ed/S01/audio/a.opus").is_file()
    assert not (out / "lectures/ed/S01/build.py").exists() and not (out / "lectures/ed/NOTES.md").exists()
    assert x["files"] == 5 and len(x["sha256"]) == 64   # player, page, voice, the items file, the viewer
    before = page_data(toy)["fingerprints"]["S01"]["fp"]
    (toy / "lectures/player/player.js").write_text("// a new player")   # a reading aid: no mark goes stale
    assert run_build(toy).returncode == 0
    assert page_data(toy)["fingerprints"]["S01"]["fp"] == before and page_data(toy)["narrated"]["sha256"] != x["sha256"]


def test_control_narrated_page_for_an_unknown_item_fails(toy):
    narrated_toy(toy, {"S99": {"page": "lectures/ed/S01/index.html"}})
    r = run_build(toy)
    assert r.returncode == 1 and "narrated page for unknown item S99" in r.stdout


def test_control_narrated_page_outside_the_copied_folders_fails(toy):
    (toy / "elsewhere").mkdir()
    (toy / "elsewhere/page.html").write_text("<!doctype html>")
    narrated_toy(toy, {"S01": {"page": "elsewhere/page.html"}})
    r = run_build(toy)
    assert r.returncode == 1 and "missing or outside the copied folders" in r.stdout


def narrated_inline(toy, inline):
    narrated_toy(toy)
    (toy / "edition.yaml").write_text((toy / "edition.yaml").read_text() + "  inline:\n" + inline)


def test_narrated_inline_names_the_player_and_its_items(toy):
    narrated_inline(toy, "    player: lectures/player/player.js\n    items: [S01]\n")
    r = run_build(toy)
    assert r.returncode == 0, r.stdout + r.stderr
    x = page_data(toy)["narrated"]
    # The address carries the copied files' hash, so a rebuild with a changed player reaches a browser that cached it.
    assert x["inline"] == {"player": "narrated/lectures/player/player.js?v=" + x["sha256"][:12], "items": ["S01"]}
    assert "NarratedPlayer" in (toy / "out/page/index.html").read_text()   # the page mounts it
    # items left out: every narrated item
    (toy / "edition.yaml").write_text((toy / "edition.yaml").read_text().replace("    items: [S01]\n", ""))
    assert run_build(toy).returncode == 0 and page_data(toy)["narrated"]["inline"]["items"] is None


def test_narrated_inline_player_version_follows_its_files(toy):
    narrated_inline(toy, "    player: lectures/player/player.js\n")
    assert run_build(toy).returncode == 0
    v1 = page_data(toy)["narrated"]["inline"]["player"]
    (toy / "lectures/player/player.js").write_text((toy / "lectures/player/player.js").read_text() + "\n// changed\n")
    assert run_build(toy).returncode == 0
    v2 = page_data(toy)["narrated"]["inline"]["player"]
    assert v1.split("?v=")[0] == v2.split("?v=")[0] and v1 != v2


def test_control_narrated_inline_player_outside_the_copied_folders_fails(toy):
    (toy / "elsewhere").mkdir()
    (toy / "elsewhere/player.js").write_text("// not copied")
    narrated_inline(toy, "    player: elsewhere/player.js\n")
    r = run_build(toy)
    assert r.returncode == 1 and "narrated.inline: player elsewhere/player.js is missing or outside the copied folders" in r.stdout


def narrated_player(toy, extra="  player:\n    at: lectures/player\n  inline: true\n"):
    narrated_toy(toy)
    (toy / "edition.yaml").write_text((toy / "edition.yaml").read_text() + extra)


def test_narrated_player_at_places_the_engines_player(toy):
    from reading_edition.build import narrated_player_files
    narrated_player(toy)
    r = run_build(toy)
    assert r.returncode == 0, r.stdout + r.stderr
    x = page_data(toy)["narrated"]
    out = toy / "out/page/narrated/lectures/player"
    for src, rel in narrated_player_files():   # the engine's files, the toy's own player.js among them replaced
        assert (out / rel).read_bytes() == src.read_bytes(), rel
    assert {"player.js", "inline.css", "player.css", "page.html", "katex/katex.min.css"} <= {rel for _, rel in narrated_player_files()}
    # `inline: true`: every item, and the address of the placed player with the copy's version
    assert x["inline"] == {"player": "narrated/lectures/player/player.js?v=" + x["sha256"][:12], "items": None}
    assert x["files"] == 4 + len(narrated_player_files())   # page, voice, items file, viewer, and the player


def test_narrated_player_at_names_the_placed_player_as_inline_player(toy):
    narrated_player(toy, "  player:\n    at: lectures/player\n  inline:\n    player: lectures/player/player.js\n    items: [S01]\n")
    r = run_build(toy)
    assert r.returncode == 0, r.stdout + r.stderr
    assert page_data(toy)["narrated"]["inline"]["items"] == ["S01"]


def test_narrated_player_at_over_links_to_the_engines_files(toy):
    # A producer keeps links to the engine's player where its pages look (`editions player DIR --link`), so the pages
    # open outside the edition too; the copy holds the engine's files, never the links.
    from reading_edition.build import narrated_player_files, place_player
    narrated_player(toy, "  player:\n    at: lectures/player\n  inline:\n    player: lectures/player/player.js\n")
    (toy / "lectures/player/player.js").unlink()
    place_player(toy / "lectures/player", link=True)
    r = run_build(toy)
    assert r.returncode == 0, r.stdout + r.stderr
    out = toy / "out/page/narrated/lectures/player"
    for src, rel in narrated_player_files():
        assert not (out / rel).is_symlink() and (out / rel).read_bytes() == src.read_bytes(), rel


def test_control_narrated_player_without_a_folder_fails(toy):
    narrated_player(toy, "  player: {}\n")
    r = run_build(toy)
    assert r.returncode == 1 and "narrated.player: `at`" in r.stdout


def test_control_narrated_player_outside_the_root_fails(toy):
    narrated_player(toy, "  player:\n    at: ../elsewhere\n")
    r = run_build(toy)
    assert r.returncode == 1 and "narrated.player: ../elsewhere is outside the edition's root" in r.stdout


def test_control_narrated_inline_with_no_player_fails(toy):
    narrated_player(toy, "  inline: true\n")
    r = run_build(toy)
    assert r.returncode == 1 and "narrated.inline: name the player" in r.stdout


def test_place_player_copies_or_links_and_refuses_other_files(tmp_path):
    from reading_edition.build import narrated_player_files, place_player
    n = len(narrated_player_files())
    assert len(place_player(tmp_path / "copy")) == n and place_player(tmp_path / "copy") == []   # once, then nothing
    assert (tmp_path / "copy/player.js").read_bytes() == narrated_player_files()[0][0].read_bytes()
    (tmp_path / "copy/player.css").write_text("/* someone else's */")
    with pytest.raises(ValueError, match="is not the engine's"):
        place_player(tmp_path / "copy")
    assert len(place_player(tmp_path / "copy", force=True)) == 1
    linked = place_player(tmp_path / "linked", link=True)
    assert len(linked) == n and all(p.is_symlink() for p in linked)
    assert (tmp_path / "linked/katex/katex.min.css").resolve() == [s for s, r in narrated_player_files() if r == "katex/katex.min.css"][0].resolve()
    assert place_player(tmp_path / "linked", link=True) == []


def test_control_narrated_inline_item_without_a_page_fails(toy):
    narrated_inline(toy, "    player: lectures/player/player.js\n    items: [S01, S02]\n")
    r = run_build(toy)
    assert r.returncode == 1 and "narrated.inline: S02 has no narrated page" in r.stdout


def test_narrated_rows_pass_through_and_the_page_can_slot_them(toy):
    # a row-by-row narration: the item's comparison rows become the narration's left column, in the order given
    narrated_toy(toy, {"S01": {"page": "lectures/ed/S01/index.html", "rows": ["Toy.double", "Toy.half"]}})
    r = run_build(toy)
    assert r.returncode == 0, r.stdout + r.stderr
    assert page_data(toy)["narrated"]["items"]["S01"]["rows"] == ["Toy.double", "Toy.half"]
    html = (toy / "out/page/index.html").read_text()
    assert '"data-decls"' in html and 'slot: "left"' in html and "left, public: !!PUB })" in html   # rows named, slotted, handed over


def test_control_narrated_rows_not_a_list_of_names_fails(toy):
    narrated_toy(toy, {"S01": {"page": "lectures/ed/S01/index.html", "rows": "Toy.double"}})
    r = run_build(toy)
    assert r.returncode == 1 and "S01: narrated rows must list the item's definition names" in r.stdout


def test_control_explore_link_to_an_unknown_item_fails(toy):
    explore_toy(toy, items="    S99:\n      - {scene: s1}\n")
    r = run_build(toy)
    assert r.returncode == 1 and "explore links for unknown item S99" in r.stdout


def test_control_explore_without_its_entry_fails(toy):
    explore_toy(toy, extra="  entry: viewer.html\n")
    r = run_build(toy)
    assert r.returncode == 1 and "explore: no viewer.html in app" in r.stdout


def test_control_explore_scene_with_a_space_fails(toy):
    explore_toy(toy, items="    S01:\n      - {scene: 'two words'}\n")
    r = run_build(toy)
    assert r.returncode == 1 and "explore scene 'two words'" in r.stdout


def test_paper_names_for_the_table_of_papers(toy):
    """The overview's table of papers names each cited source: an arXiv id by `sources.papers`, any other source text by
    `sources.cited`; a cited name needs a short name."""
    cfg = toy / "edition.yaml"
    base = cfg.read_text()
    cfg.write_text(base + "sources:\n  papers:\n    'arXiv:2102.13339v2': {key: g, cache: g.pdf, url: 'https://arxiv.org/abs/2102.13339v2', "
                   "short: 'Galashin', title: 'Critical varieties'}\n  cited:\n    'A. Book, 1963': {short: 'Book'}\n")
    r = run_build(toy)
    assert r.returncode == 0, r.stdout + r.stderr
    names = page_data(toy)["paper_names"]
    assert names == {"arXiv:2102.13339v2": {"short": "Galashin", "title": "Critical varieties"},
                     "A. Book, 1963": {"short": "Book", "title": ""}}
    cfg.write_text(base + "sources:\n  cited:\n    'A. Book, 1963': {title: 'no short name'}\n")
    r = run_build(toy)
    assert r.returncode != 0 and "needs a `short` name" in r.stdout + r.stderr


# --- the check set (edition.yaml check_set): certification on the headlines, what they use and what they rest on ------

def with_check_set(toy, **cs):
    """The toy with a check set; the headline is the theorem S02 unless given."""
    import yaml
    cfg = yaml.safe_load((toy / "edition.yaml").read_text())
    cfg["check_set"] = {"headlines": ["S02"], **cs}
    (toy / "edition.yaml").write_text(yaml.safe_dump(cfg, sort_keys=False))


def edit_statements(toy, fn):
    st_path = toy / "edition/statements.json"
    st = json.loads(st_path.read_text())
    fn(st)
    st_path.write_text(json.dumps(st, ensure_ascii=False, indent=1))


def sha_of(b):
    import hashlib
    return hashlib.sha256(b if isinstance(b, bytes) else b.encode()).hexdigest()


def write_closure(toy, closure=("double",), name="check_set/closure.json"):
    """A closure file as an edition's builder writes it from a Lean dump: S02's closure, each definition's span and
    text hash, each cited file's hash (paths relative to lean.root)."""
    lean = toy / "lean"
    def span(f, a, b):
        return "\n".join((lean / f).read_text().split("\n")[a - 1:b])
    doc = {"schema": "reading-edition/closure/v1", "made_by": "test",
           "files": {f: sha_of((lean / f).read_bytes()) for f in ("Toy/Defs.lean", "Challenge/Toy.lean")},
           "definitions": [{"name": "double", "kind": "def", "file": "Toy/Defs.lean", "line_start": 4, "line_end": 4,
                            "text_sha256": sha_of(span("Toy/Defs.lean", 4, 4))}],
           "statements": [{"item": "S02", "name": "Toy.double_even", "file": "Challenge/Toy.lean", "line_start": 7,
                           "line_end": 8, "text_sha256": sha_of(span("Challenge/Toy.lean", 7, 8)),
                           "closure": list(closure)}]}
    p = toy / name
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(doc, indent=1))
    return p, doc


def certify(toy, **kw):
    from reading_edition import receipt
    return receipt.certify(Edition(toy), "author", **kw)


def test_check_set_unknown_id_fails_the_build(toy):
    with_check_set(toy)
    r = run_build(toy)
    assert r.returncode == 0, r.stdout + r.stderr
    assert page_data(toy)["check_set"]["items"] == ["S02"]
    with_check_set(toy, headlines=["S99"])          # control: an id the edition does not have
    r = run_build(toy)
    assert r.returncode == 1 and "check_set names items that are not in the edition: ['S99']" in r.stdout
    with_check_set(toy, claimed=["UF-NOPE"])
    r = run_build(toy)
    assert r.returncode == 1 and "['UF-NOPE']" in r.stdout


@pytest.mark.parametrize("cs,message", [({"closure": "lean"}, "closure: lean needs closure_file"),
                                        ({"closure_file": "c.json"}, "closure_file is read only with closure: lean"),
                                        ({"rests_on": "some"}, "rests_on: auto (the default) or none"),
                                        ({"claimed": ["S02"]}, "S02 both a headline and claimed"),
                                        ({"headlines": []}, "name at least one item"),
                                        ({"headline": ["S02"]}, "unknown keys ['headline']"),
                                        ({"closure": "lean", "closure_file": "missing.json"}, "no file missing.json")])
def test_check_set_config_errors_fail_the_build(toy, cs, message):
    with_check_set(toy, **cs)
    r = run_build(toy)
    assert r.returncode == 1 and message in r.stdout, r.stdout + r.stderr


def test_check_set_item_unmarked_is_not_certified_but_a_reading_aid_unmarked_is(toy):
    with_check_set(toy)
    assert run_build(toy).returncode == 0
    marks = full_marks(toy)
    del marks["S01"]                                 # a reading aid, unmarked
    write_ledger(toy, marks)
    r = certify(toy)
    assert r["certified"] and not r["problems"], r["problems"]
    assert r["check_set"]["items"] == ["S02"] and r["reading_aids"]["unmarked"] == 1
    marks = full_marks(toy)
    del marks["S02"]                                 # control: the headline unmarked
    write_ledger(toy, marks)
    r = certify(toy)
    assert not r["certified"] and "1 of 1 check-set items not checked: S02" in r["problems"]
    assert r["check_set"]["missing"]["unchecked"] == ["S02"]
    marks = full_marks(toy)
    marks["S02"]["status"] = "question"              # a mark other than checked does not count
    write_ledger(toy, marks)
    assert "1 of 1 check-set items not checked: S02" in certify(toy)["problems"]


def test_question_on_a_reading_aid_stops_certification(toy):
    with_check_set(toy)
    assert run_build(toy).returncode == 0
    marks = full_marks(toy)
    marks["S01"]["log"].append({"at": "2026-10-29T11:00:00-07:00", "status": "question", "kind": "note",
                                "text": "Why is the doubling map named d here?", "fp": marks["S01"]["fp"]})
    write_ledger(toy, marks)
    r = certify(toy)
    assert not r["certified"] and r["problems"] == ["unanswered questions on: S01"]
    assert r["reading_aids"]["unanswered_questions"] == ["S01"]


def test_stale_mark_on_a_check_set_item_is_not_certified_but_on_a_reading_aid_it_is(toy):
    with_check_set(toy)
    assert run_build(toy).returncode == 0
    marks = full_marks(toy)
    marks["S01"]["fp"] = "0000000000000000"         # a reading aid, marked against an earlier version
    write_ledger(toy, marks)
    r = certify(toy)
    assert r["certified"] and r["reading_aids"]["stale"] == ["S01"] and r["stale"] == ["S01"]
    marks = full_marks(toy)
    marks["S02"]["fp"] = "0000000000000000"         # control: the headline's mark is stale
    write_ledger(toy, marks)
    r = certify(toy)
    assert not r["certified"] and r["problems"] == ["stale marks on check-set items: S02"]
    assert r["check_set"]["missing"]["stale"] == ["S02"] and r["check_set"]["checked"] == 0


def test_rests_on_auto_adds_the_items_a_headline_cites(toy):
    edit_statements(toy, lambda st: st["statements"][1]["rests_on"]["unformalized"].append("UF-INJ"))
    with_check_set(toy)
    assert run_build(toy).returncode == 0
    cs = page_data(toy)["check_set"]
    assert cs["items"] == ["S02", "UF-INJ"] and cs["rests_on"] == ["UF-INJ"] and cs["cited_by"] == {"UF-INJ": ["S02"]}
    assert cs["sentence"].startswith("To certify this release, check one statement, the one item it rests on and the one "
                                     "definition it uses")
    marks = full_marks(toy)
    del marks["UF-INJ"]
    write_ledger(toy, marks)
    assert "1 of 2 check-set items not checked: UF-INJ" in certify(toy)["problems"]
    with_check_set(toy, rests_on="none")
    assert run_build(toy).returncode == 0
    assert page_data(toy)["check_set"]["items"] == ["S02"] and certify(toy)["certified"]


def test_rests_on_see_also_is_shown_but_not_counted(toy):
    edit_statements(toy, lambda st: st["statements"][1]["rests_on"].__setitem__("see_also", ["UF-INJ"]))
    with_check_set(toy)
    assert run_build(toy).returncode == 0
    data = page_data(toy)
    cs = data["check_set"]
    assert cs["items"] == ["S02"] and cs["rests_on"] == [] and "UF-INJ" not in cs["cited_by"]
    assert next(s for s in data["statements"] if s["id"] == "S02")["rests_on"]["see_also"] == ["UF-INJ"]
    marks = full_marks(toy)
    del marks["UF-INJ"]
    write_ledger(toy, marks)
    assert certify(toy)["certified"]


def test_rests_on_an_item_of_no_edition_is_refused(toy):
    edit_statements(toy, lambda st: st["statements"][1]["rests_on"]["hypotheses"].append("H9"))
    with_check_set(toy)
    assert run_build(toy).returncode == 0           # the page builds and shows it
    assert page_data(toy)["check_set"]["elsewhere"] == [{"id": "H9", "cited_by": ["S02"]}]
    write_ledger(toy, full_marks(toy))
    r = certify(toy)
    assert not r["certified"] and r["problems"] == ["check set: H9, cited in rests_on by S02, is not an item of this edition"]


def companion_of(toy, tmp_path, name="toycomp"):
    """A second copy of the toy, edition id `name`, with one more unformalized item UF-X; built, every item marked."""
    import yaml
    d = tmp_path / name
    shutil.copytree(REPO / "examples/toy", d, ignore=shutil.ignore_patterns("out", "ledgers", "notes.json"))
    cfg = yaml.safe_load((d / "edition.yaml").read_text())
    cfg["id"] = name
    (d / "edition.yaml").write_text(yaml.safe_dump(cfg, sort_keys=False))
    uf = json.loads((d / "edition/unformalized.json").read_text())
    x = dict(uf["items"][0], id="UF-X")
    uf["items"].append(x)
    (d / "edition/unformalized.json").write_text(json.dumps(uf, ensure_ascii=False, indent=1))
    assert run_build(d).returncode == 0
    assert "UF-X" in page_data(d)["fingerprints"]
    write_ledger(d, full_marks(d))
    return d


def test_rests_on_an_item_certified_in_a_companion_counts(toy, tmp_path, monkeypatch):
    monkeypatch.setenv("READING_EDITION_PATH", str(tmp_path))
    comp = companion_of(toy, tmp_path)
    edit_statements(toy, lambda st: st["statements"][1]["rests_on"]["unformalized"].append("UF-X"))
    with_check_set(toy, companions=["toycomp"])
    assert run_build(toy).returncode == 0
    assert page_data(toy)["check_set"]["elsewhere"] == [{"id": "UF-X", "cited_by": ["S02"]}]
    write_ledger(toy, full_marks(toy))
    r = certify(toy)
    assert r["certified"], r["problems"]
    [c] = r["check_set"]["companions"]
    assert c["id"] == "UF-X" and c["edition"] == "toycomp" and c["cited_by"] == ["S02"]
    assert c["fp"] == page_data(comp)["fingerprints"]["UF-X"]["fp"] and len(c["ledger_sha256"]) == 64
    assert "UF-X" not in r["check_set"]["items"]       # not an item here, so not read twice
    # controls: each refuses
    with_check_set(toy)                                 # no companion named
    assert run_build(toy).returncode == 0
    assert certify(toy)["problems"] == ["check set: UF-X, cited in rests_on by S02, is not an item of this edition"]
    with_check_set(toy, companions=["nope"])            # a companion that does not exist
    assert run_build(toy).returncode == 0
    assert certify(toy)["problems"] == ["check set: UF-X, cited in rests_on by S02, is not an item of this edition or "
                                        "of its companions (no edition nope found)"]
    with_check_set(toy, companions=["toycomp"])
    assert run_build(toy).returncode == 0
    marks = full_marks(comp)
    del marks["UF-X"]                                   # the companion's reviewer has not checked it
    write_ledger(comp, marks)
    assert certify(toy)["problems"] == ["check set: UF-X, cited in rests_on by S02, is an item of the companion edition "
                                        "toycomp but not certified there: author has not checked it"]
    marks = full_marks(comp)
    marks["UF-X"]["fp"] = "0000000000000000"            # the companion's mark is stale
    write_ledger(comp, marks)
    assert certify(toy)["problems"] == ["check set: UF-X, cited in rests_on by S02, is an item of the companion edition "
                                        "toycomp but not certified there: author's mark on it is stale"]


def test_companions_are_validated(toy):
    with_check_set(toy, companions="tp")
    assert run_build(toy).returncode != 0
    with_check_set(toy, companions=["toy"])
    assert run_build(toy).returncode != 0
    with_check_set(toy, companions=["tp"], rests_on="none")
    assert run_build(toy).returncode != 0


def test_read_proof_is_asked_of_the_headlines_only(toy):
    assert run_build(toy).returncode == 0
    write_ledger(toy, full_marks(toy))               # "read the proof" on S02 only
    r = certify(toy, read_proof=True)                # without a check set: on every statement
    assert not r["certified"] and "1 statements without 'read the proof': S01" in r["problems"]
    with_check_set(toy)
    assert run_build(toy).returncode == 0
    write_ledger(toy, full_marks(toy))
    assert certify(toy, read_proof=True)["certified"]
    marks = full_marks(toy)
    marks["S02"]["read_proof"] = False               # control: the headline's proof not read
    write_ledger(toy, marks)
    r = certify(toy, read_proof=True)
    assert not r["certified"] and r["problems"] == ["1 headlines without 'read the proof': S02"]


def test_closure_equal_to_definitions_used_is_certified(toy):
    write_closure(toy)
    with_check_set(toy, closure="lean", closure_file="check_set/closure.json")
    r = run_build(toy)
    assert r.returncode == 0, r.stdout + r.stderr
    cs = page_data(toy)["check_set"]
    assert cs["closure"]["problems"] == [] and cs["closure"]["statements"]["S02"]["closure"] == ["double"]
    assert cs["definitions_from"] == "closure" and cs["definitions"][0]["text"] == "def double (n : Nat) : Nat := 2 * n"
    write_ledger(toy, full_marks(toy))
    r = certify(toy)
    assert r["certified"], r["problems"]
    assert r["check_set"]["closure"]["current_and_equal"] and r["check_set"]["closure"]["sha256"] == sha_of(
        (toy / "check_set/closure.json").read_bytes())
    # a statement record that names its file from the repository root (page.repo_relative_prefixes) is the same place
    edit_statements(toy, lambda st: st["statements"][1]["lean"].update(file="lean/Challenge/Toy.lean"))
    set_config(toy, page__repo_relative_prefixes=["lean/"])
    assert run_build(toy).returncode == 0
    assert page_data(toy)["check_set"]["closure"]["problems"] == []


def test_closure_definition_missing_from_definitions_used_is_refused(toy):
    write_closure(toy)
    with_check_set(toy, closure="lean", closure_file="check_set/closure.json")
    edit_statements(toy, lambda st: st["statements"][1].update(definitions_used=[]))   # control: S02's list lacks double
    r = run_build(toy)
    assert r.returncode == 0, r.stdout + r.stderr   # the page builds and shows the problem
    assert page_data(toy)["check_set"]["closure"]["statements"]["S02"]["missing"] == ["double"]
    write_ledger(toy, full_marks(toy))               # marks against the page as it is, so only the closure fails
    r = certify(toy)
    assert not r["certified"] and r["problems"] == ["closure: S02: closure definitions missing from its definitions_used: double"]


def test_closure_definition_with_no_record_is_refused(toy):
    write_closure(toy)
    with_check_set(toy, closure="lean", closure_file="check_set/closure.json")
    edit_statements(toy, lambda st: st["definitions"].pop("double"))   # control: no fingerprint can cover its text
    assert run_build(toy).returncode == 0
    write_ledger(toy, full_marks(toy))
    r = certify(toy)
    assert not r["certified"] and r["problems"] == [
        "closure: definition double: in the closure but not in the edition's definitions (statements.json), so no "
        "fingerprint covers its text"]


def test_closure_file_no_longer_matching_its_files_is_refused(toy):
    write_closure(toy)
    with_check_set(toy, closure="lean", closure_file="check_set/closure.json")
    assert run_build(toy).returncode == 0
    write_ledger(toy, full_marks(toy))
    assert certify(toy)["certified"]
    # control: the definition changes and the edition is re-pinned, but the closure is not computed again
    defs = toy / "lean/Toy/Defs.lean"
    defs.write_text(defs.read_text().replace("2 * n", "n + n"))
    new = sha_of(defs.read_bytes())
    def repin(st):
        st["pins"]["defs"]["sha256"] = new
        st["definitions"]["double"]["file_sha256"] = new
    edit_statements(toy, repin)
    assert run_build(toy).returncode == 0
    write_ledger(toy, full_marks(toy))               # re-marked against the new text: only the closure is stale
    r = certify(toy)
    assert not r["certified"] and r["pins"] == "current"
    assert all(p.startswith("closure: the closure is not current: ") for p in r["problems"]) and len(r["problems"]) == 2
    assert "Toy/Defs.lean has changed since it was computed" in r["problems"][0]
    assert "definition double (Toy/Defs.lean lines 4-4) no longer has the text" in r["problems"][1]
    # control: the closure file's own record of a file's hash is wrong
    p, doc = write_closure(toy)
    doc["files"]["Challenge/Toy.lean"] = "0" * 64
    p.write_text(json.dumps(doc))
    r = certify(toy)
    assert not r["certified"] and any("Challenge/Toy.lean has changed since it was computed" in x for x in r["problems"])


def test_closure_file_must_cover_every_check_set_statement(toy):
    p, doc = write_closure(toy)
    doc["statements"] = []
    p.write_text(json.dumps(doc))
    with_check_set(toy, closure="lean", closure_file="check_set/closure.json")
    assert run_build(toy).returncode == 0
    write_ledger(toy, full_marks(toy))
    assert certify(toy)["problems"] == ["closure: S02: the closure file has no row for it"]
    p, doc = write_closure(toy)
    doc["statements"][0].update(line_start=5, line_end=5)   # a row computed for another span than the item shows
    p.write_text(json.dumps(doc))
    r = certify(toy)
    assert any("S02: the closure was computed for Toy.double_even at Challenge/Toy.lean lines 5-5, but the item shows "
               "Challenge/Toy.lean lines 7-8" in x for x in r["problems"]), r["problems"]
    doc["statements"] = [{"item": "S02", "name": "x", "file": "Challenge/Toy.lean", "line_start": 7, "line_end": 8,
                          "text_sha256": "0" * 64, "closure": ["nothing"]}]
    p.write_text(json.dumps(doc))
    r = run_build(toy)                               # a closure naming a definition with no row is malformed
    assert r.returncode == 1 and "closure names ['nothing'] with no row under definitions" in r.stdout


def test_edition_without_a_check_set_is_certified_as_before(toy):
    from reading_edition import receipt
    assert run_build(toy).returncode == 0
    assert page_data(toy)["check_set"] is None
    marks = full_marks(toy)
    del marks["S01"]
    write_ledger(toy, marks)
    r = certify(toy)
    assert not r["certified"] and r["problems"] == ["1 of 3 items not checked: S01"] and r["check_set"] is None
    rc = receipt.receipt(Edition(toy), "author")
    assert "check_set" not in rc and not any("in_check_set" in x for x in rc["items"])
    assert rc["rule"] == "pins current; every item marked checked; no stale mark; no unanswered question"


def test_receipt_records_the_check_set_and_every_items_mark(toy):
    from reading_edition import receipt
    write_closure(toy)
    with_check_set(toy, closure="lean", closure_file="check_set/closure.json")
    assert run_build(toy).returncode == 0
    marks = full_marks(toy)
    del marks["UF-INJ"]                              # a reading aid, unmarked: still certified
    write_ledger(toy, marks)
    r = receipt.receipt(Edition(toy), "author")
    assert r["certified"] and r["rule"].startswith("on the check set (1 of 3 items)")
    assert list(r)[list(r).index("rule") + 1] == "check_set"
    cs = r["check_set"]
    assert cs["items"] == ["S02"] and cs["headlines"] == ["S02"] and cs["totals"]["checked"] == 1
    assert cs["closure_file"] == {"path": "check_set/closure.json",
                                  "sha256": sha_of((toy / "check_set/closure.json").read_bytes())}
    assert {x["id"]: x["in_check_set"] for x in r["items"]} == {"S01": False, "S02": True, "UF-INJ": False}
    assert next(x for x in r["items"] if x["id"] == "S01")["mark"]["status"] == "checked"   # marks on every item
    md = receipt.markdown(r)
    assert "| Check set | 1 items: 1 checked and current" in md and "| S01 | statement | reading aid |" in md


def test_page_shows_the_check_set_and_the_reading_aid_band(toy):
    tpl = (REPO / "reading_edition/template.html").read_text()
    for words in ("Reading aid: ", "not needed to certify this release", "reading aids only", "The check set",
                  "Its check box stays: you may still mark it, and the ledger keeps the mark."):
        assert words in tpl
    shown = " ".join(re.findall(r'"([^"]*)"', tpl[tpl.index("function csMark"):tpl.index("function viewOverview")]))
    assert "To certify" not in shown                 # the overview's line is the engine's (checkset.sentence)
    for word in ("worker", "lane", "packet", "parent", "primer", "verified"):
        assert not re.search(r"\b" + word + r"\b", shown.lower()), word
    with_check_set(toy, note="Confirmed on 2026-10-29.")
    assert run_build(toy).returncode == 0
    cs = page_data(toy)["check_set"]
    assert cs["sentence"] == ("To certify this release, check one statement and the one definition it uses (3 lines of "
                              "Lean); the other two items are reading aids.")
    assert cs["reading_aids"] == 2 and cs["lines"] == {"statements": 2, "definitions": 1, "total": 3}
    assert cs["note"] == "Confirmed on 2026-10-29."


def test_pairs_binders_form(tmp_path, capsys):
    """In the binders form a row faces a passage with marked clauses only; the form passes through to the page."""
    from reading_edition import build as B

    class Ed:
        cfg = {}
        def path(self, p): return tmp_path / p
        def get(self, *a, default=None): return default
        def out_of_scope(self, k): return False
        def whole_statements(self): return st
    st = [{"id": "S01", "lean_name": "s01", "lean": {"file": "F.lean", "line_start": 1, "line_end": 2, "text": "theorem t (h : 0 < a) : b"}, "rests_on": {"hypotheses": ["H1"]}},
          {"id": "S02", "lean_name": "s02", "lean": {"file": "F.lean", "line_start": 3, "line_end": 3, "text": "theorem u := rfl"}}]
    hypotheses = [{"id": "H1", "lean": "See.", "author_must_check": ["S01."], "published_results": [{"source": "a book", "number": "2.1", "quotation": "Q."}]}]

    def load(x):
        (tmp_path / "pairs.json").write_text(json.dumps({"items": {"H1": x}}))
        return B.load_pairs(Ed(), {"H1"}, {}, [], hypotheses)["items"]["H1"]
    row = {"label": "A", "written": "x", "published": ["2.1"], "lean": [{"statement": "S01", "marks": ["h : 0 < a"]}]}
    assert load({"form": "binders", "rows": [row]})["form"] == "binders"
    assert load({"rows": [row]})["form"] == "rows"
    # a statement with no marked binder shows all of its binders, for a row about a hypothesis it lacks
    assert load({"form": "binders", "rows": [dict(row, lean=[{"statement": "S01"}])]})["rows"][0]["lean"][0]["binders"] == "theorem t (h : 0 < a)"
    for x, word in (({"form": "binders", "rows": [dict(row, published=None, no_published="library")]}, "no passage"),
                    ({"form": "binders", "rows": [dict(row, lean=[{"statement": "S02"}])]}, "no binder list"),
                    ({"form": "columns", "rows": [row]}, "no form")):
        with pytest.raises(SystemExit):
            load(x)
        assert word in capsys.readouterr().out


def test_pairs_carry_the_items_paper_passages(tmp_path):
    """In an edition with a paper, a row reads the item's own passages by number, and none can drop out unseen."""
    from reading_edition import build as B

    class Ed:
        cfg = {}
        def path(self, p): return tmp_path / p
        def get(self, *a, default=None): return default
        def out_of_scope(self, k): return False
        def whole_statements(self): return []
    interface = [{"id": "INT1", "lean": [{"name": "e", "file": "F.lean", "line_start": 4, "line_end": 4, "text": "def e := 2"}],
                  "paper": [{"text": "Let $e=2$.", "line_start": 10, "line_end": 10}, {"text": "So $e$ is even.", "line_start": 12, "line_end": 12}],
                  "galashin": []}]

    def load(x):
        (tmp_path / "pairs.json").write_text(json.dumps({"items": {"INT1": x}}))
        return B.load_pairs(Ed(), {"INT1"}, {}, interface, [])["items"]["INT1"]
    row = {"label": "E", "written": "$e=2$", "lean": [{"name": "e"}], "paper": [1, 2]}
    got = load({"rows": [row]})
    assert got["rows"][0]["paper"] == [1, 2] and got["unplaced_paper"] == []
    got = load({"rows": [dict(row, paper=[1])], "unplaced_paper": {"2": "a remark"}})
    assert got["unplaced_paper"] == [{"n": 2, "why": "a remark"}]
    for bad in ({"rows": [dict(row, paper=[1])]},                                            # a passage dropped
                {"rows": [dict(row, paper=[1, 3])]},                                         # no third passage
                {"rows": [dict(row, paper=["1"])]},                                          # a number, not a string
                {"rows": [row], "unplaced_paper": {"2": "why"}},                             # both read and unplaced
                {"rows": [dict(row, paper=[])]}):                                            # silent about its source
        with pytest.raises(SystemExit):
            load(bad)


def test_explanation_base_must_name_another_item(tmp_path):
    from reading_edition import build as B

    class Ed:
        def path(self, p): return tmp_path / p
        def get(self, *a, default=None): return default
        def out_of_scope(self, k): return False

    def load(x):
        (tmp_path / "explanations.json").write_text(json.dumps({"items": {"S02": x}}))
        return B.load_explanations(Ed(), {"S01", "S02"})
    assert load({"says": "S01 with one more hypothesis.", "base": "S01"})["items"]["S02"]["base"] == "S01"
    for bad in ({"says": "x", "base": "S09"}, {"says": "x", "base": "S02"}, {"says": "x", "since": "S01"}):
        with pytest.raises(SystemExit):
            load(bad)


def test_anchor_in_an_input_file(toy):
    # an appendix in its own file that the paper inputs: its anchors name that file and must hold its lines
    (toy / "paper/appendix.tex").write_text("\\begin{theorem}\\label{thm:app}\nEvery $d(n)$ is even.\n\\end{theorem}\n")
    st_f = toy / "edition/statements.json"
    st = json.loads(st_f.read_text())
    st["anchors"]["A900"] = {"kind": "lines", "label": "thm:app", "tex_file": "paper/appendix.tex", "line_start": 1,
                             "line_end": 3, "text": "\\begin{theorem}\\label{thm:app}\nEvery $d(n)$ is even.\n\\end{theorem}",
                             "page": 1, "page_end": 1}
    s02 = next(s for s in st["statements"] if s["id"] == "S02")
    s02["paper_anchors"].append({"anchor": "A900", "role": "Appendix theorem", "page": 1})
    st_f.write_text(json.dumps(st))
    r = run_build(toy)
    assert r.returncode == 0, r.stdout + r.stderr
    data = page_data(toy)
    assert data["anchors"]["A900"]["input"] == "appendix.tex"
    assert "input" not in data["anchors"]["A001"]          # the paper's own file keeps its anchors as they were
    assert data["paths"]["paper_dir"].endswith("/paper")
    # the receipt names the file
    from reading_edition.receipt import _span
    assert _span(data["anchors"]["A900"])["file"] == "appendix.tex"
    # a stale span fails the build
    st["anchors"]["A900"]["text"] = "\\begin{theorem}\\label{thm:app}\nEvery $d(n)$ is odd.\n\\end{theorem}"
    st_f.write_text(json.dumps(st))
    r = run_build(toy)
    assert r.returncode != 0 and "do not hold the anchor's text" in r.stdout + r.stderr
    st["anchors"]["A900"].update(text="x", line_start=7, line_end=9)
    st_f.write_text(json.dumps(st))
    r = run_build(toy)
    assert r.returncode != 0 and "outside appendix.tex" in r.stdout + r.stderr
    st["anchors"]["A900"]["tex_file"] = "other/appendix.tex"
    st_f.write_text(json.dumps(st))
    r = run_build(toy)
    assert r.returncode != 0 and "outside the paper's directory" in r.stdout + r.stderr


def test_crop_lines_of_an_input_file():
    from reading_edition.crops import lines_of_input
    m = {"/w/out/synctex/./formal_statements.tex": {83: [(20, 1.0, 2.0)]}, "/w/out/synctex/./main.tex": {}}
    assert lines_of_input(m, "formal_statements.tex")[83] == [(20, 1.0, 2.0)]
    with pytest.raises(SystemExit):
        lines_of_input(m, "missing.tex")


def test_local_paper_inputs_share_the_paper_pdf_names_and_crops(toy):
    # A local paper's appendix in its own file (local_papers[].inputs): entries cite it by its own path and lines.
    p = toy / "papers/p"
    p.mkdir(parents=True)
    (p / "main.tex").write_text("\\documentclass{article}\n\\begin{document}\n\\input{app.tex}\n\\end{document}\n")
    (p / "app.tex").write_text("Statement one.\nIts second line.\n")
    (p / "p.pdf").write_bytes(b"%PDF-1.4 toy\n")
    cfg = toy / "edition.yaml"
    cfg.write_text(cfg.read_text() + "local_papers:\n- {source: papers/p/main.tex, pdf: papers/p/p.pdf, copy: [app.tex], "
                   "inputs: [papers/p/app.tex], short: Toy paper, title: A toy}\n")
    out = toy / "out/page"
    out.mkdir(parents=True, exist_ok=True)
    (out / "local_crops.json").write_text(json.dumps({"papers/p/app.tex": {"L1-2": {"pages": [1], "files": ["c.png"]}}}))
    r = run_build(toy)
    assert r.returncode == 0, r.stdout + r.stderr
    d = page_data(toy)
    lp = d["local_papers"]
    assert lp["papers"]["papers/p/app.tex"]["pdf"] == lp["papers"]["papers/p/main.tex"]["pdf"] == "papers/p.pdf"
    assert lp["crops"]["papers/p/app.tex\x01L1-2"] == {"pages": [1], "files": ["c.png"]}
    assert d["paper_names"]["papers/p/app.tex"] == {"short": "Toy paper", "title": "A toy"}


def test_local_paper_input_must_be_copied_into_the_rebuild(toy):
    from reading_edition.crops import local_input_rel
    ed = Edition(toy)
    lp = {"source": "papers/p/main.tex", "pdf": "papers/p/p.pdf", "copy": ["app.tex"]}
    assert local_input_rel(ed, lp, "papers/p/app.tex") == "app.tex"
    with pytest.raises(SystemExit):
        local_input_rel(ed, {**lp, "copy": []}, "papers/p/app.tex")
