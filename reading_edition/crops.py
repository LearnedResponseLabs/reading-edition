"""Crops of the typeset paper for every passage the edition quotes.

    python3 -m reading_edition.crops EDITION_DIR
    python3 -m reading_edition.crops EDITION_DIR --local

With --local, the same for each paper under `local_papers` in edition.yaml: a LaTeX paper tracked in the repository
that the edition cites (a `published` entry, an interface item's or hypothesis's published result, or an
explanation's source, whose `source` is the paper's .tex path and which gives `line_start` and `line_end`). The crops
go to <output>/local_crops/<slug>-L<start>-<end>-p<page>.png and <output>/local_crops.json, keyed by source and
span; the page shows them in place of the LaTeX quotation.

1. Rebuilds the paper in a work directory (edition.yaml crops.work) with -synctex=1 (three pdflatex passes) and requires its text layer to equal
   the tracked PDF's, page for page, so that coordinates from the rebuild apply to the tracked PDF.
2. Parses the SyncTeX file: every node record carries the main.tex line that produced it; a node inside a line box
   takes that box's top and bottom.
3. For each quoted line span, crops the region on each page where those lines print, from the tracked PDF, at 180 dpi,
   to <output>/crops/L<start>-<end>-p<page>.png, and writes <output>/crops.json.
4. Sanity check: the crop's own text layer (pdftotext on the same rectangle) must contain most of the plain words of
   the LaTeX source span; the build fails below the threshold.
"""
import gzip
import json
import re
import shutil
import subprocess
import sys
from collections import defaultdict
from pathlib import Path

from .config import Edition

SP_PER_BP = 65781.76
PAD = 4.0  # bp
# Set by configure() from edition.yaml.
ED = PAPER = PAPER_TEX = TRACKED = WORK = OUTDIR = None
COPY = ["figures"]
DPI = 180
JOB = "paper"
MARGIN = 72.0
FIGURES = {}


def configure(ed):
    """The paper, the work directory and the figures (label: [first line, last line] of the figure environment)."""
    global ED, PAPER, PAPER_TEX, TRACKED, WORK, OUTDIR, DPI, JOB, MARGIN, FIGURES, COPY
    ED, PAPER, PAPER_TEX, TRACKED = ed, ed.paper_dir, ed.paper_tex, ed.paper_pdf
    COPY = ed.get("crops", "copy", default=["figures"]) or []
    WORK = ed.path(ed.get("crops", "work", default="out/synctex"))
    OUTDIR = ed.output / "crops"
    DPI = ed.get("crops", "dpi", default=180)
    JOB = ed.get("crops", "jobname", default=ed.id)
    MARGIN = float(ed.get("crops", "margin_bp", default=72))
    FIGURES = {f["label"]: tuple(f["lines"]) for f in ed.cfg.get("figures", []) if "lines" in f}


def configure_local(ed, lp):
    """A cited paper tracked in the repository: {source: its .tex (repository path), pdf, copy, jobname}."""
    global ED, PAPER, PAPER_TEX, TRACKED, WORK, OUTDIR, DPI, JOB, MARGIN, FIGURES, COPY
    ED = ed
    PAPER_TEX = ed.rpath(lp["source"])
    PAPER = PAPER_TEX.parent
    TRACKED = ed.rpath(lp["pdf"])
    JOB = lp.get("jobname") or local_slug(lp["source"])
    WORK = ed.path(ed.get("crops", "work", default="out/synctex")).parent / ("synctex_" + JOB)
    OUTDIR = ed.output / "local_crops"
    DPI = ed.get("crops", "dpi", default=180)
    MARGIN = float(lp.get("margin_bp", ed.get("crops", "margin_bp", default=72)))
    FIGURES = {}
    COPY = lp.get("copy", ["figures"]) or []


def local_input_rel(ed, lp, f):
    """An input file of a local paper (`local_papers[].inputs`, a repository path) as a path in the paper's directory,
    which the paper must \\input once and `copy` must bring into the rebuild."""
    rel = ed.rpath(f).relative_to(ed.rpath(lp["source"]).parent).as_posix()
    if rel not in (lp.get("copy") or []):
        sys.exit(f"FAIL: local paper {lp['source']}: input {f} is not in its `copy` list")
    return rel


