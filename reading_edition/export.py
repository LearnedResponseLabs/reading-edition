"""A public, read-only export of a reading edition: static files that need no server.

    editions export ED --out DIR [--reviewer R] [--public FILE] [--require-certified] [--repo-url U] [--paper-pdf F]

The export is the edition's page with one reviewer's marks baked in, for a public site. It keeps what a reader of the
site may see: each statement of the paper beside its frozen Lean statement, the explanations, the definitions and the
diagrams, and, for each item, whether the reviewer checked it, when, and whether they also read the proof. It leaves
out everything that belongs to the working edition:

  * the log (notes, questions, proposed simplifications), the answers to them and the changelog;
  * anything that writes or needs a server: check boxes, the reviewer switch, playgrounds, live Lean, snapshots;
  * links into an editor (`vscode://`), absolute paths, and every local path;
  * crops and figures cut from cited papers: a quotation is shown as text with its citation, a cited figure as its
    citation and the edition's note;
  * the sitting plans (what to do, what to read), which instruct a reviewer, not a reader.

The paper links go to the site's copy of the paper (`paper.url` in the public settings) at the same pages, once the
served file is shown to be the pinned one (`--paper-pdf`). Lean links go to the public repository at its tag, to the
file and line located in its published tree (`lean.tree`, `lean.map`): a declaration that cannot be located there
stops the export. The repository's address is a parameter (`--repo-url`), never written into the engine or the
settings. The paper's own source can sit in the same tree (`paper.source`); its line chips then open the repository's copy at the same lines, which the export
links only when that copy is byte-identical to the pinned source. Each repository link names its host ("Open in
GitHub") where the page's editor link said "in VS Code".

Release mode (`--release`) needs the repository address and a served paper that is the pinned one. With
`--require-certified` it also refuses unless the reviewer's ledger certifies the edition (the rule of `receipt.certify`);
without it, an edition the ledger does not certify needs `label`, the line at the top of every page that says where its
check stands (a site may carry the latest version of an edition before it is certified). Without either flag the export
is a preview and says so on every page.

The text gate runs over the data and over every file written: absolute and home paths, the edition's `receipt.internal`
patterns, the forbidden links, and, when the settings name the site's `site_gate.py`, its rules. Any hit stops the
export, with the record it came from. A field may be left out by configuration (`drop`, with a reason); audited
records are never edited to clear a hit.

Public settings (YAML or JSON; paths are relative to the edition's `root` unless absolute):

    reader:   {label: the author, name: <declared name or null>}
    paper:    {url: <address of the paper, relative to the page>,
               source: <the paper's source in the published tree, e.g. papers/<paper>/main.tex; optional>}
    lean:     {tag: v0.1.0, tree: <published tree>, map: <JSON {files: {public path: {source: development path}}}>,
               prefix_map: {<development prefix>: <public prefix>}, repo_url: null,
               unlinked: [{file: <name as the data has it>, reason: ...}]}
    page:     {<key>: <value>}       replaces these strings of the page's configuration
    set:      [{path, value, reason}]  replaces a value in the data (path syntax below)
    drop:     [{path, reason}]         removes a field from the data
    receipt_config: <JSON {paths: {edition id: {prefix: public prefix}}, internal: [regex]}>
    text_gate: {site_gate: <site_gate.py>, site_content: <site_content.json>, slugs_dir: <paper directories>,
                internal: [regex]}
    banner:   {preview: <text>}
    label:    <text>                 the line at the top of every page, in either mode (before a preview's own line)
    review:   {note: <text>, external: [{by, date, summary?, url?}], external_none: <text>, short?, title?, notice?}
              (when set, the page shows this note and no mark, date, count, reviewer or ledger)

A `path` is segments joined by `/`: a key, a list index, `*` (every key or element) or `id:X` (the list element whose
`id` is X).
"""
import base64
import copy
import datetime
import hashlib
import importlib.util
import json
import re
import shutil
import sys
from pathlib import Path, PurePosixPath

import yaml

from . import __version__, build as buildmod, receipt
from .config import Edition

SCHEMA = "reading-edition/public-export/v1"
KNOWN_STATUS = ("open", "checked", "question")
# Text that must not reach a public file whatever the edition says: links into an editor or the local file system,
# and requests to the edition's own server.
FORBIDDEN = [r"vscode://", r"(?<![\w/])file://", r"(?<![\w.])api/(?:checks|ledgers|playgrounds|snapshot|live)\b"]
# Regions of the template that talk to a server or an editor, and what the public page has in their place.
SERVER_STUBS = {
    "post": 'function post() { throw new Error("this page is read-only"); }',
    "connect": "async function connect() { }",
    "snap": "function snapActions() { return null; }",
    "vscode": "function vscode() { return null; }",
    "playgrounds": "let playFetch = null; function playStates() { return Promise.resolve({}); } "
                   "function resetControl() { return null; }",
    "live": "const playground = null;",
}
HEAD_LINKS = re.compile(r'<link rel="(?:preconnect|stylesheet)" href="https://fonts\.[a-z.]+[^>]*>\n?')
LIVE_SCRIPT = '<script src="live.js"></script>\n'


class ExportError(Exception):
    """The export is refused; the message names every reason."""


# --- settings ---------------------------------------------------------------------------------------------------------
def load_public(src):
    if isinstance(src, dict):
        return copy.deepcopy(src)
    p = Path(src)
    text = p.read_text()
    return (json.loads(text) if p.suffix == ".json" else yaml.safe_load(text)) or {}


def review_settings(public):
    """The edition's review note, when the page shows it instead of the reviewer's marks (`review` in the settings), or
    None. The note and external-review list replace personal marks and their provenance."""
    r = public.get("review")
    if not r:
        return None
    if not isinstance(r, dict) or not str(r.get("note") or "").strip():
        raise ExportError("review: the settings need review.note, the text the page shows in place of the marks")
    ext = r.get("external") or []
    for i, e in enumerate(ext):
        if not isinstance(e, dict) or not e.get("by") or not e.get("date"):
            raise ExportError(f"review.external[{i}]: each external review needs `by` and `date`")
    if not ext and not str(r.get("external_none") or "").strip():
        raise ExportError("review: with no external review listed, the settings need review.external_none")
    keep = ("title", "note", "external_none", "short", "notice")
    out = {k: str(r[k]) for k in keep if r.get(k)}
    out["external"] = [{k: str(e[k]) for k in ("by", "date", "summary", "url") if e.get(k)} for e in ext]
    return out


def _file(ed, rel):
    p = Path(rel).expanduser()
    return p if p.is_absolute() else ed.root / p


# --- paths into the data ----------------------------------------------------------------------------------------------
def _descendants(node):
    """Every dict and list below `node`, depth first (including `node`)."""
    yield node
    for v in (node.values() if isinstance(node, dict) else node if isinstance(node, list) else ()):
        yield from _descendants(v)


def _children(node, seg):
    """(container, key) for each child of `node` that a path segment names."""
    if isinstance(node, dict):
        if seg == "*":
            return [(node, k) for k in list(node)]
        return [(node, seg)] if seg in node else []
    if isinstance(node, list):
        if seg == "*":
            return [(node, i) for i in range(len(node))]
        if seg.startswith("id:"):
            return [(node, i) for i, x in enumerate(node) if isinstance(x, dict) and x.get("id") == seg[3:]]
        if seg.isdigit() and int(seg) < len(node):
            return [(node, int(seg))]
    return []


