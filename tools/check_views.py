#!/usr/bin/env python3
"""Open every view of a served edition in a headless browser and report views that throw or render no title.

    python3 tools/check_views.py http://127.0.0.1:8765/ [--browser PATH] [--width 390]

With --width, the page is opened at that viewport width and a view whose page scrolls sideways is reported too.
Use 390 px to check a narrow phone viewport, including long Lean source blocks.

Run it after changes to template.html or an edition's data schema to catch runtime errors, missing titles and
horizontal overflow. Needs Playwright and a Chromium-based browser, as snapshots do.
"""
import sys, json, re, urllib.request
from playwright.sync_api import sync_playwright

sys.path.insert(0, str(__import__('pathlib').Path(__file__).resolve().parents[1]))
from reading_edition.snapshot import find_browser  # noqa: E402
url = sys.argv[1]
html = urllib.request.urlopen(url).read().decode()
D = json.loads(re.search(r'id="edition-data">(.*?)</script>', html, re.S).group(1))
ids = [s["id"] for s in D["statements"]] + [x["id"] for k in ("interface", "hypotheses", "unformalized", "closing", "claims") for x in D.get(k) or []]
ids += ["overview", "abbreviations"] + ["sitting-%d" % s["n"] for s in D["sittings"]]
bad = []
with sync_playwright() as p:
    exe = sys.argv[sys.argv.index("--browser") + 1] if "--browser" in sys.argv else find_browser()
    b = p.chromium.launch(executable_path=exe, args=["--no-sandbox", "--disable-gpu"])
    width = int(sys.argv[sys.argv.index("--width") + 1]) if "--width" in sys.argv else None
    pg = b.new_page(viewport={"width": width, "height": 900}) if width else b.new_page()
    errs = []
    pg.on("pageerror", lambda e: errs.append(str(e)))
    pg.goto(url); pg.wait_for_timeout(1200)
    for i in ids:
        errs.clear()
        pg.evaluate(f"location.hash = '#{i}'"); pg.wait_for_timeout(60)
        ok = pg.evaluate("!!document.querySelector('#view h1')")
        wide = width and pg.evaluate("Math.max(document.documentElement.scrollWidth, document.body.scrollWidth) - innerWidth")
        if errs or not ok or (wide and wide > 0):
            bad.append((i, errs[:1], ok) + ((f"{wide}px wider than the screen",) if wide and wide > 0 else ()))
    b.close()
print(url, len(ids), "views" + (f" at {width}px" if width else "") + ";", len(bad), "broken", bad[:8])
sys.exit(1 if bad else 0)