def local_slug(source):
    """A file-name stem for a local paper: its directory's name (papers/<slug>/main.tex)."""
    parts = Path(source).parts
    return parts[-2] if len(parts) > 1 else Path(source).stem


def run(cmd, **kw):
    return subprocess.run(cmd, check=True, capture_output=True, text=True, **kw)


def rebuild():
    if WORK.exists():
        shutil.rmtree(WORK)
    WORK.mkdir(parents=True)
    tex = PAPER_TEX.name
    shutil.copy(PAPER_TEX, WORK / tex)
    for extra in COPY:
        src = PAPER / extra
        if src.is_dir():
            shutil.copytree(src, WORK / extra)
        elif src.exists():
            shutil.copy(src, WORK / extra)
    for i in range(3):
        subprocess.run(["pdflatex", "-synctex=1", "-jobname=" + JOB, "-interaction=nonstopmode", "-halt-on-error", tex],
                       cwd=WORK, check=True, capture_output=True)
        # A paper with a BibTeX bibliography (copy its .bib with crops.copy) needs bibtex after the first pass.
        aux = WORK / (JOB + ".aux")
        if i == 0 and aux.exists() and "\\bibdata" in aux.read_text(errors="replace"):
            subprocess.run(["bibtex", JOB], cwd=WORK, check=True, capture_output=True)
    a = run(["pdftotext", "-layout", str(WORK / (JOB + ".pdf")), "-"]).stdout
    b = run(["pdftotext", "-layout", str(TRACKED), "-"]).stdout
    if a != b:
        sys.exit("FAIL: the SyncTeX rebuild's text layer differs from the tracked PDF")


def parse_synctex(inputs=None, input_lines=None):
    """Return {line: [(page, top_bp, bottom_bp)]} for the paper's TeX file. Given a dict `inputs`, also fill it with
    {input file path: [(page, top_bp, bottom_bp)]} for every other input file, such as a figure's \\input{} file;
    given a dict `input_lines`, also {input file path: {line: [(page, top_bp, bottom_bp)]}} (anchors in an input file)."""
    lines = defaultdict(list)
    tags = {}
    main_tag = None
    page = None
    stack = []
    # TeX ships a page out while reading some line, and the output routine's material (the running head, the page's
    # frame) carries that line's tag; a span holding that line would stretch its crop over the head (a lemma whose
    # statement crosses the page break, cropped from the running head down). So on each page the shipping line's
    # records are held back, and kept only where they lie within the band of the page's other lines: its own text, at
    # the foot of the page since the page was shipped while that line ran on to the next, stays (up to two lines below
    # the band), and the head, about 12 bp above the text block, goes (2 bp of slack above). A page with no other line
    # keeps them all.
    ship, held, band = None, [], None
    ABOVE_BP, BELOW_BP = 2.0, 24.0

    def put(tag, line, rec_):
        if tag == main_tag:
            lines[line].append(rec_)
        elif tag in tags:
            if inputs is not None:
                inputs.setdefault(tags[tag], []).append(rec_)
            if input_lines is not None:
                input_lines.setdefault(tags[tag], defaultdict(list))[line].append(rec_)

    def add(tag, line, rec_):
        nonlocal band
        if (tag, line) == ship:
            held.append((tag, line, rec_))
            return
        if tag == main_tag:   # the band is the paper's own text; a class file's records (a head) never widen it
            band = (min(band[0], rec_[1]), max(band[1], rec_[2])) if band else (rec_[1], rec_[2])
        put(tag, line, rec_)

    def flush():
        for tag, line, rec_ in held:
            if band is None or (rec_[1] >= band[0] - ABOVE_BP and rec_[2] <= band[1] + BELOW_BP):
                put(tag, line, rec_)
        held.clear()

    rec = re.compile(r"^([\[\(hxkg$])(\d+),(\d+):(-?\d+),(-?\d+)(?::(-?\d+),(-?\d+),(-?\d+))?")
    with gzip.open(WORK / (JOB + ".synctex.gz"), "rt") as f:
        for raw in f:
            s = raw.rstrip("\n")
            if s.startswith("Input:"):
                _, tag, path = s.split(":", 2)
                tags[int(tag)] = path
                if path.endswith("/" + PAPER_TEX.name):
                    main_tag = int(tag)
                continue
            if s.startswith("{"):
                page = int(s[1:]); stack = []; ship, band = None, None; continue
            if s.startswith("}"):
                flush(); page = None; continue
            if s in (")", "]"):
                if stack:
                    stack.pop()
                continue
            m = rec.match(s)
            if not m or page is None:
                continue
            kind, tag, line, h, v = m.group(1), int(m.group(2)), int(m.group(3)), int(m.group(4)), int(m.group(5))
            if ship is None:
                ship = (tag, line)
            W, H, Dp = (int(m.group(6)), int(m.group(7)), int(m.group(8))) if m.group(6) else (None, None, None)
            if kind in "[(":
                box = (kind, v / SP_PER_BP - (H or 0) / SP_PER_BP, v / SP_PER_BP + (Dp or 0) / SP_PER_BP)
                stack.append(box)
                if kind == "(" and (H or Dp) and (tag == main_tag or tag in tags):
                    add(tag, line, (page, box[1], box[2]))
                continue
            if tag != main_tag and ((inputs is None and input_lines is None) or tag not in tags):
                continue
            enclosing = next((b for b in reversed(stack) if b[0] == "(" and b[2] > b[1]), None)
            if enclosing:
                rec_ = (page, enclosing[1], enclosing[2])
            else:
                y = v / SP_PER_BP
                rec_ = (page, y - 9, y + 3)
            add(tag, line, rec_)
    return lines


