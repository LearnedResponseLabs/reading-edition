"""editions: reading editions of papers with a Lean formalization (each paper statement beside its frozen Lean text,
with a review ledger per reviewer).

  list                                 every edition: items, each reviewer's marks, unanswered notes, pins, server
  questions [ED] [--all]               reviewers' notes with no answer yet (--all also lists answered ones)
  show ED ITEM                         one item's context: Lean text and location, paper anchors, reading, notes
  answer ED ITEM --question Q --text-file F [--date D] [--no-rebuild]
                                       record an answer to a reviewer's note (the edition's notes file), then rebuild
  stale [ED]                           marks made against an earlier version of an item, and what changed since
  changelog ED [ITEM ...] [--text T]   list the edition's changelog; with items and --text, record a change to them
                                       (rebuilds first, stamps each item's new fingerprint, then rebuilds again)
  ledger ED [--json]                   every reviewer's marks side by side: coverage and disagreements
  rebuild ED [--crops]                 rebuild the page (--crops first crops the typeset paper)
  mathcheck ED [--typeset F ...] [--list] [--dump F] [--json F] [--out DIR]
                                       prose with untypeset mathematics, KaTeX errors and the typeset table's state,
                                       from every view rendered headless (a scratch build, never the served page)
  serve ED [--port P] [--reviewer R] [--host H]
                                       start the edition's server for a reviewer if not running; print its URL
                                       (--host: listen on H, e.g. 0.0.0.0 or a tailnet address, not 127.0.0.1)
  snapshot ED ITEM [--out F] [--reviewer R]
                                       the whole item as one PNG, with the reviewer's check and notes
  playground ED [NAME ...] [--reset [--all]]
                                       the Lean playgrounds the page opens: original, edited or not installed here.
                                       --reset NAME copies the original back over the reader's copy (the edited one is
                                       kept as NAME.bak); --reset --all resets every edited one
  receipt ED [--reviewer R] [--reader-name N] [--read-proof] [--out F] [--draft] [--release-tag T] [--released L=P]
                                       the release receipt: the reader's marks, the texts they were given against,
                                       the reader, the time and the ledger's SHA-256 (no notes), with public paths
                                       (receipt.paths); refused if internal text remains, unless --draft; exit 0 iff
                                       certified
  export ED --out DIR [--reviewer R] [--public FILE] [--require-certified] [--repo-url U] [--paper-pdf F]
                                       a static, read-only copy of the page for a public site: the reviewer's marks
                                       baked in, no log, no server, no editor links, no crops of cited papers; the text
                                       gate runs over it and any hit stops it. Without --require-certified it is a
                                       preview and says so on every page (docs/CONFIG.md, Public export)
  init DIR                             write a starting edition.yaml in DIR
  install-skill --client {claude,codex} [--project DIR | --user] [--force]
                                       install the general reading-edition skill (default: current project)
  player DIR [--link] [--force]        write the engine's narration player into DIR (player.js, its stylesheets, the
                                       page shell and KaTeX), for narrated pages opened outside an edition; --link
                                       writes links to the engine's own files instead of copies

ED is an edition's id (edition.yaml `id`) or its directory name. Editions are found under the roots in
$READING_EDITION_PATH (colon-separated) and in ~/.config/reading-edition/roots (one per line): every directory there
holding an edition.yaml, or the root itself if it holds one.
"""
import argparse
import datetime
import difflib
import json
import os
import re
import socket
import subprocess
import sys
from pathlib import Path

from .config import CONFIG_NAME, Edition, find_editions
from .serve import local_url, pending_changes

QUESTION_WORDS = re.compile(r"^\s*(why|how|what|which|where|when|who|can|could|should|would|is|are|does|do|did|"
                            r"explain|clarify|please)\b", re.I)
ROOTS_FILE = Path.home() / ".config" / "reading-edition" / "roots"


def die(msg, code=2):
    print("editions:", msg, file=sys.stderr)
    sys.exit(code)


def roots():
    out = [p for p in os.environ.get("READING_EDITION_PATH", "").split(":") if p]
    if ROOTS_FILE.exists():
        out += [l.strip() for l in ROOTS_FILE.read_text().splitlines() if l.strip() and not l.startswith("#")]
    return out


def editions():
    return [Edition(d) for d in find_editions(roots())]


def find(name):
    eds = editions()
    hits = [e for e in eds if name in (e.id, e.dir.name)]
    if not hits:
        die(f"no edition {name!r}; known: " + (", ".join(e.id for e in eds) or "none (set READING_EDITION_PATH or "
                                                                              f"{ROOTS_FILE})"))
    return hits[0]


def jload(p, default=None):
    try:
        return json.loads(Path(p).read_text())
    except FileNotFoundError:
        return default


