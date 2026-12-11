import json
from pathlib import Path
import re
import shutil
import sys
import threading
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer

import pytest
import yaml

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))
from reading_edition import serve
from reading_edition.build import build
from reading_edition.config import Edition
from reading_edition.export import ExportError, export


@pytest.fixture
def narrated(tmp_path):
    target = tmp_path / "narrated"
    shutil.copytree(REPO / "examples/narrated", target, ignore=shutil.ignore_patterns("out", "ledgers", "__pycache__"))
    return target


def data(path):
    return json.loads(re.search(r'id="edition-data">(.*?)</script>', path.read_text(), re.S)[1])


def test_a_sitting_with_no_narrated_item_carries_the_editions_line(narrated):
    """`narrated.none` (2026-12-02): the line a sitting with no narrated item shows; left out, the data carry nothing."""
    ed = Edition(narrated)
    build(ed)
    assert data(ed.page)["narrated"]["none"] == ""
    cfg = narrated / "edition.yaml"
    settings = yaml.safe_load(cfg.read_text())
    settings["narrated"]["none"] = "Not narrated yet."
    cfg.write_text(yaml.safe_dump(settings))
    ed = Edition(narrated)
    build(ed)
    assert data(ed.page)["narrated"]["none"] == "Not narrated yet."
    assert "D.narrated.none ?" in ed.page.read_text()   # the sitting view's use of it


@pytest.mark.parametrize("inline", [True, False])
def test_synthetic_narration_builds_inline_and_in_panel(narrated, inline):
    cfg = narrated / "edition.yaml"
    settings = yaml.safe_load(cfg.read_text())
    if not inline:
        settings["narrated"].pop("inline")
    cfg.write_text(yaml.safe_dump(settings))
    ed = Edition(narrated)
    build(ed)
    d = data(ed.page)
    assert d["narrated"]["items"]["INT1"]["rows"] == ["Toy.twice", "Toy.thrice"]
    assert bool(d["narrated"]["inline"]) == inline
    assert len(d["pairs"]["items"]["INT1"]["rows"]) == 2
    for item in d["narrated"]["items"].values():
        assert (ed.output / item["page"]).is_file()
    from reading_edition.build import PLAYER
    assert (ed.output / "narrated/narration/player/player.js").read_bytes() == (PLAYER / "player.js").read_bytes()


def test_synthetic_public_export_still_omits_narration(narrated, tmp_path):
    out = tmp_path / "public"
    result = export(Edition(narrated), out, reviewer="preview", public=narrated / "public.yaml")
    assert result["mode"] == "preview" and result["gate_hits"] == 0
    assert data(out / "index.html")["narrated"] is None
    assert not (out / "narrated").exists()


def public_tree(narrated, tmp_path):
    """The example's narration as a producer's public folder: its pages, its figure and the engine's player."""
    from reading_edition.build import place_player
    root = tmp_path / "public_narration"
    for name in ("S01", "INT1", "figure"):
        shutil.copytree(narrated / "narration" / name, root / name)
    place_player(root / "player")
    items = json.loads((narrated / "narration/items.json").read_text())["items"]
    for x in items.values():
        x["page"] = x["page"].removeprefix("narration/")
    (root / "items.json").write_text(json.dumps({"items": items}, indent=1))
    return root


def with_public_narrations(narrated, root, **spec):
    cfg = narrated / "edition.yaml"
    settings = yaml.safe_load(cfg.read_text())
    settings.setdefault("export", {})["narrated"] = {"root": str(root), "reason": "the example's narrations in public",
                                                    "inline": {"player": "player/player.js"}, **spec}
    cfg.write_text(yaml.safe_dump(settings))
    return Edition(narrated)