def lines_of_input(input_lines, rel):
    """The line map of the input file `rel` (a path in the paper's directory), from parse_synctex's `input_lines`,
    whose keys are the paths TeX opened (`/work/./appendix.tex`)."""
    want = "/" + rel.lstrip("./")
    got = [m for p, m in input_lines.items() if p.replace("/./", "/").endswith(want)]
    if len(got) != 1:
        sys.exit(f"FAIL: SyncTeX names {len(got)} files for {rel}; the paper must \\input it exactly once")
    return got[0]


INPUT_RE = re.compile(r"\\(?:input|include)\{([^}]*)\}")


def input_records(tex_line, inputs):
    """The SyncTeX records of the files a line \\input{}s: a figure drawn in its own file (TikZ, pgfplots) prints
    there, not on the main file's line."""
    out = []
    for name in INPUT_RE.findall(tex_line):
        stem = name.strip()[:-4] if name.strip().endswith(".tex") else name.strip()
        for path, recs in inputs.items():
            p = str(Path(path))
            p = p[:-4] if p.endswith(".tex") else p
            if p == stem or p.endswith("/" + stem.lstrip("./")):
                out += recs
    return out


def trim_blank_rows(png, margin=8):
    """Drop fully white rows above and below the content (a float's top margin, say), keeping a small margin."""
    from PIL import Image
    im = Image.open(png).convert("L")
    w, h = im.size
    px = im.load()
    rows = [y for y in range(h) if any(px[x, y] < 245 for x in range(0, w, 2))]
    if not rows:
        return
    top, bot = max(0, rows[0] - margin), min(h, rows[-1] + 1 + margin)
    if top > 0 or bot < h:
        Image.open(png).crop((0, top, w, bot)).save(png)


def enclosing_end(tex, ln):
    """The line of the \\end{env} closing the innermost environment open at line ln, or None."""
    depth = {}
    for i in range(ln - 1, -1, -1):
        for m in reversed(list(re.finditer(r"\\(begin|end)\{([^}]+)\}", tex[i]))):
            kind, env = m.groups()
            if kind == "end":
                depth[env] = depth.get(env, 0) + 1
            elif depth.get(env, 0):
                depth[env] -= 1
            elif env in INNER_MATH:
                continue  # keep looking outward for the display that holds it
            elif env in DISPLAYS:
                for j in range(ln - 1, len(tex)):
                    if "\\end{" + env + "}" in tex[j]:
                        return j + 1
                return None
            else:
                return None  # a line of prose or a theorem head: no fallback
    return None


DISPLAYS = {e + s for e in ("align", "equation", "gather", "multline", "flalign", "alignat", "eqnarray") for s in ("", "*")}
INNER_MATH = {"split", "aligned", "gathered", "cases", "array", "matrix", "pmatrix", "bmatrix", "vmatrix", "smallmatrix", "subarray"}


