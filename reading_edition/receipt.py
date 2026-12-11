"""A reading edition's receipt: what one reader checked, against which text, for a release.

A release of a paper ships its edition's receipt. It records, for every item, the reader's mark (status, "read the
proof", basis, time), the fingerprint of the text the mark was given against and whether that is still the item's text,
together with the pinned paper and Lean files, the reader's handle and display name, the time it was made and the
SHA-256 of the reader's ledger. It carries no notes, questions, answers or log text: the ledger keeps those, and the hash
ties the receipt to it.

Certification (`certify`) is the release rule: the pins are current (the page shows the repository's text), every item
carries the reader's mark "checked", no mark is stale (given against an earlier version of its item), and no question
of the reader is unanswered; `read_proof=True` also asks for "read the proof" on every statement.

An edition that declares a check set (edition.yaml `check_set`; module checkset) is certified on it instead: the pins
are current; every check-set item is marked "checked" and none of those marks is stale; no question is unanswered on
any item, reading aids included; with `closure: lean`, the closure file is current and each check-set statement's
`definitions_used` is its closure; `read_proof=True` asks for "read the proof" on the headlines only. The receipt then
records `check_set` (the item ids and the closure file's SHA-256), still records the mark on every item, and says of
each item whether it is in the check set.

A receipt ships publicly, so every path in it is written as the release names it. `receipt.paths` in edition.yaml (or
the caller's map) sends a prefix to its public prefix, longest first; without one, `page.pin_strip_prefix` is stripped.
A string that still looks internal (an absolute or home path, or a pattern in `receipt.internal` or the caller's list)
anywhere in the receipt stops `write`, unless the receipt is a draft.

For a release, `lean_pins` holds every Lean file an item cites (the edition's own pins, plus any other file an item's
Lean text comes from). `release_tag` checks each of them against a git tag, blob for blob: a file that differs is a
problem, since the release would then ship a text the reader did not check. `released` records the files the release
actually ships (the paper as posted, for example, with its DOI filled in), each with its SHA-256; the released LaTeX
source also carries its line diff from the checked source, so anyone can see the release changed nothing else.

A mark's `status` is "checked" or "question" today. The schema leaves room for other values (an external reviewer's
"rejected" or "unsure"); certification counts only "checked".
"""
import datetime
import difflib
import hashlib
import json
import re
import subprocess
from pathlib import Path

from . import __version__

SCHEMA = "reading-edition/receipt/v1"
# the fields of a ledger mark a receipt may carry; anything else (note, log, fp_parts) stays in the ledger
MARK_FIELDS = ("status", "read_proof", "basis", "at", "fp")
# strings that never belong in a public receipt, whatever the edition: absolute and home paths
ALWAYS_INTERNAL = [r"(^|[\s(\"'])/(home|Users|root|tmp|var|private)/", r"(^|[\s(\"'])~/", r"<user-root>"]


class ReceiptError(Exception):
    pass


def path_map(ed, paths=None):
    """{prefix: public prefix}, longest prefix first: the caller's map, else edition.yaml `receipt.paths`, else
    `page.pin_strip_prefix` stripped."""
    if paths is None:
        paths = ed.get("receipt", "paths", default=None)
    if paths is None:
        strip = ed.get("page", "pin_strip_prefix", default=None)
        paths = {strip: ""} if strip else {}
    return dict(sorted(paths.items(), key=lambda kv: -len(kv[0])))


def public(path, pmap):
    """A path as the release names it."""
    if not isinstance(path, str):
        return path
    for pre, pub in pmap.items():
        if path.startswith(pre):
            return pub + path[len(pre):]
    return path


def internal_patterns(ed, extra=()):
    """The edition's own patterns for internal text (`receipt.internal`, regular expressions) plus the caller's."""
    return list(ed.get("receipt", "internal", default=[]) or []) + list(extra)


