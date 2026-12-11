"""The check set: what a reader checks to certify a release (edition.yaml `check_set`; docs/CONFIG.md).

The check set is the headline items, the claimed items, the statement items a headline or claimed closing item shows,
and (with `rests_on: auto`, the default) the hypothesis, interface and unformalized items their records cite in
`rests_on` (not its `see_also`, related items beyond what the statement rests on). A cited item that is not an item of this edition counts when it is an item of a `companions` edition (an
edition over the same data) and certified there: checked by the same reviewer, the mark current, the companion's pins
current and no question open on it (`receipt`). Every other item is a reading aid: it keeps its page, its check box and its marks, and certification does not
count it, except that a question on it still stops certification.

With `closure: lean` the edition's builder writes `closure_file`, the Lean closure of every check-set statement (the
definitions its elaborated statement reaches, instances and abbreviations included), with each definition's file, span
and text hash. The engine only compares: the closure file is current (its file hashes and span hashes match the files),
and each check-set statement's `definitions_used` equals its closure as a set, each of those definitions recorded in
statements.json at the closure's span, so the statement's fingerprint covers every definition it reaches.

`page_block(ed, data)` is what the build embeds in the page and what `receipt.certify` recomputes; it raises
CheckSetError for a malformed key or closure file (the build fails) and reports a closure that is not current, or a
definition list that is not the closure, as `closure.problems` (the page shows them; certification refuses).
"""
import hashlib
import json
import re

from .config import EditionError

KEYS = {"headlines", "claimed", "rests_on", "companions", "closure", "closure_file", "note"}
REST_KINDS = ("hypotheses", "interface", "unformalized")
CLOSURE_SCHEMA = "reading-edition/closure/v1"
HEX64 = re.compile(r"^[0-9a-f]{64}$")


class CheckSetError(EditionError):
    pass


def sha_text(t):
    return hashlib.sha256(t.encode()).hexdigest()


def span_text(text, a, b):
    """Lines a..b (1-based, inclusive) of a file's text, joined by newlines: the text a closure row hashes."""
    lines = text.split("\n")
    if not (1 <= a <= b <= len(lines)):
        return None
    return "\n".join(lines[a - 1:b])


def _ids(v, key):
    if v is None:
        return []
    if not isinstance(v, list) or not all(isinstance(x, str) and x for x in v):
        raise CheckSetError(f"check_set.{key}: a list of item ids")
    dup = sorted({x for x in v if v.count(x) > 1})
    if dup:
        raise CheckSetError(f"check_set.{key} names {', '.join(dup)} more than once")
    return list(v)


def config(ed):
    """The edition's `check_set`, validated: {headlines, claimed, rests_on, companions, closure, closure_file, note},
    or None."""
    cs = ed.cfg.get("check_set")
    if cs is None:
        return None
    if not isinstance(cs, dict):
        raise CheckSetError("check_set: a mapping with headlines, and optionally claimed, rests_on, companions, "
                            "closure, closure_file and note")
    unknown = sorted(set(cs) - KEYS)
    if unknown:
        raise CheckSetError(f"check_set: unknown keys {unknown}")
    heads = _ids(cs.get("headlines"), "headlines")
    if not heads:
        raise CheckSetError("check_set.headlines: name at least one item")
    claimed = _ids(cs.get("claimed"), "claimed")
    both = sorted(set(heads) & set(claimed))
    if both:
        raise CheckSetError(f"check_set: {', '.join(both)} both a headline and claimed")
    ro = cs.get("rests_on", "auto")
    ro = "auto" if ro is None else "none" if ro is False else ro
    if ro not in ("auto", "none"):
        raise CheckSetError("check_set.rests_on: auto (the default) or none")
    companions = cs.get("companions") or []
    if not isinstance(companions, list) or not all(isinstance(x, str) and x for x in companions) \
            or len(set(companions)) != len(companions):
        raise CheckSetError("check_set.companions: a list of distinct edition ids")
    if companions and ro != "auto":
        raise CheckSetError("check_set.companions: read only with rests_on: auto")
    if ed.id in companions:
        raise CheckSetError("check_set.companions: an edition is not its own companion")
    cl = cs.get("closure")
    cl = None if cl in (None, "none", False) else cl
    if cl not in (None, "lean"):
        raise CheckSetError("check_set.closure: lean, or leave it out")
    cf = cs.get("closure_file")
    if cl == "lean" and not cf:
        raise CheckSetError("check_set.closure: lean needs closure_file, the Lean closure of the check set")
    if cf and cl != "lean":
        raise CheckSetError("check_set.closure_file is read only with closure: lean")
    note = cs.get("note") or ""
    if not isinstance(note, str):
        raise CheckSetError("check_set.note: a string")
    return {"headlines": heads, "claimed": claimed, "rests_on": ro, "companions": companions, "closure": cl,
            "closure_file": cf, "note": note}