def plain_words(tex):
    t = re.sub(r"%.*", " ", tex)
    t = re.sub(r"\\(label|ref|eqref|cite|begin|end)(\[[^\]]*\])?\{[^}]*\}", " ", t)
    # The file name and options of \includegraphics, and the file \input{} for a figure, are never typeset (the
    # figure's own words are in its caption).
    t = re.sub(r"\\includegraphics\*?(\[[^\]]*\])?\{[^}]*\}", " ", t)
    t = re.sub(r"\\(input|include)\{[^}]*\}", " ", t)
    t = re.sub(r"\$[^$]*\$", " ", t)
    t = re.sub(r"\\[A-Za-z]+", " ", t)
    return [w.lower() for w in re.findall(r"[A-Za-z]{5,}", t)]


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if not argv:
        sys.exit(__doc__)
    if "--local" in argv:
        main_local(Edition(argv[0]))
        return
    configure(Edition(argv[0]))
    rebuild()
    inputs, input_lines = {}, {}
    lines = parse_synctex(inputs, input_lines)
    info = run(["pdfinfo", str(TRACKED)]).stdout
    pw, ph = map(float, re.search(r"Page size:\s+([\d.]+) x ([\d.]+)", info).groups())
    tex = ED.paper_tex.read_text().splitlines()

    st = ED.statements()
    # anchors in a file the paper inputs (an appendix in its own file) are cropped from that file's lines
    by_input = defaultdict(set)
    for a in st["anchors"].values():
        rel = ED.anchor_input(a)
        if rel:
            by_input[rel].add((a["line_start"], a["line_end"]))
    spans = {(a["line_start"], a["line_end"]) for a in st["anchors"].values() if not ED.anchor_input(a)}
    for f in ("interface", "hypotheses"):
        for it in ED.items_of(f):
            for a in it.get("paper", []):
                spans.add((a["line_start"], a["line_end"]))

    # the closing item's paper passages (edition.yaml page.conclusion.paper)
    for p in ((ED.cfg.get("page") or {}).get("conclusion") or {}).get("paper") or []:
        spans.add(tuple(p["lines"]))
    # and the added statements' (page.added[*].paper)
    for A in (ED.cfg.get("page") or {}).get("added") or []:
        for p in A.get("paper") or []:
            spans.add(tuple(p["lines"]))
    # and the proof claims' statements and proofs (data.claims). Their records give the printed pages, checked against
    # the printed headings, and a claim span is cropped on those pages only: SyncTeX files a section heading set just
    # before a result under the result's first line, and vertical glue at a page break with the page before, which
    # would add a crop of the heading or a sliver of the previous page's last line.
    pages_of = {}
    for x in ED.items_of("claims"):
        for p in [x["statement"]] + list(x.get("proofs") or []):
            spans.add((p["line_start"], p["line_end"]))
            if p.get("pages"):
                a, *b = [int(v) for v in str(p["pages"]).split("-")]
                pages_of[(p["line_start"], p["line_end"])] = set(range(a, (b[0] if b else a) + 1))
    # the paper's own figures (float environments), shown beside the items they illustrate
    for label, (f1, f2) in FIGURES.items():
        assert "\\label{" + label + "}" in "\n".join(tex[f1 - 1:f2]), label
        spans.add((f1, f2))
    if OUTDIR.exists():
        shutil.rmtree(OUTDIR)
    OUTDIR.mkdir(parents=True)
    out, weak = crop_spans(spans, lines, inputs, tex, pw, ph, pages_of=pages_of)
    for rel, sp in sorted(by_input.items()):
        o, w = crop_spans(sp, lines_of_input(input_lines, rel), inputs, (PAPER / rel).read_text().splitlines(), pw, ph,
                          prefix=re.sub(r"[^A-Za-z0-9]+", "_", rel) + "-", key_prefix=rel + ":")
        out.update(o)
        weak += w
    (OUTDIR.parent / "crops.json").write_text(json.dumps(out, indent=1))
    report(out, weak)


def report(out, weak):
    print(f"spans {len(out)}; crops {sum(len(v['files']) for v in out.values())}")
    if weak:
        print("FAIL: crops whose text layer misses the source words:")
        for w in weak:
            print("  ", w)
        sys.exit(1)
    ms = [v["word_match"] for v in out.values() if v["word_match"] is not None]
    if ms:
        print(f"word match: min {min(ms)}, spans without prose words {sum(1 for v in out.values() if v['word_match'] is None)}")