def test_synthetic_public_export_carries_the_narrations_it_names(narrated, tmp_path):
    root = public_tree(narrated, tmp_path)
    out = tmp_path / "public"
    result = export(with_public_narrations(narrated, root), out, reviewer="preview", public=narrated / "public.yaml")
    assert result["gate_hits"] == 0
    from reading_edition.build import narrated_player_files
    tree = sorted(f.relative_to(root).as_posix() for f in root.rglob("*") if f.is_file())
    assert {k: result["narrated"][k] for k in ("items", "files", "inline")} == {"items": 2, "files": len(tree), "inline": True}
    assert len(tree) == 6 + len(narrated_player_files())   # two pages and their data, the figure, the index, the player
    d = data(out / "index.html")["narrated"]
    assert d["public"] is True
    assert {k: v["page"] for k, v in d["items"].items()} == {"S01": "narrated/S01/index.html", "INT1": "narrated/INT1/index.html"}
    assert d["items"]["INT1"]["rows"] == ["Toy.twice", "Toy.thrice"]
    assert re.fullmatch(r"narrated/player/player\.js\?v=[a-z2-7]{12}", d["inline"]["player"]) and d["inline"]["items"] == ["INT1"]
    copied = sorted(f.relative_to(out / "narrated").as_posix() for f in (out / "narrated").rglob("*") if f.is_file())
    assert copied == tree
    assert (out / "narrated/player/player.js").read_bytes() == (root / "player/player.js").read_bytes()


def _items(root, items):
    (root / "items.json").write_text(json.dumps({"items": items}))


@pytest.mark.parametrize("change, why", [
    (lambda root, spec: spec.update(reason=""), "`root` and `reason` are required"),
    (lambda root, spec: spec.update(root=str(root / "nowhere")), "no folder"),
    (lambda root, spec: spec.update(inline={}), "must name the public player"),
    (lambda root, spec: spec.update(inline={"player": "../player.js"}), "missing or outside the folder"),
    (lambda root, spec: _items(root, {"S01": {"page": "S01/index.html"}}), "without a public page: INT1"),
    (lambda root, spec: _items(root, {"S01": {"page": "../S01.html"}, "INT1": {"page": "INT1/index.html"}}), "outside the folder"),
    (lambda root, spec: _items(root, {"S01": {"page": "S01/index.html"}, "INT1": {"page": "INT1/index.html"},
                                      "S99": {"page": "S01/index.html"}}), "unknown item S99"),
    (lambda root, spec: (root / "S01/index.html").write_text((root / "S01/index.html").read_text() + '<a href="vscode://file/x">edit</a>'),
     "text gate"),
])
def test_control_public_narrations_that_break_a_rule_stop_the_export(narrated, tmp_path, change, why):
    root = public_tree(narrated, tmp_path)
    shutil.copyfile(root / "S01/index.html", tmp_path / "S01.html")
    spec = {"root": str(root), "reason": "the example's narrations in public", "inline": {"player": "player/player.js"}}
    change(root, spec)
    out = tmp_path / "public"
    with pytest.raises(ExportError) as e:
        export(with_public_narrations(narrated, spec.pop("root"), **spec), out, reviewer="preview",
               public=narrated / "public.yaml")
    assert why in str(e.value)
    assert not out.exists()


def strict_settings(narrated, tmp_path):
    """The example's settings with a word the gate refuses, exempted in the page's own code."""
    s = yaml.safe_load((narrated / "public.yaml").read_text())
    s["text_gate"] = {"internal": [r"\bpacket\b"], "code_exempt": [r"\bpacket\b"]}
    f = tmp_path / "strict.public.yaml"
    f.write_text(yaml.safe_dump(s))
    return f


@pytest.mark.parametrize("where, code, refused", [
    ("player/player.js", ["player/*.js"], False),   # a property name in the producer's script, listed as code: exempt
    ("player/player.js", None, True),               # the same script, not listed: gated as text
    ("S01/index.html", ["player/*.js"], True),      # the word in a page's text, the script listed: still refused
])
def test_the_producers_scripts_listed_as_code_take_the_code_exemptions_and_nothing_else_does(narrated, tmp_path, where,
                                                                                             code, refused):
    root = public_tree(narrated, tmp_path)
    word = "\n// window.packet, a property name\n" if where.endswith(".js") else "<p>a packet of work</p>"
    (root / where).write_text((root / where).read_text() + word)
    out = tmp_path / "public"
    run = lambda: export(with_public_narrations(narrated, root, **({"code": code} if code else {})), out,
                         reviewer="preview", public=strict_settings(narrated, tmp_path))
    if refused:
        with pytest.raises(ExportError, match="text gate"):
            run()
    else:
        assert run()["narrated"]["code"] == 1