def map_sources(D, sources):
    """`sources` in the settings: [{from, to, reason, name?}]. A working source (a repository path, say) is replaced by
    its public citation `to` in every `source` field of the data, and as a key of `paper_names` (its entry kept, or
    replaced by `name`: {short, title}). Returns {from: the number of fields replaced}."""
    counts = {}
    for s in sources or []:
        if not s.get("from") or not s.get("to") or not s.get("reason"):
            raise ExportError(f"sources {s.get('from')}: needs from, to and a reason")
        counts[s["from"]] = 0
    to = {s["from"]: s["to"] for s in sources or []}
    for d in _descendants(D):
        if isinstance(d, dict) and isinstance(d.get("source"), str) and d["source"] in to:
            counts[d["source"]] += 1
            d["source"] = to[d["source"]]
    names = D.get("paper_names")
    for s in sources or []:
        if isinstance(names, dict) and s["from"] in names:
            old = names.pop(s["from"])
            names[s["to"]] = s.get("name") or old
            counts[s["from"]] += 1
    return counts


def select(data, path, paths=False):
    """Every (container, key) a path names; with `paths`, (container, key, concrete path) so a hit can name where it is."""
    segs = [x for x in path.split("/") if x != ""]
    cur = [(None, None, data, "")]
    out = []
    for n, seg in enumerate(segs):
        nxt = []
        for _, _, node, where in cur:
            if seg == "**":     # this key at any depth: every container below, then the next segment applies
                if len(segs) - n != 2:
                    raise ExportError("'**' must be followed by exactly one segment")
                for d in _descendants(node):
                    if isinstance(d, (dict, list)):
                        out.extend((c, k, f"{where}/…/{k}") for c, k in _children(d, segs[n + 1]))
                continue
            for cont, key in _children(node, seg):
                w = f"{where}/{key}"
                if n == len(segs) - 1:
                    out.append((cont, key, w))
                else:
                    nxt.append((cont, key, cont[key], w))
        cur = nxt
        if seg == "**":
            break
    return out if paths else [(c, k) for c, k, _ in out]


def drop_path(data, path):
    hits = select(data, path)
    lists = {}
    for cont, key in hits:
        if isinstance(cont, dict):
            cont.pop(key, None)
        else:
            lists.setdefault(id(cont), (cont, []))[1].append(key)
    for cont, keys in lists.values():   # from the end, so that the indices stay valid
        for k in sorted(set(keys), reverse=True):
            cont.pop(k)
    return len(hits)


def apply_edits(D, edits):
    """`export.edits` in edition.yaml: [{path, old | pattern, new, reason}], the edition's own text edits for its exports.
    Each path must name at least one value, each a string in which `old` (literal text) or `pattern` (a regular
    expression; `.` matches newlines) occurs exactly once; that occurrence becomes `new` (empty: deleted). They apply to
    the page data after the marks are baked, so a mark keeps the fingerprint of the record the reviewer read; the
    report lists each edit with its reason. Anything else stops the export."""
    done = []
    for i, e in enumerate(edits or []):
        where = f"export.edits[{i}]" + (f" {e.get('path')}" if isinstance(e, dict) else "")
        if (not isinstance(e, dict) or not e.get("path") or not e.get("reason") or not isinstance(e.get("new"), str)
                or ("old" in e) == ("pattern" in e) or not (e.get("old") or e.get("pattern"))):
            raise ExportError(f"{where}: `path`, `reason`, `new` and one of `old` or `pattern` are required")
        rx = re.compile(re.escape(e["old"]) if "old" in e else e["pattern"], re.S)
        hits = select(D, e["path"])
        if not hits:
            raise ExportError(f"{where}: the path names nothing in the page data")
        for cont, key in hits:
            if not isinstance(cont[key], str):
                raise ExportError(f"{where}: the path names a value that is not text")
            n = sum(1 for _ in rx.finditer(cont[key]))
            if n != 1:
                raise ExportError(f"{where}: {'`old`' if 'old' in e else '`pattern`'} occurs {n} times, not once")
            cont[key] = rx.sub(lambda m: e["new"], cont[key])
        done.append({"path": e["path"], "reason": e["reason"], "values": len(hits)})
    return done


def set_path(data, path, value):
    """Replace the value at a path, or add it when only the last key is missing from an existing dict."""
    hits = select(data, path)
    if not hits and "/" in path.strip("/"):
        parent, key = path.strip("/").rsplit("/", 1)
        hits = [(c, key) for c, k in select(data, parent) if isinstance(c[k], dict) for c in [c[k]]]
    for cont, key in hits:
        cont[key] = copy.deepcopy(value)
    return len(hits)


# --- Lean: comments and the published tree ----------------------------------------------------------------------------
def strip_lean_comments(src):
    """Lean source with its comments removed (line comments, nested block comments and doc comments), so that two
    files can be compared by their code alone. String literals are kept whole."""
    out, i, n = [], 0, len(src)
    while i < n:
        two = src[i:i + 2]
        if two == "--":
            while i < n and src[i] != "\n":
                i += 1
        elif two == "/-":
            depth, i = 1, i + 2
            while i < n and depth:
                if src[i:i + 2] == "/-":
                    depth, i = depth + 1, i + 2
                elif src[i:i + 2] == "-/":
                    depth, i = depth - 1, i + 2
                else:
                    i += 1
            out.append(" ")
        elif src[i] == '"':
            j = i + 1
            while j < n and src[j] != '"':
                j += 2 if src[j] == "\\" else 1
            out.append(src[i:j + 1])
            i = j + 1
        elif src[i:i + 3] == "'\"'":
            out.append(src[i:i + 3])
            i += 3
        else:
            out.append(src[i])
            i += 1
    return "".join(out)


def code_of(src):
    """The code of a Lean file as a whitespace-free token string, for comparing two copies."""
    return " ".join(strip_lean_comments(src).split())


def sha_bytes(b):
    return hashlib.sha256(b).hexdigest()