def norm(t):
    return " ".join((t or "").lower().split())


def ledgers(ed):
    """{reviewer: {item: mark}} for every reviewer with a ledger."""
    return {r: (jload(f, {}) or {}).get("items", {}) for r, f in ed.reviewers().items()}


def page_data(ed):
    """The data the built page embeds; the server accepts exactly these item ids."""
    if not ed.page.exists():
        return None
    m = re.search(r'<script type="application/json" id="edition-data">(.*?)</script>', ed.page.read_text(), re.S)
    return json.loads(m.group(1)) if m else None


def records(ed):
    """Every item record, from the built page's data if present, else from the edition's data files."""
    d = page_data(ed)
    recs = {}
    if d:
        for s in d.get("statements", []):
            recs[s["id"]] = s
        for k in ("interface", "hypotheses", "unformalized", "closing", "claims"):
            for x in d.get(k, []):
                recs[x["id"]] = x
        return recs
    for s in ed.statements()["statements"]:
        recs[s["id"]] = s
    for k in ("interface", "hypotheses", "unformalized", "claims"):
        for x in ed.items_of(k):
            recs[x["id"]] = x
    from .build import load_closing
    for x in load_closing(ed, ed.statements()):
        recs[x["id"]] = x
    return recs


def entries(item):
    """A reviewer's logged notes on an item, oldest first. Before the log existed an item kept one note, which each
    edit overwrote; such a note counts as the only entry."""
    if "log" in item:
        # a re-check after a change logs the changelog it was shown (kind "change"): history, not a note
        return [e for e in item.get("log") or [] if (e.get("text") or "").strip() and e.get("kind") != "change"]
    note = (item.get("note") or "").strip()
    return [{"at": item.get("at", ""), "status": item.get("status"), "text": note}] if note else []


def answers_note(answer, entry):
    """An answer names its note by the note's timestamp (`note_at`) or quotes it (`question`), as the page matches."""
    if answer.get("note_at"):
        return answer["note_at"] == (entry.get("at") or "")
    return norm(answer.get("question")) == norm(entry.get("text"))


def classify(ed):
    """Each logged note: answered (an answer quotes it, matched one to one, as the page does), simplification,
    question or comment; and each unsent draft."""
    nts = ed.notes()
    rows = []
    for reviewer, marks in ledgers(ed).items():
        for item, mk in marks.items():
            ans = nts.get(item, [])
            used = set()
            for e in entries(mk):
                text = e["text"].strip()
                j = next((j for j, n in enumerate(ans) if j not in used and answers_note(n, e)), None)
                if j is not None:
                    used.add(j)
                    kind = "answered"
                elif e.get("kind") == "simplification":
                    kind = "simplification"
                elif e.get("status") == "question" or "?" in text or QUESTION_WORDS.match(text):
                    kind = "question"
                else:
                    kind = "comment"
                rows.append({"reviewer": reviewer, "item": item, "kind": kind, "status": e.get("status"),
                             "at": e.get("at") or "", "note": text})
            if "log" in mk and (mk.get("note") or "").strip():
                rows.append({"reviewer": reviewer, "item": item, "kind": "draft", "status": mk.get("status"),
                             "at": mk.get("at") or "", "note": mk["note"].strip()})
    rows.sort(key=lambda r: r["at"])
    return rows


def stale_marks(ed):
    """Marks (checked or question) whose fingerprint differs from the built page's: {(reviewer, item): parts}."""
    fps = (page_data(ed) or {}).get("fingerprints") or {}
    out = {}
    for reviewer, marks in ledgers(ed).items():
        for item, mk in marks.items():
            now = fps.get(item)
            if not now or mk.get("status", "open") == "open" or not mk.get("fp") or mk["fp"] == now["fp"]:
                continue
            old = mk.get("fp_parts") or {}
            changed = [k for k in sorted(set(old) | set(now["parts"])) if old.get(k) != now["parts"].get(k)]
            out[(reviewer, item)] = changed or ["the item"]
    return out


def module(name, *args):
    return [sys.executable, "-B", "-m", "reading_edition." + name, *map(str, args)]


def run_env():
    env = dict(os.environ)
    pkg_root = str(Path(__file__).resolve().parent.parent)
    env["PYTHONPATH"] = pkg_root + (os.pathsep + env["PYTHONPATH"] if env.get("PYTHONPATH") else "")
    return env


def pins(ed):
    """Does the served page still show the repository's text? Runs the builder's pin check only."""
    r = subprocess.run(module("build", ed.dir, "--check-pins"), capture_output=True, text=True, env=run_env())
    return "current" if r.returncode == 0 else "CHANGED: " + ((r.stdout + r.stderr).strip().splitlines() or ["?"])[-1]


