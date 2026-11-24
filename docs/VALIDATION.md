# Pre-publication validation

Checked on Linux with Python 3.14.8 and a Chromium browser through Playwright.

| Check | Result |
|---|---|
| Full test suite | 228 passed, no skips |
| Fresh installation | A new virtual environment installed this repository with pip; `editions --help` worked outside the checkout |
| Packaged skill | `editions install-skill --client claude --project DIR` installed the same skill files as the repository; tests also cover both clients, user scope, the current-project default, refusal and `--force` |
| Synthetic edition | Installed package built all four items and exported a static preview, with narration omitted and the supplied synthetic paper PDF matching its pin |
| Narration browser checks | Four passed: row hold and release by a Lean block tick, mobile width, rejection of a foreign origin or sender, and panel play/pause/all/end-state messages |
| Browser views | Eight views checked on desktop and eight at 390 px: no runtime errors, missing titles or page overflow |
| Screenshot | Captured from the installed synthetic example and visually reviewed; no real edition or reviewer records |
| Dated attributions | 40 before, zero after: 39 in engine/skill/docs and one in a test. The search included multiline comments and non-parenthesized author attributions |
| Attribution negative control | A temporary documentation file naming a synthetic maintainer and date caused the shipped-text test to fail; it passed after removal |
| Skill and content validation | Skill validator, public-text scan and Git whitespace check passed |

The broad name/path search left only the requested companion-tool mention in the README and a generic home-path
pattern in a privacy regression test. Project-specific test directories and figure names were replaced by synthetic
ones. Reserved example-domain email strings are fixture identities or SSH destinations, not contact addresses.
The sole real contact address is in the security policy and its checker. Package author and Git identities were
not changed. This cleanup covers the current file tree, not existing Git history.

## Reproduce

```sh
pip install -e '.[dev,snapshot]'
python -m playwright install chromium
python -m pytest -q -ra
python tools/check_public.py
export READING_EDITION_PATH="$PWD/examples"
editions rebuild narrated
editions serve narrated --reviewer example
python tools/check_views.py http://127.0.0.1:8765/
python tools/check_views.py http://127.0.0.1:8765/ --width 390
python tools/check_narrated.py http://127.0.0.1:8765/ --screenshot docs/screenshot.png
```

The narration check writes synthetic marks. Use a fresh copy of `examples/narrated` or a fresh reviewer handle for
each run. The example's README gives the export command and identifies its empty preview ledger.

## Existing limits

The current engine re-renders an item when its first saved mark introduces a fingerprint (`save()` in
`template.html`). That destroys and re-mounts inline playback, so a very first row tick can stop a narration rather
than resume it. The browser test selects a reading basis before starting playback, then verifies the row hold on
the resulting stable mount. The first-save reset is an engine behavior observed during this work and remains for
the engine maintainer to resolve; neither the synthetic player nor this branch changes that engine behavior.

The production player and its audio/figure generation pipeline were not moved or assessed. Only the interface was
read to write the contract. The synthetic player does not validate that pipeline, actual voice playback or Lean
proofs. No hosted CI run or GitHub reporting setting was verified. The repository owner still needs to enable
private vulnerability reporting, merge this branch and decide publication. Existing history was not rewritten.