class LeanTree:
    """The published Lean tree: where each development file went, and where in it a declaration is."""

    def __init__(self, ed, cfg):
        self.ed = ed
        self.tag = cfg.get("tag")
        self.tree = _file(ed, cfg["tree"]).resolve() if cfg.get("tree") else None
        self.pub_of = {}
        if cfg.get("map"):
            rec = json.loads(_file(ed, cfg["map"]).read_text())
            self.pub_of = {v["source"]: p for p, v in (rec.get("files") or {}).items() if v.get("source")}
        self.prefix_map = dict(sorted((cfg.get("prefix_map") or {}).items(), key=lambda kv: -len(kv[0])))
        self.unlinked = {u["file"]: u.get("reason", "") for u in cfg.get("unlinked") or []}
        for f, why in self.unlinked.items():
            if not why:
                raise ExportError(f"lean.unlinked {f}: a reason is required")
        # A library not yet published (`lean.unpublished`, its reason): there is no repository, tag or tree to link, so
        # every Lean file the page cites is named by its place in the library (after `prefix_map`), with this reason,
        # and linked nowhere. The page still shows the checked text of each statement.
        self.unpublished = " ".join(str(cfg.get("unpublished") or "").split()) or None
        if self.unpublished:
            extra = [k for k in ("tag", "tree", "map", "unlinked", "code_edits") if cfg.get(k)]
            if extra:
                raise ExportError("lean.unpublished: a library not yet published has no " + ", ".join(extra))
        # a published file whose code was edited for release (a renamed lemma), accepted only as reviewed: its
        # published SHA-256 and the reason; the spans the page cites from it must still have the checked code
        self.code_edits = {}
        for c in cfg.get("code_edits") or []:
            if not c.get("file") or not c.get("sha256") or not c.get("reason"):
                raise ExportError(f"lean.code_edits {c.get('file')}: needs file, sha256 and a reason")
            self.code_edits[c["file"]] = c
        self.comment_spans = []   # cited spans whose comments the published file words differently
        self._lines = {}
        self.used = {}      # public path -> {dev, sha256, checked_sha256, relation}
        self.problems = []

    def dev_rel(self, f):
        """A file as the data names it, from the repository root."""
        ed = self.ed
        if (ed.root / f).exists():
            return f
        p = ed.lean_root / f
        try:
            return p.relative_to(ed.root).as_posix() if p.exists() else f
        except ValueError:
            return f

    def public_path(self, f):
        """(public path or None, unlinked name or None). A file the settings do not list as unlinked and the tree does
        not hold is a problem."""
        if self.unpublished:
            name = self.library_name(f)
            self.unlinked.setdefault(name, self.unpublished)
            return None, name
        for u in self.unlinked:
            if f == u or f.endswith("/" + u):
                return None, u
        rel = self.dev_rel(f)
        pub = self.pub_of.get(rel)
        if pub is None:
            for pre, to in self.prefix_map.items():
                if rel.startswith(pre):
                    pub = to + rel[len(pre):]
                    break
        if pub is None or self.tree is None or not (self.tree / pub).is_file():
            raise KeyError(f"{f}: not in the published tree")
        return pub, None

    def library_name(self, f):
        """A file of a library not yet published, by its place in the library: `prefix_map` applied to its path from the
        repository root, else its path from the edition's Lean root."""
        rel = self.dev_rel(f)
        for pre, to in self.prefix_map.items():
            if rel.startswith(pre):
                return to + rel[len(pre):]
        p = (self.ed.root / rel).resolve()
        try:
            return p.relative_to(self.ed.lean_root.resolve()).as_posix()
        except ValueError:
            raise KeyError(f"{f}: outside the Lean root and every lean.prefix_map entry, so it has no name in the library")

    def tree_lines(self, pub):
        if pub not in self._lines:
            self._lines[pub] = (self.tree / pub).read_text().splitlines()
        return self._lines[pub]

    def dev_lines(self, f):
        rel = self.dev_rel(f)
        return (self.ed.root / rel).read_text().splitlines()

    def note_file(self, f, pub):
        if pub in self.used:
            return
        dev = self.ed.root / self.dev_rel(f)
        tree = self.tree / pub
        a, b = dev.read_bytes(), tree.read_bytes()
        if a == b:
            rel = "identical"
        elif code_of(a.decode("utf-8", "replace")) == code_of(b.decode("utf-8", "replace")):
            rel = "comments_only"
        else:
            rel = "differs"
            ce = self.code_edits.get(pub)
            if ce and ce["sha256"] == sha_bytes(b):
                rel = "code_edited"
            elif ce:
                self.problems.append(f"{pub}: lean.code_edits reviews another version of the published file "
                                     f"({ce['sha256'][:12]}, not {sha_bytes(b)[:12]})")
        self.used[pub] = {"sha256": sha_bytes(b), "checked_sha256": sha_bytes(a), "relation": rel,
                          **({"reason": self.code_edits[pub]["reason"]} if rel == "code_edited" else {})}

    def mapped_line(self, f, pub, n):
        """Line n of the development file as a line of the published file, when that line is unchanged there."""
        import difflib
        key = ("ops", pub)
        if key not in self._lines:
            a, b = self.dev_lines(f), self.tree_lines(pub)
            self._lines[key] = (difflib.SequenceMatcher(None, a, b, autojunk=False).get_opcodes()
                                if a != b else None)
        ops = self._lines[key]
        if ops is None:
            return n
        for tag, i1, i2, j1, _ in ops:
            if i1 <= n - 1 < i2:
                return j1 + (n - 1 - i1) + 1 if tag == "equal" else None
        return None

    def locate(self, f, pub, start, end=None, name=None, text=None):
        """(first line, last line, the published text or None) in the published file for a declaration or extract of
        the development file. The text, when given, must be found there, verbatim or else as the same code with other
        comments over as many lines (the published text is then returned, nearest the extract's own lines first);
        else the declaration `name`; else the mapped line is used only when the line is unchanged."""
        lines = self.tree_lines(pub)
        near = self.mapped_line(f, pub, start)
        if text:
            want = text.splitlines()
            hits = [j for j in range(len(lines) - len(want) + 1) if lines[j:j + len(want)] == want]
            if hits:
                j = min(hits, key=lambda j: abs(j + 1 - (near or start)))
                return j + 1, j + len(want), None
            code = code_of(text)
            if code:
                same = [j for j in range(len(lines) - len(want) + 1)
                        if code_of("\n".join(lines[j:j + len(want)])) == code]
                if same:
                    j = min(same, key=lambda j: abs(j + 1 - (near or start)))
                    return j + 1, j + len(want), "\n".join(lines[j:j + len(want)])
        if name:
            for cand in dict.fromkeys([name, name.split(".")[-1]]):
                d = buildmod.lean_decl(lines, cand)
                if d:
                    a, b, _ = d
                    if near is None or a <= near <= b or text is None:
                        span = (end - start) if end else None
                        return a, (a + span if span is not None and not text else b), None
        if near is not None and not name and not text:
            return near, near + ((end - start) if end else 0), None
        raise KeyError(f"{pub}: cannot locate {name or 'line ' + str(start)}"
                       + ("" if near is not None else f" (line {start} changed in the published file)"))


# --- rewriting the Lean references in the data ------------------------------------------------------------------------
LINE_KEYS = ("line", "line_start", "line_end")


def rewrite_lean(data, tree):
    """Every dict that names a Lean file gets the published file name and its lines in the published file; a file the
    settings list as unlinked gets its bare name. `definitions` and `proofs` are keyed by the declaration, which is the
    name to look for. Returns the problems, each (where, message)."""
    problems = []

    def one(node, path, hint):
        f = node.get("file")
        if not (isinstance(f, str) and f.endswith(".lean")):
            return
        node.pop("file_sha256", None)   # the page shows no digest, of a published file or an unlisted one; EXPORT.json
        try:                            # lists each published file's
            pub, unl = tree.public_path(f)
        except KeyError as e:
            problems.append((path, str(e)))
            return
        if unl:
            node["file"] = unl
            return
        tree.note_file(f, pub)
        name = node.get("name") or node.get("decl") or hint
        start = node.get("line_start", node.get("line"))
        if start is not None:
            try:
                a, b, shown = tree.locate(f, pub, start, node.get("line_end"), name, node.get("text"))
                if shown is not None:   # the same code, its comments worded for release: the page shows the published text
                    tree.comment_spans.append(f"{path} ({pub} {a}-{b})")
                    node["text"] = shown
                for k in ("line", "line_start"):
                    if k in node:
                        node[k] = a
                if "line_end" in node:
                    node["line_end"] = b
            except KeyError as e:
                problems.append((path, str(e)))
        node["file"] = pub

    def visit(node, path, hint=None):
        if isinstance(node, dict):
            one(node, path, hint)
            inner = node.get("name") or node.get("decl") or hint   # a nested location (proved_in) is of the same declaration
            for k, v in list(node.items()):
                if k != "text":
                    visit(v, f"{path}/{k}", inner if isinstance(v, dict) and k in ("proved_in",) else None)
        elif isinstance(node, list):
            for i, v in enumerate(node):
                visit(v, f"{path}/{i}")

    for top, v in data.items():
        if top in ("definitions", "proofs") and isinstance(v, dict):
            for k, x in v.items():
                visit(x, f"{top}/{k}", k)
        else:
            visit(v, top)
    return problems


