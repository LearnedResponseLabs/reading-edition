"""Build an edition's page from its data, its configuration and the template.

Every pinned hash is checked before anything is inlined. Output: <output>/index.html (with paper.pdf beside it), which
holds absolute paths of this checkout (for the VS Code and PDF links) and so belongs in a git-ignored directory.

    python3 -m reading_edition.build EDITION_DIR [--check-pins] [--out DIR]

--out writes the page to DIR instead of the configured output (the crops are still read from the output).
"""
import hashlib
import html as htmllib
import json
import re
import shutil
import sys
from pathlib import Path

from . import __version__, checkset, live
from .config import Edition, fail, sha
from .navigator import load_navigator

TEMPLATE = Path(__file__).with_name("template.html")
KATEX = Path(__file__).with_name("vendor") / "katex"   # typesets the mathematics in titles (MIT, 0.16.45)
PLAYER = Path(__file__).with_name("narrated")   # the narration player that `narrated.player` places (docs/NARRATED.md)
PLAYER_FILES = ("player.js", "inline.css", "player.css", "page.html")


def narrated_player_files():
    """The engine's narration player as [(source, path in its folder)]: the script, its two stylesheets, the shell of an
    item's own page, and the KaTeX stylesheet and fonts it loads from katex/ beside it."""
    out = [(PLAYER / f, f) for f in PLAYER_FILES]
    out += [(f, "katex/" + f.relative_to(KATEX).as_posix()) for f in sorted(KATEX.rglob("*"))
            if f.is_file() and (f.name in ("katex.min.css", "LICENSE") or f.parent.name == "fonts")]
    return out


def narrated_page(player, title, sitting):
    """An item's own narrated page: the engine's page shell (narrated/page.html) filled in. `player` is the player's
    folder relative to the page, ending in /; the page loads data.js beside it (docs/NARRATED.md)."""
    esc = lambda s: htmllib.escape(s, quote=True)
    return ((PLAYER / "page.html").read_text().replace("{player}", player).replace("{title}", esc(title))
            .replace("{sitting_lc}", esc(sitting.lower())).replace("{sitting}", esc(sitting)))


def place_player(folder, link=False, force=False):
    """Write the engine's narration player into `folder` (`editions player`): copies, or with `link` symbolic links to
    the engine's own files, for pages that are opened outside an edition. A different file already there is refused
    unless `force`. Returns the paths written."""
    folder = Path(folder)
    written = []
    for src, rel in narrated_player_files():
        dst = folder / rel
        same = dst.is_symlink() and dst.resolve() == src.resolve() if link else (
            dst.is_file() and not dst.is_symlink() and dst.read_bytes() == src.read_bytes())
        if same:
            continue
        if (dst.exists() or dst.is_symlink()) and not force:
            raise ValueError(f"{dst} exists and is not the engine's; --force replaces it")
        dst.parent.mkdir(parents=True, exist_ok=True)
        if dst.exists() or dst.is_symlink():
            dst.unlink()
        if link:
            dst.symlink_to(src.resolve())
        else:
            shutil.copyfile(src, dst)
        written.append(dst)
    return written
UNPROVED = ("open", "false", "not_claimed")  # a record's `status` for a frozen statement with no accepted proof
THEOREM_KINDS = ("theorem", "fixture", "control")  # a fixture is a frozen theorem about a named instance; a control,
# a frozen theorem that refutes a tempting variant (often a negated universal statement)
USER_ROOT = "<user-root>"  # stands for the home directory in pinned paths kept out of version control
DEFAULT_TIERS = ["lean (Comparator-checked)", "lean (kernel-checked)", "finite comparison", "finite evaluation",
                 "interface reading", "reading only"]


def check_pins(ed, st):
    for key, pin in st.get("pins", {}).items():
        if not isinstance(pin, dict) or "path" not in pin or "sha256" not in pin:
            continue
        if pin["path"].startswith(USER_ROOT):
            # A file outside the repository (a cached source), written without the home path.
            p = Path.home() / pin["path"][len(USER_ROOT):].lstrip("/")
        else:
            p = ed.rpath(pin["path"])
            if not p.exists():
                p = ed.path(pin["path"])
        if not p.exists() or sha(p) != pin["sha256"]:
            fail(f"pin {key} ({pin['path']}) does not match")


def load_definitions(ed, st):
    definitions, lines = {}, {}
    for name, d in st.get("definitions", {}).items():
        f = ed.lean_root / d["file"]
        if f not in lines:
            lines[f] = (f.read_text().splitlines(), sha(f))
        text_lines, file_sha = lines[f]
        if d.get("file_sha256") and d["file_sha256"] != file_sha:
            fail(f"definition {name}: stale hash")
        definitions[name] = {**d, "text": "\n".join(text_lines[d["line_start"] - 1:d["line_end"]])}
    # A declaration outside the records' closure that a reading aid shows (a lecture compares it with written text, and
    # the edition gives it a row): pinned by the parent beside the records, each with the reason it is shown.
    extra = ed.get("data", "extra_definitions")
    if extra:
        for name, d in json.loads(ed.path(extra).read_text()).get("definitions", {}).items():
            if name in definitions:
                fail(f"extra definition {name} is already in the records")
            if not d.get("why") or not d.get("file_sha256"):
                fail(f"extra definition {name}: needs `why` and `file_sha256`")
            f = ed.lean_root / d["file"]
            if not f.exists() or sha(f) != d["file_sha256"]:
                fail(f"extra definition {name}: stale hash")
            definitions[name] = {**d, "extra": True,
                                 "text": "\n".join(f.read_text().splitlines()[d["line_start"] - 1:d["line_end"]])}
    return definitions


def load_abbreviations(ed):
    a = ed.get("data", "abbreviations")
    if not a:
        return ""
    lines = ed.path(a["file"]).read_text().splitlines()
    until = a.get("until")
    end = next((i for i, l in enumerate(lines) if until and l.startswith(until)), len(lines))
    return "\n".join(lines[:end]).rstrip()


def load_sittings(ed, unformalized):
    ro = ed.data_path("reading_order", "READING_ORDER.md").read_text()
    rec_pat = ed.get("sittings", "record_pattern", default=r"\bS\d+\b")
    also_pat = ed.get("sittings", "also_pattern", default=r"\b(?:INT\d+|H\d+)\b")
    uf_ids = [x["id"] for x in unformalized]
    sittings = []
    for block in re.split(r"\n## ", ro)[1:]:
        head, _, body = block.partition("\n")
        m = re.match(r"Sitting (\d+) \(about (\d+) minutes\): (.*)", head)
        if not m:
            continue
        rec = re.search(r"^Records: (.*)$", body, re.M)
        also = re.search(r"^Also: (.*)$", body, re.M)
        read = re.search(r"^Read: (.*)$", body, re.M)
        todo = re.findall(r"^\d+\. (.*)$", body.split("What to do:", 1)[1] if "What to do:" in body else "", re.M)
        ids = re.findall(rec_pat, rec.group(1)) if rec else []
        extra = []
        if also:
            a = also.group(1)
            for prefix in re.findall(r"\b([A-Z]+-)\*", a):       # e.g. "UF-*": every unformalized item, in order
                extra += [u for u in uf_ids if u.startswith(prefix)]
            extra += re.findall(also_pat, a)
        items = [i for i in ids + extra if not ed.out_of_scope(i)]
        if ed.scope() and not items:
            continue   # a sitting of the other edition's items
        sittings.append({"n": int(m.group(1)), "minutes": int(m.group(2)), "title": m.group(3),
                         "items": items, "read": read.group(1) if read else "", "todo": todo})
    return sittings


def _closing_like(ed, st, K, iid):
    """A facing-pages item from config: its paper passages (line spans of the paper, each holding its label) and its
    Lean statements (a statement item's frozen text, or a declaration found in a Lean file, cut to its statement), so
    its fingerprint moves when any of their texts, or its own prose, does; moved lines alone do not."""
    tex = ed.paper_tex.read_text().splitlines() if ed.has_paper else []
    paper = []
    for p in K.get("paper") or []:
        a, b = p["lines"]
        text = "\n".join(tex[a - 1:b])
        # A passage with no \\label in the paper (an unnumbered theorem environment) names text it must hold instead.
        marker = p.get("contains") or "\\label{" + p["label"] + "}"
        if marker not in text:
            fail(f"{iid}: paper lines {a}-{b} do not hold {marker}")
        paper.append({"label": p.get("label", ""), "role": p.get("title") or p.get("label", ""), "group": p.get("group", ""),
                      "line_start": a, "line_end": b, "text": text})
    byid = {s["id"]: s for s in st["statements"]}
    lean = []
    for L in K.get("lean") or []:
        if L.get("statement"):
            s = byid.get(L["statement"])
            if not s:
                fail(f"{iid}: no statement {L['statement']}")
            lean.append({"title": L.get("title") or s["id"], "statement": s["id"], "name": s["lean_name"],
                         "file": s["lean"]["file"], "line_start": s["lean"]["line_start"],
                         "line_end": s["lean"]["line_end"], "text": s["lean"]["text"],
                         "file_sha256": s["lean"].get("file_sha256"),
                         "readable": (s.get("readable_restatement") or {}).get("text")})
            continue
        path = ed.rpath(L["file"])
        got = lean_decl(path.read_text().splitlines(), L["name"])
        if not got:
            fail(f"{iid}: no declaration {L['name']} in {L['file']}")
        a, b, text = got
        # the statement only, as for statement items: the proof stays in the file (and out of the fingerprint)
        tl = text.splitlines()
        cut = next((i for i, ln in enumerate(tl) if ":= by" in ln or ln.rstrip().endswith(":=")), None)
        # (a frozen statement, whose body is `sorry`, is shown whole, as statement items are)
        if cut is not None and cut < len(tl) - 1 and "\n".join(tl[cut + 1:]).strip() != "sorry":
            text, b = "\n".join(tl[:cut + 1]) + "\n  -- (the proof follows in the file)", a + cut
        x = {"title": L.get("title") or L["name"], "name": L["name"], "file": L["file"],
             "line_start": a, "line_end": b, "text": text, "file_sha256": sha(path)}
        # where the proof is, when the statement shown is a frozen one (a link, outside the fingerprint's text)
        if L.get("proof"):
            pp = ed.rpath(L["proof"]["file"])
            pg = lean_decl(pp.read_text().splitlines(), L["proof"].get("name") or L["name"])
            if not pg:
                fail(f"{iid}: no proof {L['proof'].get('name') or L['name']} in {L['proof']['file']}")
            x["proof"] = {"file": L["proof"]["file"], "line_start": pg[0], "file_sha256": sha(pp)}
        # a readable restatement tied to the statement by the kernel (its whole declaration, proof term included)
        if L.get("readable"):
            rp = ed.rpath(L["readable"]["file"])
            rg = lean_decl(rp.read_text().splitlines(), L["readable"]["name"])
            if not rg:
                fail(f"{iid}: no readable restatement {L['readable']['name']} in {L['readable']['file']}")
            x["readable"] = rg[2]
            x["readable_file"] = {"file": L["readable"]["file"], "line_start": rg[0], "file_sha256": sha(rp)}
        lean.append(x)
    return {"id": iid, "title": K["title"], "paper": paper, "lean": lean,
            "intro": K.get("intro") or [], "closing": K.get("closing") or []}


def load_closing(ed, st):
    """The closing item (edition.yaml `page.conclusion`): the theorem the items add up to, checked like any other
    item, then any added statements (`page.added`): items the paper gained after the edition's data was audited, each
    shown and checked the same way and placed after the item its `after` names."""
    out = []
    K = (ed.cfg.get("page") or {}).get("conclusion")
    if K:
        out.append(_closing_like(ed, st, K, K.get("id", "THM")))   # no `role`: its record (and fingerprint) as before
    for A in (ed.cfg.get("page") or {}).get("added") or []:
        x = _closing_like(ed, st, A, A["id"])
        x.update(role="added", kicker=A.get("kicker", "Added statement"), after=A.get("after"),
                 comparator=A.get("comparator"), open_figures=A.get("open_figures") or [],
                 open_diagrams=A.get("open_diagrams") or [])
        out.append(x)
    return out


CLAIM_KINDS = ("theorem", "proposition", "lemma", "corollary", "conjecture", "hypothesis", "claim")


