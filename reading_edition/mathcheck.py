"""Mathematics in an edition's prose that is not typeset, and typeset text that does not render.

    editions mathcheck ED [--typeset FILE ...] [--out DIR] [--list] [--dump FILE] [--json FILE]

Builds the page into a scratch directory (never the served page), opens it headless, renders every view (the
overview, each sitting, each item) and collects every string the page shows as prose: everything outside Lean code,
LaTeX source and quotations, which stay verbatim. Then it reports
  - KaTeX errors in $…$ spans (each must be fixed);
  - prose with mathematics outside $…$ and `…` spans, by a heuristic (subscripts, powers, Greek letters and operator
    symbols, ASCII operators, function notation): candidates for the typeset table;
  - the typeset table's entries (edition.yaml `typeset.file`, or --typeset FILE in its place): how many applied,
    the stale ones (their record changed since), and those whose words outside the mathematics differ from the
    record's (a typeset version changes notation, never what is said).
--dump writes the candidates as JSON lines {key, text, views, fields} for whoever writes the typeset versions.
Exit 1 when a KaTeX error or a stale entry is found.

Needs Playwright and a Chromium-based browser, as `editions snapshot` does.
"""
import collections
import json
import re
import sys
import tempfile
from pathlib import Path

from .build import IDENTIFIER, TYPESET_SKIP, TYPESET_SKIP_TOP, build, text_key
from .snapshot import ARGS, SnapshotError, find_browser

GREEK = ("alpha|beta|gamma|delta|epsilon|varepsilon|zeta|eta|theta|vartheta|iota|kappa|lambda|mu|nu|xi|pi|rho|sigma|"
         "tau|upsilon|phi|varphi|chi|psi|omega|Gamma|Delta|Theta|Lambda|Xi|Pi|Sigma|Upsilon|Phi|Psi|Omega")
# What marks a string as carrying mathematics. A heuristic: it finds candidates, and a person decides.
SIGNS = [
    ("subscript", r"(?<![\w/.])[A-Za-zͰ-Ͽ]{1,3}_[{(A-Za-z0-9Ͱ-Ͽ+\-]"),
    ("power", r"[A-Za-z0-9)\]}Ͱ-Ͽ]\^[-{(A-Za-z0-9+Ͱ-Ͽ]"),
    ("greek word", r"(?<![A-Za-z\\_])(" + GREEK + r")(?![A-Za-z])"),
    ("ascii operator", r"(?<![<\-=>])(<=|>=|!=|->|=>|\|->|<->)(?![<\-=>])"),
    ("math symbol", "[∑∏≤≥≠∈∉⊆⊂⊇⊃∩∪∞→"
                    "↦↔⇒⇔∀∃×∘⁻¹²³⁰-ₜᵀ"
                    "ᵢⱼα-ωΓ-Ω′‖√∂∇∫∧∨¬"
                    "≡≈≅⌊⌋⌈⌉⟨⟩⊕⊗⋅±]"),
    ("function", r"(?<![A-Za-z])(sin|cos|cot|tan|det|diag|exp|log|max|min|sum|prod|sgn|rank|span)\s*\("),
    ("relation", r"(?<![\w.'])[A-Za-z]\s*(=|<|>)\s*[-\w(]"),
    ("application", r"(?<![\w.])[A-Za-z]{1,4}\([A-Za-z0-9][A-Za-z0-9,+\- ]{0,11}\)"),
    # a one-letter variable standing alone ('column j', 'for every n'); 'a', 'A' and 'I' are words
    ("variable", r"(?<![\w'\u2019.\-/\\])[b-zB-HJ-Z](?![\w'\u2019\-/]|\.\w)"),
    # a Lean name outside `…`: camelCase, PascalCase with an inner capital, or dotted
    ("lean name", r"(?<![\w`.])(?!(?:arXiv|LaTeX|TeX|KaTeX|MathJax|GitHub|JavaScript|PhD|McMullen)\b)"
                  r"([a-z]+[A-Z][A-Za-z0-9]*|[A-Z][a-z]+[A-Z][A-Za-z0-9]*|[A-Z][A-Za-z0-9]*\.[a-z][A-Za-z0-9_]*)"),
]
SIGN_RE = [(k, re.compile(p)) for k, p in SIGNS]
MATH_SPAN = re.compile(r"\$[^$]+\$")
CODE_SPAN = re.compile(r"`[^`]+`")


def unmarked(s):
    """The string without its $…$ and `…` spans."""
    return CODE_SPAN.sub(" ", MATH_SPAN.sub(" ", s))


