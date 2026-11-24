#!/usr/bin/env python3
"""Replay every beat of narrated pages through their own player, silently: drive the figure to the beat's state, light
what the beat names, and check the beat's `expect`. A beat whose drive fails, whose light comes back empty, or whose
numbers miss its `expect` is a miss.

  python3 tools/check_drives.py FOLDER [PAGE ...] [--control] [--json FILE]

FOLDER is served over HTTP: a built edition's narrated folder (`out/page/narrated`), or a public narrations folder.
PAGEs are paths inside it; with none, every `index.html` with a `data.js` beside it. One line per page, then a
summary; exit 1 on any miss or on a page whose player does not mount. `--control` asks every lit beat to light a
target no figure has, so each must come back a miss: a check that passes its control is not checking lights.
"""
import argparse
import json
import sys
import threading
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

REPLAY = r"""async (control) => {
  const P = window.PILOT_PLAYER, out = {beats: P.all.length, lights: 0, lit: 0, expects: 0, misses: []};
  for (const q of P.all) {
    const drv = q.b.drive || {};
    if (control && drv.light) q.b.drive = Object.assign({}, drv, {light: {group: 'no-such-target'}});
    const light = (q.b.drive || {}).light || null;
    let r;
    try { r = await P.show(q, {voice: false, hold: false, look: false}); }
    catch (e) { r = {problems: [String(e.message || e)], lit: null}; }
    const why = [...((r && r.problems) || [])];
    if (light) { out.lights++; if (r && r.lit) out.lit++; else if (!why.length) why.push('nothing lit'); }
    if (q.b.expect) out.expects++;
    if (why.length) out.misses.push({track: q.t.id, beat: q.bi + 1, why: why.join('; ').slice(0, 200)});
  }
  return out;
}"""


class Quiet(SimpleHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *a):
        pass


def pages_in(folder):
    return sorted(p.relative_to(folder).as_posix() for p in folder.rglob("index.html") if (p.parent / "data.js").is_file())


def check(folder, pages=None, control=False, report=print):
    """Replay every beat of each page; returns {"pages": [...], "summary": {...}, "bad": n}."""
    from playwright.sync_api import sync_playwright
    from reading_edition.snapshot import ARGS, find_browser
    folder = Path(folder).resolve()
    pages = pages or pages_in(folder)
    server = ThreadingHTTPServer(("127.0.0.1", 0), partial(Quiet, directory=str(folder)))
    threading.Thread(target=server.serve_forever, daemon=True).start()
    results, tot, bad = [], dict(pages=0, beats=0, lights=0, lit=0, expects=0, misses=0), 0
    try:
        with sync_playwright() as pw:
            b = pw.chromium.launch(executable_path=find_browser(), args=ARGS)
            for rel in pages:
                p = b.new_page(viewport={"width": 1440, "height": 1000})
                errors = []
                p.on("pageerror", lambda e: errors.append(str(e)[:200]))
                try:
                    p.goto(f"http://127.0.0.1:{server.server_address[1]}/{rel}")
                    p.wait_for_function("window.PILOT_PLAYER && document.getElementById('caption').textContent.length > 0",
                                        timeout=30000)
                    r = p.evaluate(REPLAY, control)
                    if errors:
                        r["misses"].append({"track": None, "beat": None, "why": "page error: " + errors[0]})
                except Exception as e:
                    r = {"error": str(e).splitlines()[0][:200]}
                p.close()
                r["page"] = rel
                results.append(r)
                report(json.dumps(r, ensure_ascii=False))
                tot["pages"] += 1
                if "error" in r:
                    bad += 1
                    continue
                for k in ("beats", "lights", "lit", "expects"):
                    tot[k] += r[k]
                tot["misses"] += len(r["misses"])
                bad += bool(r["misses"])
            b.close()
    finally:
        server.shutdown()
        server.server_close()
    return {"pages": results, "summary": tot, "bad": bad}


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("folder", type=Path)
    ap.add_argument("pages", nargs="*")
    ap.add_argument("--control", action="store_true")
    ap.add_argument("--json", type=Path)
    a = ap.parse_args()
    res = check(a.folder, a.pages, a.control)
    if a.json:
        a.json.write_text(json.dumps(res, indent=1, ensure_ascii=False) + "\n")
    print("SUMMARY", json.dumps(res["summary"]), "pages with a miss or not mounted:", res["bad"])
    if a.control:
        every = res["summary"]["lights"] > 0 and all("error" not in r and len(r["misses"]) >= r["lights"] for r in res["pages"])
        print("CONTROL: " + ("every lit beat missed, as it must" if every else "the check let a missing light through"))
        sys.exit(0 if every else 1)
    sys.exit(1 if res["bad"] else 0)