def load_claims(ed):
    """Proof claims (`data.claims`, default edition/claims.json): the numbered results of a paper read without a formal
    bridge, each with its statement and its proofs as passages of the paper. An edition of proof claims is for a paper
    with no formalization (docs/DATA.md, "claims.json"). Each statement passage must hold the result's \\label, and
    each proof passage must open a proof environment or a heading that names it as a proof, so a revision that moves
    the paper fails here until the spans are redone. The passages' text goes into the record, and so into its
    fingerprint: for a proof claim the proof is what the reader judges."""
    raw = ed.items_of("claims")
    if not raw:
        return []
    if not ed.has_paper:
        fail("claims: an edition of proof claims needs the paper")
    tex = ed.paper_tex.read_text().splitlines()
    ids = {x["id"] for x in raw}

    def passage(iid, span, what):
        a, b = span["line_start"], span["line_end"]
        if not (1 <= a <= b <= len(tex)):
            fail(f"{iid}: {what} lines {a}-{b} are outside the paper")
        return {**span, "text": "\n".join(tex[a - 1:b])}

    out = []
    for x in raw:
        iid = x["id"]
        if x.get("kind") not in CLAIM_KINDS:
            fail(f"{iid}: kind {x.get('kind')!r} is none of {', '.join(CLAIM_KINDS)}")
        st = passage(iid, x["statement"], "statement")
        first = st["text"].lstrip()
        if not first.startswith("\\begin{" + x["kind"]) or "\\label{" + x["label"] + "}" not in st["text"]:
            fail(f"{iid}: statement lines {st['line_start']}-{st['line_end']} do not open \\begin{{{x['kind']}}} "
                 f"with \\label{{{x['label']}}}")
        proofs = []
        for p in x.get("proofs") or []:
            q = passage(iid, p, "proof")
            head = q["text"].lstrip()
            # a proof environment, a "Proof of" subsection, or a subsection that opens "This subsection proves ..." (or "gives the
            # proof of ...")
            body = [ln for ln in head.splitlines()[1:] if ln.strip()]
            proves = (re.match(r"\\(sub)*section\*?\{", head) and body
                      and re.match(r"\s*This subsection (?:proves|gives the proof of)\b", body[0]))
            if not (head.startswith("\\begin{proof}") or re.match(r"\\(sub)*section\*?\{Proof", head) or proves):
                fail(f"{iid}: proof lines {q['line_start']}-{q['line_end']} open no proof")
            proofs.append(q)
        for u in x.get("uses") or []:
            if u not in ids:
                fail(f"{iid}: uses {u}, which is no claim of this edition")
        out.append({**x, "statement": st, "proofs": proofs})
    return out


def claim_pins(ed):
    """The claims file's pins ({key: {path, sha256}}), checked with the statements' pins."""
    p = ed.data_path("claims", "edition/claims.json")
    return json.loads(p.read_text()).get("pins", {}) if p.exists() else {}


def place_added(sittings, closing):
    """Each added item goes into the sitting of the item it follows, right after it."""
    for x in closing:
        if x.get("role") != "added":
            continue
        s_ = next((s_ for s_ in sittings if x.get("after") in s_["items"]), None)
        if not s_:
            fail(f"{x['id']}: `after: {x.get('after')}` names no item in the reading order")
        s_["items"].insert(s_["items"].index(x["after"]) + 1, x["id"])


def closing_sitting(ed, sittings, closing):
    """The closing item's own last sitting."""
    K = (ed.cfg.get("page") or {}).get("conclusion") or {}
    concl = next(x for x in closing if x.get("role") != "added")
    return {"n": max([s["n"] for s in sittings] or [0]) + 1, "minutes": int(K.get("minutes", 20)),
            "title": K.get("sitting_title") or K.get("title", "the theorem, assembled"), "items": [concl["id"]],
            "read": K.get("read", ""), "todo": K.get("todo") or []}


def defining_items(st):
    out = {}
    for s_ in st["statements"]:
        m = re.search(r"defining equation of (\w+)", s_["lean_name"]) if s_["kind"] == "example" else None
        if m:
            out.setdefault(m.group(1), []).append(s_["id"])
    return out


def check_dependency_order(st, sittings, ed=None):
    """No statement may come before the defining equation of a definition it uses. In a scoped edition, a definition
    whose defining item is the other edition's is read there."""
    sitting_of = {i: s_["n"] for s_ in sittings for i in s_["items"]}
    defined_by = {k: v[0] for k, v in defining_items(st).items()}
    for s_ in st["statements"]:
        for name in s_.get("definitions_used") or []:
            src = defined_by.get(name)
            if src and ed is not None and ed.out_of_scope(src):
                continue
            if src and src != s_["id"] and sitting_of[src] > sitting_of[s_["id"]]:
                fail(f"{s_['id']} (sitting {sitting_of[s_['id']]}) uses {name}, whose defining equation {src} "
                     f"comes later (sitting {sitting_of[src]})")


# Where a passage sits, not what it says: line spans, pages, page checks, and file hashes. A record's fingerprint leaves
# these out, so an edit elsewhere in the paper or a Lean file stales only the items whose own text changed.
LOCATION_KEYS = frozenset({"line_start", "line_end", "page", "page_end", "pages", "aux_page", "page_checks",
                           "page_is_range_between_neighbouring_lines", "tex_file", "tex_sha256", "file_sha256",
                           "sha256", "label_line", "record_sha256"})


def record_content(x):
    """A record without its location fields, recursively."""
    if isinstance(x, dict):
        return {k: record_content(v) for k, v in x.items() if k not in LOCATION_KEYS}
    if isinstance(x, list):
        return [record_content(v) for v in x]
    return x


def fingerprints(st, definitions, others, bridges=None, claims=(), written=None):
    """What a reviewer judges on each item: the frozen statement, the text of every definition it uses and each paper
    passage; for interface, hypothesis and unformalized items, the whole record without its location fields (line
    spans, pages, file hashes); and the text of every declaration in the item's formal bridge. Never Lean proofs, and
    not the reading aids of statement items. A proof claim is the exception that judges a proof: its parts are the
    statement's text, each proof's text and the rest of its record, without its locations, the paper's number for it
    or its claims-table rows, so a draft that only moves or renumbers results leaves the marks standing; when a
    bridge shows its Lean statement, that text; and its written statement (edition.yaml `written`), which the reader
    compares with the Lean. A mark made against another fingerprint is stale."""
    def fh(x):
        return hashlib.sha256(json.dumps(x, sort_keys=True, ensure_ascii=False).encode()).hexdigest()[:16]
    bridged = (bridges or {}).get("items", {})

    def add_bridge(iid, parts):
        for block in bridged.get(iid, []):
            for d in block["decls"]:
                parts["bridge " + d["name"]] = fh(d["text"])
        return parts
    out = {}
    for s_ in st["statements"]:
        parts = {"the Lean statement": fh(s_["lean"]["text"])}
        for name in s_.get("definitions_used") or []:
            if name in definitions:
                parts["definition " + name] = fh(definitions[name]["text"])
        for pa in s_.get("paper_anchors") or []:
            parts["paper passage " + pa["anchor"]] = fh(st["anchors"][pa["anchor"]]["text"])
        for i, p in enumerate(s_.get("published") or []):
            parts[f"published statement {i + 1}"] = fh({k: p.get(k, "") for k in ("source", "number", "quotation")})
        parts = add_bridge(s_["id"], parts)
        out[s_["id"]] = {"fp": fh(parts), "parts": parts}
    for x in others:
        parts = add_bridge(x["id"], {"the item's record": fh(record_content(x))})
        out[x["id"]] = {"fp": fh(parts), "parts": parts}
    for x in claims:
        parts = {"the statement": fh(x["statement"]["text"])}
        for i, p in enumerate(x["proofs"]):
            parts["the proof" if len(x["proofs"]) == 1 else f"proof {i + 1}"] = fh(p["text"])
        # the rest of the record (id, label, kind, title, uses), without the paper's number, which a renumbering draft
        # changes, or the claims-table rows, whose status is the author's registry and not what the reader judges
        parts["the item's record"] = fh(record_content({k: v for k, v in x.items()
                                                        if k not in ("statement", "proofs", "number", "claims")}))
        parts = add_bridge(x["id"], parts)  # a Lean statement shown beside the result is judged with it
        w = ((written or {}).get("items") or {}).get(x["id"])
        if w:
            parts["the written statement"] = fh(w["blocks"])
        out[x["id"]] = {"fp": fh(parts), "parts": parts}
    return out


DECL_START = re.compile(r"^ ?(?:@\[[^\]]*\]\s*)?(?:(?:noncomputable|private|protected)\s+)*"
                        r"(?:def|theorem|lemma|abbrev|structure|instance|inductive|class)\s+(\S+)")
TOP_LEVEL = re.compile(r"^ ?(?:/--|/-!|@\[|noncomputable\b|private\b|protected\b|def\b|theorem\b|lemma\b|abbrev\b|"
                       r"structure\b|instance\b|inductive\b|class\b|example\b|end\b|namespace\b|section\b|variable\b|"
                       r"open\b|#)")


def lean_decl(lines, name):
    """Declaration `name` with the doc comment just above it, up to the next top-level command: (first line, last
    line, text), 1-based. A dotted name matches exactly; an undotted one also matches the last component. Top-level
    commands may be indented by one space, as some frozen challenge files are."""
    idx = None
    for i, line in enumerate(lines):
        m = DECL_START.match(line)
        if m and (m.group(1) == name or ("." not in name and m.group(1).split(".")[-1] == name)):
            idx = i
            break
    if idx is None:
        return None
    start = idx
    j = idx - 1
    if j >= 0 and lines[j].rstrip().endswith("-/"):
        while j >= 0:
            t = lines[j].lstrip()
            if t.startswith("/--"):
                start = j
                break
            if t.startswith("/-") or (j < idx - 1 and lines[j].rstrip().endswith("-/")):
                break
            j -= 1
    end = idx + 1
    while end < len(lines) and not TOP_LEVEL.match(lines[end]):
        end += 1
    while end > idx + 1 and not lines[end - 1].strip():
        end -= 1
    return start + 1, end, "\n".join(lines[start:end])


def load_bridges(ed, known):
    """Formal bridges (edition.yaml `bridges`): Lean declarations shown verbatim on an item, each file pinned by hash.

    A `transcription` block is the cited source's definitions as Lean states them, which the reader checks against
    the source; a `theorem` block is the proved statement that ties the item to them. Their text is part of the item's
    fingerprint, so a mark made before a bridge was added or changed is stale. `status` gives dated statuses of items
    that are not interface items, such as an unformalized step that has since been formalized."""
    br = ed.cfg.get("bridges")
    if not br:
        return None
    if br.get("file"):  # the bridges in a JSON file of the edition (a generated bridge); keys in edition.yaml win
        loaded = json.loads(ed.path(br["file"]).read_text())
        br = {**loaded, **{k: v for k, v in br.items() if k != "file"}}
    pins = br.get("pins") or {}
    files = {}

    def lines_of(f):
        if f not in files:
            if f not in pins:
                fail(f"bridge file {f} has no pin")
            p = ed.rpath(f)
            if not p.is_file() or sha(p) != pins[f]:
                fail(f"bridge file {f} does not match its pin")
            files[f] = p.read_text().splitlines()
        return files[f]
    items = {}
    for iid, blocks in (br.get("items") or {}).items():
        if ed.out_of_scope(iid):
            continue
        if iid not in known:
            fail(f"bridges for unknown item {iid}")
        out = []
        for b in blocks:
            if b.get("role") not in ("transcription", "theorem"):
                fail(f"{iid}: a bridge block's role is transcription or theorem")
            decls = []
            for name in b.get("decls") or []:
                got = lean_decl(lines_of(b["file"]), name)
                if got is None:
                    fail(f"{iid}: no declaration {name} in {b['file']}")
                text = got[2]
                if b["role"] == "theorem":  # the statement only: fingerprints never cover proofs
                    for sep in (":= by", ":= sorry"):  # a proof, or a frozen challenge's placeholder
                        if sep in text:
                            text = text[:text.index(sep)].rstrip()
                            break
                decls.append({"name": name, "file": b["file"], "line_start": got[0], "line_end": got[1], "text": text})
            if b.get("pair") and (b["role"] != "transcription" or len(decls) != 1 or b.get("group")):
                fail(f"{iid}: the block shown beside the written statement (`pair`) is one transcribed declaration")
            out.append({"role": b["role"], "label": b.get("label"), "note": b.get("note"), "group": b.get("group"),
                        "pair": bool(b.get("pair")), "decls": decls})
        if sum(1 for b in out if b["pair"]) > 1:
            fail(f"{iid}: more than one bridge block is marked `pair`")
        items[iid] = out
    status = {k: v for k, v in (br.get("status") or {}).items() if not ed.out_of_scope(k)}
    for iid in status:
        if iid not in known:
            fail(f"bridge status for unknown item {iid}")
    return {"title": br.get("title", "Formal bridge"), "intro": br.get("intro", ""), "pair_tag": br.get("pair_tag"),
            "more": br.get("more"), "items": items, "status": status}