def test_control_a_code_glob_that_matches_nothing_stops_the_export(narrated, tmp_path):
    root = public_tree(narrated, tmp_path)
    with pytest.raises(ExportError, match="matches no file"):
        export(with_public_narrations(narrated, root, code=["lib/*.js"]), tmp_path / "public", reviewer="preview",
               public=narrated / "public.yaml")


def test_synthetic_public_page_plays_with_go_on_and_no_check_hold(narrated, tmp_path):
    pytest.importorskip("playwright")
    from tools.check_narrated import check_public
    out = tmp_path / "public"
    export(with_public_narrations(narrated, public_tree(narrated, tmp_path)), out, reviewer="preview",
           public=narrated / "public.yaml")
    server = ThreadingHTTPServer(("127.0.0.1", 0), partial(SimpleHTTPRequestHandler, directory=str(out)))
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        assert len(check_public(f"http://127.0.0.1:{server.server_port}/index.html")) == 3
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)


def test_contrast_a_public_page_that_offers_a_check_hold_fails_the_browser_check(narrated, tmp_path, monkeypatch):
    pytest.importorskip("playwright")
    from reading_edition import build as buildmod
    from tools.check_narrated import check_public
    tpl = buildmod.TEMPLATE.read_text()
    undone = tpl.replace('PUB ? null : h("label", { class: "inline", title: left ?', 'h("label", { class: "inline", title: left ?')
    assert undone != tpl
    (tmp_path / "template.html").write_text(undone)
    monkeypatch.setattr(buildmod, "TEMPLATE", tmp_path / "template.html")
    out = tmp_path / "public"
    export(with_public_narrations(narrated, public_tree(narrated, tmp_path)), out, reviewer="preview",
           public=narrated / "public.yaml")
    server = ThreadingHTTPServer(("127.0.0.1", 0), partial(SimpleHTTPRequestHandler, directory=str(out)))
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        with pytest.raises(AssertionError, match="expected to have count '0'"):
            check_public(f"http://127.0.0.1:{server.server_port}/index.html")
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)


def test_synthetic_browser_row_checks_and_panel_protocol(narrated):
    pytest.importorskip("playwright")
    from tools.check_narrated import check
    ed = Edition(narrated)
    build(ed)
    ledgers = serve.Ledgers(ed, "example", serve.Page(ed))
    server = ThreadingHTTPServer(("127.0.0.1", 0), serve.make_handler(ed, ledgers, {}))
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        assert len(check(f"http://127.0.0.1:{server.server_port}/")) == 4
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)


def test_public_narrations_at_an_address_are_named_there_and_copied_nowhere(narrated, tmp_path):
    # `at`: the producer serves the folder itself (another repository on the same site); the page names it there.
    root = public_tree(narrated, tmp_path)
    copied = export(with_public_narrations(narrated, root), tmp_path / "copied", reviewer="preview",
                    public=narrated / "public.yaml")
    out = tmp_path / "public"
    result = export(with_public_narrations(narrated, root, at="/narrations/example/"), out, reviewer="preview",
                    public=narrated / "public.yaml")
    assert result["gate_hits"] == 0 and result["narrated"]["at"] == "/narrations/example/"
    assert result["narrated"]["files"] == copied["narrated"]["files"]
    d = data(out / "index.html")["narrated"]
    assert {k: v["page"] for k, v in d["items"].items()} == {"S01": "/narrations/example/S01/index.html",
                                                             "INT1": "/narrations/example/INT1/index.html"}
    v = data(tmp_path / "copied/index.html")["narrated"]["inline"]["player"].split("?v=")[1]
    assert d["inline"]["player"] == "/narrations/example/player/player.js?v=" + v and d["at"] == "/narrations/example/"
    assert not (out / "narrated").exists()


@pytest.mark.parametrize("at", ["narrations/example/", "/narrations/example", "http://example.org/n/", "//example.org/n/",
                                "/n/?v=1/", ""])
