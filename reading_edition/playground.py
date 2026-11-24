"""The reader's Lean playgrounds: the copies the page opens, and resetting one to its original.

A playground is a Lean file the reader edits and evaluates: a sitting's playground and an exercise's own playground
(`learning`), and the file that draws the diagrams live (`diagrams.playground`). The page opens the *installed* copy,
a file in a built copy of the project outside the repository; the tracked `source` is its original. What the reader
types stays in that copy, so it never reaches version control, and a reset copies the original back over it.

A reset keeps the edited copy as `<name>.bak` beside it (the last one only), writes the original atomically (an
editor holding the file reloads it), and updates `<stem>.installed.sha256` when one is there (an installer's record
of what it last installed), so the installer sees an unedited copy and gives it later originals.
"""
import hashlib
import os
import shutil
import tempfile
from pathlib import Path


def sha(p):
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


def playgrounds(ed, data):
    """Every playground the built page names, once each (by installed copy): [{name, source, src, installed,
    install}], with `src` the original's absolute path."""
    found = []
    lr = data.get("learning") or {}
    for sp in (lr.get("sittings") or {}).values():
        found.append(sp.get("playground"))
    for it in (lr.get("items") or {}).values():
        found += [t.get("playground") for t in it.get("try", [])]
    dg = data.get("diagrams")
    if isinstance(dg, dict):
        found.append(dg.get("playground"))
    out, seen = [], set()
    for pg in found:
        if not pg or not pg.get("installed") or pg["installed"] in seen:
            continue
        seen.add(pg["installed"])
        out.append({"name": Path(pg["installed"]).name, "source": pg["source"], "src": str(ed.rpath(pg["source"])),
                    "installed": pg["installed"], "install": pg.get("install", "")})
    return sorted(out, key=lambda p: p["installed"])


def state(pg):
    """'missing' (not installed on this machine), 'original' (the same bytes as the source) or 'edited'."""
    inst = Path(pg["installed"])
    if not inst.is_file():
        return "missing"
    return "original" if sha(inst) == sha(pg["src"]) else "edited"


def reset(pg):
    """Copy the original over the installed copy. Returns {state, backup}: the state before, and the file the edited
    copy was kept in (None when it was already the original)."""
    inst, src = Path(pg["installed"]), Path(pg["src"])
    before = state(pg)
    if before == "missing":
        raise FileNotFoundError(f"{inst} is not installed on this machine" +
                                (f"; install it with: {pg['install']}" if pg.get("install") else ""))
    backup = None
    if before == "edited":
        backup = inst.with_name(inst.name + ".bak")
        shutil.copy2(inst, backup)
        fd, tmp = tempfile.mkstemp(dir=inst.parent, prefix="." + inst.name + ".")
        os.close(fd)
        try:
            shutil.copyfile(src, tmp)
            os.replace(tmp, inst)
        finally:
            if os.path.exists(tmp):
                os.unlink(tmp)
    stamp = inst.with_suffix(".installed.sha256")
    if stamp.exists():
        stamp.write_text(sha(src) + "\n")
    return {"state": before, "backup": str(backup) if backup else None}