def load_written(ed, claim_ids):
    """Written statements of proof claims (edition.yaml `written: {file}`): each result's statement set for the page,
    drawn beside its Lean statement in the narration player's serif. A JSON file of the edition gives `note` and
    `items: {id: {tag, blocks}}`; a block is `{"p": segments}`, `{"display": tex, "tag"?}` or
    `{"list": [{"label", "blocks"}]}`, and a segment `["t", text]`, `["m", tex]` or `["em", segments]`. The producer sets
    them from the paper's source and checks them; the build checks their shape and that each names a claim."""
    w = ed.cfg.get("written")
    if not w:
        return None
    data = json.loads(ed.path(w["file"]).read_text()) if w.get("file") else {}
    data = {**data, **{k: v for k, v in w.items() if k != "file"}}

    def segs(ss, iid):
        if not isinstance(ss, list):
            fail(f"written {iid}: segments are a list")
        for sg in ss:
            if not (isinstance(sg, list) and len(sg) == 2 and sg[0] in ("t", "m", "em")):
                fail(f"written {iid}: a segment is [\"t\"|\"m\"|\"em\", value]")
            if sg[0] == "em":
                segs(sg[1], iid)
            elif not isinstance(sg[1], str):
                fail(f"written {iid}: a text or mathematics segment is a string")

    def blocks(bs, iid):
        if not isinstance(bs, list) or not bs:
            fail(f"written {iid}: blocks are a nonempty list")
        for b in bs:
            if "p" in b:
                segs(b["p"], iid)
            elif "display" in b:
                if not isinstance(b["display"], str):
                    fail(f"written {iid}: a display is a string")
            elif "list" in b:
                for it in b["list"]:
                    if not isinstance(it.get("label"), str):
                        fail(f"written {iid}: a list item has a label")
                    blocks(it.get("blocks"), iid)
            else:
                fail(f"written {iid}: a block is a paragraph, a display or a list")
    items = {}
    for iid, x in (data.get("items") or {}).items():
        if ed.out_of_scope(iid):
            continue
        if iid not in claim_ids:
            fail(f"written statement for {iid}, which is no proof claim")
        blocks(x.get("blocks"), iid)
        items[iid] = {"tag": x.get("tag") or "Written statement", "blocks": x["blocks"]}
    return {"note": data.get("note", ""), "items": items}


DECL_RE = re.compile(r"^ ?(?:@\[[^\]]*\]\s*)?(?:private |protected )?(?:theorem|lemma) ([^\s(:\[{]+)")


def solution_decls(ed, by_location=None):
    """Every theorem or lemma in the solution modules: name -> (file, line, proof text, comments stripped), the first
    found for each short name. Given a dict `by_location`, also fill it with (file, line) -> the same tuple for every
    declaration, so that two declarations sharing a short name in different namespaces stay apart."""
    sol_dir = ed.get("lean", "solution_dir")
    if not sol_dir:
        return {}
    lean = ed.lean_root
    dirs = [sol_dir] if isinstance(sol_dir, str) else list(sol_dir)
    pattern = ed.get("lean", "solution_glob", default="*.lean")
    # an entry that is a file (a layer kept in one module) is read as itself; a directory is searched with the glob
    files = [f for d in dirs for f in ([lean / d] if (lean / d).is_file() else sorted((lean / d).glob(pattern)))]
    out = {}
    for f in files:
        text = re.sub(r"/-.*?-/", lambda m: "\n" * m.group(0).count("\n"), f.read_text(), flags=re.S)
        lines = [re.sub(r"--.*", "", l) for l in text.splitlines()]
        # a declaration may be indented by one space (lean_tp's DimerTop2Graph has one), as DECL_START allows
        starts = [i for i, l in enumerate(lines) if re.match(r"^ ?(?:@\[|private |protected |noncomputable |theorem |lemma |def |abbrev |instance |structure |inductive |end |namespace |section |/-)", l)]
        for idx, i in enumerate(starts):
            m = DECL_RE.match(lines[i])
            if not m:
                continue
            j = next((t for t in starts if t > i), len(lines))
            block = "\n".join(lines[i:j])
            by = ":= by" in block
            # a tactic proof follows the first `:= by`; a term proof follows the last `:=` (a `let` in the statement
            # has its own `:=`)
            proof = block.split(":= by", 1)[1] if by else block.rsplit(":=", 1)[-1]
            ent = (str(f.relative_to(lean)), i + 1, proof, by)
            out.setdefault(m.group(1).split(".")[-1], ent)
            if by_location is not None:
                by_location[ent[:2]] = ent
    return out


def handoff(proof, by, decls):
    """The solution lemma a proof hands off to: the first `exact NAME` of a tactic proof, or the head of a term
    proof, when NAME is a lemma of the solution modules."""
    m = re.search(r"^\s*exact [⟨(\s]*([A-Za-z_][\w'.]*)", proof, flags=re.M) if by else \
        re.match(r"[⟨(\s]*([A-Za-z_][\w'.]*)", proof)
    name = m.group(1).split(".")[-1] if m else None
    return name if name in decls else None


def proof_uses(ed, st, proofs, depth=4):
    """For each frozen theorem, the other frozen items its proof reaches through the solution's own lemmas (a
    textual scan of the proofs, comments stripped, at most `depth` lemmas deep), each with the chain of lemmas; and
    the reverse. An item is reached through its proved declaration or the lemma that declaration hands off to."""
    decls = solution_decls(ed)
    if not decls:
        return {}
    def pure_handoff(name, core):
        """The declaration's whole proof is one direct application of `core` (`exact core args` or `core args`),
        so `core` stands for the item. Not when `core` is only the head of a projection, a pair or a longer proof."""
        _, _, proof, by = decls[name]
        lines = [l for l in proof.splitlines() if l.strip()]
        if not lines:
            return False
        ind = len(lines[0]) - len(lines[0].lstrip())
        head = lines[0].strip()
        if by:
            if not head.startswith("exact "):
                return False
            head = head[len("exact "):].lstrip()
        return bool(re.match(re.escape(core) + r"(\s|$)", head)) and \
            all(len(l) - len(l.lstrip()) > ind for l in lines[1:])

    owner = {}
    for s_ in st["statements"]:
        if s_["kind"] not in THEOREM_KINDS:
            continue
        pf = proofs.get(s_["lean_name"]) or {}
        name = s_["lean_name"].split(".")[-1]
        owner.setdefault(name, s_["id"])
        if pf.get("core") and pure_handoff(name, pf["core"]["name"]):
            owner.setdefault(pf["core"]["name"], s_["id"])
    token = re.compile(r"[A-Za-z_][A-Za-z0-9_']*")
    uses = {}
    for s_ in st["statements"]:
        if s_["kind"] not in THEOREM_KINDS:
            continue
        me = s_["id"]
        start = [s_["lean_name"].split(".")[-1]]
        pf = proofs.get(s_["lean_name"]) or {}
        if pf.get("core") and owner.get(pf["core"]["name"]) == me:
            start.append(pf["core"]["name"])
        seen = set(start)
        frontier = [(start[0], [])] + [(nm, [nm]) for nm in start[1:]]
        found = {}
        for _ in range(depth):
            nxt = []
            for nm, path in frontier:
                if nm not in decls:
                    continue
                for tok in dict.fromkeys(token.findall(decls[nm][2])):
                    if tok in seen or tok not in decls:
                        continue
                    seen.add(tok)
                    other = owner.get(tok)
                    if other and other != me:
                        found.setdefault(other, path + [tok])
                    else:
                        nxt.append((tok, path + [tok]))
            frontier = nxt
        uses[me] = [{"item": k, "via": [{"name": n, "file": decls[n][0], "line": decls[n][1]} for n in v]}
                    for k, v in sorted(found.items())]
    used_by = {}
    for k, v in uses.items():
        for u in v:
            used_by.setdefault(u["item"], []).append({"item": k, "via": u["via"]})
    return {"uses": uses, "used_by": used_by}


def find_proofs(ed, st):
    """For each frozen theorem, the proved declaration in the solution modules and the lemma it hands off to (found
    inside that declaration only). A record's `solution` ({file, line}, file relative to lean.root), when given,
    names the declaration; otherwise it is looked up by the theorem's short name."""
    at = {}
    decls = solution_decls(ed, at)
    if not decls:
        return {}
    proofs = {}
    for s_ in st["statements"]:
        if s_["kind"] not in THEOREM_KINDS or s_.get("status") in UNPROVED:
            continue
        name = s_["lean_name"].split(".")[-1]
        sol = s_.get("solution") or {}
        if sol.get("file") and sol.get("line"):
            if (sol["file"], sol["line"]) not in at:
                fail(f"{s_['id']}: no declaration at its recorded solution {sol['file']}:{sol['line']}")
            f, line, proof, by = at[(sol["file"], sol["line"])]
        elif name not in decls:
            fail(f"no solution declaration for {name}")
        else:
            f, line, proof, by = decls[name]
        ent = {"file": f, "line": line}
        core = handoff(proof, by, decls)
        if core and core != name:
            ent["core"] = {"name": core, "file": decls[core][0], "line": decls[core][1]}
        proofs[s_["lean_name"]] = ent
    return proofs


def load_diagrams(ed):
    """Diagrams drawn from Lean's output, each checked against the Lean output its directory pins."""
    notes = ed.get("diagrams", "notes", default={}) or {}
    cites = ed.get("diagrams", "cites", default={}) or {}
    # `diagrams.playground: {source, installed, install}`: a Lean file that draws the diagrams live (ProofWidgets
    # `#html`), with a section `/-! ## <diagram id>` for each one it draws; the diagram links to that line.
    pg = ed.get("diagrams", "playground", default=None)
    play_lines, play = [], None
    if pg:
        src = ed.rpath(pg["source"])
        if not src.is_file():
            fail(f"diagrams.playground: no file {pg['source']}")
        play_lines = src.read_text().splitlines()
        inst = Path(pg["installed"]).expanduser() if pg.get("installed") else None
        play = {"source": pg["source"], "installed": str(inst) if inst else None,
                "available": bool(inst and inst.is_file()), "install": pg.get("install", "")}
    out = []
    for pk in ed.get("diagrams", "packets", default=[]) or []:
        dp = ed.path(pk["dir"])
        meta = json.loads((dp / "diagrams.json").read_text())
        if sha(ed.path(pk["output"])) != meta["source_output_sha256"]:
            fail(f"{pk['dir']}: diagrams drawn from a different Lean output than the one pinned")
        for d in meta["diagrams"]:
            if ed.scope() and all(ed.out_of_scope(i) for i in d["items"]):
                continue   # a diagram of the other edition's items
            svg = (dp / d["file"]).read_text()
            if not svg.lstrip().startswith("<svg") or "<script" in svg.lower():
                fail(f"diagram {d['id']}: not a plain SVG")
            out.append({"id": d["id"], "caption": d["caption"], "items": [i for i in d["items"] if not ed.out_of_scope(i)],
                        "example": d["example"],
                        "lines": len(d["lean_lines"]), "svg": svg, "note": notes.get(d["id"]),
                        "cites": d.get("cites") or cites.get(d["id"], []),
                        "play_line": next((i for i, l in enumerate(play_lines, 1)
                                           if re.match(r"/-! ## " + re.escape(d["id"]) + r"\b", l)), None)})
    return {"items": out, "playground": play} if play else out