# --- the text gate ----------------------------------------------------------------------------------------------------
class Gate:
    """The edition's forbidden-text rules: always-internal text, the forbidden links, the program's `receipt.internal`
    patterns and, when the settings name it, the site's own release rules."""

    def __init__(self, ed, public):
        cfg = public.get("text_gate") or {}
        rc = {}
        if public.get("receipt_config"):
            rc = json.loads(_file(ed, public["receipt_config"]).read_text())
        self.paths = (rc.get("paths") or {}).get(ed.id)
        patterns = list(rc.get("internal") or []) + list(cfg.get("internal") or [])
        self.patterns = receipt.internal_patterns(ed, patterns)
        self.compiled = [re.compile(p) for p in receipt.ALWAYS_INTERNAL + self.patterns]
        self.forbidden = [re.compile(p) for p in FORBIDDEN]
        # what the settings allow: the declared name and the program's address, as whole matches (or a word of the name)
        allow = [str(a) for a in cfg.get("allow") or []] + [str(n) for n in [(public.get("reader") or {}).get("name")] if n]
        self.allow = {a.lower() for a in allow} | {w.lower() for a in allow for w in a.split() if not "@" in a}
        # internal-vocabulary patterns that do not apply to the page's own code (a property name in the script)
        self.code_exempt = [re.compile(p) for p in cfg.get("code_exempt") or []]
        self.site = None
        self.identity = None
        self.slug_re = None
        if cfg.get("site_gate"):
            spec = importlib.util.spec_from_file_location("_site_gate", _file(ed, cfg["site_gate"]))
            mod = importlib.util.module_from_spec(spec)
            sys.modules["_site_gate"] = mod   # dataclasses look their module up here
            spec.loader.exec_module(mod)
            self.site = mod
            content = json.loads(_file(ed, cfg["site_content"]).read_text()) if cfg.get("site_content") else {}
            self.identity = mod.AuthorIdentity(content)
            if cfg.get("slugs_dir"):
                known = {p.name for p in _file(ed, cfg["slugs_dir"]).iterdir() if p.is_dir()}
                known = {s for s in known if re.fullmatch(r"[a-z][a-z0-9_]{6,}", s)}
                unreleased = sorted(known - mod.public_papers(content))
                if unreleased:
                    self.slug_re = re.compile(r"(?<![0-9A-Za-z_])(" + "|".join(map(re.escape, unreleased)) + r")(?![0-9A-Za-z_])")

    def text_hits(self, rel, text, code=False):
        """[(rule, matched text)] for one string or file. `code` is the page's own script and markup, to which the
        settings' `code_exempt` patterns do not apply."""
        hits = []
        for p in self.compiled:
            if code and any(e.pattern == p.pattern for e in self.code_exempt):
                continue
            for m in p.finditer(text):
                hits.append((f"internal /{p.pattern}/", m.group(0)))
        for p in self.forbidden:
            for m in p.finditer(text):
                hits.append((f"forbidden /{p.pattern}/", m.group(0)))
        if self.site:
            for h in self.site.scan_views(rel, text, 200, self.slug_re):
                if self.identity and self.identity.waives(h):
                    continue
                if h.rule in ("INTERNAL_VOCAB", "EMAIL") and h.text.strip().strip(".,;:").lower() in self.allow:
                    continue
                hits.append((f"site {h.rule}", h.text))
        return hits

    def data_hits(self, data, base=""):
        """[(where, rule, matched text)] over every key and string in the data, `where` naming the record."""
        out = []

        def where(path, ctx):
            return (ctx + ": " if ctx else "") + path

        def walk(node, path, ctx, in_list=False):
            if isinstance(node, dict):
                rid = node.get("id") if in_list and isinstance(node.get("id"), str) else None
                for k, v in node.items():
                    if k == "svg":
                        for rule, t in self.text_hits(path + "/" + k, v):
                            out.append((where(path + "/" + k, rid or ctx), rule, t))
                        continue
                    for rule, t in self.text_hits(path + "/" + str(k) + "(key)", str(k)):
                        out.append((where(path + "/" + str(k), rid or ctx), rule, t))
                    walk(v, path + "/" + str(k), rid or ctx)
            elif isinstance(node, list):
                for i, v in enumerate(node):
                    walk(v, f"{path}/{i}", ctx, True)
            elif isinstance(node, str):
                for rule, t in self.text_hits(path, node):
                    out.append((where(path, ctx), rule, t))
        walk(data, base, "")
        return out

    def file_hits(self, rel, path, code=False):
        try:
            text = Path(path).read_bytes().decode("utf-8")
        except UnicodeDecodeError:
            return []
        return [(rel, rule, t) for rule, t in self.text_hits(rel, text, code)]


# --- the page ---------------------------------------------------------------------------------------------------------
def public_template(template):
    """The template with each server-only region replaced by its stub, the web fonts and the live script taken out."""
    s = template
    for name, stub in SERVER_STUBS.items():
        pat = re.compile(r"^[ \t]*// @server-begin " + name + r"\n.*?^[ \t]*// @server-end " + name + r"\n", re.S | re.M)
        if len(pat.findall(s)) != 1:
            raise ExportError(f"the template has no single server-only region {name!r}")
        s = pat.sub(lambda m: "  " + stub + "\n", s)
    s, n = HEAD_LINKS.subn("", s)
    if n < 1:
        raise ExportError("the template no longer loads web fonts; the export expects to take them out")
    if s.count(LIVE_SCRIPT) != 1:
        raise ExportError("the template does not load live.js in the expected place")
    s = s.replace(LIVE_SCRIPT, "")
    return s


def day_of(at):
    return str(at)[:10] if at else None


def bake_marks(ids, ledger, fps):
    """{id: {status, read_proof, at, current}} for the items the reviewer marked; the log and notes stay behind."""
    marks, bad = {}, []
    for i in ids:
        m = ledger.get(i) or {}
        st = m.get("status", "open")
        if st not in KNOWN_STATUS:
            bad.append(f"{i}: status {st!r}")
            continue
        if st == "open":
            marks[i] = {"status": "open"}
            continue
        marks[i] = {"status": st, "read_proof": bool(m.get("read_proof")), "at": m.get("at"),
                    "current": m.get("fp") == (fps.get(i) or {}).get("fp")}
    if bad:
        raise ExportError("marks with a status the export does not know: " + "; ".join(bad))
    return marks


def third_party(output):
    """(paths, SHA-256s) of the images cropped from cited papers, from the edition's own record of them in its output
    directory."""
    f = output / "source_crops.json"
    paths, hashes = set(), set()
    if f.exists():
        sc = json.loads(f.read_text())
        files = [c.get("file") for c in (sc.get("crops") or {}).values()] + [x.get("file") for x in sc.get("figures") or []]
        for rel in filter(None, files):
            paths.add(rel)
            p = output / rel
            if p.is_file():
                hashes.add(sha_bytes(p.read_bytes()))
    return paths, hashes


