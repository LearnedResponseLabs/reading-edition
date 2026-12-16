"""The narration player's Lean layout changes white space only, keeps each character's place, and fits its columns."""
import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

PLAYER = Path(__file__).resolve().parents[1] / "reading_edition" / "narrated" / "player.js"
TEXT = """variable {n : ℕ}

theorem toy [NeZero n] (a : Fin n → ℝ)
(M : {θ : Fin n → ℝ | (∀ p q, Edge p q → 0 <
  (fun (θ : Fin n → ℝ) (e : Fin n × Fin n) => θ e.2 - θ e.1 +
  Real.pi * (if e.2 < e.1 then 1 else 0)) θ (p,q) ∧ θ p = a p)} → ℝ)
  : let S := {θ : Fin n → ℝ | ∀ p, θ p = a p} let G := fun θ : Fin n → ℝ =>
  if θ = a then (if 0 < n then 1 else 2) else if 1 < n then 3 else 4
∃ g : S → ℝ, (∀ θ, g θ = G θ.val) ∧ ∀ z, ∃ h : 0 < z, g ⟨a, rfl⟩ = z :="""


def layout(text, cols):
    node = shutil.which("node")
    if not node:
        pytest.skip("node is not installed")
    src = PLAYER.read_text()
    code = src[src.index("const LEAN_HEAD="):src.index("// mount(R, P, O): R is the document")]
    js = code + "\nconst [t,c]=JSON.parse(require('fs').readFileSync(0,'utf8'));const r=leanLayout(t,c);" \
                "console.log(JSON.stringify({text:r.text,at:[...r.at]}));"
    out = subprocess.run([node, "-e", js], input=json.dumps([text, cols]), capture_output=True, text=True, check=True)
    return json.loads(out.stdout)


@pytest.mark.parametrize("cols", [36, 50, 80])
def test_only_white_space_changes(cols):
    r = layout(TEXT, cols)
    assert r["text"].split() == TEXT.split()
    assert all(r["text"][r["at"][i]] == c for i, c in enumerate(TEXT) if not c.isspace())
    assert max(map(len, r["text"].split("\n"))) <= cols


def test_structure_shows():
    lines = layout(TEXT, 50)["text"].split("\n")
    starts = {w: next(l for l in lines if l.lstrip().startswith(w)) for w in ("let S", "let G", "∃ g")}
    assert len({re.match(" *", l).end() for l in starts.values()}) == 1   # the lets and the statement after them


def test_text_that_fits_is_left_alone():
    t = "theorem t (n : ℕ) :\n    n = n ∧\n      n ≤ n :="
    assert layout(t, 60)["text"] == t