def internal_strings(r, patterns=()):
    """Every (where, pattern) in the receipt whose text looks internal: keys and values, walked recursively."""
    pats = [re.compile(p) for p in ALWAYS_INTERNAL + list(patterns)]
    hits = []

    def walk(o, where):
        if isinstance(o, dict):
            for k, v in o.items():
                walk(k, where + "/" + str(k) + "(key)")
                walk(v, where + "/" + str(k))
        elif isinstance(o, list):
            for i, v in enumerate(o):
                walk(v, f"{where}/{i}")
        elif isinstance(o, str):
            for p in pats:
                if p.search(o):
                    hits.append((where, p.pattern, o[:120]))
    walk(r, "")
    return hits


def _cli():
    from . import cli   # cli imports serve, which is heavy; load it only when a receipt is made
    return cli


def certify(ed, reviewer="author", read_proof=False):
    """The release rule, as a dict: items, checked, read_proof, pins, stale, unanswered_questions, ledger_sha256,
    certified and problems (the fields a release gate built on this reads), and check_set (None when the edition
    declares no check set, which is then certified on every item)."""
    from . import checkset
    try:
        declared = checkset.config(ed) is not None
    except checkset.CheckSetError:
        declared = True   # a malformed check_set is reported, and refused, by the check-set rule
    if declared:
        return _certify_check_set(ed, reviewer, read_proof)
    cli = _cli()
    recs = cli.records(ed)
    marks = cli.ledgers(ed).get(reviewer, {})
    pins = cli.pins(ed)
    stale = sorted(item for (rev, item) in cli.stale_marks(ed) if rev == reviewer)
    questions = sorted({r["item"] for r in cli.classify(ed) if r["reviewer"] == reviewer and r["kind"] == "question"})
    unchecked = sorted(i for i in recs if (marks.get(i) or {}).get("status") != "checked")
    # "read the proof" is asked of every statement, and of every proof claim that has a proof (a conjecture has none)
    statements = {s["id"] for s in ed.statements()["statements"]} | {x["id"] for x in ed.items_of("claims")
                                                                      if x.get("proofs")}
    unread = sorted(i for i in statements if not (marks.get(i) or {}).get("read_proof")) if read_proof else []
    ledger = ed.reviewers().get(reviewer)
    ledger_sha = hashlib.sha256(Path(ledger).read_bytes()).hexdigest() if ledger and Path(ledger).exists() else None
    problems = []
    if pins != "current":
        problems.append(f"pins {pins}")
    if unchecked:
        problems.append(f"{len(unchecked)} of {len(recs)} items not checked: {', '.join(unchecked[:12])}"
                        + (" ..." if len(unchecked) > 12 else ""))
    if stale:
        problems.append(f"stale marks: {', '.join(stale)}")
    if questions:
        problems.append(f"unanswered questions on: {', '.join(questions)}")
    if unread:
        problems.append(f"{len(unread)} statements without 'read the proof': {', '.join(unread[:12])}"
                        + (" ..." if len(unread) > 12 else ""))
    return {"edition": ed.id, "reviewer": reviewer, "items": len(recs), "checked": len(recs) - len(unchecked),
            "read_proof": sum(1 for m in marks.values() if m.get("read_proof")), "pins": pins, "stale": stale,
            "unanswered_questions": questions, "ledger_sha256": ledger_sha, "certified": not problems,
            "problems": problems, "check_set": None}


def _ids(xs, cap=12):
    return ", ".join(xs[:cap]) + (" ..." if len(xs) > cap else "")


