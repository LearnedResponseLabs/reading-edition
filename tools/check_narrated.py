#!/usr/bin/env python3
"""Check the synthetic narration, played by the engine's player: its row holds and its panel protocol; optionally
capture its initial inline view."""
import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


def check(url, screenshot=None):
    from playwright.sync_api import sync_playwright, expect
    from reading_edition.snapshot import ARGS, find_browser
    checks, errors = [], []
    with sync_playwright() as p:
        browser = p.chromium.launch(executable_path=find_browser(), args=ARGS)
        try:
            page = browser.new_page(viewport={"width": 1440, "height": 1080})
            page.on("pageerror", lambda err: errors.append(str(err)))
            page.goto(url + "#INT1")
            expect(page.locator("#saveState")).to_contain_text("Reviewing as")
            inline = page.locator("#narrated")
            expect(inline.get_by_role("button", name="Compare", exact=True)).to_be_visible()
            assert "Synthetic" in page.title(), "This check only writes to the synthetic example"
            expect(inline.locator(".pair-row")).to_have_count(2)
            if screenshot:
                page.screenshot(path=str(screenshot), full_page=True)
            # The first saved mark adds a fingerprint and re-renders the current engine's page.
            # Establish a reading basis before playback so the row-hold check tests a stable mount.
            page.locator("#basis").select_option("guided")
            expect(page.locator("#saveState")).to_have_text("Saved")
            expect(inline.get_by_role("button", name="Compare", exact=True)).to_be_visible()
            inline.get_by_label("Go on", exact=True).uncheck()
            inline.get_by_label("Wait for my check", exact=True).check()
            inline.get_by_role("button", name="Compare", exact=True).click()
            expect(inline.get_by_text("Waiting for your check of this row.", exact=True)).to_be_visible(timeout=7000)
            expect(inline.locator('.pair-row.nr-on')).to_have_attribute("data-decls", "Toy.twice")
            inline.locator('.pair-row').first.locator('input[type="checkbox"]').check()
            expect(inline.locator('.pair-row.nr-on')).to_have_attribute("data-decls", "Toy.thrice", timeout=7000)
            checks.append("inline row hold released by Lean block check")
            expect(inline.get_by_text("End of Compare.", exact=True)).to_be_visible(timeout=10000)
            page.set_viewport_size({"width": 390, "height": 844})
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth"), "Mobile overflow"
            checks.append("inline mobile width")
            page.set_viewport_size({"width": 1440, "height": 1080})
            page.goto(url + "#S01")
            page.get_by_role("button", name="Narrated ▶", exact=True).click()
            frame = page.frame_locator("iframe.nr-frame")
            expect(frame.get_by_role("button", name="Compare", exact=True)).to_be_visible()
            child = page.locator("iframe.nr-frame").element_handle().content_frame()
            page.evaluate("""() => { window.exampleStates = [];
                addEventListener('message', e => {if(e.data?.kind==='nr-state') exampleStates.push(e.data)}); }""")
            for origin, source in [("https://example.invalid", "parent"), (None, "window")]:
                child.evaluate("""([origin, source]) => dispatchEvent(new MessageEvent('message', {
                    origin: origin || location.origin, source: source === 'parent' ? parent : window,
                    data: {kind:'nr-cmd', play:'compare'}}))""", [origin, source])
            page.wait_for_timeout(600)
            expect(frame.locator("#play")).to_have_text("Play")
            assert not page.evaluate("exampleStates.some(s => s.playing)"), "a command from a foreign origin or the page itself played"
            checks.append("panel rejects foreign origin and wrong sender")
            page.evaluate("document.querySelector('iframe.nr-frame').contentWindow.postMessage({kind:'nr-cmd',play:'compare'},location.origin)")
            expect(frame.locator("#play")).to_have_text("Pause")
            page.wait_for_function("exampleStates.some(s => s.item==='S01' && s.playing && s.track==='compare')", timeout=5000)
            page.evaluate("document.querySelector('iframe.nr-frame').contentWindow.postMessage({kind:'nr-cmd',pause:true},location.origin)")
            expect(frame.locator("#play")).to_have_text("Play")
            page.wait_for_function("exampleStates.length && !exampleStates[exampleStates.length - 1].playing", timeout=5000)
            page.evaluate("document.querySelector('iframe.nr-frame').contentWindow.postMessage({kind:'nr-cmd',play:'all'},location.origin)")
            page.wait_for_function("exampleStates.some(s => s.item==='S01' && s.ended && s.track==='all' && !s.playing)", timeout=20000)
            checks.append("panel play pause all and end-state protocol")
            assert not errors, errors
        finally:
            browser.close()
    return checks


def check_public(url):
    """A public export's narration (export.narrated): it plays in the page and in the panel with "Go on" and no
    "Wait for my check", and a row with an unticked Lean block does not hold it."""
    from playwright.sync_api import sync_playwright, expect
    from reading_edition.snapshot import ARGS, find_browser
    checks, errors = [], []
    with sync_playwright() as p:
        browser = p.chromium.launch(executable_path=find_browser(), args=ARGS)
        try:
            page = browser.new_page(viewport={"width": 1440, "height": 1080})
            page.on("pageerror", lambda err: errors.append(str(err)))
            page.goto(url + "#INT1")
            assert "Synthetic" in page.title(), "This check is written for the synthetic example"
            inline = page.locator("#narrated")
            expect(inline.get_by_role("button", name="Compare", exact=True)).to_be_visible()
            expect(inline.locator(".pair-row")).to_have_count(2)
            expect(inline.get_by_label("Go on", exact=True)).to_be_checked()
            expect(inline.get_by_label("Wait for my check", exact=True)).to_have_count(0)
            checks.append("public inline: Go on, and no Wait for my check")
            inline.get_by_label("Go on", exact=True).uncheck()
            inline.get_by_role("button", name="Compare", exact=True).click()
            expect(inline.locator(".pair-row.nr-on")).to_have_attribute("data-decls", "Toy.thrice", timeout=7000)
            expect(inline.get_by_text("End of Compare.", exact=True)).to_be_visible(timeout=10000)
            expect(inline.get_by_text("Waiting for your check of this row.", exact=True)).to_have_count(0)
            checks.append("public inline: past an unticked row to the end")
            page.goto(url + "#S01")
            page.get_by_role("button", name="Narrated ▶", exact=True).click()
            frame = page.frame_locator("iframe.nr-frame")
            expect(frame.get_by_role("button", name="Compare", exact=True)).to_be_visible()
            panel = page.locator(".nr-panel")
            expect(panel.get_by_label("Go on", exact=True)).to_be_visible()
            expect(panel.get_by_label("Wait for my check", exact=True)).to_have_count(0)
            checks.append("public panel: Go on, and no Wait for my check")
            assert not errors, errors
        finally:
            browser.close()
    return checks


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("url")
    ap.add_argument("--screenshot", type=Path)
    args = ap.parse_args()
    import json
    print(json.dumps({"synthetic": True, "checks": check(args.url, args.screenshot)}, indent=2))
