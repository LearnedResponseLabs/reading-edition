"""Crops of the cited papers: each quoted statement where it is printed, and chosen figures.

    python3 -m reading_edition.sourcecrops EDITION_DIR

1. Every quotation the edition takes from a configured paper with a cached PDF (`sources.papers`) is found on its page
   from the PDF's word boxes (`pdftotext -bbox-layout`). The quotations are the statements' `published` entries, the
   interface and hypothesis items' published fields, and the explanations' `sources`.
2. The lines it spans are cropped across the page's text block, at the crop dpi, from the cached PDF (`pdftoppm`).
3. Figures listed under `source_figures` (`{source, page, bbox: [x0, y0, x1, y1] in PDF points from the top left,
   title, items}`) are cropped as given.
4. Writes `<output>/crops/src/*.png` and `<output>/source_crops.json`.

A quotation not found on its page is listed under `missed`, not cropped. Matching ignores whitespace and Unicode
compatibility forms, and joins words hyphenated across a line break. If the whole quotation is not found (inline
mathematics can come out of the text layer in another order), its first and last 24 characters are matched instead,
and the span between them is used when it is no more than three times the quotation's length. Failing that, a
unique match of its opening (at least 10 characters) is followed through the text character by character, skipping
quotation characters the text layer placed elsewhere (a superscript on its own line); if that follows less than 80% of
the quotation, the span is the quotation's length.
"""
import hashlib
import html
import json
import re
import subprocess
import sys
import unicodedata
from pathlib import Path

from .config import Edition

PAD = 3.0      # bp at the sides
PAD_TOP, PAD_BOTTOM = 5.0, 1.5   # superscripts rise above a line box; the next line's rise below it
DPI = 180
EDGE = 24      # characters matched at each end in the fallback


def norm(s):
    return re.sub(r"\s+", "", unicodedata.normalize("NFKC", s or ""))


def key(source, page, quotation):
    """The page data's key for a quotation: plain text, so the page can look it up without hashing."""
    return f"{source}\x01{page}\x01{quotation}"


def words(pdf, page):
    """[(text, line index, (xMin, yMin, xMax, yMax))] in reading order, and the page's line boxes."""
    out = subprocess.run(["pdftotext", "-bbox-layout", "-f", str(page), "-l", str(page), str(pdf), "-"],
                         capture_output=True, text=True, check=True).stdout
    lines, ws = [], []
    for li, m in enumerate(re.finditer(r'<line xMin="([\d.]+)" yMin="([\d.]+)" xMax="([\d.]+)" yMax="([\d.]+)">(.*?)</line>',
                                       out, re.S)):
        lines.append(tuple(float(m.group(i)) for i in range(1, 5)))
        for w in re.finditer(r'<word xMin="([\d.]+)" yMin="([\d.]+)" xMax="([\d.]+)" yMax="([\d.]+)">(.*?)</word>', m.group(5)):
            ws.append((html.unescape(w.group(5)), li, tuple(float(w.group(i)) for i in range(1, 5))))
    return ws, lines


