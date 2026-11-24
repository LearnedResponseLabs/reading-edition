#!/usr/bin/env python3
"""Check shipped text for dated personal attributions and unapproved contact addresses."""
from pathlib import Path
import re
import subprocess

ROOT = Path(__file__).resolve().parents[1]
ATTRIBUTION = re.compile(r"\([\w][\w .'-]*,(?:\s|//|#)*\d{4}-\d{2}-\d{2}|\bauthor,(?:\s|//|#)*\d{4}-\d{2}-\d{2}", re.I)
CONTACT = "learnedresponselabs@gmail.com"


def findings(root=ROOT):
    paths = subprocess.check_output(["git", "ls-files", "-co", "--exclude-standard", "-z"], cwd=root).decode().split("\0")
    errors = []
    for name in sorted(set(paths) - {""}):
        p = root / name
        if not p.is_file() or p.suffix.lower() in (".png", ".woff2", ".pdf"):
            continue
        try:
            text = p.read_text()
        except UnicodeError:
            continue
        for m in ATTRIBUTION.finditer(text):
            errors.append(f"{name}:{text.count(chr(10), 0, m.start()) + 1}: dated attribution")
        for email in re.findall(r"\b[\w.+-]+@[\w.-]+\.[A-Za-z]{2,}\b", text):
            # Reserved example domains include fixture identities and synthetic SSH destinations.
            if email != CONTACT and not email.endswith((".invalid", ".example", "@example.com")):
                errors.append(f"{name}: unapproved contact address")
    return errors


if __name__ == "__main__":
    errors = findings()
    print("\n".join(errors) if errors else "Public text checks passed")
    raise SystemExit(bool(errors))
