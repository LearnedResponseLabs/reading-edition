"""Serve an edition locally and keep one reviewer's ledger.

    python3 -m reading_edition.serve EDITION_DIR [--port 8765] [--reviewer HANDLE] [--host 127.0.0.1]

Serves the built page (index.html, crops/, paper.pdf) as one reviewer (default: the edition's
`ledgers.default_reviewer`). Each reviewer has a separate ledger file, and this server writes only its own.

It listens on 127.0.0.1 unless --host says otherwise: 0.0.0.0 (every interface) or one address, such as a tailnet's,
to read on a phone or another machine. The server has no login. Anyone who can reach the port can read the page and
the cited papers' cached copies and write this reviewer's ledger, so listen beyond 127.0.0.1 only on a private
network.

  GET  api/checks    this reviewer's ledger, with {reviewer, ledger}
  GET  api/ledgers   every reviewer's ledger, read-only (for the side-by-side view)
  POST api/checks    {id, status, note[, read_proof, basis, reconfirm, add, kind, parts]}
                     records the item's status, its unsent draft note, whether the reviewer also read the proof, and
                     how they read it (independent: before the edition's reading aids; guided: with them).
                     "add": text appends to the item's append-only log, with the time, the status, its kind (note or
                     simplification) and the fingerprint of what the page shows; "reconfirm": true re-stamps the
                     fingerprint after the reviewer re-checks a stale item. "parts": {key: hash} replaces the ticks on
                     the item's separate Lean blocks (key: the block's Lean name; hash: of the text it ticked); a post
                     without it keeps the ticks there are.
  GET  sources/<key>.pdf   a cited paper's cached copy (edition.yaml sources), never copied into the repository
  GET  media/<key><suffix>  a related media file (edition.yaml related.media), with byte ranges for seeking
  GET  api/snapshot?item=ID  the whole item as one PNG, with this reviewer's check and notes (reading_edition.snapshot,
                     run in a subprocess; one at a time)
  GET  api/playgrounds       the Lean playgrounds the page opens: each installed copy and whether it is the original,
                     edited by the reader, or missing on this machine
  POST api/playgrounds/reset {installed}  copies a playground's original over its installed copy, keeping the edited
                     copy as <name>.bak (reading_edition.playground); only copies the page names are accepted

Ledgers are written atomically. Only the edition's item ids and the statuses open, checked and question are accepted.
"""
import argparse
import datetime
import json
import os
import re
import signal
import subprocess
import sys
import tempfile
import threading
from pathlib import Path
from urllib.parse import parse_qs, urlparse
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer

from .config import Edition
from . import playground
from .live_runtime import Evaluator, Offline, Superseded

STATUSES = {"open", "checked", "question"}
BASES = {"", "independent", "guided"}
KINDS = {"note", "simplification"}
PART_HASH = re.compile(r"^[0-9a-f]{1,64}$")
HANDLE = re.compile(r"^[a-z0-9][a-z0-9_-]{0,31}$")
LOCK = threading.Lock()
SNAP_LOCK = threading.Semaphore(1)

ABOUT = ("A reviewer's ledger in a reading edition: one entry per item (statement record, interface item, hypothesis "
         "or unformalized item). status is open, checked or question; note is the unsent draft; read_proof says the "
         "reviewer also read the proof; basis says how they read the item (independent: before the edition's reading "
         "aids; guided: with them). log is the append-only list of the reviewer's notes, questions and proposed "
         "simplifications on the item, each with its time, the status then, its kind and the fingerprint it was "
         "written against. fp and fp_parts fingerprint what the item showed when it was last marked (the frozen "
         "statement, the definitions it uses, the paper passages). A mark whose fp differs from the served page's is "
         "stale. parts, where present, holds the reviewer's ticks on an item's separate Lean blocks: each block's Lean "
         "name and a hash of the text ticked; they record progress through the item and are not its status.")


def local_url(host, port):
    """The URL this machine reaches a server on: the loopback address when it listens on every interface."""
    return f"http://{'127.0.0.1' if host in ('', '0.0.0.0') else host}:{port}/"


def migrated_fp_note():
    return (f"stamped on {datetime.date.today().isoformat()} when fingerprints were introduced: the edition's pins had "
            "not changed since it was built, so the marked text is the text the fingerprint describes")