def servers():
    """Running edition servers: {(edition dir, reviewer): (pid, port, host)}."""
    found = {}
    for proc in Path("/proc").iterdir():
        if not proc.name.isdigit():
            continue
        try:
            args = [a.decode(errors="replace") for a in (proc / "cmdline").read_bytes().split(b"\0") if a]
            if "reading_edition.serve" not in args:
                continue
            rest = args[args.index("reading_edition.serve") + 1:]
            cwd = Path(os.readlink(proc / "cwd"))
            d = (cwd / rest[0]).resolve()
            port = int(rest[rest.index("--port") + 1]) if "--port" in rest else 8765
            reviewer = rest[rest.index("--reviewer") + 1] if "--reviewer" in rest else Edition(d).default_reviewer
            host = rest[rest.index("--host") + 1] if "--host" in rest else "127.0.0.1"
            found[(d, reviewer)] = (int(proc.name), port, host)
        except (OSError, ValueError, IndexError, Exception):
            continue
    return found


def cmd_list(a):
    srv = servers()
    eds = editions()
    if not eds:
        print("no reading editions under", ", ".join(roots()) or f"(no roots: set READING_EDITION_PATH or {ROOTS_FILE})")
        return
    for ed in eds:
        rows = classify(ed)
        print(f"{ed.id}  ({ed.dir})")
        print(f"  items {len(records(ed))}")
        for reviewer, mk in ledgers(ed).items():
            counts = {s: sum(1 for m in mk.values() if m.get("status") == s) for s in ("checked", "question")}
            print(f"  {reviewer}: checked {counts['checked']}, question {counts['question']}, "
                  f"read the proof {sum(1 for m in mk.values() if m.get('read_proof'))}")
        q = sum(1 for r in rows if r["kind"] == "question")
        c = sum(1 for r in rows if r["kind"] == "comment")
        sp = sum(1 for r in rows if r["kind"] == "simplification")
        dr = sum(1 for r in rows if r["kind"] == "draft")
        print(f"  unanswered: {q} question(s), {c} comment(s), {sp} proposed simplification(s); unsent drafts: {dr}; "
              f"answers on {len(ed.notes())} item(s)")
        print(f"  pins: {pins(ed)}; marks to re-check: {len(stale_marks(ed))}")
        mine = {r: v for (d, r), v in srv.items() if d == ed.dir}
        if mine:
            for r, (pid, port, host) in mine.items():
                print(f"  server: {local_url(host, port)} (reviewer {r}, pid {pid}{listening(host)})")
        else:
            print("  server: not running")


def cmd_questions(a):
    eds = [find(a.edition)] if a.edition else editions()
    any_out = False
    for ed in eds:
        recs = records(ed)
        rows = [r for r in classify(ed) if a.all or r["kind"] != "answered"]
        if not rows:
            continue
        any_out = True
        print(f"== {ed.id}  ({ed.dir})")
        for r in rows:
            rec = recs.get(r["item"], {})
            what = rec.get("lean_name") or rec.get("title") or rec.get("name") or rec.get("kind") or ""
            print(f"  [{r['kind']}] {r['item']}  {what}  ({r['reviewer']}, marked {r['status']}, {r['at']})")
            print("     " + r["note"].replace("\n", "\n     "))
    if not any_out:
        print("no unanswered notes" if not a.all else "no notes")


def cmd_show(a):
    ed = find(a.edition)
    rec = records(ed).get(a.item)
    if rec is None:
        die(f"no item {a.item} in {ed.id}")
    print(f"{a.item}  kind={rec.get('kind')}  {rec.get('lean_name', '')}")
    lean = rec.get("lean") or {}
    if lean:
        print(f"\nLean ({lean.get('file')}:{lean.get('line_start')}-{lean.get('line_end')}):\n{lean.get('text', '')}")
    for anc in rec.get("paper_anchors", []) or []:
        print(f"\npaper anchor {anc.get('anchor')}: {anc.get('role')}, page {anc.get('page')}")
    rd = rec.get("reading")
    if isinstance(rd, dict) and rd.get("text"):
        print("\nreading aid:", rd["text"])
    for k in ("definitions_used", "symbols", "rests_on", "examples"):
        if rec.get(k):
            print(f"\n{k}: {json.dumps(rec[k], ensure_ascii=False)[:600]}")
    wf = rec.get("watch_for") or []
    if wf:
        print("\nwatch_for:")
        for w in wf:
            print("  -", w[:500] + ("…" if len(w) > 500 else ""))
    for reviewer, marks in ledgers(ed).items():
        mk = marks.get(a.item)
        if not mk:
            continue
        extra = "; read the proof" if mk.get("read_proof") else ""
        extra += f"; basis {mk['basis']}" if mk.get("basis") else ""
        print(f"\n{reviewer}'s mark: {mk.get('status')} at {mk.get('at')}{extra}")
        for e in entries(mk):
            print(f"  log {e.get('at')} [{e.get('status')}{', ' + e['kind'] if e.get('kind') else ''}]: {e['text']}")
        if "log" in mk and (mk.get("note") or "").strip():
            print(f"  unsent draft: {mk['note']}")
    for n in ed.notes().get(a.item, []):
        print(f"\nanswer {n['date']} to {n['question']!r}:\n  {n['text'][:400]}…")
    if not lean and not rec.get("paper_anchors"):
        print("\nrecord:", json.dumps(rec, ensure_ascii=False, indent=1)[:3000])