def records(data):
    """{id: (kind, record)} for every item of a page's data."""
    out = {}
    for s in data.get("statements") or []:
        out[s["id"]] = ("statement", s)
    for kind, key in (("interface", "interface"), ("hypothesis", "hypotheses"), ("unformalized", "unformalized"),
                      ("closing", "closing"), ("claim", "claims")):
        for x in data.get(key) or []:
            out[x["id"]] = (kind, x)
    return out


def membership(cfg, data):
    """Who is in the check set and why: headlines, claimed, shown (statement items a closing member shows), rests_on
    (items a member's record cites), elsewhere (ids a member cites that are not items of this edition), roles {id:
    role}, cited_by {id: [ids]} and items (every member, in reading order)."""
    recs = records(data)
    unknown = [i for i in cfg["headlines"] + cfg["claimed"] if i not in recs]
    if unknown:
        raise CheckSetError(f"check_set names items that are not in the edition: {unknown[:8]}")
    roles = {i: "headline" for i in cfg["headlines"]}
    roles.update({i: "claimed" for i in cfg["claimed"]})
    shown, shown_by = [], {}
    for i in cfg["headlines"] + cfg["claimed"]:
        kind, rec = recs[i]
        if kind != "closing":
            continue
        for L in rec.get("lean") or []:
            sid = L.get("statement")
            if sid:
                shown_by.setdefault(sid, []).append(i)
                if sid not in roles:
                    roles[sid] = "shown"
                    shown.append(sid)
    rests, cited_by, elsewhere = [], {}, {}
    if cfg["rests_on"] == "auto":
        for i in list(roles):
            ro = recs[i][1].get("rests_on")
            if not isinstance(ro, dict):
                continue
            for k in REST_KINDS:
                for r in ro.get(k) or []:
                    cited_by.setdefault(r, [])
                    if i not in cited_by[r]:
                        cited_by[r].append(i)
                    if r not in recs:
                        elsewhere.setdefault(r, cited_by[r])
                    elif r not in roles:
                        roles[r] = "rests_on"
                        rests.append(r)
    order = [i for s in data.get("sittings") or [] for i in s["items"]]
    rank = {}
    for n, i in enumerate(order):
        rank.setdefault(i, n)
    items = sorted(roles, key=lambda i: (rank.get(i, len(rank)), i))
    return {"headlines": cfg["headlines"], "claimed": cfg["claimed"], "shown": shown, "shown_by": shown_by,
            "rests_on": rests, "cited_by": cited_by, "elsewhere": [{"id": k, "cited_by": v} for k, v in elsewhere.items()],
            "roles": roles, "items": items, "recs": recs}


# --- the closure file -------------------------------------------------------------------------------------------------

def _need(cond, msg):
    if not cond:
        raise CheckSetError("closure file: " + msg)