def page_data(ed):
    html = ed.page.read_text()
    m = re.search(r'<script type="application/json" id="edition-data">(.*?)</script>', html, re.S)
    if not m:
        raise ValueError(f"no edition data in {ed.page}")
    return json.loads(m.group(1))


def item_ids(data):
    ids = {s["id"] for s in data["statements"]}
    for k in ("interface", "hypotheses", "unformalized", "closing", "claims"):
        ids |= {x["id"] for x in data.get(k) or []}
    return ids


class Page:
    """The served page's item ids and fingerprints, read again whenever the page file changes.

    A rebuild under a running server then takes effect at once: marks are stamped with the fingerprints of the page
    the reviewer sees, and items the rebuild added can be marked. (Read once at startup, a server running across a
    rebuild stamped re-checks with its old fingerprints, so they stayed stale, and refused the new items.)"""

    def __init__(self, ed):
        self.ed, self.key, self.lock = ed, None, threading.Lock()
        self.ids, self.fp, self.changelog, self.playgrounds, self.media = set(), {}, [], [], {}
        self.current()

    def current(self):
        with self.lock:
            try:
                st = self.ed.page.stat()
                key = (st.st_mtime_ns, st.st_size)
                if key != self.key:
                    data = page_data(self.ed)
                    self.ids, self.fp, self.key = item_ids(data), data.get("fingerprints") or {}, key
                    self.changelog = data.get("changelog") or []
                    self.playgrounds = playground.playgrounds(self.ed, data)
                    # the media files too, from edition.yaml as it now stands: a rebuild that points a key at a new
                    # cut must not leave the server playing the old file against the new chapter times
                    self.media = media_files(Edition(self.ed.dir))
            except (OSError, ValueError):
                if self.key is None:
                    raise
                # a page caught mid-rewrite: keep the last complete one; the next request reads it again
        return self


class Ledgers:
    def __init__(self, ed, reviewer, page):
        self.ed, self.reviewer, self.page = ed, reviewer, page
        self.file = ed.ledger_path(reviewer)

    @property
    def fp(self):
        return self.page.current().fp

    def migrate(self, doc):
        """Bring an older ledger up to date: a single overwritten note becomes the log's first entry; marks from before
        fingerprints are stamped with the current ones (sound only while the pins are unchanged since the build)."""
        changed = doc.get("about") != ABOUT or doc.get("reviewer") != self.reviewer
        doc["about"], doc["reviewer"], doc["edition"] = ABOUT, self.reviewer, self.ed.id
        fps = self.fp
        for iid, item in doc.get("items", {}).items():
            if "fp" not in item and iid in fps:
                item["fp"], item["fp_parts"], item["fp_note"] = fps[iid]["fp"], fps[iid]["parts"], migrated_fp_note()
                for e in item.get("log") or []:
                    e.setdefault("fp", fps[iid]["fp"])
                changed = True
            if "log" not in item:
                note = (item.get("note") or "").strip()
                item["log"] = [{"at": item.get("at"), "status": item.get("status", "open"), "text": note,
                                "migrated": True}] if note else []
                item["note"] = ""
                changed = True
        return changed

    def load(self):
        if self.file.exists():
            doc = json.loads(self.file.read_text())
            self.migrate(doc)
            return doc
        return {"about": ABOUT, "reviewer": self.reviewer, "edition": self.ed.id, "items": {}}

    def store(self, doc):
        self.file.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp = tempfile.mkstemp(dir=self.file.parent, prefix=".ledger-", suffix=".json")
        with os.fdopen(fd, "w") as f:
            json.dump(doc, f, indent=1, ensure_ascii=False, sort_keys=True)
            f.write("\n")
        os.replace(tmp, self.file)

    def all(self):
        out = {}
        for r, f in self.ed.reviewers().items():
            try:
                out[r] = {"items": json.loads(f.read_text()).get("items", {})}
            except (OSError, ValueError):
                continue
        return out

    def record(self, iid, status, note, read_proof, basis, add, kind, reconfirm, parts=None):
        now = datetime.datetime.now().astimezone().isoformat(timespec="seconds")
        doc = self.load()
        item = doc["items"].get(iid) or {"log": []}
        log = list(item.get("log") or [])
        fp = self.fp.get(iid, {})
        if add:
            log.append({"at": now, "status": status, "kind": kind, "text": add, "fp": fp.get("fp")})
            note = ""
        if reconfirm and item.get("fp") and fp.get("fp") and item["fp"] != fp["fp"]:
            log.append(change_entry(iid, item, fp, self.page.current().changelog, now, status))
        entry = {"status": status, "note": note, "by": self.reviewer, "at": now, "log": log}
        if read_proof:
            entry["read_proof"] = True
        if basis:
            entry["basis"] = basis
        # ticks on the item's separate Lean blocks: progress marks beside the item's status, never part of it
        parts = item.get("parts") if parts is None else parts
        if parts:
            entry["parts"] = parts
        if add or reconfirm or status != item.get("status") or "fp" not in item:
            # a status set or a note added now is a judgment on the text the page shows now
            entry.update(fp=fp.get("fp"), fp_parts=fp.get("parts"), fp_at=now)
        else:
            entry.update({k: item[k] for k in ("fp", "fp_parts", "fp_note", "fp_at") if k in item})
        doc["items"][iid] = entry
        self.store(doc)
        return entry