def rebuild(ed, crops=False):
    if crops and ed.has_paper:
        r = subprocess.run(module("crops", ed.dir), env=run_env())
        if r.returncode:
            die("cropping the paper failed", r.returncode)
    if crops and ed.cfg.get("local_papers"):
        r = subprocess.run(module("crops", ed.dir, "--local"), env=run_env())
        if r.returncode:
            die("cropping the local papers failed", r.returncode)
    if crops and ed.sources():
        r = subprocess.run(module("sourcecrops", ed.dir), env=run_env())
        if r.returncode:
            die("cropping the cited papers failed", r.returncode)
    r = subprocess.run(module("build", ed.dir), capture_output=True, text=True, env=run_env())
    sys.stdout.write(r.stdout[-2000:])
    sys.stderr.write(r.stderr[-2000:])
    if r.returncode:
        die("the build failed", r.returncode)


def cmd_answer(a):
    ed = find(a.edition)
    if a.item not in records(ed):
        die(f"no item {a.item} in {ed.id}")
    text = Path(a.text_file).read_text().strip()
    if (a.question is None) == (a.note_at is None):
        die("name the note with exactly one of --question (its text) or --note-at (its timestamp)")
    if not text or not (a.question or a.note_at or "").strip():
        die("empty question or answer")
    if a.note_at and not any(e.get("at") == a.note_at for marks in ledgers(ed).values()
                             for e in entries(marks.get(a.item) or {})):
        die(f"no note on {a.item} logged at {a.note_at} (see `editions questions`)")
    p = ed.notes_path
    old = p.read_text() if p.exists() else json.dumps({"notes": {}}, indent=1) + "\n"
    doc = json.loads(old)
    if old != json.dumps(doc, indent=1, ensure_ascii=False) + "\n":
        die(f"{p} is not in canonical form (indent=1, ensure_ascii=False); patch it by hand")
    ents = doc["notes"].setdefault(a.item, [])
    ref = {"note_at": a.note_at.strip()} if a.note_at else {"question": a.question.strip()}
    if any(e.get("note_at") == ref.get("note_at") and norm(e.get("question")) == norm(ref.get("question"))
           and norm(e.get("text")) == norm(text) for e in ents):
        die("this answer is already recorded")
    ents.append({"date": a.date or datetime.date.today().isoformat(), **ref, "text": text})
    new = json.dumps(doc, indent=1, ensure_ascii=False) + "\n"
    removed = [l for l in difflib.ndiff(old.splitlines(), new.splitlines()) if l.startswith("- ")]
    if any(l[2:].strip() not in ("]", "}", "],", "},", '"notes": {}') for l in removed):
        die("refusing: the rewrite would change existing lines:\n" + "\n".join(removed[:5]))
    p.write_text(new)
    print(f"recorded an answer on {a.item} in {p}")
    if a.no_rebuild:
        return
    rebuild(ed)
    if any(d == ed.dir for d, _ in servers()):
        print("the server is running: reviewers see it on reload")


def cmd_stale(a):
    eds = [find(a.edition)] if a.edition else editions()
    any_out = False
    for ed in eds:
        p = pins(ed)
        st = stale_marks(ed)
        if p != "current":
            any_out = True
            print(f"== {ed.id}: pins {p}. The served page is the last good build; refresh the edition before trusting "
                  "new marks.")
        if st:
            any_out = True
            print(f"== {ed.id}: {len(st)} mark(s) made against an earlier version")
            led = ledgers(ed)
            log = (page_data(ed) or {}).get("changelog") or []
            for (reviewer, item), parts in sorted(st.items()):
                mk = led[reviewer][item]
                print(f"  {item} ({reviewer}: {mk.get('status')}, {mk.get('at')}): changed {', '.join(parts)}")
                pend = pending_changes(item, mk, log)
                for e in pend:
                    print(f"    {e['id']} {e['at'][:10]}: {e['text'].strip()}")
                if not pend:
                    print(f"    no changelog entry: add one with `editions changelog {ed.id} {item} --text ...`")
    if not any_out:
        print("no stale marks; pins current")