def signs(s):
    """The kinds of untypeset mathematics a string carries."""
    if IDENTIFIER.match(s):   # a bare identifier is never typeset (build.apply_typeset)
        return []
    r = unmarked(s)
    # 'p. 12', 'pp. 3-4', 'arXiv:2102.13339v2 (p. 11)' and dates are not mathematics
    r = re.sub(r"\b(pp?|Sec|Thm|Lemma|Prop|Cor|Fig|Eq)\.\s*[\d–\-]+", " ", r)
    r = re.sub(r"\S*/\S*\.(lean|tex|md|json|py|pdf|txt)\b\S*|\b[\w.-]{2,}/\S*|https?://\S+", " ", r)  # paths
    r = re.sub(r"\b[\w\-]+\.(lean|tex|md|json|py|pdf|txt|yaml)\b", " ", r)  # file names
    r = re.sub(r"\b(thm|lem|prop|cor|eq|sec|def|defn|rem|ex|fig|tab|app|subsec):[\w\-:.]+", " ", r)  # LaTeX labels
    r = re.sub(r"\((?:[a-h]|i{1,3}|iv|vi{0,3})\)", " ", r)  # enumerations: (b), Figure 1(d), (iii)
    return [k for k, p in SIGN_RE if p.search(r)]


WORD = re.compile(r"[A-Za-z]{2,}")


def wording(was, now):
    """Words of `now` outside its mathematics that `was` lacks, and words of `was` found nowhere in `now`."""
    out = collections.Counter(w.lower() for w in WORD.findall(unmarked(now)))
    for m in CODE_SPAN.findall(now):
        out.update(w.lower() for w in WORD.findall(m))
    inside = collections.Counter()
    for m in MATH_SPAN.findall(now):
        inside.update(w.lower() for w in WORD.findall(m))
    old = collections.Counter(w.lower() for w in WORD.findall(was))
    added = out - old
    dropped = old - out - inside
    return sorted(added.elements()), sorted(dropped.elements())


def data_strings(data):
    """Every string of the page data that may be prose, with the fields it sits in."""
    out = collections.defaultdict(set)

    def walk(x, path, top=False):
        if isinstance(x, dict):
            big = len(x) > 12 and not top
            for k, v in x.items():
                if k not in (TYPESET_SKIP_TOP if top else TYPESET_SKIP):
                    walk(v, path + (".*" if big else "." + str(k)))
        elif isinstance(x, list):
            for v in x:
                walk(v, path + "[]")
        elif isinstance(x, str) and len(x) > 3:
            out[x].add(path)
    walk(data, "", True)
    return out


PAGE_JS = """async (view) => {
  window.__proseLog = []; window.__mathErrors = [];
  if (location.hash !== '#' + view) {
    await new Promise((r) => { window.addEventListener('hashchange', () => setTimeout(r, 0), { once: true }); location.hash = view; });
  }
  return { prose: window.__proseLog, errors: window.__mathErrors };
}"""


def collect(page_file, views, browser=None):
    """{view: {"prose": [strings], "errors": [{src, error}]}} for each view of the built page."""
    try:
        from playwright.sync_api import sync_playwright
    except ImportError as e:
        raise SnapshotError("mathcheck needs Playwright: pip install playwright") from e
    exe = find_browser(browser)
    res = {}
    with sync_playwright() as p:
        b = p.chromium.launch(executable_path=exe, headless=True, args=ARGS) if exe else p.chromium.launch()
        try:
            pg = b.new_page()
            pg.add_init_script("window.__proseLog = []; window.__mathErrors = [];")
            pg.goto(Path(page_file).resolve().as_uri() + "#overview")
            pg.wait_for_function("document.getElementById('view') && document.getElementById('view').children.length > 0")
            res["overview"] = pg.evaluate("() => ({ prose: window.__proseLog, errors: window.__mathErrors })")
            for v in views:
                if v != "overview":
                    res[v] = pg.evaluate(PAGE_JS, v)
        finally:
            b.close()
    return res


def page_data(page_file):
    t = Path(page_file).read_text()
    m = re.search(r'<script[^>]*id="edition-data"[^>]*>(.*?)</script>', t, re.S)
    return json.loads(m.group(1).replace("<\\/", "</"))