def locate(ws, quotation):
    """The first and last word index of the quotation in the page's words, or None."""
    for dehyphen in (True, False):
        text, owner = "", []
        for i, (w, li, _) in enumerate(ws):
            t = norm(w)
            last_on_line = i + 1 == len(ws) or ws[i + 1][1] != li
            if dehyphen and last_on_line and t.endswith("-") and len(t) > 1:
                t = t[:-1]
            text += t
            owner += [i] * len(t)
        q = norm(quotation)
        if not q:
            return None
        j = text.find(q)
        if j >= 0:
            return owner[j], owner[j + len(q) - 1]
        if len(q) > 2 * EDGE:
            a, b = text.find(q[:EDGE]), text.find(q[-EDGE:])
            if a >= 0 and b >= a and b + EDGE - a <= 3 * len(q):
                return owner[a], owner[b + EDGE - 1]
        edge = min(EDGE, len(q) // 2)
        a = text.find(q[:edge]) if edge >= 10 else -1
        if a >= 0 and text.find(q[:edge], a + 1) < 0:   # a unique opening
            # Follow the quotation through the text, skipping its characters that the text layer put elsewhere (a
            # superscript set on its own line); when most of it is followed, the span ends at its last match.
            pos, last, hit = a, a, 0
            for ch in q:
                if pos < len(text) and text[pos] == ch:
                    last, pos, hit = pos, pos + 1, hit + 1
            if hit >= 0.8 * len(q):
                return owner[a], owner[last]
            return owner[a], owner[min(a + len(q), len(text)) - 1]   # else: the quotation's length
    # Last, the letters alone: the text layer writes some mathematics its own way (a mapsto as '7→', a bar after its
    # letter, '6=' for ≠), but the words around it are the same. Only a unique match of a long enough run counts.
    text, owner = "", []
    for i, (w, _, _) in enumerate(ws):
        t = re.sub(r"[^A-Za-z]", "", norm(w))
        text += t
        owner += [i] * len(t)
    q = re.sub(r"[^A-Za-z]", "", norm(quotation))
    j = text.find(q) if len(q) >= 12 else -1
    if j >= 0 and text.find(q, j + 1) < 0:
        return owner[j], owner[j + len(q) - 1]
    return None


def neighbours(lines, l0, l1):
    """How far a crop of lines l0..l1 may reach without cutting through the text lines above and below it: the padding
    leaves room for superscripts, but on tightly set pages it would take in half of the next line."""
    mid = lambda b: (b[1] + b[3]) / 2
    outside = [b for i, b in enumerate(lines) if not l0 <= i <= l1 and b[2] - b[0] > 100]
    above = [b[3] for b in outside if b[3] <= mid(lines[l0])]
    below = [b[1] for b in outside if b[1] >= mid(lines[l1])]
    return (max(above) if above else float("-inf")), (min(below) if below else float("inf"))


def render(pdf, page, box, dst, dpi=DPI):
    x0, y0, x1, y1 = box
    s = dpi / 72.0
    dst.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(["pdftoppm", "-hide-annotations", "-r", str(dpi), "-f", str(page), "-l", str(page), "-x", str(int(x0 * s)),
                    "-y", str(int(y0 * s)), "-W", str(int((x1 - x0) * s) + 1), "-H", str(int((y1 - y0) * s) + 1),
                    "-png", "-singlefile", str(pdf), str(dst.with_suffix(""))], check=True, capture_output=True)


def quotations(ed):
    """(source, page, quotation) for every quotation the edition takes from a paper, once each."""
    st = ed.statements()
    found = []
    for s in st["statements"]:
        found += s.get("published") or []
    field = (ed.cfg.get("page") or {}).get("interface_published_field") or "published"
    for x in ed.items_of("interface"):
        found += x.get(field) or []
    for x in ed.items_of("hypotheses"):
        found += x.get("published_results") or []
    ef = ed.path(ed.get("data", "explanations", default="explanations.json"))
    if ef.exists():
        for x in (json.loads(ef.read_text()).get("items") or {}).values():
            found += x.get("sources") or []
    pf = ed.path(ed.get("data", "pairs", default="pairs.json"))
    if pf.exists():
        for x in (json.loads(pf.read_text()).get("items") or {}).values():
            for r in x.get("rows") or []:
                found += r.get("sources") or []
    seen, out = set(), []
    for p in found:
        if isinstance(p, dict) and p.get("quotation") and p.get("page") is not None:
            k = key(p.get("source", ""), p["page"], p["quotation"])
            if k not in seen:
                seen.add(k)
                out.append((p.get("source", ""), p["page"], p["quotation"]))
    return out


def paper_for(ed, source):
    m = re.search(r"arXiv:(?:\d{4}\.\d{4,5}|[a-z-]+(?:\.[A-Z]{2})?/\d{7})v\d+", source or "")
    src = ed.sources().get(m.group(0)) if m else None
    return (ed.sources_cache / src["cache"], src["key"]) if src else (None, None)


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    ed = Edition(argv[0])
    dpi = ed.get("crops", "dpi", default=DPI)
    outdir = ed.output / "crops" / "src"
    manifest = {"crops": {}, "missed": [], "figures": []}
    cache = {}
    for source, page, q in quotations(ed):
        pdf, skey = paper_for(ed, source)
        if not pdf or not pdf.is_file():
            continue
        if (pdf, page) not in cache:
            cache[(pdf, page)] = words(pdf, page)
        ws, lines = cache[(pdf, page)]
        span = locate(ws, q)
        if not span:
            manifest["missed"].append({"source": source, "page": page, "quotation": q})
            continue
        l0, l1 = ws[span[0]][1], ws[span[1]][1]
        body = [b for b in lines if b[2] - b[0] > 100] or lines   # the text block: wide lines, not page numbers
        top, bottom = neighbours(lines, l0, l1)
        box = (min(b[0] for b in body) - PAD, max(top, min(lines[i][1] for i in range(l0, l1 + 1)) - PAD_TOP),
               max(b[2] for b in body) + PAD, min(bottom, max(lines[i][3] for i in range(l0, l1 + 1)) + PAD_BOTTOM))
        name = f"{skey}-p{page}-{hashlib.sha256(q.encode()).hexdigest()[:10]}.png"
        render(pdf, page, box, outdir / name, dpi)
        manifest["crops"][key(source, page, q)] = {"file": f"crops/src/{name}", "lines": l1 - l0 + 1}
    for i, f in enumerate(ed.cfg.get("source_figures") or []):
        pdf, skey = paper_for(ed, f.get("source"))
        if not pdf or not pdf.is_file():
            sys.exit(f"source_figures[{i}]: no cached copy for {f.get('source')}")
        name = f"{skey}-p{f['page']}-fig{i + 1}.png"
        render(pdf, f["page"], f["bbox"], outdir / name, dpi)
        manifest["figures"].append({**f, "file": f"crops/src/{name}"})
    (ed.output / "source_crops.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=1) + "\n")
    print(f"source crops: {len(manifest['crops'])} quotations, {len(manifest['figures'])} figures, "
          f"{len(manifest['missed'])} not found on their page")
    for m in manifest["missed"]:
        print(f"  not found: {m['source']} p. {m['page']}: {m['quotation'][:70]}")


if __name__ == "__main__":
    main()