def prune_learning(learning):
    if not learning:
        return None
    out = {k: v for k, v in learning.items() if k in ("title", "notice")}
    out["sittings"] = {n: {"intro": "", "lean_notes": s.get("lean_notes", [])}
                       for n, s in (learning.get("sittings") or {}).items()}
    out["items"] = {}
    for iid, x in (learning.get("items") or {}).items():
        out["items"][iid] = {"why": x.get("why", []), "paper": [{k: v for k, v in p.items() if k != "line"} for p in x.get("paper", [])],
                             "lean": [{k: v for k, v in e.items() if k != "abs"} for e in x.get("lean", [])],
                             "lean_notes": x.get("lean_notes", []), "try": []}
    return out


def shown_definitions(D):
    """The definitions a page shows: each statement's `definitions_used` and its check-set closure (with `extra`), the
    definition an example's defining equation reads, and each interface item's `definition_names` and the declarations
    it quotes. The page reaches the definitions table only through these, and the glossary only through each
    statement's `symbols`; a scoped edition's data holds the whole data set's tables, so a public page keeps only
    these. Returns (definition names, symbol names)."""
    defs, syms = set(), set()
    for s in D.get("statements") or []:
        defs.update(s.get("definitions_used") or [])
        syms.update(s.get("symbols") or [])
        m = re.search(r"defining equation of ([^\s)]+)", s.get("lean_name") or "") if s.get("kind") == "example" else None
        if m:
            defs.add(m.group(1))
    for x in D.get("interface") or []:
        defs.update(x.get("definition_names") or [])
        defs.update(l["name"] for l in x.get("lean") or [] if isinstance(l, dict) and l.get("name"))
    for r in (((D.get("check_set") or {}).get("closure") or {}).get("statements") or {}).values():
        defs.update(r.get("closure") or [])
        defs.update(r.get("extra") or [])
    return defs, syms


def public_narrated(ed, spec, private, known):
    """`export.narrated`: the producer's public narration tree, played on the public page (docs/NARRATED.md).

    `root` (relative to edition.yaml) is a folder the producer built for the public: its pages, player and audio under
    the paths they should have there. Its `items_file` (default `items.json`) and `inline.player` are named inside it,
    and every page must lie inside it. Each file is copied to narrated/<its path inside root>, so no path above the
    tree reaches the page, as the edition's own `copy` folders keep theirs. The items must be the edition's own narrated
    items, so a public page neither gains nor loses one unseen; an edition that plays inline must name the public
    player. `code` lists globs (inside root) of the producer's own scripts, gated as the page's own code is, so that
    the settings' `code_exempt` patterns apply to them; everything else, the pages' data among it, is gated as text.
    `at`, when given, is the address the producer serves the same folder from (an https:// address, or a path from the
    site's root, ending in /): nothing is copied, the page names its pages and player at that address, and the files are
    gated where they are, as they would be in the copy.
    Returns (the page's `narrated` data, [(source, path in the export)], {paths in the export gated as code}); with `at`,
    a file's path in the export is the name the gate gives it, and nothing is written there."""
    if not isinstance(spec, dict) or not spec.get("root") or not spec.get("reason"):
        raise ExportError("export.narrated: `root` and `reason` are required")
    if not private:
        raise ExportError("export.narrated: the edition has no narrated pages of its own (`narrated`)")
    at = spec.get("at")
    if at is not None and not (isinstance(at, str) and re.fullmatch(r"(?:https://[^/\s?#]+)?/(?:(?!/)[^\s?#]*/)?", at)):
        raise ExportError("export.narrated: `at` is the address the folder is served from: an https:// address or a path "
                          "from the site's root, ending in /")
    prefix = at if at is not None else "narrated/"
    root = ed.path(spec["root"]).resolve()
    if not root.is_dir():
        raise ExportError(f"export.narrated: no folder {spec['root']}")
    items_file = (root / spec.get("items_file", "items.json")).resolve()
    if not items_file.is_file() or not items_file.is_relative_to(root):
        raise ExportError(f"export.narrated: no items file {spec.get('items_file', 'items.json')} in the folder")
    items = {}
    for iid, x in (json.loads(items_file.read_text()).get("items") or {}).items():
        if ed.out_of_scope(iid):
            continue
        if iid not in known:
            raise ExportError(f"export.narrated: a page for unknown item {iid}")
        page = (root / x["page"]).resolve()
        if not page.is_file() or not page.is_relative_to(root):
            raise ExportError(f"export.narrated: {iid}'s page {x['page']} is missing or outside the folder")
        items[iid] = {"page": prefix + page.relative_to(root).as_posix(), "label": x.get("label") or iid,
                      "seconds": x.get("seconds"), "base": x.get("base")}
        if "rows" in x:
            if not isinstance(x["rows"], list) or not x["rows"] or not all(isinstance(r, str) and r for r in x["rows"]):
                raise ExportError(f"export.narrated: {iid}'s rows must list the item's definition names")
            items[iid]["rows"] = list(x["rows"])
    if set(items) != set(private["items"]):
        missing, extra = sorted(set(private["items"]) - set(items)), sorted(set(items) - set(private["items"]))
        raise ExportError("export.narrated: the public pages must be the edition's narrated items"
                          + (f"; without a public page: {', '.join(missing)}" if missing else "")
                          + (f"; not narrated in the edition: {', '.join(extra)}" if extra else ""))
    # the producer built the folder for the public, so every file goes, its licences too, but for the default excludes
    # (scripts, notes); `include` and `exclude` replace those as for `narrated.copy`
    include = tuple(spec.get("include") or ("*",))
    exclude = tuple(spec.get("exclude") or buildmod.NARRATED_EXCLUDE)
    files, digest = [], hashlib.sha256()
    for f in sorted(f for f in root.rglob("*") if f.is_file() and any(f.match(p) for p in include)
                    and not any(f.match(p) for p in exclude)):
        rel = f.relative_to(root).as_posix()
        files.append((f, "narrated/" + rel))
        digest.update(rel.encode() + b"\0" + f.read_bytes() + b"\0")
    copied = {prefix + dst[len("narrated/"):] for _, dst in files}
    code = {dst for f, dst in files if any(f.relative_to(root).match(g) for g in spec.get("code") or ())}
    for g in spec.get("code") or ():
        if not any(f.relative_to(root).match(g) for f, _ in files):
            raise ExportError(f"export.narrated: code {g} matches no file copied")
    # the version on the player's address: the copy's digest in base 32, so that no hexadecimal id is on the page
    version = base64.b32encode(digest.digest()).decode().lower()[:12]
    for iid, it in items.items():
        if it["page"] not in copied:
            raise ExportError(f"export.narrated: {iid}'s page is not among the files copied")
    inline = None
    if private.get("inline"):
        il = spec.get("inline") or {}
        if not il.get("player"):
            raise ExportError("export.narrated: the edition plays its narrations in the page, so `inline.player` must "
                              "name the public player")
        player = (root / il["player"]).resolve()
        rel = prefix + player.relative_to(root).as_posix() if player.is_relative_to(root) else None
        if rel not in copied:
            raise ExportError(f"export.narrated: the player {il['player']} is missing or outside the folder")
        inline = {"player": rel + "?v=" + version, "items": private["inline"].get("items")}
    nar = {"title": spec.get("title", private.get("title")), "intro": spec.get("intro", private.get("intro")),
           "items": items, "files": len(files), "sha256": digest.hexdigest(), "inline": inline, "public": True}
    if at is not None:
        nar["at"] = at
    return nar, files, code