def _span_row(r, where):
    _need(isinstance(r, dict), f"{where}: an object")
    for k in ("name", "file", "text_sha256"):
        _need(isinstance(r.get(k), str) and r[k], f"{where}: needs {k}")
    for k in ("line_start", "line_end"):
        _need(isinstance(r.get(k), int) and not isinstance(r.get(k), bool), f"{where} ({r['name']}): needs {k}")
    _need(1 <= r["line_start"] <= r["line_end"], f"{where} ({r['name']}): line_start..line_end is not a span")
    _need(bool(HEX64.match(r["text_sha256"])), f"{where} ({r['name']}): text_sha256 is not a SHA-256")


def load_closure(ed, cfg):
    """(the closure document, the SHA-256 of its bytes), the document's shape checked; CheckSetError if malformed."""
    p = ed.path(cfg["closure_file"])
    if not p.is_file():
        raise CheckSetError(f"check_set.closure_file: no file {cfg['closure_file']}")
    raw = p.read_bytes()
    try:
        doc = json.loads(raw)
    except ValueError as e:
        raise CheckSetError(f"closure file {cfg['closure_file']}: not JSON ({e})")
    _need(isinstance(doc, dict) and doc.get("schema") == CLOSURE_SCHEMA, f"schema is not {CLOSURE_SCHEMA}")
    files = doc.get("files")
    _need(isinstance(files, dict) and files, "needs files, {path: sha256}")
    for f, h in files.items():
        _need(isinstance(h, str) and bool(HEX64.match(h)), f"files: {f}: not a SHA-256")
    defs = doc.get("definitions")
    _need(isinstance(defs, list), "needs definitions, a list of rows")
    names, enames = set(), set()
    for n, r in enumerate(defs):
        _span_row(r, f"definitions[{n}]")
        _need(r["name"] not in names, f"definition {r['name']} listed twice")
        names.add(r["name"])
        en = r.get("edition_name", r["name"])
        _need(isinstance(en, str) and en and en not in enames, f"definition {r['name']}: edition_name {en!r} is empty or "
                                                               "used twice")
        enames.add(en)
        _need(r["file"] in files, f"definition {r['name']}: its file {r['file']} has no hash under files")
    sts = doc.get("statements")
    _need(isinstance(sts, list), "needs statements, a list of rows")
    items = set()
    for n, r in enumerate(sts):
        _span_row(r, f"statements[{n}]")
        _need(isinstance(r.get("item"), str) and r["item"], f"statement {r['name']}: needs item, the edition's item id")
        _need(r["item"] not in items, f"item {r['item']} has two statement rows")
        items.add(r["item"])
        _need(r["file"] in files, f"statement {r['name']}: its file {r['file']} has no hash under files")
        cl = r.get("closure")
        _need(isinstance(cl, list) and all(isinstance(x, str) for x in cl), f"statement {r['name']}: needs closure, a "
                                                                           "list of definition names")
        _need(len(set(cl)) == len(cl), f"statement {r['name']}: a name twice in its closure")
        bad = [x for x in cl if x not in names]
        _need(not bad, f"statement {r['name']}: closure names {bad[:4]} with no row under definitions")
    return doc, hashlib.sha256(raw).hexdigest()


def _lean_path(ed, f):
    """A file of a closure row or a definition record: relative to lean.root."""
    return (ed.lean_root / f).resolve()


def _statement_path(ed, f):
    """A statement record's Lean file: relative to the repository root when it starts with one of
    `page.repo_relative_prefixes` (as the page links it), else to lean.root."""
    if any(f.startswith(p) for p in ed.get("page", "repo_relative_prefixes", default=[]) or []):
        return (ed.root / f).resolve()
    return (ed.lean_root / f).resolve()


def _same_place(p1, a1, b1, p2, a2, b2):
    return p1 == p2 and (a1, b1) == (a2, b2)