def changelog_path(ed):
    return ed.path(ed.get("data", "changelog", default="changelog.json"))


def cmd_changelog(a):
    ed = find(a.edition)
    p = changelog_path(ed)
    old = p.read_text() if p.exists() else json.dumps({"entries": []}, indent=1) + "\n"
    doc = json.loads(old)
    if not a.items:
        for e in doc["entries"]:
            print(f"{e['id']}  {e['at']}  {', '.join(e['items'])}  {e.get('commit') or ''}\n    {e['text']}")
        if not doc["entries"]:
            print(f"no changelog entries ({p})")
        return
    text = (Path(a.text_file).read_text() if a.text_file else a.text or "").strip()
    if not text:
        die("give the change with --text or --text-file")
    if old != json.dumps(doc, indent=1, ensure_ascii=False) + "\n":
        die(f"{p} is not in canonical form (indent=1, ensure_ascii=False); patch it by hand")
    recs = records(ed)
    unknown = [i for i in a.items if i not in recs]
    if unknown:
        die(f"no items {unknown} in {ed.id}")
    # Stamp the fingerprints of the changed text: rebuild first, so the page describes the edition as it is now.
    rebuild(ed)
    fps = (page_data(ed) or {}).get("fingerprints") or {}
    n = max([int(m.group(1)) for e in doc["entries"] if (m := re.fullmatch(r"C(\d+)", e["id"]))] + [0]) + 1
    try:
        commit = subprocess.run(["git", "-C", str(ed.root), "rev-parse", "--short", "HEAD"], capture_output=True,
                                text=True, timeout=10).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        commit = ""
    entry = {"id": f"C{n:03d}", "at": datetime.datetime.now().astimezone().isoformat(timespec="seconds"),
             "items": list(dict.fromkeys(a.items)), "text": text, "commit": a.commit or commit,
             "fp": {i: (fps.get(i) or {}).get("fp") for i in dict.fromkeys(a.items)}}
    doc["entries"].append(entry)
    new = json.dumps(doc, indent=1, ensure_ascii=False) + "\n"
    removed = [l for l in difflib.ndiff(old.splitlines(), new.splitlines()) if l.startswith("- ")]
    if any(l[2:].strip() not in ("]", "}", "],", "},", '"entries": []') for l in removed):
        die("refusing: the rewrite would change existing lines:\n" + "\n".join(removed[:5]))
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(new)
    print(f"recorded {entry['id']} on {', '.join(entry['items'])} in {p}")
    rebuild(ed)
    if any(d == ed.dir for d, _ in servers()):
        print("the server is running: reviewers see it on reload")


def ledger_report(ed):
    led = ledgers(ed)
    recs = records(ed)
    order = list(recs)
    data = page_data(ed) or {}
    if data.get("sittings"):
        order = [i for s in data["sittings"] for i in s["items"]]
    stale = stale_marks(ed)
    items = []
    for i in order:
        marks = {r: led[r][i] for r in led if i in led[r] and led[r][i].get("status", "open") != "open"}
        if not marks:
            continue
        statuses = {m["status"] for m in marks.values()}
        items.append({"id": i, "disagree": len(statuses) > 1, "reviews": {
            r: {"status": m["status"], "at": m.get("at"), "read_proof": bool(m.get("read_proof")),
                "basis": m.get("basis") or None, "stale": (r, i) in stale,
                "notes": len(entries(m)),
                "simplifications": sum(1 for e in m.get("log") or [] if e.get("kind") == "simplification")}
            for r, m in marks.items()}})
    return {"edition": ed.id, "items_total": len(order), "reviewers": sorted(led), "items": items,
            "generated": datetime.datetime.now().astimezone().isoformat(timespec="seconds")}


def cmd_ledger(a):
    ed = find(a.edition)
    rep = ledger_report(ed)
    if a.json:
        print(json.dumps(rep, ensure_ascii=False, indent=1))
        return
    rs = rep["reviewers"]
    print(f"{ed.id}: {len(rep['items'])} of {rep['items_total']} items marked by at least one reviewer; "
          f"reviewers: {', '.join(rs) or 'none'}")
    for r in rs:
        rv = [it["reviews"][r] for it in rep["items"] if r in it["reviews"]]
        print(f"  {r}: checked {sum(1 for x in rv if x['status'] == 'checked' and not x['stale'])}, question "
              f"{sum(1 for x in rv if x['status'] == 'question')}, read the proof {sum(1 for x in rv if x['read_proof'])}, "
              f"independent {sum(1 for x in rv if x['basis'] == 'independent')}, to re-check {sum(1 for x in rv if x['stale'])}")
    w = max([len(r) for r in rs] + [8])
    print("\n  item     " + "  ".join(r.ljust(w) for r in rs))
    for it in sorted(rep["items"], key=lambda x: not x["disagree"]):
        cells = []
        for r in rs:
            x = it["reviews"].get(r)
            cells.append(("—" if not x else x["status"] + ("*" if x["stale"] else "") + ("+p" if x["read_proof"] else ""))
                         .ljust(w))
        print(("! " if it["disagree"] else "  ") + it["id"].ljust(7) + "  " + "  ".join(cells))
    print("\n  ! reviewers disagree; * stale (marked against an earlier version); +p also read the proof")