def public_data(ed, data, public, marks, reader, repo, paper_url, mode, banner, unlinked):
    """The page's data for a public page: the working edition's parts removed, the marks and addresses added."""
    D = copy.deepcopy(data)
    ver = str(D.get("engine") or __version__).split(" ")[0]
    D.update({"engine": ver, "parent_notes": {}, "changelog": [], "fingerprints": {}, "edition_commit": "",
              "local": False, "related": None, "navigator": None, "local_papers": None, "pins": {}, "narrated": None,
              "explore": ({k: v for k, v in D["explore"].items() if k != "sha256"}
                          if (D.get("explore") or {}).get("public") else None),
              "learning": prune_learning(D.get("learning"))})
    for k in ("paths", "live", "playground_sections"):
        D.pop(k, None)
    defs, syms = shown_definitions(D)   # the tables keep only what the page shows
    D["definitions"] = {k: v for k, v in (D.get("definitions") or {}).items() if k in defs}
    D["symbols"] = {k: v for k, v in (D.get("symbols") or {}).items() if k in syms}
    if (D.get("check_set") or {}).get("closure"):   # the closure file is named by its hash alone on a public page
        D["check_set"]["closure"]["file"] = ""
    sc = D.get("source_crops")
    if sc:
        D["source_crops"] = {"crops": {}, "figures": [{k: v for k, v in f.items() if k != "file"}
                                                      for f in sc.get("figures") or []]}
    dg = D.get("diagrams")
    items = dg["items"] if isinstance(dg, dict) else dg
    D["diagrams"] = [{k: v for k, v in d.items() if k != "play_line"} for d in items or []]
    for s in D.get("sittings") or []:
        s["read"], s["todo"], s["minutes"] = "", [], 0
    D["public"] = {"mode": mode, "reader": reader, "marks": marks, "paper_url": paper_url, "repo": repo,
                   "unlinked": unlinked, "banner": banner}
    D["config"] = dict(D.get("config") or {})
    return D