def check_closure(ed, cfg, data, memb):
    """The closure file against the files it cites and against the check-set statements: {file, sha256, problems,
    statements: {id: {closure, missing, extra}}, rows: {edition name: row}, texts: {edition name: text}}."""
    doc, digest = load_closure(ed, cfg)
    problems = []
    texts = {}
    bytes_of = {}
    for f, want in doc["files"].items():
        p = ed.lean_root / f
        if not p.is_file():
            problems.append(f"the closure cites {f}, which does not exist")
            continue
        b = p.read_bytes()
        got = hashlib.sha256(b).hexdigest()
        if got != want:
            problems.append(f"the closure is not current: {f} has changed since it was computed "
                            f"(SHA-256 {got[:12]}, recorded {want[:12]})")
        bytes_of[f] = b.decode("utf-8", "replace")
    defs = doc["definitions"]
    rows = {r.get("edition_name", r["name"]): r for r in defs}
    ename = {r["name"]: r.get("edition_name", r["name"]) for r in defs}

    def span_ok(r, what):
        if r["file"] not in bytes_of:
            return None
        t = span_text(bytes_of[r["file"]], r["line_start"], r["line_end"])
        if t is None or sha_text(t) != r["text_sha256"]:
            problems.append(f"the closure is not current: {what} {r['name']} ({r['file']} lines {r['line_start']}-"
                            f"{r['line_end']}) no longer has the text it was computed for")
            return None
        return t
    for r in defs:
        t = span_ok(r, "definition")
        if t is not None:
            texts[ename[r["name"]]] = t
    by_item = {r["item"]: r for r in doc["statements"]}
    recs = memb["recs"]
    out = {}
    reached = set()
    for i in memb["items"]:
        kind, rec = recs[i]
        if kind == "closing":
            for L in rec.get("lean") or []:
                if not L.get("statement"):
                    problems.append(f"{i}: its Lean text {L.get('name')} is not a statement item, so no definition list "
                                    "covers its closure")
            continue
        if kind != "statement":
            continue
        row = by_item.get(i)
        if row is None:
            problems.append(f"{i}: the closure file has no row for it")
            continue
        span_ok(row, "statement")
        L = rec.get("lean") or {}
        if not _same_place(_lean_path(ed, row["file"]), row["line_start"], row["line_end"],
                           _statement_path(ed, L.get("file", "")), L.get("line_start"), L.get("line_end")):
            problems.append(f"{i}: the closure was computed for {row['name']} at {row['file']} lines "
                            f"{row['line_start']}-{row['line_end']}, but the item shows {L.get('file')} lines "
                            f"{L.get('line_start')}-{L.get('line_end')}")
        closure = sorted(ename[n] for n in row["closure"])
        used = set(rec.get("definitions_used") or [])
        missing = sorted(set(closure) - used)
        extra = sorted(used - set(closure))
        if missing:
            problems.append(f"{i}: closure definitions missing from its definitions_used: {', '.join(missing)}")
        if extra:
            problems.append(f"{i}: definitions_used names definitions outside its closure: {', '.join(extra)}")
        out[i] = {"closure": closure, "missing": missing, "extra": extra}
        reached.update(closure)
    table = data.get("definitions") or {}
    for n in sorted(reached):
        d, r = table.get(n), rows[n]
        if d is None:
            problems.append(f"definition {n}: in the closure but not in the edition's definitions (statements.json), "
                            "so no fingerprint covers its text")
        elif not _same_place(_lean_path(ed, d.get("file", "")), d.get("line_start"), d.get("line_end"),
                             _lean_path(ed, r["file"]), r["line_start"], r["line_end"]):
            problems.append(f"definition {n}: the edition records {d.get('file')} lines {d.get('line_start')}-"
                            f"{d.get('line_end')}, the closure {r['file']} lines {r['line_start']}-{r['line_end']}")
    return {"file": cfg["closure_file"], "sha256": digest, "problems": problems, "statements": out,
            "rows": rows, "texts": texts}


# --- what the page shows ----------------------------------------------------------------------------------------------

