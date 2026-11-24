from pathlib import Path
import sys

import pytest

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))
from reading_edition import cli
from reading_edition.mathcheck import signs
from tools.check_public import ATTRIBUTION, findings


def test_shipped_files_have_no_private_attributions_or_contacts():
    assert findings(REPO) == []


@pytest.mark.parametrize("name", ["author", "Researcher", "Other-project"])
def test_attribution_guard_catches_any_name_and_wrapped_comments(name):
    for sep in (" ", "\n  // ", "\n  # "):
        assert ATTRIBUTION.search("(" + name + "," + sep + "2031-02-03: an example)")


@pytest.mark.parametrize("client,folder", [("claude", ".claude"), ("codex", ".agents")])
def test_project_skill_install_refuses_overwrite_and_force_replaces(client, folder, tmp_path, capsys):
    args = ["install-skill", "--client", client, "--project", str(tmp_path)]
    cli.main(args)
    target = tmp_path / folder / "skills/reading-edition"
    assert (target / "SKILL.md").read_bytes() == (REPO / "skill/SKILL.md").read_bytes()
    assert (target / "edition_worker_prompt.md").is_file()
    assert str(target / "SKILL.md") in capsys.readouterr().out
    (target / "local-note.md").write_text("keep me")
    with pytest.raises(SystemExit) as exc:
        cli.main(args)
    assert exc.value.code == 2 and (target / "local-note.md").read_text() == "keep me"
    cli.main([*args, "--force"])
    assert not (target / "local-note.md").exists()


@pytest.mark.parametrize("client,folder", [("claude", ".claude"), ("codex", ".codex")])
def test_user_skill_install_uses_client_home(client, folder, tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.delenv("CODEX_HOME", raising=False)
    cli.main(["install-skill", "--client", client, "--user"])
    assert (tmp_path / folder / "skills/reading-edition/SKILL.md").is_file()


def test_codex_home_and_default_project(tmp_path, monkeypatch):
    monkeypatch.setenv("CODEX_HOME", str(tmp_path / "custom-codex"))
    cli.main(["install-skill", "--client", "codex", "--user"])
    assert (tmp_path / "custom-codex/skills/reading-edition/SKILL.md").is_file()
    monkeypatch.chdir(tmp_path)
    cli.main(["install-skill", "--client", "claude"])
    assert (tmp_path / ".claude/skills/reading-edition/SKILL.md").is_file()


def test_skill_install_scopes_are_exclusive():
    with pytest.raises(SystemExit) as exc:
        cli.main(["install-skill", "--client", "claude", "--project", ".", "--user"])
    assert exc.value.code == 2


def test_mathcheck_ignores_generic_directory_paths_but_keeps_math():
    assert not signs("See workspace/notes/alpha and collection/exports/x_data")
    assert not signs("Read source/Theorem.lean and https://example.invalid/math")
    assert signs("The variable x is positive")
    assert signs("The ratio x/y is bounded by z")