def cmd_receipt(a):
    from . import receipt
    ed = find(a.edition)
    if page_data(ed) is None:
        die(f"{ed.id}: no built page; run `editions rebuild {ed.id}` first")
    rel = []
    for x in a.released or []:
        if "=" not in x:
            die(f"--released takes LABEL=PATH, not {x!r}")
        lab, path = x.split("=", 1)
        if not Path(path).is_file():
            die(f"--released {lab}: no file {path}")
        rel.append((lab, path))
    r = receipt.receipt(ed, a.reviewer or ed.default_reviewer, a.reader_name, a.read_proof, draft=a.draft,
                        release_tag=a.release_tag, released=rel)
    try:
        out, md = receipt.write(r, a.out or ed.output.parent / f"{ed.id}_receipt.json", receipt.internal_patterns(ed))
    except receipt.ReceiptError as e:
        die(f"{ed.id}: {e}")
    t = r["totals"]
    print(f"{ed.id}: {t['checked']} of {t['items']} items checked and current by {r['reader']['name']}; "
          f"{'CERTIFIED' if r['certified'] else 'NOT CERTIFIED'}; ledger sha256 {r['ledger_sha256']}")
    for p in r["problems"]:
        print("  NOT YET: " + p)
    print(f"  {out}\n  {md}")
    sys.exit(0 if r["certified"] else 1)


def cmd_export(a):
    from . import export as ex
    d = Path(a.edition)
    ed = Edition(d) if (d / CONFIG_NAME).is_file() else find(a.edition)
    try:
        r = ex.export(ed, a.out, a.reviewer, a.public, a.require_certified, a.repo_url, a.paper_pdf, a.paper_url,
                      keep_work=a.keep_work, release=a.release)
    except ex.ExportError as e:
        print(f"editions: {ed.id}: export refused:\n{e}", file=sys.stderr)
        sys.exit(1)
    t = r["totals"]
    print(f"{ed.id}: {r['mode']} export of {r['items']} items into {r['out']}: {t['checked']} checked and current, "
          f"{t['stale']} stale, {t['question']} questions, {t['open']} not yet; {'certified' if r['certified'] else 'not certified'}; "
          f"{r['size']['total']} bytes; text gate: {r['gate_hits']} hits")
    for w in r["warnings"]:
        print("  warning: " + w)


def cmd_rebuild(a):
    rebuild(find(a.edition), a.crops)


def listening(host):
    return "" if host == "127.0.0.1" else f", listening on {host}"


def cmd_mathcheck(a):
    from .mathcheck import main as mathcheck_main
    if a.typeset:
        a.typeset = [str(Path(f).resolve()) for f in a.typeset]
    sys.exit(mathcheck_main(find(a.edition), a))


def cmd_serve(a):
    ed = find(a.edition)
    reviewer = a.reviewer or ed.default_reviewer
    srv = servers()
    if (ed.dir, reviewer) in srv:
        pid, port, host = srv[(ed.dir, reviewer)]
        print(f"already running: {local_url(host, port)} (reviewer {reviewer}, pid {pid}{listening(host)})")
        if a.host and a.host != host:
            print(f"  it listens on {host}, not {a.host}; to change that, stop it (kill {pid}) and serve again")
        return
    if not ed.page.exists():
        die(f"no built page; run: editions rebuild {ed.id} --crops")
    used = {port for _, port, _ in srv.values()}
    host = a.host or "127.0.0.1"
    port = a.port or 8765
    while True:
        s = socket.socket()
        # as the server binds: a port left in TIME_WAIT by a stopped server is free to reuse
        s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            s.bind((host, port))
            s.close()
            if port not in used:
                break
        except OSError:
            pass
        port += 1
    logf = ed.output.parent / f"serve-{reviewer}.log"
    log = logf.open("a")
    proc = subprocess.Popen(module("serve", ed.dir, "--port", port, "--reviewer", reviewer, "--host", host),
                            stdout=log, stderr=subprocess.STDOUT, start_new_session=True, env=run_env())
    print(f"started: {local_url(host, port)} (reviewer {reviewer}, pid {proc.pid}{listening(host)}; log {logf})")