def _companion_items(cli, cs, reviewer):
    """The check set's cited items that are not items of this edition: each counts when it is an item of a companion
    edition (check_set.companions, in order) and certified there for the same reviewer, that is checked, the mark
    current, the companion's pins current and no question of the reviewer open on it. Returns ([{id, edition, cited_by,
    fp, ledger_sha256}], problems)."""
    out, problems = [], []
    names = (cs or {}).get("companions") or []
    eds = {}
    for e in (cs or {}).get("elsewhere") or []:
        i, by = e["id"], ", ".join(e["cited_by"])
        found = None
        for name in names:
            if name not in eds:
                eds[name] = next((x for x in cli.editions() if x.id == name), None)
            ced = eds[name]
            if ced is not None and i in cli.records(ced):
                found = (name, ced)
                break
        if found is None:
            missing = [n for n in names if eds.get(n) is None]
            where = "this edition" + (" or of its companions" if names else "")
            problems.append(f"check set: {i}, cited in rests_on by {by}, is not an item of {where}"
                            + (f" (no edition {', '.join(missing)} found)" if missing else ""))
            continue
        name, ced = found
        mark = cli.ledgers(ced).get(reviewer, {}).get(i) or {}
        why = []
        if cli.pins(ced) != "current":
            why.append(f"its pins are {cli.pins(ced)}")
        if mark.get("status") != "checked":
            why.append(f"{reviewer} has not checked it")
        elif (reviewer, i) in set(cli.stale_marks(ced)):
            why.append(f"{reviewer}'s mark on it is stale")
        if any(r["item"] == i and r["reviewer"] == reviewer and r["kind"] == "question" for r in cli.classify(ced)):
            why.append("a question on it is open")
        if why:
            problems.append(f"check set: {i}, cited in rests_on by {by}, is an item of the companion edition {name} "
                            f"but not certified there: {'; '.join(why)}")
            continue
        ledger = ced.reviewers().get(reviewer)
        out.append({"id": i, "edition": name, "cited_by": e["cited_by"], "fp": mark.get("fp"),
                    "ledger_sha256": hashlib.sha256(Path(ledger).read_bytes()).hexdigest()})
    return out, problems


def _certify_check_set(ed, reviewer, read_proof):
    """Certification on the edition's check set (module docstring). The check set is recomputed from edition.yaml and
    the built page's records, and the closure file is read again, so a changed file is seen without a rebuild."""
    from . import checkset
    cli = _cli()
    recs = cli.records(ed)
    marks = cli.ledgers(ed).get(reviewer, {})
    pins = cli.pins(ed)
    stale_all = sorted(item for (rev, item) in cli.stale_marks(ed) if rev == reviewer)
    questions = sorted({r["item"] for r in cli.classify(ed) if r["reviewer"] == reviewer and r["kind"] == "question"})
    ledger = ed.reviewers().get(reviewer)
    ledger_sha = hashlib.sha256(Path(ledger).read_bytes()).hexdigest() if ledger and Path(ledger).exists() else None
    status = lambda i: (marks.get(i) or {}).get("status")   # noqa: E731
    data = cli.page_data(ed)
    problems, cs, error = [], None, None
    if pins != "current":
        problems.append(f"pins {pins}")
    if data is None:
        error = "the edition has no built page; rebuild it"
    else:
        try:
            cs = checkset.page_block(ed, data)
        except checkset.CheckSetError as e:
            error = str(e)
    if error:
        problems.append("check set: " + error)
    members = set(cs["items"]) if cs else set()
    scope = cs["items"] if cs else []
    unchecked = [i for i in scope if status(i) != "checked"]
    stale = [i for i in stale_all if i in members]
    unread = [i for i in cs["headlines"] if not (marks.get(i) or {}).get("read_proof")] if cs and read_proof else []
    if cs and (data.get("check_set") or {}).get("items") != scope:
        problems.append("the page shows another check set than edition.yaml declares; rebuild the edition")
    if unchecked:
        problems.append(f"{len(unchecked)} of {len(scope)} check-set items not checked: {_ids(unchecked)}")
    if stale:
        problems.append(f"stale marks on check-set items: {', '.join(stale)}")
    if questions:
        problems.append(f"unanswered questions on: {', '.join(questions)}")
    companion_items, companion_problems = _companion_items(cli, cs, reviewer)
    problems += companion_problems
    closure = (cs or {}).get("closure")
    if closure:
        problems += ["closure: " + x for x in closure["problems"]]
    if unread:
        problems.append(f"{len(unread)} headlines without 'read the proof': {_ids(unread)}")
    aids = [i for i in recs if i not in members]
    stale_set = set(stale_all)
    return {"edition": ed.id, "reviewer": reviewer, "items": len(recs),
            "checked": sum(1 for i in recs if status(i) == "checked"),
            "read_proof": sum(1 for m in marks.values() if m.get("read_proof")), "pins": pins, "stale": stale_all,
            "unanswered_questions": questions, "ledger_sha256": ledger_sha, "certified": not problems,
            "problems": problems,
            "check_set": {
                "error": error, "items": scope,
                **{k: (cs or {}).get(k) or [] for k in ("headlines", "claimed", "shown", "rests_on", "statements")},
                "elsewhere": [e["id"] for e in (cs or {}).get("elsewhere") or []],
                "companions": companion_items,
                "definitions": len((cs or {}).get("definitions") or []),
                "lines": (cs or {}).get("lines"),
                "closure": None if not closure else {"file": closure["file"], "sha256": closure["sha256"],
                                                     "current_and_equal": not closure["problems"],
                                                     "problems": closure["problems"]},
                "checked": len(scope) - len(unchecked) - len([i for i in stale if status(i) == "checked"]),
                "missing": {"unchecked": unchecked, "stale": stale, "unread": unread}},
            "reading_aids": {"items": len(aids),
                             "checked": sum(1 for i in aids if status(i) == "checked" and i not in stale_set),
                             "question": sum(1 for i in aids if status(i) == "question"),
                             "stale": sorted(i for i in aids if i in stale_set),
                             "unmarked": sum(1 for i in aids if status(i) in (None, "open")),
                             "unanswered_questions": [i for i in questions if i not in members]}}