def when(at):
    try:
        return datetime.datetime.fromisoformat(at)
    except (TypeError, ValueError):
        return None


def pending_changes(iid, mark, changelog):
    """The changelog entries a stale mark has not seen: entries naming the item, made after the mark was stamped
    (`fp_at`; a mark from before that field sees every entry), except those whose fingerprint is the marked one. The
    page applies the same rule."""
    stamped = when(mark.get("fp_at"))
    out = []
    for e in changelog:
        if iid not in (e.get("items") or []) or (e.get("fp") or {}).get(iid) == mark.get("fp"):
            continue
        t = when(e.get("at"))
        if stamped and t and t.tzinfo and stamped.tzinfo and t < stamped:
            continue
        out.append(e)
    return out


def change_entry(iid, mark, fp, changelog, now, status):
    """The log entry a re-check after a change leaves: what changed (the fingerprint parts) and the changelog entries
    the reviewer was shown, so the log keeps the item's history after the re-check box is gone."""
    old, new = mark.get("fp_parts") or {}, fp.get("parts") or {}
    parts = [k for k in dict.fromkeys([*old, *new]) if old.get(k) != new.get(k)] or ["the item"]
    pend = pending_changes(iid, mark, changelog)
    lines = ["Re-checked after a change to: " + "; ".join(parts) + "."]
    lines += [f"{(e.get('at') or '')[:10]} ({e['id']}): {e['text'].strip()}" for e in pend]
    if not pend:
        lines.append("No changelog entry describes this change.")
    return {"at": now, "status": status, "kind": "change", "text": "\n".join(lines), "parts": parts,
            "changes": [e["id"] for e in pend], "fp_from": mark.get("fp"), "fp": fp.get("fp")}


def media_files(ed):
    out = {}
    for key, m in ((ed.cfg.get("related") or {}).get("media") or {}).items():
        if m.get("path"):
            f = ed.rpath(m["path"])
            out[key + f.suffix] = f
    return out