def cmd_playground(a):
    from . import playground
    from .serve import page_data
    ed = find(a.edition)
    if not ed.page.exists():
        die(f"no built page; run: editions rebuild {ed.id}")
    pgs = playground.playgrounds(ed, page_data(ed))
    if not pgs:
        die(f"{ed.id} opens no Lean playground")
    if a.names:
        want = {n.removesuffix(".lean") for n in a.names}
        chosen = [p for p in pgs if p["name"].removesuffix(".lean") in want]
        missing = want - {p["name"].removesuffix(".lean") for p in chosen}
        if missing:
            die(f"no playground named {', '.join(sorted(missing))}; the page opens: {', '.join(p['name'] for p in pgs)}")
    elif a.reset and not a.all:
        die("name the playgrounds to reset, or pass --all to reset every edited one")
    else:
        chosen = pgs
    for pg in chosen:
        st = playground.state(pg)
        if a.reset and st == "edited":
            done = playground.reset(pg)
            print(f"{pg['name']}: reset to the original ({pg['source']}); the edited copy is kept as {done['backup']}")
        elif a.reset and st == "missing":
            print(f"{pg['name']}: not installed here" + (f"; install it with: {pg['install']}" if pg["install"] else ""))
        else:
            print(f"{pg['name']}: {'already the original' if a.reset else st}  {pg['installed']}")


def cmd_snapshot(a):
    import time
    import urllib.request
    from .snapshot import SnapshotError, snapshot
    ed = find(a.edition)
    reviewer = a.reviewer or ed.default_reviewer
    if not ed.page.exists():
        die(f"no built page; run: editions rebuild {ed.id}")
    out = Path(a.out) if a.out else ed.output.parent / "snapshots" / f"{ed.id}-{a.item}.png"
    srv = servers().get((ed.dir, reviewer))
    proc = None
    if srv:
        base = local_url(srv[2], srv[1])
    else:   # a temporary server for this reviewer, stopped afterwards
        s = socket.socket()
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
        s.close()
        base = f"http://127.0.0.1:{port}/"
        proc = subprocess.Popen(module("serve", ed.dir, "--port", port, "--reviewer", reviewer),
                                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, env=run_env())
        for _ in range(50):
            try:
                urllib.request.urlopen(base + "api/checks", timeout=1).read()
                break
            except OSError:
                time.sleep(0.2)
    try:
        snapshot(base, a.item, out, a.width or ed.get("snapshot", "width", default=1280),
                 ed.get("snapshot", "browser"), scale=a.scale or ed.get("snapshot", "scale", default=2))
    except SnapshotError as e:
        die(str(e))
    finally:
        if proc:
            proc.terminate()
            proc.wait(timeout=10)
    print(f"wrote {out}")


def cmd_install_skill(a):
    from .skill_install import install_skill
    try:
        written = install_skill(a.client, a.project, a.user, a.force)
    except (OSError, ValueError) as exc:
        die(str(exc))
    for path in written:
        print(f"wrote {path}")


def cmd_player(a):
    from .build import place_player
    try:
        written = place_player(a.dir, a.link, a.force)
    except (OSError, ValueError) as exc:
        die(str(exc))
    print(f"{len(written)} written in {a.dir}" if written else f"{a.dir} already holds the engine's player")


def cmd_init(a):
    d = Path(a.dir).resolve()
    d.mkdir(parents=True, exist_ok=True)
    f = d / CONFIG_NAME
    if f.exists():
        die(f"{f} exists")
    f.write_text((Path(__file__).with_name("edition.example.yaml")).read_text())
    print(f"wrote {f}; fill it in, extract the edition data (see the skill), then: editions rebuild <id> --crops")