def _span(x):
    """A paper locator: lines and pages of one anchor or passage."""
    out = {}
    for k in ("anchor", "label"):
        if x.get(k):
            out[k] = x[k]
    if x.get("input"):
        out["file"] = x["input"]
    if x.get("line_start") is not None:
        out["lines"] = [x["line_start"], x.get("line_end", x["line_start"])]
    if x.get("page") is not None:
        out["pages"] = [x["page"], x.get("page_end") or x["page"]]
    elif x.get("pages"):
        out["pages"] = x["pages"]
    return out


def _repo_rel(ed, f):
    """A Lean file named from the repository root: data files name some from the root and some from the Lean project
    (`lean.root`); a receipt names them all one way, so one path map covers them."""
    if ed is None or not f or f.startswith(("<", "/")) or (ed.root / f).exists():
        return f
    p = ed.lean_root / f
    try:
        return p.relative_to(ed.root).as_posix() if p.exists() else f
    except ValueError:
        return f


def _lean(x, pmap, ed=None):
    out = {"name": x.get("name") or x.get("theorem")} if (x.get("name") or x.get("theorem")) else {}
    if x.get("file"):
        out["file"] = public(_repo_rel(ed, x["file"]), pmap)
        out["lines"] = [x.get("line_start"), x.get("line_end", x.get("line_start"))]
    return out


def _item(kind, rec, data, pmap, ed=None):
    """id, kind, label and where the item is, in the paper and in Lean."""
    anchors = data.get("anchors") or {}
    if kind == "statement":
        paper = [_span({**anchors.get(a["anchor"], {}), **a}) for a in rec.get("paper_anchors") or []]
        lean = [{"name": rec.get("lean_name"), **_lean(rec.get("lean") or {}, pmap, ed)}]
        out = {"label": rec.get("lean_name"), "statement_kind": rec.get("kind")}
        if rec.get("published"):
            out["published"] = [p.get("source") for p in rec["published"] if p.get("source")]
    elif kind == "interface":
        paper = [_span(p) for p in rec.get("paper") or []]
        lean = [_lean(x, pmap, ed) for x in rec.get("lean") or []]
        out = {"label": rec.get("title")}
    elif kind == "hypothesis":
        paper = [_span(p) for p in rec.get("paper") or []]
        lean = [_lean(rec.get("lean") or {}, pmap, ed)]
        out = {"label": rec.get("name")}
    elif kind == "closing":
        paper = [_span(p) for p in rec.get("paper") or []]
        lean = [{"name": x.get("name"), **_lean(x, pmap, ed)} for x in rec.get("lean") or []]
        out = {"label": rec.get("title")}
        if rec.get("role") == "added":   # a statement the paper gained after the edition's data was audited
            kind = "added_statement"
    elif kind == "claim":   # a paper's result read without a formal bridge: its statement and its proofs
        paper = [_span(p) for p in [rec.get("statement") or {}] + list(rec.get("proofs") or [])]
        lean = []
        out = {"label": " ".join(x for x in (rec.get("kind", "").capitalize(), rec.get("number", "")) if x)
               + (f" ({rec['title']})" if rec.get("title") else ""), "claim_kind": rec.get("kind")}
    else:
        paper = [_span(p) for p in rec.get("proved_in_paper") or []]
        lean = []
        out = {"label": rec.get("item")}
    return {"id": rec["id"], "kind": kind, **out, "paper": paper, "lean": [x for x in lean if x]}