def crop_spans(spans, lines, inputs, tex, pw, ph, prefix="", key_prefix="", pages_of=None):
    """Crop each line span from the tracked PDF into OUTDIR. Returns ({key: record}, weak spans). `pages_of` maps a
    span to the pages it is known to print on (a proof claim's record): it is cropped on those only, and a first or last
    known page with nothing to crop makes the span weak (an interior one may be a page of floats)."""
    left, right = MARGIN - 10, pw - MARGIN + 10
    out, weak = {}, []
    for (l1, l2) in sorted(spans):
        per_page = defaultdict(list)
        whole_display = False
        # a float with an image; a `figures` entry may also be a statement (a theorem environment), cropped as prose
        is_figure = (l1, l2) in set(FIGURES.values()) and any(
            "\\begin{figure" in tex[ln - 1] or "\\includegraphics" in tex[ln - 1] for ln in range(l1, l2 + 1))
        line_range = range(l1, l2 + 1)
        if is_figure:
            # a float's begin/end lines are recorded where the float was called, not where it prints:
            # keep the image and caption lines, on the pages where the image itself prints
            line_range = [ln for ln in line_range if "\\begin{figure" not in tex[ln - 1] and "\\end{figure" not in tex[ln - 1]]
            image_pages = {p for ln in line_range if "\\includegraphics" in tex[ln - 1] for (p, _, _) in lines.get(ln, [])}
            drawn = [r for ln in line_range for r in input_records(tex[ln - 1], inputs)]
            image_pages |= {p for (p, _, _) in drawn}
            for (p, t, b) in drawn:
                per_page[p].append((t, b))
        for ln in line_range:
            recs = lines.get(ln, [])
            if not recs and tex[ln - 1].strip():
                # amsmath displays: SyncTeX files the whole body under the environment's closing line
                env_end = enclosing_end(tex, ln)
                if env_end:
                    recs = lines.get(env_end, [])
                    whole_display = whole_display or bool(recs)
            for (p, t, b) in recs:
                if is_figure and p not in image_pages:
                    continue
                per_page[p].append((t, b))
        # SyncTeX also files page furniture (the running head, the page number) under whatever line the output routine
        # ran at, often a display's closing line; such a box would stretch the crop to the whole page, or add a page the
        # span never prints on. Keep only boxes inside the text block, and drop a page that has no other.
        for p in list(per_page):
            inside = [(t, b) for (t, b) in per_page[p] if b > MARGIN - 15 and t < ph - (MARGIN - 15)]
            if inside:
                per_page[p] = inside
            else:
                del per_page[p]
        known = (pages_of or {}).get((l1, l2))
        if known:
            for p in list(per_page):
                if p not in known:
                    del per_page[p]
        crops = []
        for p in sorted(per_page):
            top = max(0.0, min(t for t, _ in per_page[p]) - PAD)
            bot = min(ph, max(b for _, b in per_page[p]) + PAD)
            if bot - top < 6:
                continue
            name = f"{prefix}L{l1}-{l2}-p{p}.png"
            k = DPI / 72
            run(["pdftoppm", "-png", "-singlefile", "-r", str(DPI), "-f", str(p), "-l", str(p),
                 "-x", str(int(left * k)), "-y", str(int(top * k)), "-W", str(int((right - left) * k)),
                 "-H", str(int((bot - top) * k)), str(TRACKED), str(OUTDIR / name[:-4])])
            trim_blank_rows(OUTDIR / name)
            text = run(["pdftotext", "-f", str(p), "-l", str(p), "-x", str(int(left)), "-y", str(int(top)),
                        "-W", str(int(right - left)), "-H", str(int(bot - top)), str(TRACKED), "-"]).stdout.lower()
            crops.append({"page": p, "file": OUTDIR.name + "/" + name, "text": text})
        words = plain_words("\n".join(tex[l1 - 1:l2]))
        found = sum(1 for w in words if any(w in c["text"] for c in crops))
        ratio = found / len(words) if words else None
        key = f"{key_prefix}L{l1}-{l2}"
        out[key] = {"line_start": l1, "line_end": l2, "whole_display": whole_display, "pages": [c["page"] for c in crops],
                    "files": [c["file"] for c in crops], "word_match": None if ratio is None else round(ratio, 3)}
        # A known range's first and last pages must each have a crop, and no crop may fall outside it. An interior page
        # may have none: a page of floats inside the span (a figure page between a proof's two pages) prints none of its
        # lines; the word match above still requires the span's words in the crops.
        got = {c["page"] for c in crops}
        off_range = known and (not got <= known or min(known) not in got or max(known) not in got)
        if not crops or (ratio is not None and len(words) >= 4 and ratio < 0.8) or off_range:
            weak.append((key, ratio, len(words), [c["page"] for c in crops]))
    return out, weak