def mathcheck(ed, typeset_files=None, out=None, browser=None):
    """The report as a dict (see the module docstring)."""
    out_dir = Path(out) if out else ed.output.parent / "mathcheck"
    report = build(ed, out=out_dir, typeset_files=typeset_files) or {}
    applied = report.get("typeset", {}).get("applied", {})
    stale = report.get("typeset", {}).get("stale", [])
    data = page_data(out_dir / "index.html")
    views = (["overview"] + [f"sitting-{s['n']}" for s in data.get("sittings") or []]
             + (["abbreviations"] if data.get("abbreviations") else [])
             + [s["id"] for s in data["statements"]] + [x["id"] for k in ("interface", "hypotheses", "unformalized", "closing", "claims")
                                                         for x in data.get(k) or []])
    shown = collect(out_dir / "index.html", views, browser or ed.get("snapshot", "browser"))
    fields = data_strings(data)
    errors, flagged = [], collections.defaultdict(lambda: {"views": [], "signs": None})
    for v, r in shown.items():
        for e in r["errors"]:
            errors.append({"view": v, **e})
        for s in r["prose"]:
            k = signs(s)
            if k:
                f = flagged[s]
                f["signs"] = k
                if v not in f["views"]:
                    f["views"].append(v)
    files = typeset_files if typeset_files is not None else ed.get("typeset", "file") or []
    borrow = ed.get("typeset", "borrow") or []
    files = ([files] if isinstance(files, str) else list(files)) + ([borrow] if isinstance(borrow, str) else list(borrow))
    plain = set()   # strings reviewed and left as they are: no mathematics to typeset (borrowed tables' too)
    for one in files:
        plain |= set(json.loads(ed.path(one).read_text()).get("plain") or [])
    found, composite = {}, []
    for s, f in flagged.items():
        # a paragraph of a longer string stands for the whole string, which is what the typeset table keys
        part = s[:-1] if s.endswith("…") else s   # a title cut short for the side list
        whole = s if s in fields else next((d for d in fields if part in d), None)
        if whole is None:   # put together by the page from parts, or written by the engine
            composite.append({"text": s, "views": f["views"]})
            continue
        if text_key(whole) in plain:
            continue
        x = found.setdefault(whole, {"key": text_key(whole), "text": whole, "views": [], "fields": sorted(fields[whole]),
                                     "signs": signs(whole)})
        x["views"] += [v for v in f["views"] if v not in x["views"]]
    cands = list(found.values())
    changed = []
    for k, (was, now) in applied.items():
        added, dropped = wording(was, now)
        if added or dropped:
            changed.append({"key": k, "was": was, "now": now, "added": added, "dropped": dropped})
    return {"edition": ed.id, "views": len(shown), "katex_errors": errors, "candidates": cands,
            "composite": composite, "typeset": {"applied": len(applied), "stale": stale, "wording": changed,
                                                 "plain": len(plain)}}


def main(ed, a):
    try:
        r = mathcheck(ed, a.typeset or None, a.out)
    except SnapshotError as e:
        sys.exit(f"editions: {e}")
    c = r["candidates"]
    print(f"mathcheck {r['edition']}: {r['views']} views")
    print(f"  KaTeX errors: {len(r['katex_errors'])}")
    for e in r["katex_errors"][:20]:
        print(f"    {e['view']}: ${e['src']}$  ({e['error'][:100]})")
    print(f"  prose with untypeset mathematics: {len(c)} strings in {len({v for x in c for v in x['views']})} views"
          + (f"; {len(r['composite'])} more put together by the page" if r["composite"] else ""))
    t = r["typeset"]
    print(f"  typeset table: {t['applied']} applied, {len(t['stale'])} stale, {len(t['wording'])} with other words "
          f"outside the mathematics, {t['plain']} reviewed as plain")
    if a.list:
        for x in c:
            print(f"\n  [{x['key']}] {', '.join(x['views'][:4])}  ({', '.join(x['signs'])})\n    {x['text']}")
        for x in r["composite"]:
            print(f"\n  [composite] {', '.join(x['views'][:4])}\n    {x['text']}")
        for x in t["wording"]:
            print(f"\n  [{x['key']}] words: +{x['added']} -{x['dropped']}\n    was: {x['was']}\n    now: {x['now']}")
        for k in t["stale"]:
            print(f"  stale: {k}")
    if a.dump:
        with open(a.dump, "w") as f:
            for x in c:
                f.write(json.dumps(x, ensure_ascii=False) + "\n")
        print(f"  wrote {len(c)} candidates -> {a.dump}")
    if a.json:
        Path(a.json).write_text(json.dumps(r, ensure_ascii=False, indent=1))
    return 1 if r["katex_errors"] or t["stale"] else 0