def _commit(ed):
    try:
        r = subprocess.run(["git", "-C", str(ed.dir), "rev-parse", "HEAD"], capture_output=True, text=True)
        return r.stdout.strip() if r.returncode == 0 else None
    except OSError:
        return None


def _pin_paths(ed, pins, pmap=None):
    """The pins split into the paper's tex and pdf, the Lean files and the rest, each {path: sha256} (a pin that is
    a plain string, such as a release tag, goes with the rest under its key)."""
    want = {}
    if ed.has_paper:
        want["tex"] = ed.paper_tex.resolve()
        if ed.get("paper", "pdf"):
            want["pdf"] = ed.paper_pdf.resolve()
    paper, lean, other = {}, {}, {}
    for key, p in pins.items():
        if not isinstance(p, dict):   # a statement about the pins (a release tag), kept as written
            other[key] = p
            continue
        path, sha = p.get("path"), p.get("sha256")
        if not path:
            continue
        hit = next((k for k, f in want.items() if not path.startswith("<") and
                    f in (ed.rpath(path), ed.path(path))), None)
        pub = public(path, pmap or {})
        if hit:
            paper[hit] = {"path": pub, "sha256": sha}
        elif path.endswith(".lean"):
            lean[pub] = sha
        else:
            other[pub] = sha
    return paper, lean, other


def _sha(b):
    return hashlib.sha256(b).hexdigest()


def _disk(ed, f):
    """The file a pin or a record names, wherever the edition resolves it."""
    for p in (ed.rpath(f), ed.path(f), ed.root / f, ed.lean_root / f):
        try:
            if p.is_file():
                return p.resolve()
        except (OSError, ValueError):
            pass
    return None


def _lean_files(ed, kinds, pins, pmap):
    """{public path: file on disk} for every Lean file the pins name or an item's Lean text comes from."""
    out = {}
    for p in pins.values():
        if isinstance(p, dict) and str(p.get("path", "")).endswith(".lean") and not p["path"].startswith("<"):
            d = _disk(ed, p["path"])
            if d:
                out.setdefault(public(p["path"], pmap), d)
    for kind, recs in kinds:
        for rec in recs:
            xs = rec.get("lean") or []
            for x in (xs if isinstance(xs, list) else [xs]):
                f = _repo_rel(ed, x.get("file")) if isinstance(x, dict) else None
                if f and not f.startswith(("<", "/")):
                    d = _disk(ed, f)
                    if d:
                        out.setdefault(public(f, pmap), d)
    return out


def _git(cwd, *args):
    r = subprocess.run(["git", "-C", str(cwd), *args], capture_output=True)
    return r.stdout if r.returncode == 0 else None


def _release_tag(ed, tag, files):
    """Each Lean file against the same path at `tag`: {tag, commit, lean_files, identical, differing}."""
    top = _git(ed.root, "rev-parse", "--show-toplevel")
    commit = _git(ed.root, "rev-parse", "--verify", "--quiet", tag + "^{commit}")
    if not top or not commit:
        return {"tag": tag, "commit": None, "lean_files": len(files), "identical": 0, "differing": sorted(files)}
    top = Path(top.decode().strip())
    differing = []
    for pub, d in sorted(files.items()):
        try:
            rel = d.relative_to(top.resolve()).as_posix()
        except ValueError:
            differing.append(pub)
            continue
        blob = _git(top, "show", f"{tag}:{rel}")
        if blob is None or _sha(blob) != _sha(d.read_bytes()):
            differing.append(pub)
    return {"tag": tag, "commit": commit.decode().strip(), "lean_files": len(files),
            "identical": len(files) - len(differing), "differing": differing}