def main(argv=None):
    ap = argparse.ArgumentParser(prog="editions", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("list")
    q = sub.add_parser("questions")
    q.add_argument("edition", nargs="?")
    q.add_argument("--all", action="store_true")
    s = sub.add_parser("show")
    s.add_argument("edition")
    s.add_argument("item")
    an = sub.add_parser("answer")
    an.add_argument("edition")
    an.add_argument("item")
    an.add_argument("--question", help="the reviewer's note, verbatim (it is how the answer is matched)")
    an.add_argument("--note-at", help="instead of --question: the note's timestamp, as `editions questions` prints it "
                    "(the answer then carries no copy of the note)")
    an.add_argument("--text-file", required=True)
    an.add_argument("--date")
    an.add_argument("--no-rebuild", action="store_true")
    cl = sub.add_parser("changelog")
    cl.add_argument("edition")
    cl.add_argument("items", nargs="*")
    cl.add_argument("--text")
    cl.add_argument("--text-file")
    cl.add_argument("--commit", help="the commit that made the change (default: the repository's HEAD)")
    stl = sub.add_parser("stale")
    stl.add_argument("edition", nargs="?")
    lg = sub.add_parser("ledger")
    lg.add_argument("edition")
    lg.add_argument("--json", action="store_true")
    r = sub.add_parser("rebuild")
    r.add_argument("edition")
    r.add_argument("--crops", action="store_true")
    mc = sub.add_parser("mathcheck")
    mc.add_argument("edition")
    mc.add_argument("--typeset", nargs="+", help="typeset table(s) to check in place of edition.yaml's")
    mc.add_argument("--list", action="store_true")
    mc.add_argument("--dump")
    mc.add_argument("--json")
    mc.add_argument("--out")
    sv = sub.add_parser("serve")
    sv.add_argument("edition")
    sv.add_argument("--port", type=int)
    sv.add_argument("--reviewer")
    sv.add_argument("--host")
    sn = sub.add_parser("snapshot")
    sn.add_argument("edition")
    sn.add_argument("item")
    sn.add_argument("--out")
    sn.add_argument("--reviewer")
    sn.add_argument("--width", type=int)
    sn.add_argument("--scale", type=float, help="pixel density (default 2)")
    pl = sub.add_parser("playground")
    pl.add_argument("edition")
    pl.add_argument("names", nargs="*")
    pl.add_argument("--reset", action="store_true")
    pl.add_argument("--all", action="store_true")
    rc = sub.add_parser("receipt")
    rc.add_argument("edition")
    rc.add_argument("--reviewer")
    rc.add_argument("--reader-name", help="the reader's display name, when edition.yaml has no ledgers.names entry")
    rc.add_argument("--read-proof", action="store_true", help="also require 'read the proof' on every statement")
    rc.add_argument("--out", help="the receipt's JSON path (default: beside the page, <id>_receipt.json)")
    rc.add_argument("--draft", action="store_true", help="a preview: written even if a path still looks internal")
    rc.add_argument("--release-tag", help="a git tag every pinned Lean file must equal, blob for blob")
    rc.add_argument("--released", action="append", metavar="LABEL=PATH",
                    help="a file the release ships (tex, pdf, ...): recorded with its SHA-256; tex also gets its diff "
                         "from the checked source")
    ex = sub.add_parser("export")
    ex.add_argument("edition")
    ex.add_argument("--out", required=True)
    ex.add_argument("--reviewer")
    ex.add_argument("--public", help="the public settings (YAML or JSON)")
    ex.add_argument("--require-certified", action="store_true",
                    help="release mode: refuse unless the ledger certifies the edition (and the repository address and "
                         "the served paper are given); without it the export is a preview")
    ex.add_argument("--release", action="store_true",
                    help="release mode without certification: the repository address and the served paper are needed, and "
                         "an edition the ledger does not certify needs `label` in the settings")
    ex.add_argument("--repo-url", help="the Lean repository's address (never written into the settings or the engine)")
    ex.add_argument("--paper-pdf", help="the paper's file as the site serves it; its SHA-256 must equal the pinned PDF's")
    ex.add_argument("--paper-url", help="the paper's address from the page, overriding the settings")
    ex.add_argument("--keep-work", action="store_true", help="keep the build directory (OUT.work) for inspection")
    it = sub.add_parser("init")
    it.add_argument("dir")
    ins = sub.add_parser("install-skill", help="Install the general reading-edition skill")
    ins.add_argument("--client", required=True, choices=("claude", "codex"))
    dest = ins.add_mutually_exclusive_group()
    dest.add_argument("--project", type=Path, help="project root (default: current directory)")
    dest.add_argument("--user", action="store_true", help="install for the current user")
    ins.add_argument("--force", action="store_true", help="replace an existing reading-edition skill")
    pp = sub.add_parser("player", help="Write the engine's narration player into a folder")
    pp.add_argument("dir")
    pp.add_argument("--link", action="store_true", help="links to the engine's files instead of copies")
    pp.add_argument("--force", action="store_true", help="replace files that are not the engine's")
    a = ap.parse_args(argv)
    {"list": cmd_list, "questions": cmd_questions, "show": cmd_show, "answer": cmd_answer, "rebuild": cmd_rebuild, "mathcheck": cmd_mathcheck,
     "serve": cmd_serve, "stale": cmd_stale, "changelog": cmd_changelog, "ledger": cmd_ledger, "snapshot": cmd_snapshot, "playground": cmd_playground, "receipt": cmd_receipt, "export": cmd_export, "init": cmd_init, "install-skill": cmd_install_skill, "player": cmd_player}[a.cmd](a)


if __name__ == "__main__":
    main()