def load_related(ed, known, sittings=()):
    """Related material for each item, such as chapters of an exposition video (edition.yaml `related`).

    `sittings` maps a sitting's number to the media key of its whole lecture, shown on the sitting's page.

    `watch_along: true` gives each media its timeline, [{t, items}] in chapter order, so the page can play a sitting's
    lecture beside the items and keep the two together. `blocks` names a JSON file, {"media": {key: {item: [{t, name}]}}},
    giving the moment each of an item's separate Lean blocks (by declaration name) comes on screen; each time must fall
    inside a chapter of that item.

    Media are local files served by the edition server at media/<key><suffix>; a link names a chapter by its title,
    resolved to a time from the media's chapters file, so a retimed or renamed chapter fails the build instead of
    pointing at the wrong moment."""
    rel = ed.cfg.get("related")
    if not rel:
        return None
    media = {}
    for key, m in (rel.get("media") or {}).items():
        if not re.fullmatch(r"[a-z0-9-]+", key):
            fail(f"related media key {key!r}: use lower-case letters, digits and '-'")
        path = ed.rpath(m["path"]) if m.get("path") else None
        chapters, duration, timeline = {}, None, []
        if m.get("chapters"):
            record = json.loads(ed.rpath(m["chapters"]).read_text())
            duration = record.get("duration")
            for c in record.get("chapters", []):
                t = round(float(c["t"] if "t" in c else c["start"]), 2)  # either spelling of the start
                chapters[c["title"].strip()] = t
                # The items a chapter is about: its own list, else the id its title starts with ("S001 · name").
                named = c.get("items") if c.get("items") is not None else [c["title"].split(" \u00b7")[0].strip()]
                timeline.append({"t": t, "items": [i for i in named if i in known and not ed.out_of_scope(i)]})
        media[key] = {"title": m["title"], "url": m.get("url"), "series": m.get("series"),
                      "available": bool(path and path.is_file()), "suffix": path.suffix if path else "",
                      "duration": duration, "chapters": chapters}
        if rel.get("watch_along"):
            media[key]["timeline"] = timeline
    if rel.get("blocks") and rel.get("watch_along"):
        given = json.loads(ed.path(rel["blocks"]).read_text()).get("media") or {}   # beside edition.yaml
        for key, per_item in given.items():
            if key not in media:
                fail(f"related blocks: unknown media {key}")
            T, out = media[key]["timeline"], {}
            for iid, blocks in per_item.items():
                spans = [(c["t"], T[j + 1]["t"] if j + 1 < len(T) else float("inf")) for j, c in enumerate(T) if iid in c["items"]]
                if not spans:
                    fail(f"related blocks: {iid} has no chapter in {key}")
                for b in blocks:
                    if not any(a <= b["t"] < z for a, z in spans):
                        fail(f"related blocks: {iid} {b['name']} at {b['t']} s is outside its chapters in {key}")
                out[iid] = sorted(({"t": round(float(b["t"]), 2), "name": b["name"]} for b in blocks), key=lambda b: b["t"])
            media[key]["blocks"] = out
    numbers = {s["n"] for s in sittings}
    lectures = {}
    for n, key in (rel.get("sittings") or {}).items():
        if n not in numbers:
            fail(f"related lecture for unknown sitting {n}")
        if key not in media:
            fail(f"sitting {n}: unknown related media {key}")
        lectures[str(n)] = key
    items = {}
    for iid, links in (rel.get("items") or {}).items():
        if ed.out_of_scope(iid):
            continue
        if iid not in known:
            fail(f"related links for unknown item {iid}")
        out = []
        for ln in links:
            if "media" in ln:
                m = media.get(ln["media"])
                if m is None:
                    fail(f"{iid}: unknown related media {ln['media']}")
                t = ln.get("t")
                if ln.get("chapter") is not None:
                    if ln["chapter"] not in m["chapters"]:
                        fail(f"{iid}: no chapter {ln['chapter']!r} in {ln['media']}")
                    t = m["chapters"][ln["chapter"]]
                out.append({"media": ln["media"], "chapter": ln.get("chapter"), "t": t, "note": ln.get("note")})
            elif "url" in ln:
                out.append({"url": ln["url"], "label": ln.get("label", ln["url"]), "note": ln.get("note")})
            else:
                fail(f"{iid}: a related link needs media or url")
        items[iid] = out
    for m in media.values():
        m.pop("chapters")
    return {"title": rel.get("title", "Related"), "intro": rel.get("intro", ""), "media": media, "items": items,
            "sittings": lectures, "watch_along": bool(rel.get("watch_along"))}


EXPLORE_INCLUDE = ("*.html", "*.js", "*.css", "*.json", "*.svg", "*.png", "*.jpg", "*.woff2")
EXPLORE_EXCLUDE = ("check_*", "*.cjs", "*.py", "README*")


def load_explore(ed, known, out_dir):
    """An interactive explorer shown inside items (edition.yaml `explore`): a static web app, such as a viewer of the
    paper's objects, copied into the page at explore/ and opened in a panel at the scene each item names.

    Items link to scenes: `items` (inline) and `items_file` (JSON `{"items": {...}}`, relative to root) give, for an
    item id, a list of `{scene, label, note}`. The panel loads `explore/<entry>?<embed>#scene=<scene>` (or
    `#item=<id>` when a link names no scene) in a frame when opened, and links the full app in a new tab. The copy is
    a reading aid, outside every fingerprint; its SHA-256 over paths and bytes is shown, so a reader can tell which
    version of the app they used."""
    ex = ed.cfg.get("explore")
    if not ex:
        return None
    src = ed.rpath(ex["dir"])
    entry = ex.get("entry", "index.html")
    if not (src / entry).is_file():
        fail(f"explore: no {entry} in {ex['dir']}")
    links = {}
    for iid, ln in (ex.get("items") or {}).items():
        links.setdefault(iid, []).extend(ln)
    if ex.get("items_file"):
        for iid, ln in (json.loads(ed.rpath(ex["items_file"]).read_text()).get("items") or {}).items():
            links.setdefault(iid, []).extend(ln)
    items = {}
    for iid, ln in links.items():
        if ed.out_of_scope(iid):
            continue
        if iid not in known:
            fail(f"explore links for unknown item {iid}")
        out = []
        for x in ln:
            scene = x.get("scene")
            if scene is not None and not re.fullmatch(r"[A-Za-z0-9_.:-]+", str(scene)):
                fail(f"{iid}: explore scene {scene!r}: use letters, digits and _ . : -")
            out.append({"scene": scene, "label": x.get("label") or scene or iid, "note": x.get("note")})
        items[iid] = out
    include = tuple(ex.get("include") or EXPLORE_INCLUDE)
    exclude = tuple(ex.get("exclude") or EXPLORE_EXCLUDE)
    files = sorted(f for f in src.rglob("*") if f.is_file()
                   and any(f.match(p) for p in include) and not any(f.match(p) for p in exclude))
    if (src / entry) not in files:
        fail(f"explore: {entry} is left out by the include and exclude patterns")
    dst = out_dir / "explore"
    if dst.exists():
        shutil.rmtree(dst)
    digest = hashlib.sha256()
    for f in files:
        rel = f.relative_to(src)
        (dst / rel).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(f, dst / rel)
        digest.update(str(rel).encode() + b"\0" + f.read_bytes() + b"\0")
    return {"title": ex.get("title", "Explore"), "intro": ex.get("intro", ""), "entry": entry,
            "embed": ex.get("embed", "embed=1"), "height": int(ex.get("height", 560)),
            "public": bool(ex.get("public", False)), "overview": ex.get("overview", ""), "items": items, "files": len(files), "sha256": digest.hexdigest()}


NARRATED_INCLUDE = EXPLORE_INCLUDE + ("*.opus", "*.ogg", "*.mp3")
NARRATED_EXCLUDE = EXPLORE_EXCLUDE + ("*.md",)


def load_narrated(ed, known, out_dir):
    """Narrated pages for items (edition.yaml `narrated`): static pages, one per item, each comparing the item's written
    statement with its Lean text in voiced beats, played in a panel beside the page.

    `copy` lists folders (relative to root), each copied to narrated/<the same path>, so the pages' own relative links
    to a shared player or an explainer hold in the copy. `items_file` (JSON `{"items": {ID: {page, label, seconds}}}`,
    relative to root) names each item's page, relative to root and inside a copied folder. The copy is a reading aid,
    outside every fingerprint; its SHA-256 over paths and bytes is shown."""
    nr = ed.cfg.get("narrated")
    if not nr:
        return None
    roots = [ed.rpath(c) for c in nr.get("copy") or []]
    for c, r in zip(nr.get("copy") or [], roots):
        if not r.is_dir():
            fail(f"narrated: no folder {c}")
    base = ed.rpath(".").resolve()
    given = json.loads(ed.rpath(nr["items_file"]).read_text()).get("items") or {} if nr.get("items_file") else {}
    items = {}
    for iid, x in {**given, **(nr.get("items") or {})}.items():
        if ed.out_of_scope(iid):
            continue
        if iid not in known:
            fail(f"narrated page for unknown item {iid}")
        page = ed.rpath(x["page"]).resolve()
        if not page.is_file() or not any(page.is_relative_to(r.resolve()) for r in roots):
            fail(f"{iid}: narrated page {x['page']} is missing or outside the copied folders")
        items[iid] = {"page": "narrated/" + page.relative_to(base).as_posix(), "label": x.get("label") or iid,
                      "seconds": x.get("seconds"), "base": x.get("base")}
        # a row-by-row narration: the item's written-and-Lean rows are its left column, in this order (definition names)
        if "rows" in x:
            if not isinstance(x["rows"], list) or not x["rows"] or not all(isinstance(r, str) and r for r in x["rows"]):
                fail(f"{iid}: narrated rows must list the item's definition names")
            items[iid]["rows"] = list(x["rows"])
    include = tuple(nr.get("include") or NARRATED_INCLUDE)
    exclude = tuple(nr.get("exclude") or NARRATED_EXCLUDE)
    # `player.at`: the engine's own player, written to this folder of the copy, where the pages' relative links look for
    # it; a file the copied folders hold at one of its names gives way to the engine's.
    at = None
    if nr.get("player") is not None:
        pl = nr["player"]
        if not isinstance(pl, dict) or not isinstance(pl.get("at"), str) or not pl["at"]:
            fail("narrated.player: `at`, the folder (relative to root) where the pages look for the player, is required")
        at_dir = ed.rpath(pl["at"]).resolve()
        if not at_dir.is_relative_to(base):
            fail(f"narrated.player: {pl['at']} is outside the edition's root")
        at = at_dir.relative_to(base)
    placed = {at / rel for _, rel in narrated_player_files()} if at is not None else set()
    dst = out_dir / "narrated"
    if dst.exists():
        shutil.rmtree(dst)
    digest, n = hashlib.sha256(), 0
    for r in roots:
        for f in sorted(f for f in r.rglob("*") if f.is_file()
                        and any(f.match(p) for p in include) and not any(f.match(p) for p in exclude)):
            rel = f.resolve().relative_to(base) if not f.is_symlink() else f.parent.resolve().relative_to(base) / f.name
            if rel in placed:
                continue
            (dst / rel).parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(f, dst / rel)
            digest.update(str(rel).encode() + b"\0" + f.read_bytes() + b"\0")
            n += 1
    for src, rel in narrated_player_files() if at is not None else ():
        (dst / at / rel).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(src, dst / at / rel)
        digest.update(str(at / rel).encode() + b"\0" + src.read_bytes() + b"\0")
        n += 1
    # `inline`: the narration plays in the item's page itself, its explainer floating beside the statements, through a
    # player script in the copied folders that defines NarratedPlayer.inline(host, {page, play, onState}).
    inline = None
    if nr.get("inline"):
        il = nr["inline"] if isinstance(nr["inline"], dict) else {}   # `inline: true`: every item, the placed player
        if il.get("player"):
            named = ed.root / il["player"]   # not rpath, which resolves links
            player = named.resolve()
            # the placed player, named where the pages find it, which may hold links to the engine's files
            engine = at is not None and named.parent.resolve() / named.name == base / at / "player.js"
            if not engine and (not player.is_file() or not any(player.is_relative_to(r.resolve()) for r in roots)):
                fail(f"narrated.inline: player {il['player']} is missing or outside the copied folders")
            if engine:
                player = base / at / "player.js"
        elif at is not None:
            player = base / at / "player.js"
        else:
            fail("narrated.inline: name the player (`inline.player`), or place the engine's with `narrated.player`")
        only = il.get("items")
        if only is not None:
            for iid in only:
                if iid not in items and not ed.out_of_scope(iid):
                    fail(f"narrated.inline: {iid} has no narrated page")
        # The player's address carries the copied files' hash, so a browser that cached an older player loads the new
        # one after a rebuild.
        inline = {"player": "narrated/" + player.relative_to(base).as_posix() + "?v=" + digest.hexdigest()[:12],
                  "items": None if only is None else [i for i in only if i in items]}
    return {"title": nr.get("title", "Narrated"), "intro": nr.get("intro", ""), "none": nr.get("none", ""), "items": items, "files": n,
            "sha256": digest.hexdigest(), "inline": inline}