def export(ed, out, reviewer=None, public=None, require_certified=False, repo_url=None, paper_pdf=None, paper_url=None,
           keep_work=False, now=None, release=False):
    """Write the public export of `ed` into the directory `out`. Returns a report dict; raises ExportError, with
    nothing left in `out`, when a rule is broken. `ed` is read, never written: the build runs in a work directory
    beside `out`."""
    from . import cli
    public = load_public(public or {})
    reviewer = reviewer or ed.default_reviewer
    now = now or datetime.datetime.now(datetime.timezone.utc)
    out = Path(out).resolve()
    work = out.with_name(out.name + ".work")
    tmp = out.with_name(out.name + ".tmp")
    for d in (work, tmp):
        if d.exists():
            shutil.rmtree(d)
    work.mkdir(parents=True)
    problems, warnings = [], []
    lean_cfg = public.get("lean") or {}
    release = release or require_certified
    mode = "release" if release else "preview"
    label = " ".join(str(public.get("label") or "").split())
    try:
        # 1. a snapshot of the reviewer's ledger, so that every read below sees the same marks
        ledger_file = ed.reviewers().get(reviewer)
        if ledger_file is None:
            raise ExportError(f"no ledger for reviewer {reviewer!r}")
        snap = work / "ledger.json"
        snap.write_bytes(Path(ledger_file).read_bytes())
        # 2. a fresh build in the work directory, so the served page of the edition is never touched
        orig_out = ed.output
        tp_paths, tp_hashes = third_party(orig_out)
        ed.cfg["output"] = str(work / "page")
        (work / "page").mkdir()
        # the edition's own data files for its exports (`export.data`), each with a reason: read in place of the
        # served page's, for content the edition shows its reviewers but not the public
        data_overrides = []
        for key, spec in ((ed.cfg.get("export") or {}).get("data") or {}).items():
            if not isinstance(spec, dict) or not spec.get("file") or not spec.get("reason"):
                raise ExportError(f"export.data.{key}: `file` and `reason` are required")
            if not ed.path(spec["file"]).is_file():
                raise ExportError(f"export.data.{key}: {spec['file']} is not a file")
            ed.cfg.setdefault("data", {})[key] = spec["file"]
            data_overrides.append({"data": key, "file": spec["file"], "reason": spec["reason"]})
        for name in ("crops.json", "source_crops.json", "local_crops.json"):
            if (orig_out / name).is_file():
                shutil.copy2(orig_out / name, work / "page" / name)
        ed.cfg.setdefault("ledgers", {}).setdefault("files", {})[reviewer] = str(snap)
        buildmod.build(ed, out=work / "page", reports=False)
        data = cli.page_data(ed)
        # the files the paper inputs that passages cite (an appendix in its own file): each is pinned below, as the
        # paper's own file is, and its lines are linked only where `paper.source` publishes it too (see step 5)
        inputs_used = sorted({a["input"] for a in (data.get("anchors") or {}).values() if a.get("input")})
        # 3. certification: the release rule
        cert = receipt.certify(ed, reviewer)
        if require_certified and not cert["certified"]:
            raise ExportError("the ledger does not certify the edition: " + "; ".join(cert["problems"]))
        if release and not cert["certified"] and not label:
            raise ExportError("the ledger does not certify the edition, so a release needs `label` in the settings: the "
                              "line at the top of every page that says where its check stands")
        ledger = (json.loads(snap.read_text()) or {}).get("items", {})
        ids = [i for s in data["sittings"] for i in s["items"]]
        marks = bake_marks(ids, ledger, data["fingerprints"])
        review = review_settings(public)
        # 4. addresses
        repo_url = repo_url or lean_cfg.get("repo_url")
        paper_url = paper_url or (public.get("paper") or {}).get("url")
        pdf_pin = None
        if ed.get("paper", "pdf"):
            pdf_pin = sha_bytes(ed.paper_pdf.read_bytes())
        served_ok = None
        if paper_pdf:
            served_ok = sha_bytes(Path(paper_pdf).read_bytes()) == pdf_pin
            if not served_ok:
                (problems if release else warnings).append(
                    "the paper the page links is not the pinned one: its page numbers may not match")
        elif release and pdf_pin:
            problems.append("release mode needs --paper-pdf, the file the site serves, to show it is the pinned paper")
        if ed.has_paper and not paper_url:
            problems.append("the settings give no address for the paper (paper.url)")
        # 5. the data
        tree = LeanTree(ed, lean_cfg)
        if tree.unpublished and repo_url:
            problems.append("lean.unpublished and a repository address: a library not yet published has no address")
        elif release and not repo_url and not tree.unpublished:
            problems.append("release mode needs the Lean repository's address (--repo-url), or lean.unpublished with its "
                            "reason for a library not yet published")
        # the paper's source in the published tree: its lines are linked only when it is the pinned file, byte for byte
        paper_source = None
        src = (public.get("paper") or {}).get("source")
        if src and ed.has_paper:
            pub_src = tree.tree / src if tree.tree else None
            if pub_src is None or not pub_src.is_file():
                problems.append(f"paper.source {src}: not in the published tree")
            elif pub_src.read_bytes() != ed.paper_tex.read_bytes():
                (problems if release else warnings).append(
                    f"paper.source {src}: the published copy is not the pinned source, so the paper's lines are not linked")
            else:
                paper_source = src
        # a file the paper inputs is linked when the published tree holds it beside the paper's source, byte for byte
        paper_inputs = {}
        for rel in inputs_used if paper_source else []:
            pub = (PurePosixPath(paper_source).parent / rel).as_posix()
            pub_f = tree.tree / pub
            if not pub_f.is_file() or pub_f.read_bytes() != (ed.paper_dir / rel).read_bytes():
                (problems if release else warnings).append(
                    f"{pub}: the paper inputs {rel}, and the published tree " +
                    ("does not hold it" if not pub_f.is_file() else "holds a copy that is not the pinned file") +
                    ", so its lines are not linked")
            else:
                paper_inputs[rel] = pub
        banner = ""
        reader_cfg = public.get("reader") or {}
        reader = {"handle": reviewer, "label": reader_cfg.get("label", "the reviewer"), "name": reader_cfg.get("name")}
        # With a review note the page carries no mark, date, count or reviewer: certification stays the release rule.
        shown_marks, shown_reader = ({}, {"handle": "", "label": "", "name": None}) if review else (marks, reader)
        D = public_data(ed, data, public, shown_marks, shown_reader, None, paper_url, mode, banner, [])
        if review:
            D["public"]["review"] = review
        # the producer's public narrations (`export.narrated`); without it the public page has none
        narrated_files, narrated_code, narrated_report = [], set(), None
        nx = (ed.cfg.get("export") or {}).get("narrated")
        if nx:
            D["narrated"], narrated_files, narrated_code = public_narrated(ed, nx, data.get("narrated"), set(ids))
            narrated_report = {"items": len(D["narrated"]["items"]), "files": len(narrated_files), "code": len(narrated_code),
                               "bytes": sum(f.stat().st_size for f, _ in narrated_files),
                               "inline": bool(D["narrated"]["inline"]), "reason": nx["reason"]}
            if nx.get("at") is not None:
                narrated_report["at"] = nx["at"]   # served from there: gated here, copied nowhere
        lean_problems = rewrite_lean(D, tree)
        for where, msg in lean_problems:
            problems.append(f"Lean location at {where}: {msg}")
        problems.extend(tree.problems)
        warnings.extend(f"lean.code_edits {f}: the page cites no line of it" for f in tree.code_edits if f not in tree.used)
        for pub, rec in tree.used.items():
            if rec["relation"] == "differs":
                problems.append(f"{pub}: the published file's code differs from the file the marks were made against")
        # the edition's own text edits for its exports (`export.edits`), before the settings' edits below
        edits = apply_edits(D, (ed.cfg.get("export") or {}).get("edits"))
        # configured edits to the data: drop, then set, then the page strings
        unmatched = []
        for d in public.get("drop") or []:
            if not d.get("reason"):
                raise ExportError(f"drop {d.get('path')}: a reason is required")
            if drop_path(D, d["path"]) == 0:
                unmatched.append(d["path"])
        for s in public.get("set") or []:
            if not s.get("reason"):
                raise ExportError(f"set {s.get('path')}: a reason is required")
            if set_path(D, s["path"], s["value"]) == 0:
                unmatched.append(s["path"])
        source_counts = map_sources(D, public.get("sources"))
        unmatched += [f"sources {k}" for k, n in source_counts.items() if n == 0]
        D["config"].update(public.get("page") or {})
        # the internal ids of work that finished after the edition was extracted, shown as the settings word them
        labels = public.get("pending_labels") or {}
        for cov in (x for fr in ((D.get("framing") or {}).get("items") or {}).values() for x in fr.get("coverage") or []):
            if "lane" in cov:   # the record's key for the finished work names the process: the page gets a label instead
                cov["pending_id"] = labels.get(cov.pop("lane"), "Proved after the edition was extracted")
        D["config"]["pending"] = {}
        gate = Gate(ed, public)
        dropped_on_hit = []
        for d in public.get("drop_if_hit") or []:
            if not d.get("reason"):
                raise ExportError(f"drop_if_hit {d.get('path')}: a reason is required")
            n_seen, doomed = 0, []
            for cont, key, where in select(D, d["path"], paths=True):
                n_seen += 1
                found = gate.data_hits(cont[key], where)
                if found:
                    dropped_on_hit.append({"path": d["path"], "at": where, "hits": sorted({(r, t) for _, r, t in found}),
                                           "reason": d["reason"]})
                    doomed.append((cont, key))
            for cont, key in sorted(doomed, key=lambda ck: (id(ck[0]), ck[1] if isinstance(ck[1], int) else 0), reverse=True):
                if isinstance(cont, dict):
                    cont.pop(key, None)
                else:
                    cont.pop(key)
            if n_seen == 0:
                unmatched.append(d["path"])
        if unmatched:
            warnings.append("settings paths that matched nothing: " + ", ".join(unmatched))
        # provenance: what the marks were made against. It goes to EXPORT.json, not the page, which shows no build
        # panel and no digest of the paper or the Lean files.
        pmap = receipt.path_map(ed, receipt_paths(ed, public))
        paper = {}
        if ed.has_paper:
            paper["tex"] = {"name": receipt.public(ed.paper_tex.relative_to(ed.root).as_posix(), pmap),
                            "sha256": sha_bytes(ed.paper_tex.read_bytes())}
            if paper_source:
                paper["tex"]["published"] = paper_source
            if inputs_used:
                paper["inputs"] = [{"name": receipt.public((ed.paper_dir / rel).relative_to(ed.root).as_posix(), pmap),
                                    "file": rel, "sha256": sha_bytes((ed.paper_dir / rel).read_bytes()),
                                    **({"published": paper_inputs[rel]} if rel in paper_inputs else {})}
                                   for rel in inputs_used]
            if ed.get("paper", "pdf"):
                paper["pdf"] = {"name": receipt.public(ed.paper_pdf.relative_to(ed.root).as_posix(), pmap), "sha256": pdf_pin}
        files = [{"path": p, **{k: v for k, v in r.items() if k != "checked_sha256"},
                  "checked_sha256": r["checked_sha256"]} for p, r in sorted(tree.used.items())]
        if tree.unlinked:
            files += [{"path": u, "sha256": None, "relation": "unpublished" if tree.unpublished else "unlinked"}
                      for u in tree.unlinked]
        built = now.astimezone(datetime.timezone.utc).strftime("%Y-%m-%d")
        provenance = {"built": built, "certified": cert["certified"], "problems": cert["problems"],
                      "ledger_sha256": cert["ledger_sha256"], "paper": paper,
                      "lean": {"tag": tree.tag, "files": files}}
        if review:
            provenance = {"built": built, "paper": paper, "lean": {"tag": tree.tag, "files": files}}
        n_checked = sum(1 for m in marks.values() if m["status"] == "checked" and m["current"])
        if mode == "preview":
            banner = ("Preview: this page is a preview of the public edition, built " + built + ". "
                      + ((public.get("banner") or {}).get("preview", "")) + " "
                      + ("" if cert["certified"] else f"The author's check is not complete ({n_checked} of {len(ids)} items). ")
                      + ("" if repo_url or tree.unpublished else "The Lean repository's address is not set, so Lean files are named but not linked. ")
                      ).strip()
        banner = " ".join(x for x in (label, banner) if x)   # the label first, in either mode
        D["public"].update({"banner": banner, "unlinked": sorted(tree.unlinked),
                            "unpublished": tree.unpublished,
                            "repo": {"url": repo_url, "tag": tree.tag} if repo_url else None,
                            "paper_source": paper_source, "paper_inputs": paper_inputs})
        D["config"].setdefault("title", ed.title)
        # 6. the text gate over the data
        hits = [(w, r, t) for w, r, t in gate.data_hits(D)]
        # 7. the crops of the edition's own paper
        crop_files = []
        for key, c in (D.get("crops") or {}).items():
            for f in c.get("files") or []:
                if f in tp_paths or f.startswith("crops/src/") or "/src/" in f:
                    problems.append(f"crop {key}: {f} is cropped from a cited paper")
                    continue
                if not (orig_out / f).is_file():
                    problems.append(f"crop {key}: no file {f}")
                    continue
                crop_files.append(f)
        # 8. write
        tmp.mkdir(parents=True)
        tpl = public_template(buildmod.TEMPLATE.read_text())
        head = '<link rel="icon" href="data:,">' + ('<meta name="robots" content="noindex">' if mode == "preview" else "")
        html = buildmod.render_html(D["config"].get("title") or ed.title, D, template=tpl, head=head)
        (tmp / "index.html").write_text(html)
        for f in sorted(set(crop_files)):
            (tmp / f).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(orig_out / f, tmp / f)
        buildmod.copy_katex(tmp)
        for f, rel in narrated_files if not (nx and nx.get("at") is not None) else ():
            (tmp / rel).parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(f, tmp / rel)
        explore_code = set()
        if D.get("explore"):
            # the explorer's copy, as the build made it (explore.public; outside the review, like every reading aid)
            shutil.copytree(work / "page" / "explore", tmp / "explore")
            # `explore.code`: globs (inside the explorer's folder) of its own scripts, gated as page code, as the
            # narrations' `code` is; everything else of it, its data among it, is gated as text
            for g in ed.get("explore", "code", default=None) or []:
                got = {"explore/" + f.relative_to(tmp / "explore").as_posix() for f in (tmp / "explore").glob(g) if f.is_file()}
                if not got:
                    problems.append(f"explore.code {g}: matches no file of the explorer's copy")
                explore_code |= got
        if not (tmp / "katex" / "LICENSE").is_file():
            problems.append("the KaTeX licence notice is missing from the export")
        manifest = {
            "schema": SCHEMA, "mode": mode, "built": built, "engine": D["engine"], "edition": ed.id,
            "reader": {"label": reader["label"], "name": reader["name"]}, "ledger_sha256": cert["ledger_sha256"],
            "certified": cert["certified"], "problems": cert["problems"], "totals": {
                "items": len(ids), "checked": n_checked,
                "stale": sum(1 for m in marks.values() if m["status"] != "open" and not m["current"]),
                "open": sum(1 for m in marks.values() if m["status"] == "open"),
                "question": sum(1 for m in marks.values() if m["status"] == "question"),
                "read_proof": sum(1 for m in marks.values() if m.get("read_proof"))},
            "paper": paper, "paper_served_is_pinned": served_ok, "lean": provenance["lean"],
            "repo_url_set": bool(repo_url), "paper_source_linked": bool(paper_source and repo_url),
            "paper_inputs_linked": sorted(paper_inputs) if repo_url else []}
        written = manifest   # what EXPORT.json says; the report to the operator keeps the full totals
        if review:
            written = {k: v for k, v in manifest.items() if k not in ("reader", "ledger_sha256", "problems", "totals")}
            written["totals"] = {"items": len(ids)}
            written["review"] = review
        (tmp / "EXPORT.json").write_text(json.dumps(written, ensure_ascii=False, indent=1) + "\n")
        # 9. the gate over every file written
        for p in sorted(tmp.rglob("*")):
            if not p.is_file():
                continue
            rel = p.relative_to(tmp).as_posix()
            if rel == "index.html":
                payload = re.sub(r'(<script type="application/json" id="edition-data">).*?(</script>)', r"\1\2", p.read_text(), flags=re.S)
                tmpf = work / "index_without_data.html"
                tmpf.write_text(payload)
                hits += gate.file_hits(rel, tmpf, code=True)
                # the data was gated by record above; forbid editor and server links anywhere in the file as well
                for rule, t in gate.text_hits(rel, p.read_text(), code=True):
                    if rule.startswith("forbidden"):
                        hits.append((rel, rule, t))
                continue
            if rel.startswith("katex/"):
                continue
            hits += gate.file_hits(rel, p, code=rel in narrated_code or rel in explore_code)
            if p.suffix.lower() in (".png", ".jpg", ".jpeg", ".gif", ".webp") and sha_bytes(p.read_bytes()) in tp_hashes:
                problems.append(f"{rel}: an image cropped from a cited paper")
        if nx and nx.get("at") is not None:   # served from `at`, not copied: gated where they are, as the copy would be
            for f, rel in narrated_files:
                hits += gate.file_hits(rel, f, code=rel in narrated_code)
        if hits:
            problems.append(f"the text gate found {len(hits)} hit(s)")
        if problems:
            if keep_work:
                (work / "hits.json").write_text(json.dumps(hits, ensure_ascii=False, indent=1))
            raise ExportError("\n".join(problems) + ("\n" + summarize_hits(hits) if hits else ""))
        # 10. done: move into place
        if out.exists():
            shutil.rmtree(out)
        tmp.rename(out)
        size = {"total": 0}
        for p in out.rglob("*"):
            if p.is_file():
                top = p.relative_to(out).parts[0]
                size[top] = size.get(top, 0) + p.stat().st_size
                size["total"] += p.stat().st_size
        return {"mode": mode, "built": built, "dropped_on_hit": dropped_on_hit,
                "left_out": {k: len(data.get(k) or {}) - len(D.get(k) or {}) for k in ("definitions", "symbols")},
                "sources_mapped": source_counts, "certified": cert["certified"], "problems": cert["problems"],
                "totals": manifest["totals"], "gate_hits": len(hits), "hits": hits, "warnings": warnings, "size": size,
                "lean_files": len(tree.used), "lean_relations": {r: sum(1 for x in tree.used.values() if x["relation"] == r)
                                                                 for r in ("identical", "comments_only", "code_edited", "differs")},
                "comment_edited_spans": tree.comment_spans, "data_overrides": data_overrides, "edits": edits,
                "narrated": narrated_report,
                "crops": len(set(crop_files)), "out": str(out), "items": len(ids)}
    except ExportError:
        raise
    finally:
        if tmp.exists():
            shutil.rmtree(tmp)
        if work.exists() and not keep_work:
            shutil.rmtree(work)


