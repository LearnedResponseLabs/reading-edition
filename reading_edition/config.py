"""An edition's configuration: `edition.yaml` in the edition directory.

Paths under `paper:` and `lean:` are relative to the repository root (`root:`, itself relative to the edition
directory); every other path is relative to the edition directory. See docs/CONFIG.md.
"""
import hashlib
import json
import re
import sys
from pathlib import Path

import yaml

CONFIG_NAME = "edition.yaml"


class EditionError(Exception):
    pass


def sha(p):
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


def fail(msg):
    print("FAIL:", msg)
    sys.exit(1)


class Edition:
    def __init__(self, directory):
        self.dir = Path(directory).resolve()
        f = self.dir / CONFIG_NAME
        if not f.is_file():
            raise EditionError(f"no {CONFIG_NAME} in {self.dir}")
        self.cfg = yaml.safe_load(f.read_text()) or {}
        self.root = (self.dir / self.cfg.get("root", ".")).resolve()

    # --- paths ---
    def path(self, rel):
        """A path relative to the edition directory."""
        return (self.dir / rel).resolve()

    def rpath(self, rel):
        """A path relative to the repository root."""
        return (self.root / rel).resolve()

    def get(self, *keys, default=None):
        o = self.cfg
        for k in keys:
            if not isinstance(o, dict) or k not in o:
                return default
            o = o[k]
        return o

    @property
    def id(self):
        return self.cfg.get("id") or self.dir.name

    @property
    def title(self):
        return self.cfg.get("title") or f"{self.id} reading edition"

    @property
    def output(self):
        return self.path(self.cfg.get("output", "out/page"))

    @property
    def page(self):
        return self.output / "index.html"

    # --- data files ---
    def data_path(self, key, default):
        return self.path(self.get("data", key, default=default))

    def _statements_file(self):
        """The statements data, or none at all for an edition of proof claims with no statements file (a paper with
        no formalization reads its results as `claims`)."""
        p = self.data_path("statements", "edition/statements.json")
        if not p.exists() and self.get("data", "statements") is None and self.data_path("claims", "edition/claims.json").exists():
            return {"statements": [], "anchors": {}, "pins": {}}
        return json.loads(p.read_text())

    def statements(self):
        st = self._statements_file()
        if self.scope():
            self._seen.update(s["id"] for s in st["statements"])
            st["statements"] = [s for s in st["statements"] if not self.out_of_scope(s["id"])]
        return st

    def whole_statements(self):
        """Every statement of the data set, in or out of this edition's scope."""
        return self._statements_file()["statements"]

    def items_of(self, key):
        p = self.data_path(key, f"edition/{key}.json")
        items = json.loads(p.read_text())["items"] if p.exists() else []
        if self.scope():
            self._seen.update(x["id"] for x in items)
            items = [x for x in items if not self.out_of_scope(x["id"])]
        return items

    # --- scope: an edition of part of a data set ---
    def scope(self):
        """edition.yaml `scope: {include: [...]}` or `{exclude: [...]}`: the edition shows part of its data, the rest
        being another edition's (one library's records split between two pages, each with its own ledger). Entries
        are item ids or ranges `S173..S239`, `UF-10..UF-15`, several to an entry if separated by spaces or commas.
        Items out of scope are dropped where the data is read, so records and fingerprints are those of the whole
        data; whatever names them (sittings, notes, explanations, changelog, learning aids, figures, diagrams, live
        outputs) skips them, and a sitting left with no item is dropped. Returns None or (kind, ids)."""
        if not hasattr(self, "_scope"):
            sc = self.cfg.get("scope")
            self._seen = set()
            if not sc:
                self._scope = None
            else:
                if not isinstance(sc, dict) or set(sc) - {"include", "exclude", "note"} or ("include" in sc) == ("exclude" in sc):
                    raise EditionError("scope: give `include` or `exclude` (a list of item ids and ranges), not both")
                kind = "include" if "include" in sc else "exclude"
                self._scope = (kind, expand_ids(sc[kind]))
        return self._scope

    def out_of_scope(self, iid):
        """True when the edition has a scope and leaves this item to another edition."""
        sc = self.scope()
        if not sc:
            return False
        kind, ids = sc
        return (iid not in ids) if kind == "include" else (iid in ids)

    def check_scope(self):
        """Every id the scope names is in the data, so a typo can neither drop nor keep an item silently."""
        sc = self.scope()
        if sc:
            missing = sorted(sc[1] - self._seen)
            if missing:
                raise EditionError(f"scope names items that are not in the data: {missing[:8]}")

    # --- the paper ---
    @property
    def paper_dir(self):
        return self.rpath(self.get("paper", "dir", default="."))

    @property
    def has_paper(self):
        """An edition may have no paper of its own: each statement then faces the published results it formalizes
        (statement field `published`)."""
        return bool(self.cfg.get("paper"))

    @property
    def paper_tex(self):
        return self.paper_dir / self.get("paper", "tex", default="main.tex")

    def anchor_input(self, anchor):
        """The file an anchor's lines are in, relative to the paper's directory, when that is not the paper's TeX file
        but one it inputs (`tex_file`, a repository path, such as an appendix written to its own file); else None."""
        tf = anchor.get("tex_file")
        if not tf or not self.has_paper:
            return None
        p = self.rpath(tf)
        if p == self.paper_tex.resolve():
            return None
        try:
            return p.relative_to(self.paper_dir).as_posix()
        except ValueError:
            raise SystemExit(f"FAIL: anchor file {tf} is outside the paper's directory")

    @property
    def paper_pdf(self):
        return self.paper_dir / self.get("paper", "pdf")

    # --- the Lean project ---
    @property
    def lean_root(self):
        return self.rpath(self.get("lean", "root", default="."))

    # --- reviewers and their ledgers ---
    @property
    def default_reviewer(self):
        return self.get("ledgers", "default_reviewer", default="author")

    def ledger_path(self, reviewer):
        files = self.get("ledgers", "files", default={}) or {}
        if reviewer in files:
            return self.path(files[reviewer])
        return self.path(self.get("ledgers", "dir", default="ledgers")) / f"{reviewer}.json"

    def reviewers(self):
        """Every reviewer with a ledger on disk (named in the config, or a file in the ledgers directory)."""
        out = {}
        for r, f in (self.get("ledgers", "files", default={}) or {}).items():
            if self.path(f).exists():
                out[r] = self.path(f)
        d = self.path(self.get("ledgers", "dir", default="ledgers"))
        if d.is_dir():
            for f in sorted(d.glob("*.json")):
                out.setdefault(f.stem, f)
        return out

    # --- answers to the reviewers' notes ---
    @property
    def notes_path(self):
        return self.data_path("notes", "notes.json")

    def notes(self):
        p = self.notes_path
        return json.loads(p.read_text())["notes"] if p.exists() else {}

    # --- cited papers ---
    def sources(self):
        """{arXiv id: {key, cache, url, short}}; cached copies live outside the repository (`sources_cache`)."""
        return self.get("sources", "papers", default={}) or {}

    @property
    def sources_cache(self):
        c = self.get("sources", "cache", default="~/.cache/reading-edition-sources")
        return Path(c).expanduser()