def load_source_crops(ed, known):
    """Crops of the cited papers (`editions rebuild ED --crops`, module sourcecrops): {crops: {key: {file}}, figures:
    [{source, page, title, items, file}]}. Reading aids, outside every fingerprint."""
    f = ed.output / "source_crops.json"
    if not f.exists():
        return None
    sc = json.loads(f.read_text())
    # The words come from edition.yaml as it now reads (a crop is matched by source, page and box), so a retitled
    # figure or a changed item list shows without cropping again.
    current = {(x.get("source"), x.get("page"), tuple(x.get("bbox") or ())): x for x in ed.cfg.get("source_figures") or []}
    figures = []
    for fig in sc.get("figures") or []:
        now = current.get((fig.get("source"), fig.get("page"), tuple(fig.get("bbox") or ())))
        if now:
            fig.update({k: now[k] for k in ("title", "items", "number", "note") if k in now})
        if ed.scope():
            fig["items"] = [i for i in fig.get("items") or [] if not ed.out_of_scope(i)]
            if not fig["items"]:
                continue   # a figure of the other edition's items
        figures.append(fig)
        unknown = [i for i in fig.get("items") or [] if i not in known and i != "overview"]
        if unknown:
            fail(f"source figure {fig.get('title')}: unknown items {unknown}")
    return {"crops": sc.get("crops") or {}, "figures": figures}


def load_local_papers(ed, out_dir):
    """Cited papers tracked in the repository (edition.yaml `local_papers`) and their crops (`editions rebuild --crops`,
    crops.py --local): {papers: {source: {pdf, tex}}, crops: {source + "\\x01" + "L<start>-<end>": {pages, files}}}. Each
    paper's PDF is copied beside the page as papers/<slug>.pdf. Reading aids, outside every fingerprint."""
    from .crops import local_slug
    papers = ed.cfg.get("local_papers") or []
    if not papers:
        return None
    f = ed.output / "local_crops.json"
    got = json.loads(f.read_text()) if f.exists() else {}
    out = {"papers": {}, "crops": {}}
    for lp in papers:
        pdf = ed.rpath(lp["pdf"])
        if not pdf.is_file():
            fail(f"local paper: no PDF {lp['pdf']}")
        (out_dir / "papers").mkdir(exist_ok=True)
        dst = out_dir / "papers" / (local_slug(lp["source"]) + ".pdf")
        if not dst.is_file() or dst.read_bytes() != pdf.read_bytes():
            shutil.copy(pdf, dst)
        # The paper's own file and the files it \inputs that entries cite by their own path (`inputs`): one PDF.
        for src in [lp["source"]] + list(lp.get("inputs") or []):
            out["papers"][src] = {"pdf": "papers/" + dst.name, "tex": str(ed.rpath(src))}
            for key, rec in (got.get(src) or {}).items():
                out["crops"][src + "\x01" + key] = {"pages": rec["pages"], "files": rec["files"]}
    return out


def paper_names(ed):
    """The cited papers' names for the overview's table of papers: {source: {short, title}}, keyed as the published
    entries cite them. From `sources.papers` (an arXiv id), `local_papers` (a .tex path; `short` defaults to the file's
    name) and `sources.cited` (any other source text, such as a book, mapped to `{short, title}`)."""
    out = {}
    for k, v in ed.sources().items():
        out[k] = {"short": v.get("short") or k, "title": v.get("title") or ""}
    for lp in ed.cfg.get("local_papers") or []:
        for src in [lp["source"]] + list(lp.get("inputs") or []):
            out[src] = {"short": lp.get("short") or Path(lp["source"]).name, "title": lp.get("title") or ""}
    for k, v in (ed.get("sources", "cited", default={}) or {}).items():
        if not isinstance(v, dict) or not v.get("short"):
            fail(f"sources.cited: {k!r} needs a `short` name")
        out[k] = {"short": v["short"], "title": v.get("title") or ""}
    return out


def load_changelog(ed, known):
    """The edition's changelog (`data.changelog`, default `changelog.json`): what an editor changed in which items, and
    when. A reviewer whose mark is stale sees the entries made since the mark in the re-check box, and re-checking
    copies them into the reviewer's log. Entries are apparatus, outside every fingerprint. Written by `editions
    changelog`; each entry is `{id, at, items, text, commit, fp}`, `fp` being each item's fingerprint after the change."""
    f = ed.path(ed.get("data", "changelog", default="changelog.json"))
    if not f.exists():
        return []
    out = json.loads(f.read_text()).get("entries", [])
    if ed.scope():   # entries keep their in-scope items; an entry about the other edition's items only is left out
        kept = []
        for e in out:
            if isinstance(e, dict) and e.get("items"):
                items = [i for i in e["items"] if not ed.out_of_scope(i)]
                if not items:
                    continue
                e = {**e, "items": items, "fp": {k: v for k, v in (e.get("fp") or {}).items() if k in items}}
            kept.append(e)
        out = kept
    seen = set()
    for e in out:
        if not isinstance(e, dict) or not e.get("id") or not e.get("at") or not (e.get("text") or "").strip():
            fail(f"changelog entry without id, time or text: {e}")
        if e["id"] in seen:
            fail(f"duplicate changelog id {e['id']}")
        seen.add(e["id"])
        unknown = [i for i in e.get("items") or [] if i not in known]
        if not e.get("items") or unknown:
            fail(f"changelog {e['id']}: no items, or unknown items {unknown}")
    return out


def load_explanations(ed, known):
    """Plain-language explanations (`data.explanations`, default `explanations.json`), shown at the top of an item's
    left page, facing the Lean: `{title, notice, items: {ID: {says, lean, background, sources, base}}}`, the first three a
    string or a list of paragraphs, with `$…$` mathematics and `code` spans, and `sources` published passages in the
    form of a statement's `published` entries (cropped like them). `base` names the item a variant lightly modifies: its
    explanation says only the difference, and the page folds the variant's notes that repeat the base's word for word
    under one line naming the base. Reading aids, outside every fingerprint."""
    f = ed.path(ed.get("data", "explanations", default="explanations.json"))
    if not f.exists():
        return None
    ex = json.loads(f.read_text())
    items = {k: v for k, v in (ex.get("items") or {}).items() if not ed.out_of_scope(k)}
    unknown = sorted(set(items) - known)
    if unknown:
        fail(f"explanations for unknown items: {unknown[:5]}")
    for iid, x in items.items():
        if not isinstance(x, dict) or not x.get("says") or set(x) - {"says", "lean", "background", "sources", "base"}:
            fail(f"explanation {iid}: needs `says`, and only `says`, `lean`, `background`, `sources` and `base`")
        if "base" in x and (x["base"] not in known or x["base"] == iid):
            fail(f"explanation {iid}: no base item {x['base']!r}")
        for p in x.get("sources") or []:
            if not isinstance(p, dict) or not p.get("source") or not (p.get("quotation") or p.get("number")):
                fail(f"explanation {iid}: a source needs a source and a number or quotation")
    return {"title": ex.get("title", "In plain words"), "notice": ex.get("notice", ""), "items": items}


def _statements_named(text):
    """The statement ids a record's text names, expanding ranges such as `S055–S057` and `S244-S277`."""
    found = set()
    for line in text if isinstance(text, list) else [text or ""]:
        for a, b in re.findall(r"\bS(\d+)(?:[–-]S?(\d+))?", line):
            width = len(a)
            found |= {f"S{i:0{width}d}" for i in range(int(a), int(b or a) + 1)}
    return found


def _pair_lean(iid, ref, own, st, definitions, others):
    """One Lean block of a row: a definition by `name`, or a statement by `statement` (of the whole data set: an item may
    name a statement another edition shows), with `marks` that must occur in its text verbatim. The text always comes
    from the records, so a row cannot drift from the Lean."""
    if ref.get("statement"):
        s = next((x for x in st if x["id"] == ref["statement"]), None)
        if not s:
            fail(f"pairs {iid}: no statement {ref['statement']}")
        got = {"name": s["lean_name"], "statement": s["id"], "file": s["lean"]["file"], "line_start": s["lean"]["line_start"],
               "line_end": s["lean"]["line_end"], "code": s["lean"]["text"]}
    else:
        name = ref.get("name")
        l = next((x for x in own if isinstance(x, dict) and x.get("name") == name), None) or definitions.get(name) \
            or next((x for it in others for x in (it.get("lean") or []) if isinstance(x, dict) and x.get("name") == name), None)
        if not l:
            fail(f"pairs {iid}: no Lean definition {name}")
        got = {"name": name, "file": l["file"], "line_start": l["line_start"], "line_end": l["line_end"], "code": l["text"]}
    for m in ref.get("marks") or []:
        if m not in got["code"]:
            fail(f"pairs {iid}: {got['name']} does not hold {m!r}")
    got["marks"] = ref.get("marks") or []
    return got


def _binder_head(code):
    """A declaration's text up to the colon that opens its conclusion (outside brackets), or '' when there is none."""
    depth = 0
    for i, c in enumerate(code):
        if c in "([{⦃⟨":
            depth += 1
        elif c in ")]}⦄⟩":
            depth -= 1
        elif c == ":" and depth == 0 and code[i + 1:i + 2] != "=":
            return code[:i].rstrip()
    return ""


PAIR_RELATIONS = ("whole", "more general", "part", "special case", "related", "not compared")
PAIR_COMPARED = ("whole", "more general", "part", "special case")  # the rest go to the item's background, off the rows


def _pair_relations(iid, r, sources):
    """Each passage of a row with its `relation`: one `{passage, kind, note}` per passage, in order. Only `whole` may go without a note."""
    rel = r.get("relation")
    if rel is None:
        return sources
    if not sources:
        fail(f"pairs {iid}: row {r['label']!r} has a relation and no source")
    if [x.get("passage") for x in rel] != [p.get("number") for p in sources]:
        fail(f"pairs {iid}: row {r['label']!r}: the relation must name its passages in order: {[p.get('number') for p in sources]}")
    for x in rel:
        if x.get("kind") not in PAIR_RELATIONS:
            fail(f"pairs {iid}: row {r['label']!r}: no relation kind {x.get('kind')!r}")
        if x["kind"] != "whole" and not x.get("note"):
            fail(f"pairs {iid}: row {r['label']!r}: a relation {x['kind']!r} needs a note saying what")
    return [dict(p, relation={"kind": x["kind"], "note": x.get("note")}) for p, x in zip(sources, rel)]


def _pair_sort(label, sources):
    """A row holds only what it compares: split its passages into those kept on the row and its footnotes, which are the
    passages it does not compare and the notes kept passages carried. A row with no `relation` keeps its passages as they are."""
    kept, notes = [], []
    for p in sources:
        rel = p.get("relation")
        if rel is None:
            kept.append(p)
        elif rel["kind"] in PAIR_COMPARED:
            kept.append({k: v for k, v in p.items() if k != "note"})
            if p.get("note"):
                notes.append({"row": label, "number": p.get("number"), "note": p["note"]})
        else:
            notes.append({"row": label, "entry": {k: v for k, v in p.items() if k != "relation"}, "note": rel["note"]})
    return kept, notes