def test_control_public_narrations_at_an_address_that_is_not_one_stops_the_export(narrated, tmp_path, at):
    root = public_tree(narrated, tmp_path)
    with pytest.raises(ExportError, match="`at` is the address the folder is served from"):
        export(with_public_narrations(narrated, root, at=at), tmp_path / "public", reviewer="preview",
               public=narrated / "public.yaml")


def test_control_public_narrations_at_an_address_are_still_gated(narrated, tmp_path):
    root = public_tree(narrated, tmp_path)
    (root / "S01/index.html").write_text((root / "S01/index.html").read_text() + '<a href="vscode://file/x">edit</a>')
    out = tmp_path / "public"
    with pytest.raises(ExportError, match="text gate"):
        export(with_public_narrations(narrated, root, at="/narrations/example/"), out, reviewer="preview",
               public=narrated / "public.yaml")
    assert not out.exists()


def test_synthetic_public_page_plays_its_narrations_from_their_address(narrated, tmp_path):
    pytest.importorskip("playwright")
    from tools.check_narrated import check_public
    root = public_tree(narrated, tmp_path)
    site = tmp_path / "site"
    export(with_public_narrations(narrated, root, at="/narrations/example/"), site, reviewer="preview",
           public=narrated / "public.yaml")
    shutil.copytree(root, site / "narrations/example")   # the producer's own repository, served beside the site
    server = ThreadingHTTPServer(("127.0.0.1", 0), partial(SimpleHTTPRequestHandler, directory=str(site)))
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        assert len(check_public(f"http://127.0.0.1:{server.server_port}/index.html")) == 3
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)


def test_synthetic_figure_answers_every_beat_drive_light_and_expect(narrated):
    pytest.importorskip("playwright")
    from tools.check_drives import check
    ed = Edition(narrated)
    build(ed)
    res = check(ed.output / "narrated", report=lambda line: None)
    assert res["bad"] == 0, res
    assert res["summary"] == {"pages": 2, "beats": 9, "lights": 8, "lit": 8, "expects": 5, "misses": 0}


def test_control_drives_check_misses_every_light_no_figure_has(narrated):
    pytest.importorskip("playwright")
    from tools.check_drives import check
    ed = Edition(narrated)
    build(ed)
    res = check(ed.output / "narrated", control=True, report=lambda line: None)
    assert res["summary"]["lights"] == 8 and res["summary"]["lit"] == 0
    assert all(len(r["misses"]) == r["lights"] for r in res["pages"])


def test_control_drives_check_misses_an_expect_the_numbers_do_not_meet(narrated):
    pytest.importorskip("playwright")
    from tools.check_drives import check
    d = narrated / "narration/S01/data.js"
    text = d.read_text()
    wrong = text.replace('"total": 6', '"total": 7', 1)
    assert wrong != text
    d.write_text(wrong)
    ed = Edition(narrated)
    build(ed)
    res = check(ed.output / "narrated", ["narration/S01/index.html"], report=lambda line: None)
    misses = res["pages"][0]["misses"]
    assert res["bad"] == 1 and len(misses) == 1 and "total should be 7, is 6" in misses[0]["why"], misses


def expected_steps(data):
    """Each beat's steps, from the page's data alone: the track's sets since its start or its last set.initial (empty
    sets left out), and each earlier sweep's end."""
    out = []
    for t in data["tracks"]:
        steps = []
        for b in t["beats"]:
            d = b.get("drive") or {}
            own = {k: v for k, v in (d.get("set") or {}).items() if k != "initial"}
            if (d.get("set") or {}).get("initial"):
                steps = []
            if own:
                steps = steps + [own]
            out.append((t["id"], steps))
            if d.get("sweep"):
                steps = steps + [{d["sweep"]["key"]: d["sweep"]["to"]}]
    return out


def page_data(path):
    text = path.read_text()
    return json.loads(text[text.index("{"):text.rindex("}") + 1])