def cited_spans(ed, source):
    """The line spans of `source` that the edition's published entries and explanation sources quote."""
    entries = []
    st = ed.statements()
    for s_ in st["statements"]:
        entries += s_.get("published") or []
    for kind, field in (("interface", ed.get("page", "interface_published_field", default="published")),
                        ("hypotheses", "published_results")):
        for it in ed.items_of(kind):
            v = it.get(field) or []
            entries += v if isinstance(v, list) else [v]
    f = ed.path(ed.get("data", "explanations", default="explanations.json"))
    if f.exists():
        for x in json.loads(f.read_text()).get("items", {}).values():
            entries += x.get("sources") or []
    f = ed.path(ed.get("data", "pairs", default="pairs.json"))
    if f.exists():
        for x in json.loads(f.read_text()).get("items", {}).values():
            for r in x.get("rows") or []:
                entries += r.get("sources") or []
    return {(int(e["line_start"]), int(e["line_end"])): e.get("quotation") or "" for e in entries
            if isinstance(e, dict) and e.get("source") == source and e.get("line_start") and e.get("line_end")}


def squash(s):
    return re.sub(r"\s+", " ", s).strip()


def main_local(ed):
    papers = ed.cfg.get("local_papers") or []
    if not papers:
        sys.exit("no local_papers in edition.yaml")
    out_dir = ed.output / "local_crops"
    if out_dir.exists():
        shutil.rmtree(out_dir)
    out_dir.mkdir(parents=True)
    result, weak_all = {}, []
    for lp in papers:
        configure_local(ed, lp)
        # The paper's own file, then the files it \inputs that entries cite by their own path (`inputs`).
        files = [(lp["source"], None)] + [(f, local_input_rel(ed, lp, f)) for f in lp.get("inputs") or []]
        quoted = {f: cited_spans(ed, f) for f, _ in files}
        if not any(quoted.values()):
            print(f"{lp['source']}: no quoted span")
            continue
        # A span must still say what the entry quotes: a revision that moved lines fails here, not in a wrong crop.
        for f, _ in files:
            src = ed.rpath(f).read_text().splitlines()
            moved = [(a, b) for (a, b), q in quoted[f].items() if q and squash(q) not in squash("\n".join(src[a - 1:b]))]
            if moved:
                sys.exit(f"FAIL: {f}: lines {moved[:5]} no longer hold the quoted text; refresh the entries' line spans")
        rebuild()
        inputs, input_lines = {}, {}
        lines = parse_synctex(inputs, input_lines)
        info = run(["pdfinfo", str(TRACKED)]).stdout
        pw, ph = map(float, re.search(r"Page size:\s+([\d.]+) x ([\d.]+)", info).groups())
        for f, rel in files:
            if not quoted[f]:
                continue
            tex = ed.rpath(f).read_text().splitlines()
            if rel is None:
                out, weak = crop_spans(set(quoted[f]), lines, inputs, tex, pw, ph, prefix=JOB + "-")
            else:
                out, weak = crop_spans(set(quoted[f]), lines_of_input(input_lines, rel), inputs, tex, pw, ph,
                                       prefix=JOB + "-" + re.sub(r"[^A-Za-z0-9]+", "_", rel) + "-")
            result[f] = out
            weak_all += weak
            print(f"{f}: {len(out)} spans")
    (ed.output / "local_crops.json").write_text(json.dumps(result, indent=1))
    report({k: v for o in result.values() for k, v in o.items()}, weak_all)


if __name__ == "__main__":
    main()