def page_block(ed, data):
    """The check set as the page and certification read it, or None when the edition declares none."""
    cfg = config(ed)
    if cfg is None:
        return None
    memb = membership(cfg, data)
    recs = memb["recs"]
    closure = check_closure(ed, cfg, data, memb) if cfg["closure"] == "lean" else None
    statements = [i for i in memb["items"] if recs[i][0] == "statement"]
    stated = [i for i in memb["items"] if recs[i][0] in ("statement", "closing")]
    rested = [i for i in memb["items"] if recs[i][0] not in ("statement", "closing")]
    # the definitions they use: the closure, or (without one) the definitions_used of the check-set statements
    table = data.get("definitions") or {}
    names = set()
    for i in statements:
        if closure and i in closure["statements"]:
            names.update(closure["statements"][i]["closure"])
        else:
            names.update(recs[i][1].get("definitions_used") or [])
    defs = []
    for n in names:
        row = (closure or {}).get("rows", {}).get(n)
        d = table.get(n) or {}
        src = row or d
        a, b = src.get("line_start"), src.get("line_end")
        defs.append({"name": n, "file": src.get("file"), "line_start": a, "line_end": b,
                     "lines": (b - a + 1) if isinstance(a, int) and isinstance(b, int) else 0,
                     "kind": (row or {}).get("kind") or d.get("kind"), "recorded": n in table,
                     "text": ((closure or {}).get("texts") or {}).get(n) or d.get("text") or ""})
    defs.sort(key=lambda x: (x["file"] or "", x["line_start"] or 0, x["name"]))
    def_lines = len({(_lean_path(ed, x["file"]), k) for x in defs if x["file"] and x["lines"]
                     for k in range(x["line_start"], x["line_end"] + 1)})
    st_lines = 0
    for i in stated:
        kind, rec = recs[i]
        spans = [rec.get("lean") or {}] if kind == "statement" else [L for L in rec.get("lean") or []
                                                                     if not L.get("statement")]
        for L in spans:
            if isinstance(L.get("line_start"), int) and isinstance(L.get("line_end"), int):
                st_lines += L["line_end"] - L["line_start"] + 1
    every = [i for s in data.get("sittings") or [] for i in s["items"]]
    every = list(dict.fromkeys(every)) or list(recs)
    out = {k: memb[k] for k in ("headlines", "claimed", "shown", "shown_by", "rests_on", "cited_by", "elsewhere",
                                 "roles", "items")}
    out.update({"statements": statements, "stated": stated, "rested": rested,
                "reading_aids": len([i for i in every if i not in memb["roles"]]), "definitions": defs,
                "definitions_from": "closure" if closure else "definitions_used",
                "lines": {"statements": st_lines, "definitions": def_lines, "total": st_lines + def_lines},
                "note": cfg["note"], "rests_on_rule": cfg["rests_on"], "companions": cfg["companions"],
                "closure_rule": cfg["closure"],
                "closure": None if closure is None else {k: closure[k] for k in ("file", "sha256", "problems",
                                                                                 "statements")}})
    out["sentence"] = sentence(out)
    return out


WORDS = ["no", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten", "eleven", "twelve"]


def sentence(cs):
    """The overview's first line: what a reader checks to certify the release."""
    def n_of(n, one, many):
        return f"{WORDS[n] if n < len(WORDS) else n} {one if n == 1 else many}"
    n, r, m, k = len(cs["stated"]), len(cs["rested"]), len(cs["definitions"]), cs["reading_aids"]
    they = "it uses" if n == 1 else "they use"
    parts = n_of(n, "statement", "statements")
    if r:
        parts += (", the " if m else " and the ") + n_of(r, "item", "items") + (" it rests on" if n == 1 else " they rest on")
    lines = f"{cs['lines']['total']} lines of Lean"
    if m:
        out = f"To certify this release, check {parts} and the {n_of(m, 'definition', 'definitions')} {they} ({lines})"
    else:
        out = f"To certify this release, check {parts} ({lines}; no definition of the project is used)"
    if k:
        out += "; the other " + ("item is a reading aid" if k == 1 else f"{n_of(k, 'item', 'items')} are reading aids")
    return out + "."