def check_input_anchors(ed, st):
    """An anchor in a file the paper inputs (`tex_file`, see Edition.anchor_input) must hold exactly its file's lines,
    since the page links that file and crops those lines; each gets `input` (its path in the paper's directory)."""
    cache = {}
    for aid, a in (st.get("anchors") or {}).items():
        rel = ed.anchor_input(a)
        if not rel:
            continue
        if rel not in cache:
            f = ed.paper_dir / rel
            if not f.is_file():
                fail(f"anchor {aid}: no file {rel} in the paper's directory")
            cache[rel] = f.read_text().splitlines()
        lines = cache[rel]
        a1, a2 = a.get("line_start"), a.get("line_end")
        if not (isinstance(a1, int) and isinstance(a2, int) and 1 <= a1 <= a2 <= len(lines)):
            fail(f"anchor {aid}: lines {a1}-{a2} are outside {rel}")
        if "\n".join(lines[a1 - 1:a2]) != a.get("text"):
            fail(f"anchor {aid}: {rel} lines {a1}-{a2} do not hold the anchor's text")
        a["input"] = rel


def load_statement_passages(ed, st):
    """The paper passages that state each frozen theorem (`data.statement_passages`, default
    `statement_passages.json`): `{title?, items: {ID: {passages: [ANCHOR, ...], why?}}}`. The page sets only these
    passages beside the Lean, followed by the statement's reading aid in the paper's notation, and folds the item's
    other passages, published entries and explanation into a closed box below. An item without an entry keeps every passage on the
    left. Layout only, outside every fingerprint; the build fails on an unknown item or a passage the item does not
    have."""
    f = ed.path(ed.get("data", "statement_passages", default="statement_passages.json"))
    if not f.exists():
        return None
    px = json.loads(f.read_text())
    recs = {s["id"]: s for s in st["statements"]}
    out = {}
    for iid, x in (px.get("items") or {}).items():
        if ed.out_of_scope(iid):
            continue
        if iid not in recs:
            fail(f"statement_passages: {iid} is not a statement")
        own = [pa["anchor"] for pa in recs[iid].get("paper_anchors") or []]
        ps = list(x.get("passages") or [])
        if not ps:
            fail(f"statement_passages {iid}: no passage named")
        if len(set(ps)) != len(ps):
            fail(f"statement_passages {iid}: a passage is named twice")
        bad = [a for a in ps if a not in own]
        if bad:
            fail(f"statement_passages {iid}: {bad} not among its paper passages {own}")
        out[iid] = {"passages": ps, "why": x.get("why", "")}
    return {"title": px.get("title"), "items": out}


def load_pairs(ed, known, definitions, interface, hypotheses):
    """Written statements row by row beside the Lean (`data.pairs`, default `pairs.json`), for items whose left and
    right pages would otherwise not line up: `{title, notice, items: {ID: {rows, unplaced}}}`. A row has `label`,
    `written` ($...$ mathematics and `code` spans), `lean` (see _pair_lean), and says where the written statement stands:
    `published` (the `number`s of the item's own published entries; entries sharing a number are `NUMBER #1`, `NUMBER #2`, in
    record order), `sources` (further passages, cropped like them) or `no_published` (why there is none). `unplaced` gives the
    reason for any published entry no row carries. In an edition with a paper, `paper` names the item's own paper passages
    (1-based, in record order) that the row reads, shown as the paper shows them, and `unplaced_paper` gives the reason for
    any passage no row carries. `also` lists the
    further statements a row's form covers, `{ID: MARK}` with MARK verbatim in that statement's Lean, or `{ID: {"none": WHY}}`
    when its own text holds no such clause. `relation` says how the row's Lean stands to each of its passages, in their order;
    an item using it must use it on every passage. It is a reader's comparison, which no build can check. The row keeps only
    the passages it compares, with no record note; the rest goes to the item's numbered `background`, and the row's `refs` name it.
    A row with `elsewhere` is not part of the item's comparison: the same condition in another sitting, which the page lists in
    a closed box in the related section, by statement and clause, with its passages. It is checked and counted like any other row.

    Nothing can drop out unseen: the build fails on a definition of the item with no row, a statement its record's
    `author_must_check` names or whose `rests_on` lists the item with no row, a published entry neither in a row nor in
    `unplaced`, or a row silent about its source. An item's `left_out` (`{statement: reason}`) names statements it would
    require that its rows deliberately leave out, as a public version's rows do; each must be required and shown by no
    row, and the page does not show them. Reading aids, outside every fingerprint."""
    f = ed.path(ed.get("data", "pairs", default="pairs.json"))
    if not f.exists():
        return None
    px = json.loads(f.read_text())
    items = {k: v for k, v in (px.get("items") or {}).items() if not ed.out_of_scope(k)}
    unknown = sorted(set(items) - known)
    if unknown:
        fail(f"pairs for unknown items: {unknown[:5]}")
    field = (ed.cfg.get("page") or {}).get("interface_published_field") or "published"
    records = {x["id"]: (x.get("lean") or [], x.get(field) or []) for x in interface}
    records.update({x["id"]: (x.get("lean") or [], x.get("published_results") or []) for x in hypotheses})
    papers = {x["id"]: [a for a in (x.get("paper") or []) if isinstance(a, dict)] for x in interface + hypotheses}
    others = interface + hypotheses
    by_id = {x["id"]: x for x in hypotheses}
    whole = ed.whole_statements()
    out = {}
    for iid, x in items.items():
        if iid not in records:
            fail(f"pairs {iid}: only interface and hypothesis items take rows")
        own, pubs = records[iid]
        own = own if isinstance(own, list) else []
        pubs = pubs if isinstance(pubs, list) else [pubs]
        numbers = [p.get("number") for p in pubs]
        byn = {(f"{m} #{numbers[:i + 1].count(m)}" if numbers.count(m) > 1 else m): p for i, (m, p) in enumerate(zip(numbers, pubs))}
        form = x.get("form", "rows")
        if form not in ("rows", "binders"):
            fail(f"pairs {iid}: no form {form!r} (rows or binders)")
        rows, shown, placed, background, read = [], set(), set(), [], set()
        for r in x.get("rows") or []:
            if not r.get("label") or not r.get("written") or not r.get("lean"):
                fail(f"pairs {iid}: a row needs label, written and lean")
            if form == "binders" and not r.get("elsewhere"):
                # the source's sentence faces the binders, so the row needs a passage and every statement its clauses
                if not (r.get("paper") or r.get("published") or r.get("sources")):
                    fail(f"pairs {iid}: row {r['label']!r} in the binders form names no passage to face its binders")
            if not (r.get("paper") or r.get("published") or r.get("sources") or r.get("no_published")):
                fail(f"pairs {iid}: row {r['label']!r} does not say where it stands: paper, published, sources or no_published")
            for i in r.get("paper") or []:
                if not (isinstance(i, int) and 1 <= i <= len(papers[iid])):
                    fail(f"pairs {iid}: row {r['label']!r} names no paper passage {i!r} (the item has {len(papers[iid])})")
                read.add(i)
            for n in r.get("published") or []:
                if n not in byn:
                    fail(f"pairs {iid}: row {r['label']!r} names no published entry {n!r}")
                placed.add(n)
            lean = [_pair_lean(iid, ref, own, whole, definitions, others) for ref in r["lean"]]
            if form == "binders" and not r.get("elsewhere"):
                for l in lean:
                    # a statement with no marked binder is a row about a hypothesis it lacks: show all its binders
                    if l.get("statement") and not l["marks"]:
                        l["binders"] = _binder_head(l["code"])
                        if not l["binders"]:
                            fail(f"pairs {iid}: row {r['label']!r} in the binders form: no binder list found in {l['name']}")
            shown |= {l["name"] for l in lean}
            also = []
            for sid, m in (r.get("also") or {}).items():
                s = next((y for y in whole if y["id"] == sid), None)
                if not s:
                    fail(f"pairs {iid}: no statement {sid}")
                if isinstance(m, str):
                    if m not in s["lean"]["text"]:
                        fail(f"pairs {iid}: {sid} does not hold {m!r}")
                elif not (isinstance(m, dict) and m.get("none")):
                    fail(f"pairs {iid}: `also` {sid} needs a mark in its Lean, or none with a reason")
                also.append({"id": sid, "name": s["lean_name"], "mark": m if isinstance(m, str) else None, "why": None if isinstance(m, str) else m["none"]})
            passages = _pair_relations(iid, r, [byn[n] for n in r.get("published") or []] + (r.get("sources") or []))
            if r.get("elsewhere"):
                rows.append({"label": r["label"], "written": r["written"], "lean": [{k: l[k] for k in ("name", "statement", "marks") if k in l} for l in lean],
                             "also": also, "no_published": r.get("no_published"), "sources": [{k: v for k, v in p.items() if k != "note"} for p in passages],
                             "paper": r.get("paper") or [], "refs": [], "elsewhere": True})
                continue
            sources, notes = _pair_sort(r["label"], passages)
            refs = list(range(len(background) + 1, len(background) + len(notes) + 1))
            background += [dict(b, n=n) for n, b in zip(refs, notes)]
            rows.append({"label": r["label"], "written": r["written"], "lean": lean, "also": also, "no_published": r.get("no_published"),
                         "sources": sources, "paper": r.get("paper") or [], "refs": refs})
        if rows and all(r.get("elsewhere") for r in rows):
            fail(f"pairs {iid}: every row is `elsewhere`, so the item compares nothing")
        related = {"relation" in r for r in x.get("rows") or [] if r.get("published") or r.get("sources")}
        if len(related) > 1:
            fail(f"pairs {iid}: some rows with sources have a relation and some do not")
        missing = [l["name"] for l in own if isinstance(l, dict) and l.get("name") not in shown]
        if missing:
            fail(f"pairs {iid}: Lean definitions with no row: {missing}")
        named = _statements_named(by_id.get(iid, {}).get("author_must_check"))
        if iid in by_id:
            named |= {s["id"] for s in whole if iid in ((s.get("rests_on") or {}).get("hypotheses") or [])}
        shown_ids = {l["statement"] for r in rows for l in r["lean"] if l.get("statement")} | {a["id"] for r in rows for a in r["also"]}
        # `left_out`: statements the item would require that these rows deliberately leave out, each with its reason (a
        # public version's rows, which leave out comparisons the edition's own page keeps). Checked, never shown.
        left_out = x.get("left_out") or {}
        if not isinstance(left_out, dict) or not all(isinstance(v, str) and v.strip() for v in left_out.values()):
            fail(f"pairs {iid}: `left_out` maps each statement to its reason")
        if set(left_out) - named:
            fail(f"pairs {iid}: `left_out` names statements the item does not require: {sorted(set(left_out) - named)}")
        if set(left_out) & shown_ids:
            fail(f"pairs {iid}: `left_out` names statements a row still shows: {sorted(set(left_out) & shown_ids)}")
        absent = sorted(named - shown_ids - set(left_out))
        if absent:
            fail(f"pairs {iid}: statements the item names or that rest on it, with no row: {absent}")
        unplaced = x.get("unplaced") or {}
        loose = sorted(set(byn) - placed - set(unplaced))
        if loose:
            fail(f"pairs {iid}: published entries in no row and not in unplaced: {loose}")
        if set(unplaced) & placed or set(unplaced) - set(byn):
            fail(f"pairs {iid}: `unplaced` must name published entries that no row carries")
        unread = {int(k): why for k, why in (x.get("unplaced_paper") or {}).items()}
        if set(unread) & read or set(unread) - set(range(1, len(papers[iid]) + 1)):
            fail(f"pairs {iid}: `unplaced_paper` must name paper passages that no row carries")
        loose = sorted(set(range(1, len(papers[iid]) + 1)) - read - set(unread))
        if loose:
            fail(f"pairs {iid}: paper passages in no row and not in unplaced_paper: {loose}")
        out[iid] = {"form": form, "rows": rows, "background": background,
                    "unplaced": [{"entry": byn[n], "why": why} for n, why in unplaced.items()],
                    "unplaced_paper": [{"n": n, "why": why} for n, why in sorted(unread.items())]}
    return {"title": px.get("title", "Side by side"), "notice": px.get("notice", ""), "items": out}