def make_handler(ed, ledgers, sources, media=None, evaluator=None):
    """`media`: a fixed map of media files; None (the server's own) follows the page, read again after each rebuild."""
    def media_now():
        return media if media is not None else ledgers.page.current().media
    class Handler(SimpleHTTPRequestHandler):
        def __init__(self, *a, **kw):
            super().__init__(*a, directory=str(ed.output), **kw)

        def log_message(self, fmt, *args):
            pass

        def _json(self, code, body):
            raw = json.dumps(body).encode()
            self.send_response(code)
            self.send_header("Content-Type", "application/json")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)

        def do_GET(self):
            path = self.path.split("?")[0].split("#")[0]
            if path == "/api/checks":
                with LOCK:
                    doc = ledgers.load()
                return self._json(200, {**doc, "reviewer": ledgers.reviewer, "ledger": ledgers.file.name})
            if path == "/api/ledgers":
                with LOCK:
                    return self._json(200, {"reviewers": ledgers.all()})
            if path == "/api/snapshot":
                return self._snapshot()
            if path == "/api/live/status":
                return self._json(200, evaluator.status() if evaluator else {"state": "off", "where": None})
            if path == "/api/playgrounds":
                return self._json(200, {"playgrounds": [
                    {k: pg[k] for k in ("name", "source", "installed")} | {"state": playground.state(pg)}
                    for pg in ledgers.page.current().playgrounds]})
            mm = re.fullmatch(r"/media/([a-z0-9-]+\.[a-z0-9]+)", path)
            if mm:
                return self._media(media_now().get(mm.group(1)))
            m = re.fullmatch(r"/sources/([a-z0-9-]+)\.pdf", path)
            if m:
                f = sources.get(m.group(1))
                if not f or not f.is_file():
                    return self._json(404, {"error": "no cached copy of that source"})
                raw = f.read_bytes()
                self.send_response(200)
                self.send_header("Content-Type", "application/pdf")
                self.send_header("Content-Length", str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)
                return
            return super().do_GET()

        def _media(self, f):
            """A local media file, whole or by byte range (video players seek with Range requests)."""
            if not f or not f.is_file():
                return self._json(404, {"error": "that media file is not on this machine"})
            size = f.stat().st_size
            start, end = 0, size - 1
            rng = re.fullmatch(r"bytes=(\d*)-(\d*)", self.headers.get("Range", "") or "")
            if rng and (rng.group(1) or rng.group(2)):
                if rng.group(1):
                    start = int(rng.group(1))
                    end = min(int(rng.group(2)), size - 1) if rng.group(2) else size - 1
                else:
                    start = max(0, size - int(rng.group(2)))
                if start > end or start >= size:
                    self.send_response(416)
                    self.send_header("Content-Range", f"bytes */{size}")
                    self.end_headers()
                    return
                self.send_response(206)
                self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
            else:
                self.send_response(200)
            ctype = {".mp4": "video/mp4", ".webm": "video/webm", ".mp3": "audio/mpeg"}.get(f.suffix, "application/octet-stream")
            self.send_header("Content-Type", ctype)
            self.send_header("Accept-Ranges", "bytes")
            self.send_header("Content-Length", str(end - start + 1))
            self.end_headers()
            try:
                with f.open("rb") as fh:
                    fh.seek(start)
                    left = end - start + 1
                    while left > 0:
                        chunk = fh.read(min(1 << 20, left))
                        if not chunk:
                            break
                        self.wfile.write(chunk)
                        left -= len(chunk)
            except (BrokenPipeError, ConnectionResetError):
                pass

        def _snapshot(self):
            item = (parse_qs(urlparse(self.path).query).get("item") or [""])[0]
            if item not in ledgers.page.current().ids and item != "overview" and not re.fullmatch(r"sitting-\d+", item):
                return self._json(400, {"error": "unknown item"})
            if not SNAP_LOCK.acquire(timeout=1):
                return self._json(503, {"error": "another image is being rendered; try again in a moment"})
            try:
                fd, tmp = tempfile.mkstemp(suffix=".png")
                os.close(fd)
                cmd = [sys.executable, "-B", "-m", "reading_edition.snapshot",
                       local_url(*self.server.server_address[:2]), item, tmp,
                       "--width", str(ed.get("snapshot", "width", default=1280)),
                       "--scale", str(ed.get("snapshot", "scale", default=2))]
                if ed.get("snapshot", "browser"):
                    cmd += ["--browser", str(ed.get("snapshot", "browser"))]
                env = dict(os.environ)
                root = str(Path(__file__).resolve().parent.parent)
                env["PYTHONPATH"] = root + (os.pathsep + env["PYTHONPATH"] if env.get("PYTHONPATH") else "")
                try:
                    r = subprocess.run(cmd, capture_output=True, text=True, timeout=180, env=env)
                except subprocess.TimeoutExpired:
                    return self._json(504, {"error": "the renderer took too long"})
                if r.returncode != 0:
                    err = (r.stderr.strip().splitlines() or ["the renderer failed"])[-1]
                    return self._json(500, {"error": err.replace("snapshot: ", "")})
                raw = Path(tmp).read_bytes()
            finally:
                try:
                    os.unlink(tmp)
                except (OSError, UnboundLocalError):
                    pass
                SNAP_LOCK.release()
            self.send_response(200)
            self.send_header("Content-Type", "image/png")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)

        def _reset_playground(self):
            try:
                n = int(self.headers.get("Content-Length", "0"))
                installed = str(json.loads(self.rfile.read(min(n, 65536)))["installed"])
            except Exception:
                return self._json(400, {"error": "expected JSON {installed}"})
            pg = next((p for p in ledgers.page.current().playgrounds if p["installed"] == installed), None)
            if not pg:
                return self._json(400, {"error": "not a playground this page opens"})
            try:
                with LOCK:
                    done = playground.reset(pg)
            except FileNotFoundError as e:
                return self._json(404, {"error": str(e)})
            return self._json(200, {"ok": True, "name": pg["name"], "was": done["state"], "backup": done["backup"]})

        def _live(self):
            try:
                n = int(self.headers.get('Content-Length', '0'))
                if not 0 < n <= 16384:
                    raise ValueError('request too large or empty')
                body = json.loads(self.rfile.read(n))
                if not isinstance(body, dict) or set(body) - {'item', 'pilot', 'values', 'client'}:
                    raise ValueError('expected declared control values')
                if evaluator is None:
                    return self._json(503, {'error': 'live evaluation is off'})
                future = evaluator.submit(body['item'], body['pilot'], body['values'], body.get('client', 'reader'))
            except (ValueError, KeyError, TypeError):
                return self._json(400, {'error': 'invalid live playground values'})
            except Exception:
                return self._json(503, {'error': 'live evaluation is off'})
            try:
                return self._json(200, future.result(timeout=600))
            except Superseded:
                return self._json(409, {'error': 'a newer request replaced this one'})
            except Exception:
                return self._json(503, {'error': 'live evaluation is off'})

        def do_POST(self):
            if self.path.split('?')[0] == '/api/live':
                return self._live()
            if self.path.split("?")[0] == "/api/playgrounds/reset":
                return self._reset_playground()
            if self.path.split("?")[0] != "/api/checks":
                return self._json(404, {"error": "not found"})
            try:
                n = int(self.headers.get("Content-Length", "0"))
                body = json.loads(self.rfile.read(min(n, 65536)))
                iid, status, note = body["id"], body.get("status", "open"), str(body.get("note", ""))[:20000]
                add = str(body.get("add", "")).strip()[:20000]
                kind = body.get("kind") or "note"
                basis = body.get("basis") or ""
                read_proof = bool(body.get("read_proof"))
                reconfirm = bool(body.get("reconfirm"))
                parts = body.get("parts")
                if parts is not None and not (isinstance(parts, dict) and len(parts) <= 200 and all(
                        isinstance(k, str) and 0 < len(k) <= 400 and isinstance(v, str) and PART_HASH.match(v)
                        for k, v in parts.items())):
                    raise ValueError("parts")
            except Exception:
                return self._json(400, {"error": "expected JSON {id, status, note[, read_proof, basis, add, kind, parts]}"})
            if iid not in ledgers.page.current().ids or status not in STATUSES or basis not in BASES or kind not in KINDS:
                return self._json(400, {"error": "unknown item, status, basis or kind"})
            with LOCK:
                entry = ledgers.record(iid, status, note, read_proof, basis, add, kind, reconfirm, parts)
            return self._json(200, {"ok": True, "item": entry})
    return Handler