def test_synthetic_beats_carry_their_tracks_steps(narrated):
    pytest.importorskip("playwright")
    from playwright.sync_api import sync_playwright
    from reading_edition.snapshot import ARGS, find_browser
    ed = Edition(narrated)
    build(ed)
    folder = ed.output / "narrated"
    server = ThreadingHTTPServer(("127.0.0.1", 0), partial(SimpleHTTPRequestHandler, directory=str(folder)))
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        with sync_playwright() as pw:
            b = pw.chromium.launch(executable_path=find_browser(), args=ARGS)
            for item in ("S01", "INT1"):
                p = b.new_page()
                p.goto(f"http://127.0.0.1:{server.server_port}/narration/{item}/index.html")
                p.wait_for_function("window.PILOT_PLAYER && document.getElementById('caption').textContent.length > 0")
                got = p.evaluate("PILOT_PLAYER.all.map(q => [q.t.id, q.steps])")
                want = expected_steps(page_data(narrated / f"narration/{item}/data.js"))
                assert [tuple(x) for x in got] == want, (item, got, want)
                p.close()
            b.close()
    finally:
        server.shutdown()
        server.server_close()
    # the example has a sweep that is not the last step of what came before: S01 math's third beat
    assert expected_steps(page_data(narrated / "narration/S01/data.js"))[2] == ("math", [{"each": 3}, {"each": 1}])


def coupled(narrated):
    """The example figure with a rule like a path's: setting groups sets each to groups + 1. INT1's beats that set
    groups to 3 therefore show 3 groups of 4, and the beat that states its total states 12."""
    f = narrated / "narration/figure/index.html"
    text = f.read_text()
    ruled = text.replace("function rule(next,key){}", "function rule(next,key){if(key==='groups')next.each=Math.min(5,next.groups+1);}", 1)
    assert ruled != text
    f.write_text(ruled)
    d = narrated / "narration/INT1/data.js"
    text = d.read_text()
    restated = text.replace('"total": 9', '"total": 12', 1)
    assert restated != text
    d.write_text(restated)


def test_synthetic_a_figure_whose_rule_moves_a_slider_shows_the_state_its_track_reached(narrated):
    pytest.importorskip("playwright")
    from tools.check_drives import check
    coupled(narrated)
    ed = Edition(narrated)
    build(ed)
    res = check(ed.output / "narrated", ["narration/INT1/index.html"], report=lambda line: None)
    assert res["bad"] == 0, res


def test_control_without_steps_a_figure_whose_rule_moves_a_slider_refuses_the_flat_state(narrated, tmp_path, monkeypatch):
    pytest.importorskip("playwright")
    from reading_edition import build as buildmod
    from tools.check_drives import check
    coupled(narrated)
    player = tmp_path / "player"
    shutil.copytree(buildmod.PLAYER, player)
    js = (player / "player.js").read_text()
    flat = js.replace("steps:ONE?undefined:q.steps,", "", 1)
    assert flat != js
    (player / "player.js").write_text(flat)
    monkeypatch.setattr(buildmod, "PLAYER", player)
    ed = Edition(narrated)
    build(ed)
    res = check(ed.output / "narrated", ["narration/INT1/index.html"], report=lambda line: None)
    whys = [m["why"] for m in res["pages"][0]["misses"]]
    assert res["bad"] == 1 and len(whys) == 2 and all("These values conflict" in w for w in whys), whys


def test_control_a_player_that_does_not_hold_fails_the_row_check(narrated, tmp_path, monkeypatch):
    pytest.importorskip("playwright")
    from reading_edition import build as buildmod
    from tools.check_narrated import check
    player = tmp_path / "player"
    shutil.copytree(buildmod.PLAYER, player)
    js = (player / "player.js").read_text()
    undone = js.replace("H=O.left&&O.left.held", "H=null", 1)
    assert undone != js
    (player / "player.js").write_text(undone)
    monkeypatch.setattr(buildmod, "PLAYER", player)
    ed = Edition(narrated)
    build(ed)
    ledgers = serve.Ledgers(ed, "example", serve.Page(ed))
    server = ThreadingHTTPServer(("127.0.0.1", 0), serve.make_handler(ed, ledgers, {}))
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        with pytest.raises(AssertionError, match="Waiting for your check of this row"):
            check(f"http://127.0.0.1:{server.server_port}/")
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)