def load_learning(ed, known, sittings):
    """Learning aids (edition.yaml `learning.file`, one file or a list merged): for an item, why it is true, where the paper and the Lean proof
    do it, notes on reading its Lean, and exercises in its sitting's Lean playground.

    They are reading aids, outside every fingerprint, so adding or changing one never makes a mark stale. Every Lean
    declaration, paper line and playground anchor they name must resolve, so a renamed lemma or an edited playground
    fails the build instead of linking to the wrong place."""
    f = ed.get("learning", "file")
    if not f:
        return None
    # Several files merge (a hand-written pilot beside generated playgrounds); a sitting or an item in two is an error.
    lr = {"sittings": {}, "items": {}}
    for part in ([f] if isinstance(f, str) else f):
        one = json.loads(ed.path(part).read_text())
        for k in ("title", "notice", "open_in"):
            if k in one and k not in lr:
                lr[k] = one[k]
        for k in ("sittings", "items"):
            dup = sorted(set(lr[k]) & set(one.get(k) or {}))
            if dup:
                fail(f"learning aids: {k} {dup[:5]} in more than one file")
            lr[k].update(one.get(k) or {})
    lr_file = {k: lr.get(k, "") for k in ("title", "notice")}
    for k in ("title", "notice"):   # the edition may restate these, e.g. once its playgrounds are dropped ('' clears)
        if ed.get("learning", k) is not None:
            lr[k] = ed.get("learning", k)
    numbers = {s["n"] for s in sittings}
    item_sitting = {i: s["n"] for s in sittings for i in s["items"]}
    tex_lines = len(ed.paper_tex.read_text().splitlines()) if ed.has_paper else 0

    def lean_file(rel):
        p = ed.rpath(rel)
        if not p.is_file():
            fail(f"learning aids: no file {rel}")
        return p

    def decl_line(rel, name):
        for i, line in enumerate(lean_file(rel).read_text().splitlines(), 1):
            m = DECL_START.match(line)
            if m and (m.group(1) == name or ("." not in name and m.group(1).split(".")[-1] == name)):
                return i
        fail(f"learning aids: no declaration {name} in {rel}")

    # `open_in`: open Lean files in a built copy of the project (where the editor can show proof states), when the
    # copy holds the same file byte for byte; otherwise in the repository.
    oi = lr.get("open_in") or {}

    def opened(rel):
        src = lean_file(rel)
        if oi.get("from") and rel.startswith(oi["from"]):
            alt = Path(oi["to"]).expanduser() / rel[len(oi["from"]):]
            if alt.is_file() and sha(alt) == sha(src):
                return str(alt)
        return str(src)

    # `playgrounds: false` keeps the aids and drops the Lean playgrounds: each sitting's playground and its intro, and
    # the items' exercises.
    playgrounds = ed.get("learning", "playgrounds") is not False
    sits, play_lines = {}, {}
    for key, sp in (lr.get("sittings") or {}).items():
        n = int(key)
        if n not in numbers and ed.scope():
            continue   # a sitting of the other edition
        if n not in numbers:
            fail(f"learning aids for unknown sitting {key}")
        out = {"intro": sp.get("intro", "") if playgrounds else "", "lean_notes": sp.get("lean_notes", []), "playground": None}
        pg = sp.get("playground") if playgrounds else None
        if pg:
            play_lines[n] = lean_file(pg["source"]).read_text().splitlines()
            inst = Path(pg["installed"]).expanduser() if pg.get("installed") else None
            out["playground"] = {"source": pg["source"], "installed": str(inst) if inst else None,
                                 "available": bool(inst and inst.is_file()), "install": pg.get("install", "")}
        sits[str(n)] = out
    items = {}
    for iid, it in (lr.get("items") or {}).items():
        if ed.out_of_scope(iid):
            continue
        if iid not in known:
            fail(f"learning aids for unknown item {iid}")
        lean = [{**e, "line": decl_line(e["file"], e["decl"]), "abs": opened(e["file"])} for e in it.get("lean", [])]
        for p in it.get("paper", []):
            if p.get("line") is not None and not 1 <= p["line"] <= tex_lines:
                fail(f"{iid}: paper line {p['line']} is outside {ed.paper_tex.name}")
        tries = []
        for t in (it.get("try", []) if playgrounds else []):
            own = t.get("playground")   # an exercise in a playground of its own, not the sitting's
            if own:
                lines = lean_file(own["source"]).read_text().splitlines()
                inst = Path(own["installed"]).expanduser() if own.get("installed") else None
                own = {"source": own["source"], "installed": str(inst) if inst else None,
                       "available": bool(inst and inst.is_file()), "install": own.get("install", "")}
            else:
                lines = play_lines.get(item_sitting.get(iid))
            if lines is None:
                fail(f"{iid}: an exercise needs a playground in the item's sitting")
            line = next((i for i, l in enumerate(lines, 1) if t["find"] in l), None)
            if line is None:
                fail(f"{iid}: {t['find']!r} is not in the playground")
            tries.append({"text": t["text"], "line": line, **({"playground": own} if own else {})})
        items[iid] = {"why": it.get("why", []), "paper": it.get("paper", []), "lean": lean,
                      "lean_notes": it.get("lean_notes", []), "try": tries}
    # The words a dropped playground took with it, so their typeset entries read as withheld rather than stale.
    withheld = [] if playgrounds else (
        [lr_file.get("title", ""), lr_file.get("notice", "")]
        + [sp.get("intro", "") for sp in (lr.get("sittings") or {}).values()]
        + [t["text"] for it in (lr.get("items") or {}).values() for t in it.get("try", [])])
    return {"title": lr.get("title", "Why it is true"), "notice": lr.get("notice", ""), "items": items, "sittings": sits,
            "_withheld": [w for w in withheld if w]}


def load_framing(ed, st):
    f = ed.get("framing", "file")
    if not f:
        return None
    fr = json.loads(ed.path(f).read_text())
    examples = {s_["id"] for s_ in st["statements"] if s_["kind"] == "example"}
    if set(fr["items"]) != examples:
        fail(f"framing items differ from the definitional items: {sorted(set(fr['items']) ^ examples)}")
    return fr


def theorem_classes(ed, st):
    tc = ed.cfg.get("theorem_classes")
    if not tc:
        return None
    ids = [s_["id"] for s_ in st["statements"] if s_["kind"] in THEOREM_KINDS]
    listed = [i for c in tc["classes"] for i in c["items"]]
    if sorted(listed) != sorted(ids) or len(set(listed)) != len(listed):
        fail(f"theorem classes do not cover the theorems exactly once: {sorted(set(ids) ^ set(listed))}")
    return {**tc, "total": len(ids)}


def semantic_dependencies(ed, st, framing, classes, unformalized, write=True):
    """What reading each frozen theorem as the paper's statement depends on, beyond the kernel and the Comparator."""
    sem = ed.get("semantic")
    if not sem or framing is None or classes is None:
        return None
    status = sem.get("interface_status", {})
    hsrc = sem.get("hypothesis_sources", {})
    pending = sem.get("pending_resolved", {})
    tiers = sem.get("tiers", DEFAULT_TIERS)
    partial = sem.get("partial", {}) or {}

    def coverage_tier(c):
        if c["type"] == "lean_theorem":
            return tiers[0] if c.get("comparator") else tiers[1]
        if c["type"] == "pending":
            return tiers[0] if c.get("lane") in pending else tiers[5]
        if c["type"] == "finite_check":
            return tiers[2] if c.get("role") == "comparison" else tiers[3]
        if c["type"] == "interface_item":
            return tiers[4]
        return tiers[5]
    defitems = defining_items(st)
    cls = {i: c["name"] for c in classes["classes"] for i in c["items"]}
    uf = {x["id"]: x.get("item", "") for x in unformalized}
    out = []
    for s_ in st["statements"]:
        if s_["kind"] not in THEOREM_KINDS:
            continue
        ro = s_["rests_on"]
        for i in ro["interface"]:
            if i not in status:
                fail(f"{s_['id']}: interface item {i} has no status")
        defs = []
        for d in s_["definitions_used"]:
            items = defitems.get(d, [])
            ts = [coverage_tier(c) for i in items for c in framing["items"][i]["coverage"]]
            defs.append({"name": d, "items": items, "strongest": min(ts, key=tiers.index) if ts else None})

        def level(i):
            # an interface item bridged in Lean except for a residue that only some definitions touch
            rule = partial.get(i)
            if rule and not any(d in s_["definitions_used"] for d in rule.get("unless_uses", [])):
                return rule.get("level", "Lean")
            return status[i]["level"]
        reading_ints = [i for i in ro["interface"] if level(i) != "Lean"]
        parts = []
        if ro["hypotheses"]:
            parts.append(sem.get("hypotheses_phrase", "hypotheses") + " " + ", ".join(ro["hypotheses"])
                         + " (published results, not constructed in Lean)")
        if ro["unformalized"]:
            parts.append("unformalized " + ", ".join(ro["unformalized"]))
        if reading_ints:
            parts.append("your reading of " + ", ".join(f"{i} ({status[i]['level']})" for i in reading_ints))
        lean_ints = [i for i in ro["interface"] if level(i) == "Lean"]
        out.append({
            "id": s_["id"], "lean_name": s_["lean_name"], "kind": cls.get(s_["id"]),
            "lean": sem.get("lean_line", "proved; Comparator-checked against the frozen statement"),
            "interface": [{"id": i, **status[i], "level": level(i)} for i in ro["interface"]],
            "hypotheses": [{"id": h_, "stands_for": hsrc[h_]} for h_ in ro["hypotheses"]],
            "unformalized": [{"id": u, "item": uf.get(u, "")} for u in ro["unformalized"]],
            "definitions": defs,
            "reading_depends_on": ("; ".join(parts) if parts else "no interface reading, hypothesis or unformalized step")
                                  + (("; bridged in Lean: " + ", ".join(lean_ints)) if lean_ints else ""),
        })
    report = {"about": sem.get("about", "What reading each frozen theorem as the paper's statement depends on, beyond "
                                        "the kernel and the Comparator. Generated by the edition build; regenerate, "
                                        "do not edit."),
              "interface_status": status, "hypothesis_sources": hsrc, "tiers": tiers, "theorems": out}
    if write and sem.get("report"):
        ed.path(sem["report"]).write_text(json.dumps(report, ensure_ascii=False, indent=1) + "\n")
    return report


def engine_commit():
    """The engine checkout's commit, when it is a git checkout (recorded in the page for provenance)."""
    import subprocess
    try:
        r = subprocess.run(["git", "-C", str(Path(__file__).resolve().parent), "rev-parse", "--short=10", "HEAD"],
                           capture_output=True, text=True, timeout=10)
        dirty = subprocess.run(["git", "-C", str(Path(__file__).resolve().parent), "status", "--porcelain", "--", "."],
                               capture_output=True, text=True, timeout=10).stdout.strip()
        return f" ({r.stdout.strip()}{', modified' if dirty else ''})" if r.returncode == 0 and r.stdout.strip() else ""
    except (OSError, subprocess.SubprocessError):
        return ""


PAGE_KEYS = ["subtitle_html", "lean_name_prefix", "display_strip_prefix", "pin_strip_prefix", "repo_relative_prefixes",
             "edition_relative_prefixes", "definitions_label", "readable_file", "comparator_labels", "sources_panel_title",
             "interface_published_field", "answer_label", "storage_key", "overview", "semantic_intro", "release_notice",
             "placeholder_note", "math", "library_source_pattern", "conclusion", "added", "claims_kicker", "main_results", "sittings_heading"]


# Never prose: these parts of the page data, and fields anywhere holding identifiers, paths, code, quotations (the key
# of a source crop) or pictures.
TYPESET_SKIP_TOP = frozenset({"fingerprints", "paths", "sources", "paper_names", "crops", "source_crops", "local_papers", "proofs", "proof_uses", "pins",
                              "abbreviations", "engine", "playground_sections", "live", "check_set", "navigator"})
TYPESET_SKIP = frozenset({"quotation", "file", "abs", "repo_path", "tex_file", "lean_name", "full_name", "id", "key",
                          "svg", "code", "decl", "anchor", "source", "marks"})


IDENTIFIER = re.compile(r"^[\w.'\u2019]+$")


def text_key(s):
    """The key of a string in a typeset table: the first 16 hex digits of its SHA-256."""
    return hashlib.sha256(s.encode()).hexdigest()[:16]


def load_typeset(ed, files=None):
    """Typeset versions of the edition's prose (edition.yaml `typeset.file`, one file or a list merged): {"entries":
    {key: text}}, `key` being text_key of the string as the records hold it and `text` the same words with the
    mathematics marked $…$ (KaTeX) and Lean names marked `…`.

    The records stay as audited and every fingerprint is computed on them, so a typeset version changes no mark. An
    entry applies only while its record reads exactly as it did when typeset: a changed record shows as it now reads,
    and `editions mathcheck` lists the entry as stale."""
    f = files if files is not None else ed.get("typeset", "file")
    table = {}
    for part in ([] if not f else [f] if isinstance(f, str) else f):
        one = json.loads(ed.path(part).read_text())
        dup = sorted(set(table) & set(one.get("entries") or {}))
        if dup:
            fail(f"typeset: entries {dup[:5]} in more than one file")
        table.update(one.get("entries") or {})
    return table