def main(argv=None):
    ap = argparse.ArgumentParser(prog="reading_edition.serve")
    ap.add_argument("edition")
    ap.add_argument("--port", type=int, default=8765)
    ap.add_argument("--reviewer")
    ap.add_argument("--host", default="127.0.0.1")
    args = ap.parse_args(argv)
    ed = Edition(args.edition)
    reviewer = args.reviewer or ed.default_reviewer
    if not HANDLE.match(reviewer):
        sys.exit("a reviewer handle is lower-case letters, digits, '-' or '_' (a handle, not a name)")
    page = Page(ed)
    ledgers = Ledgers(ed, reviewer, page)
    with LOCK:
        if ledgers.file.exists():
            doc = json.loads(ledgers.file.read_text())
            if ledgers.migrate(doc):
                ledgers.store(doc)
    sources = {v["key"]: ed.sources_cache / v["cache"] for v in ed.sources().values()}
    evaluator = Evaluator(ed) if ed.get('live', 'file') and ed.get('live', 'evaluate') is not False else None
    srv = ThreadingHTTPServer((args.host, args.port), make_handler(ed, ledgers, sources, None, evaluator))
    print(f"{ed.title}: {local_url(args.host, args.port)}  ({len(page.ids)} items; reviewer {reviewer}; "
          f"listening on {args.host}; ledger {ledgers.file})", flush=True)
    def stopping(signum, frame):
        raise KeyboardInterrupt
    signal.signal(signal.SIGTERM, stopping)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        if evaluator:
            evaluator.close()
        srv.server_close()


if __name__ == "__main__":
    main()