RANGE = re.compile(r"^([A-Za-z]+-?)(\d+)\.\.(?:([A-Za-z]+-?))?(\d+)$")


def expand_ids(entries):
    """Item ids from a list of entries, each one id, a range `S173..S239` (the start's width kept: S001..S012), or
    several of these separated by spaces or commas."""
    out = set()
    for e in [entries] if isinstance(entries, str) else entries or []:
        for tok in re.split(r"[\s,]+", str(e).strip()):
            if not tok:
                continue
            m = RANGE.match(tok)
            if not m:
                if ".." in tok:
                    raise EditionError(f"scope: bad range {tok!r}")
                out.add(tok)
                continue
            prefix, a, prefix2, b = m.groups()
            if prefix2 and prefix2 != prefix or int(b) < int(a):
                raise EditionError(f"scope: bad range {tok!r}")
            out.update(f"{prefix}{n:0{len(a)}d}" for n in range(int(a), int(b) + 1))
    return out


def find_editions(roots):
    """Every edition directory (one holding edition.yaml) directly under, or at, each root."""
    out = []
    for r in roots:
        r = Path(r).expanduser().resolve()
        if (r / CONFIG_NAME).is_file():
            out.append(r)
        elif r.is_dir():
            out.extend(sorted(p.parent for p in r.glob(f"*/{CONFIG_NAME}")))
    return out
