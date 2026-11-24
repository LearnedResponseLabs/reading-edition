"""Render one item of a served edition as a single PNG, the whole item at once.

    python3 -m reading_edition.snapshot URL ITEM OUT.png [--width 1280] [--scale 2] [--browser PATH]

URL is a running edition server (http://127.0.0.1:8765/). The page opens in snapshot mode (?snapshot=1): no side list,
no buttons, every crop loaded, with a caption naming the edition, the item and the time. The reviewer's check and
notes are included as that server shows them. --scale is the pixel density (2: twice the page's pixels each way, as
on a high-density screen); it backs off for an item so tall that the image would pass MAX_HEIGHT pixels.

Needs Playwright (pip install playwright) and a Chromium-based browser: $READING_EDITION_BROWSER, edition.yaml
`snapshot.browser`, a browser found on this machine, or Playwright's own Chromium (playwright install chromium).
"""
import argparse
import os
import shutil
import sys
from pathlib import Path

CANDIDATES = ["/opt/brave.com/brave/brave", "/opt/google/chrome/chrome", "/usr/lib64/chromium-browser/chromium-browser",
              "/usr/lib/chromium/chromium", "/usr/lib/chromium-browser/chromium-browser",
              "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
              "/Applications/Brave Browser.app/Contents/MacOS/Brave Browser",
              "/Applications/Chromium.app/Contents/MacOS/Chromium"]
NAMES = ["chromium", "chromium-browser", "google-chrome", "google-chrome-stable", "brave-browser", "brave"]
MAX_HEIGHT = 32000   # device pixels; Chromium renders taller full-page captures unreliably
ARGS = ["--no-sandbox", "--disable-gpu", "--disable-extensions", "--disable-component-update", "--no-first-run",
        "--disable-crash-reporter"]


class SnapshotError(Exception):
    pass


def find_browser(configured=None):
    """The browser to drive: explicit, then $READING_EDITION_BROWSER, then known install paths. None means Playwright's
    own Chromium."""
    for c in (configured, os.environ.get("READING_EDITION_BROWSER")):
        if c:
            if not Path(c).expanduser().exists():
                raise SnapshotError(f"browser not found: {c}")
            return str(Path(c).expanduser())
    for c in CANDIDATES:
        if Path(c).exists():
            return c
    for n in NAMES:
        w = shutil.which(n)
        if w:
            return w
    return None


def snapshot(url, item, out, width=1280, browser=None, timeout_ms=60000, scale=2.0):
    try:
        from playwright.sync_api import sync_playwright
    except ImportError as e:
        raise SnapshotError("snapshots need Playwright: pip install playwright") from e
    exe = find_browser(browser)
    out = Path(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as p:
        try:
            b = p.chromium.launch(executable_path=exe, headless=True, args=ARGS) if exe else p.chromium.launch()
        except Exception as e:  # noqa: BLE001 - report any launch failure plainly
            raise SnapshotError(f"could not start a browser ({exe or 'Playwright Chromium'}): {e}") from e
        try:
            def render(dpr):
                pg = b.new_page(viewport={"width": width, "height": 900}, device_scale_factor=dpr)
                pg.goto(url.rstrip("/") + "/?snapshot=1#" + item, timeout=timeout_ms)
                pg.wait_for_function("document.body.dataset.snapshotReady === '1'", timeout=timeout_ms)
                if pg.evaluate("document.body.dataset.snapshotItem") != item:
                    raise SnapshotError(f"no item {item} in this edition")
                return pg
            pg = render(scale)
            height = pg.evaluate("document.documentElement.scrollHeight")
            if height * scale > MAX_HEIGHT and scale > 1:
                pg.close()
                pg = render(max(1.0, MAX_HEIGHT / height))
            pg.screenshot(path=str(out), full_page=True)
        finally:
            b.close()
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(prog="reading_edition.snapshot", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("url")
    ap.add_argument("item")
    ap.add_argument("out")
    ap.add_argument("--width", type=int, default=1280)
    ap.add_argument("--scale", type=float, default=2.0)
    ap.add_argument("--browser")
    a = ap.parse_args(argv)
    try:
        print(snapshot(a.url, a.item, a.out, a.width, a.browser, scale=a.scale))
    except SnapshotError as e:
        print("snapshot:", e, file=sys.stderr)
        sys.exit(2)


if __name__ == "__main__":
    main()