def apply_typeset(data, table):
    """`data` with every prose string that has an entry in `table` replaced by it. Returns (data, {key: [was, now]})."""
    applied = {}

    def walk(x, top=False):
        if isinstance(x, dict):
            return {k: (v if k in (TYPESET_SKIP_TOP if top else TYPESET_SKIP) else walk(v)) for k, v in x.items()}
        if isinstance(x, list):
            return [walk(v) for v in x]
        # A bare identifier (an item id, a Lean name, a key into the page data) is never replaced: the same word may be
        # a key elsewhere, and replacing it there breaks the lookup.
        if isinstance(x, str) and len(x) > 3 and not IDENTIFIER.match(x):
            k = text_key(x)
            if k in table:
                applied[k] = [x, table[k]]
                return table[k]
        return x
    return (walk(data, True) if table else data), applied


def page_config(ed, known=None):
    """The strings and options the template reads: edition.yaml's `page:` section, checked against the known keys."""
    page = ed.cfg.get("page") or {}
    unknown = sorted(set(page) - set(PAGE_KEYS))
    if unknown:
        fail(f"unknown page keys in edition.yaml: {unknown}")
    groups = page.get("main_results", [])
    if not isinstance(groups, list):
        fail("page.main_results must be a list of groups")
    seen = set()
    for group in groups:
        if not isinstance(group, dict) or not isinstance(group.get("title"), str) or not group["title"].strip():
            fail("page.main_results group needs a title")
        links = group.get("links")
        if not isinstance(links, list) or not links:
            fail("page.main_results group needs nonempty links")
        for link in links:
            if not isinstance(link, dict) or not isinstance(link.get("id"), str) or not isinstance(link.get("label"), str) or not link["label"].strip():
                fail("page.main_results link needs an id and label")
            if "number" in link and (not isinstance(link["number"], str) or not link["number"].strip()):
                fail("page.main_results link number must be nonempty text")
            if known is not None and link["id"] not in known:
                fail(f"page.main_results unknown item: {link['id']}")
            if link["id"] in seen:
                fail(f"page.main_results duplicate item: {link['id']}")
            seen.add(link["id"])
    return {**page, "id": ed.id, "title": ed.title, "tex_name": ed.paper_tex.name if ed.has_paper else "",
            "pending": ed.get("semantic", "pending_labels", default={}), "default_reviewer": ed.default_reviewer,
            "has_pdf": bool(ed.get("paper", "pdf"))}


def render_html(title, data, template=None, head=""):
    """The page: the template with the edition's data inlined. `template` replaces the engine's (the public export
    passes its own, without the server code); `head` is added inside <head>."""
    payload = json.dumps(data, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/")
    tpl = TEMPLATE.read_text() if template is None else template
    if tpl.count("/*__EDITION_DATA__*/") != 1:
        fail("template placeholder")
    html = tpl.replace("/*__EDITION_DATA__*/", payload).replace("__EDITION_TITLE__", htmllib.escape(title))
    return ('<!doctype html><html lang="en"><head><meta charset="utf-8">'
            '<meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover">' + head +
            '<style>body{margin:0}img{max-width:100%}[hidden]{display:none!important}</style></head><body>'
            + html + "</body></html>")


def build(ed, check_only=False, out=None, typeset_files=None, reports=True):
    """Build the page. Returns {"typeset": {"applied": {key: [was, now]}, "stale": [keys]}} for `editions mathcheck`;
    `typeset_files` replaces edition.yaml's typeset files (a candidate table, checked before it is adopted).
    `reports=False` writes no report file beside the edition's data (the semantic report): the public export builds
    editions it does not own."""
    st = ed.statements()
    check_pins(ed, st)
    check_pins(ed, {"pins": claim_pins(ed)})
    definitions = load_definitions(ed, st)
    if check_only:
        print("PINS OK")
        return
    interface, hypotheses, unformalized = ed.items_of("interface"), ed.items_of("hypotheses"), ed.items_of("unformalized")
    claims = load_claims(ed)
    ed.check_scope()
    check_input_anchors(ed, st)
    for s_ in st["statements"]:
        for p in s_.get("published") or []:
            if not isinstance(p, dict) or not p.get("source") or not (p.get("quotation") or p.get("number")):
                fail(f"{s_['id']}: a published statement needs a source and a number or quotation")
        if not s_.get("paper_anchors") and not s_.get("published") and not ed.has_paper:
            fail(f"{s_['id']}: an edition without a paper needs a published statement for every statement")
    sittings = load_sittings(ed, unformalized)
    closing = load_closing(ed, st)
    place_added(sittings, closing)
    if any(x.get("role") != "added" for x in closing):
        sittings.append(closing_sitting(ed, sittings, closing))
    all_ids = [s["id"] for s in st["statements"]] + [i["id"] for i in interface + hypotheses + unformalized + closing
                                                     + claims]
    placed = [i for s in sittings for i in s["items"]]
    missing = sorted(set(all_ids) - set(placed))
    if missing:
        fail(f"items in no sitting: {missing}")
    if len(set(all_ids)) != len(all_ids):
        fail("duplicate item ids")
    check_dependency_order(st, sittings, ed)

    out_dir = Path(out).resolve() if out else ed.output
    out_dir.mkdir(parents=True, exist_ok=True)
    crops_file = ed.path(ed.get("data", "crops", default=str(ed.output / "crops.json")))
    crops = json.loads(crops_file.read_text()) if crops_file.exists() else None
    pdf_pin = ed.get("paper", "pdf_pin", default="paper_pdf")
    if ed.get("paper", "pdf"):
        if pdf_pin in st.get("pins", {}) and sha(ed.paper_pdf) != st["pins"][pdf_pin]["sha256"]:
            fail("tracked PDF differs from the pin")
        shutil.copy(ed.paper_pdf, out_dir / "paper.pdf")

    notes = ed.notes()
    known = set(all_ids)
    notes = {k: v for k, v in notes.items() if not ed.out_of_scope(k)}
    for item_id in notes:
        if item_id not in known:
            fail(f"note for unknown item {item_id}")
    framing = load_framing(ed, st)
    classes = theorem_classes(ed, st)
    bridges = load_bridges(ed, known)
    written = load_written(ed, {x["id"] for x in claims})
    data = {
        "engine": __version__ + engine_commit(),
        "config": page_config(ed, known),
        "notice": st.get("reading_aid_notice", ""),
        "pins": st.get("pins", {}),
        "counts": st.get("counts", {}),
        "statements": st["statements"],
        "anchors": st["anchors"],
        "definitions": definitions,
        "mathlib": st.get("mathlib_notions", {}),
        "symbols": st.get("symbol_table", {}),
        "examples": st.get("examples", {}),
        "interface": interface,
        "hypotheses": hypotheses,
        "unformalized": unformalized,
        "parent_notes": notes,
        "fingerprints": fingerprints(st, definitions, interface + hypotheses + unformalized + closing, bridges, claims, written),
        "closing": closing,
        "claims": claims,
        "sources": {k: {kk: v[kk] for kk in ("key", "url", "short")} for k, v in ed.sources().items()},
        "paper_names": paper_names(ed),
        "sittings": sittings,
        "abbreviations": load_abbreviations(ed),
        "edition_commit": ed.cfg.get("edition_commit", ""),
        "crops": crops,
        "proofs": (proofs := find_proofs(ed, st)),
        "proof_uses": proof_uses(ed, st, proofs),
        "paths": {"repo": str(ed.root), "lean": str(ed.lean_root), "edition": str(ed.path(ed.get("data", "edition_files", default="."))), "main_tex": str(ed.paper_tex) if ed.has_paper else "",
                  "paper_dir": str(ed.paper_dir) if ed.has_paper else ""},
        "local": True,
        "figures": [{**f, "key": f.get("key") or f"L{f['lines'][0]}-{f['lines'][1]}"} for f in ed.cfg.get("figures", [])],
        "diagrams": load_diagrams(ed),
        "framing": framing,
        "theorem_classes": classes,
        "semantic": semantic_dependencies(ed, st, framing, classes, unformalized, write=reports),
        "related": load_related(ed, set(all_ids), sittings),
        "navigator": load_navigator(ed, set(all_ids)),
        "explore": load_explore(ed, set(all_ids), out_dir),
        "narrated": load_narrated(ed, set(all_ids), out_dir),
        "learning": load_learning(ed, known, sittings),
        "changelog": load_changelog(ed, known),
        "explanations": load_explanations(ed, known),
        "pairs": load_pairs(ed, known, definitions, interface, hypotheses),
        "statement_passages": load_statement_passages(ed, st),
        "source_crops": load_source_crops(ed, known),
        "local_papers": load_local_papers(ed, out_dir),
        "bridges": bridges,
        "written": written,
    }
    # The check set (edition.yaml `check_set`): an unknown id or a malformed closure file fails the build; a closure
    # that is not current, or a definition list that is not the closure, is shown on the page and refused by
    # certification (receipt.certify recomputes this block).
    try:
        data["check_set"] = checkset.page_block(ed, data)
    except checkset.CheckSetError as e:
        fail(str(e))
    data['playground_sections'] = live.build_sections(ed, data)
    data['live'] = live.build_live(ed, known)
    table = load_typeset(ed, typeset_files)
    # `typeset.borrow`: another edition's tables (a scoped edition sharing its data), applied here but owned there, so
    # their entries for that edition's strings are never stale here.
    borrowed = load_typeset(ed, ed.get("typeset", "borrow") or [])
    if set(borrowed) & set(table):
        fail(f"typeset: entries {sorted(set(borrowed) & set(table))[:5]} both owned and borrowed")
    withheld = {text_key(w) for w in (data.get("learning") or {}).pop("_withheld", [])}
    data, applied = apply_typeset(data, {**borrowed, **table})
    html = render_html(ed.title, data)
    shutil.copyfile(Path(__file__).with_name('live.js'), out_dir / 'live.js')
    copy_katex(out_dir)
    page = out_dir / "index.html"
    # build.json: the page's own hash, which a page left open compares with the one it was loaded with, to offer a
    # reload after a rebuild. The hash is taken with the placeholder in place, so a rebuild that changes nothing keeps it.
    if html.count('"__EDITION_BUILD__"') != 1:
        fail("template build placeholder")
    build_id = hashlib.sha256(html.encode()).hexdigest()[:16]
    page.write_text(html.replace('"__EDITION_BUILD__"', json.dumps(build_id)))
    (out_dir / "build.json").write_text(json.dumps({"build": build_id}) + "\n")
    stale = sorted(set(table) - set(applied) - withheld)
    cs = data.get("check_set")
    if cs:
        print(f"check set: {len(cs['items'])} items ({len(cs['headlines'])} headlines), {len(cs['definitions'])} "
              f"definitions, {cs['lines']['total']} lines; {cs['reading_aids']} reading aids"
              + (f"; closure: {len(cs['closure']['problems'])} problems" if cs.get("closure") else ""))
    print(f"items {len(all_ids)} in {len(sittings)} sittings; page {page.stat().st_size} bytes -> {page}"
          + (f"; typeset {len(applied)} strings" + (f", {len(stale)} stale entries (editions mathcheck)" if stale else "")
             if table or borrowed else ""))
    return {"typeset": {"applied": applied, "stale": stale}}


def copy_katex(out_dir):
    """The page loads KaTeX from katex/ beside it, so it works with no network (the phone over the tailnet)."""
    for f in sorted(KATEX.rglob("*")):
        if f.is_file():
            dst = out_dir / "katex" / f.relative_to(KATEX)
            if not dst.is_file() or dst.read_bytes() != f.read_bytes():
                dst.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy(f, dst)


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if not argv:
        sys.exit(__doc__)
    out = argv[argv.index("--out") + 1] if "--out" in argv else None
    build(Edition(argv[0]), check_only="--check-pins" in argv, out=out)


if __name__ == "__main__":
    main()