def summarize_hits(hits, limit=40):
    """The hits grouped by the shape of the field they come from and the rule, with a count and the first example,
    so that a few dozen lines name every kind of hit."""
    groups = {}
    for where, rule, text in hits:
        shape = re.sub(r"/\d+(?=/|$)", "/N", re.sub(r"\b(?:S|H|INT|A|EX|D|UF-)[A-Za-z0-9_-]*\d+\b", "ID", where))
        shape = re.sub(r"^([^:]*: )?", "", shape)
        g = groups.setdefault((shape, rule), [0, where, text])
        g[0] += 1
    lines = [f"  {n:4d} x {rule}  at {shape}   e.g. {where.split(': ')[0] if ': ' in where else where}: {text!r}"
             for (shape, rule), (n, where, text) in sorted(groups.items(), key=lambda kv: -kv[1][0])]
    return "\n".join(lines[:limit]) + (f"\n  ... {len(lines) - limit} more kinds" if len(lines) > limit else "")


def receipt_paths(ed, public):
    """The receipt's path map for this edition, from the settings' `receipt_config`, else edition.yaml."""
    if public.get("receipt_config"):
        rc = json.loads(_file(ed, public["receipt_config"]).read_text())
        return (rc.get("paths") or {}).get(ed.id)
    return None