DIFF_CAP = 400


def _released(ed, released, paper):
    """The files a release ships: label, file name, SHA-256; the LaTeX source (label `tex`) also gets its line diff
    from the checked source."""
    out = []
    for label, path in released:
        f = Path(path)
        body = f.read_bytes()
        e = {"label": label, "name": f.name, "sha256": _sha(body)}
        if label == "tex" and ed.has_paper and (paper or {}).get("tex"):
            checked = Path(ed.paper_tex).read_bytes()
            e["checked_sha256"] = _sha(checked)
            diff = list(difflib.unified_diff(checked.decode("utf-8", "replace").splitlines(),
                                             body.decode("utf-8", "replace").splitlines(),
                                             "checked/" + Path(ed.paper_tex).name, "released/" + f.name,
                                             n=0, lineterm=""))
            e["diff_lines"] = len(diff)
            e["diff_from_checked"] = diff[:DIFF_CAP]
            if len(diff) > DIFF_CAP:
                e["diff_truncated"] = True
        out.append(e)
    return out


def receipt(ed, reviewer="author", reader_name=None, read_proof=False, now=None, paths=None, draft=False,
            release_tag=None, released=()):
    """The receipt as a dict. The reader's display name comes from edition.yaml `ledgers.names.<handle>`, else
    `reader_name`, else the handle. Paths go through `path_map(ed, paths)`."""
    cli = _cli()
    pmap = path_map(ed, paths)
    data = cli.page_data(ed) or {}
    cert = certify(ed, reviewer, read_proof)
    cs = cert.get("check_set")
    members = set(cs["items"]) if cs else set()
    marks = cli.ledgers(ed).get(reviewer, {})
    fps = data.get("fingerprints") or {}
    stale = set(cert["stale"])
    kinds = [("statement", data.get("statements") or []), ("interface", data.get("interface") or []),
             ("hypothesis", data.get("hypotheses") or []), ("unformalized", data.get("unformalized") or []),
             ("closing", data.get("closing") or []), ("claim", data.get("claims") or [])]
    order = [i for s in data.get("sittings") or [] for i in s["items"]]
    rank = {i: n for n, i in enumerate(order)}
    items = []
    for kind, recs in kinds:
        for rec in recs:
            it = _item(kind, rec, data, pmap, ed)
            it["fingerprint"] = (fps.get(rec["id"]) or {}).get("fp")
            mk = marks.get(rec["id"]) or {}
            if mk.get("status", "open") != "open":
                m = {k: mk[k] for k in MARK_FIELDS if k in mk}
                it["mark"] = {"status": m.get("status"), "read_proof": bool(m.get("read_proof")),
                              "basis": m.get("basis"), "marked_at": m.get("at"), "fingerprint": m.get("fp"),
                              "current": rec["id"] not in stale and m.get("fp") == it["fingerprint"]}
            else:
                it["mark"] = None
            if cs is not None:
                it["in_check_set"] = rec["id"] in members
            items.append(it)
    items.sort(key=lambda x: rank.get(x["id"], len(rank)))
    paper, lean, other = _pin_paths(ed, data.get("pins") or {}, pmap)
    files = _lean_files(ed, kinds, data.get("pins") or {}, pmap)
    for pub, d in files.items():
        lean.setdefault(pub, _sha(d.read_bytes()))
    problems = list(cert["problems"])
    tag = _release_tag(ed, release_tag, files) if release_tag else None
    if tag and tag["commit"] is None:
        problems.append(f"release tag {release_tag} not found")
    elif tag and tag["differing"]:
        problems.append(f"Lean files differ from release tag {release_tag}: " + ", ".join(tag["differing"]))
    rel = _released(ed, released, paper) if released else []
    for e in rel:
        if "checked_sha256" in e and e["checked_sha256"] != paper["tex"]["sha256"]:
            problems.append(f"the checked source is not the pinned one ({e['checked_sha256'][:12]})")
    name = (ed.get("ledgers", "names", default={}) or {}).get(reviewer) or reader_name or reviewer
    marked = [x["mark"] for x in items if x["mark"]]
    now = now or datetime.datetime.now(datetime.timezone.utc)
    if cs is not None:
        rule = (f"on the check set ({len(cs['items'])} of {len(items)} items): pins current; every check-set item "
                "marked checked; no stale mark on a check-set item; no unanswered question on any item"
                + ("; the closure file current and each check-set statement's definitions its Lean closure"
                   if cs.get("closure") else "")
                + ("; 'read the proof' on every headline" if read_proof else ""))
    else:
        rule = ("pins current; every item marked checked; no stale mark; no unanswered question"
                + ("; 'read the proof' on every statement" if read_proof else ""))
    out = {
        "schema": SCHEMA,
        "edition": {"id": ed.id, "title": ed.title},
        "paper": paper or None,
        "lean_pins": dict(sorted(lean.items())),
        "other_pins": other,
        "release_tag": tag,
        "released": rel,
        "engine": data.get("engine") or __version__,
        "repository_commit": _commit(ed),
        "built_from_commit": data.get("edition_commit"),
        "reader": {"handle": reviewer, "name": name},
        "generated_at": now.astimezone(datetime.timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z"),
        "ledger_sha256": cert["ledger_sha256"],
        "rule": rule,
        "certified": not problems,
        "draft": bool(draft),
        "problems": problems,
        "totals": {"items": len(items),
                   "checked": sum(1 for m in marked if m["status"] == "checked" and m["current"]),
                   "stale": sum(1 for m in marked if not m["current"]),
                   "unmarked": sum(1 for x in items if not x["mark"]),
                   "other_status": sum(1 for m in marked if m["status"] != "checked"),
                   "read_proof": sum(1 for m in marked if m["read_proof"])},
        "items": items,
    }
    if cs is None:
        return out
    # the check set, after the rule: which items certify the release, and the closure file they were checked against
    cf = None
    if cs.get("closure"):
        f = ed.path(cs["closure"]["file"])
        try:
            rel = f.relative_to(ed.root).as_posix()
        except ValueError:
            rel = str(f)
        cf = {"path": public(rel, pmap), "sha256": cs["closure"]["sha256"]}
    mine = [x for x in items if x.get("in_check_set")]
    block = {"items": cs["items"], "headlines": cs["headlines"], "claimed": cs["claimed"], "shown": cs["shown"],
             "rests_on": cs["rests_on"], "closure_file": cf,
             "totals": {"items": len(mine),
                        "checked": sum(1 for x in mine if x["mark"] and x["mark"]["status"] == "checked"
                                       and x["mark"]["current"]),
                        "stale": sum(1 for x in mine if x["mark"] and not x["mark"]["current"]),
                        "unmarked": sum(1 for x in mine if not x["mark"]),
                        "read_proof": sum(1 for x in mine if x["mark"] and x["mark"]["read_proof"])}}
    ordered = {}
    for k, v in out.items():
        ordered[k] = v
        if k == "rule":
            ordered["check_set"] = block
    return ordered


def _cell(t):
    return str(t if t is not None else "").replace("|", "\\|").replace("\n", " ")


def markdown(r):
    """A short readable summary of a receipt: the record, then one row per item."""
    t = r["totals"]
    p = r.get("paper") or {}
    lines = [f"# Reading-edition receipt: {r['edition']['title']}", "",
             ("**Certified.**" if r["certified"] else "**Not certified.**") + (" **Draft.**" if r.get("draft") else "")
             + " " + r["rule"] + ".", "",
             "| | |", "|---|---|",
             f"| Edition | `{r['edition']['id']}` |",
             f"| Reader | {_cell(r['reader']['name'])} (`{r['reader']['handle']}`) |",
             f"| Generated | {r['generated_at']} |",
             f"| Ledger SHA-256 | `{r['ledger_sha256']}` |"]
    for k in ("tex", "pdf"):
        if k in p:
            lines.append(f"| Paper {k} | `{p[k]['path']}` `{p[k]['sha256']}` |")
    tg = r.get("release_tag")
    if tg:
        lines.append(f"| Release tag | `{tg['tag']}` (`{(tg['commit'] or 'not found')[:12]}`): {tg['identical']} of "
                     f"{tg['lean_files']} Lean files identical |")
    for e in r.get("released") or []:
        lines.append(f"| Released {_cell(e['label'])} | `{e['name']}` `{e['sha256']}` |")
    cs = r.get("check_set")
    if cs:
        ct = cs["totals"]
        lines.append(f"| Check set | {ct['items']} items: {ct['checked']} checked and current, {ct['stale']} stale, "
                     f"{ct['unmarked']} unmarked; headlines {', '.join(cs['headlines'])} |")
        if cs.get("closure_file"):
            lines.append(f"| Closure file | `{cs['closure_file']['path']}` `{cs['closure_file']['sha256']}` |")
    lines += [f"| Lean files pinned | {len(r['lean_pins'])} |",
              f"| Repository commit | `{r['repository_commit']}` |",
              f"| Items | {t['items']}: {t['checked']} checked and current, {t['stale']} stale, {t['unmarked']} unmarked, "
              f"{t['other_status']} other; proof read on {t['read_proof']} |", ""]
    if r["problems"]:
        lines += ["Not yet:", ""] + [f"- {_cell(x)}" for x in r["problems"]] + [""]
    for e in r.get("released") or []:
        if "diff_from_checked" in e:
            lines += [f"The released `{e['name']}` against the checked source ({e['diff_lines']} diff lines"
                      + ("; truncated" if e.get("diff_truncated") else "") + "):", "", "```diff",
                      *e["diff_from_checked"], "```", ""]
    if cs:
        lines += ["| Item | Kind | Check set | Paper | Lean | Mark | Proof read | Marked at | Current |",
                  "|---|---|---|---|---|---|---|---|---|"]
    else:
        lines += ["| Item | Kind | Paper | Lean | Mark | Proof read | Marked at | Current |",
                  "|---|---|---|---|---|---|---|---|"]
    def where(s):
        pages = list(dict.fromkeys(s["pages"])) if isinstance(s.get("pages"), list) else None
        if pages:
            return ("pp. " if len(pages) > 1 else "p. ") + "–".join(map(str, pages))
        if s.get("pages"):
            return "p. " + str(s["pages"])
        return "lines " + "–".join(map(str, s["lines"])) if s.get("lines") else ""

    for it in r["items"]:
        paper = "; ".join(w for w in map(where, it["paper"]) if w)
        lean = "; ".join(f"{x.get('file', '')}:{(x.get('lines') or [''])[0]}" for x in it["lean"] if x.get("file"))
        m = it["mark"] or {}
        in_cs = (("yes" if it.get("in_check_set") else "reading aid") + " | ") if cs else ""
        lines.append(f"| {it['id']} | {it['kind']} | {in_cs}{_cell(paper)} | {_cell(lean)} | {m.get('status') or 'unmarked'} | "
                     f"{'yes' if m.get('read_proof') else ''} | {m.get('marked_at') or ''} | "
                     f"{('yes' if m.get('current') else 'no') if m else ''} |")
    return "\n".join(lines) + "\n"


def write(r, out, internal=()):
    """Write the receipt to `out` (JSON) and its summary beside it (same stem, .md). Returns both paths. A string that
    looks internal (`internal_strings`) anywhere in either raises ReceiptError, unless the receipt is a draft."""
    hits = internal_strings(r, internal) + [("summary", p, x) for (_, p, x) in internal_strings(markdown(r), internal)]
    if hits and not r.get("draft"):
        raise ReceiptError("the receipt would publish internal text; map its paths (receipt.paths) or write a draft:\n"
                           + "\n".join(f"  {w}: /{p}/ in {x!r}" for w, p, x in hits[:20])
                           + (f"\n  ... {len(hits) - 20} more" if len(hits) > 20 else ""))
    out = Path(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(r, ensure_ascii=False, indent=1) + "\n")
    md = out.with_suffix(".md")
    md.write_text(markdown(r))
    return out, md
