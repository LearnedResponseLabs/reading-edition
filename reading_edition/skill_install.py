"""Install the packaged general skill for one client and scope."""
import os
from pathlib import Path
import shutil


def install_skill(client, project=None, user=False, force=False):
    if client not in ("claude", "codex"):
        raise ValueError(f"unknown client: {client}")
    if user and project is not None:
        raise ValueError("choose --project or --user")
    source = Path(__file__).with_name("skill")
    if not source.is_dir():  # source checkout or editable installation
        source = Path(__file__).resolve().parents[1] / "skill"
    if not (source / "SKILL.md").is_file():
        raise ValueError("the installation is missing its reading-edition skill")
    if user:
        base = (Path(os.environ.get("CODEX_HOME", "~/.codex")).expanduser()
                if client == "codex" else Path.home() / ".claude")
    else:
        base = Path(project or Path.cwd()).expanduser().resolve() / (".agents" if client == "codex" else ".claude")
    target = base / "skills" / "reading-edition"
    if target.is_symlink():
        raise ValueError(f"{target} is a symlink; remove the link before installing")
    if target.exists():
        if not force:
            raise ValueError(f"{target} already exists; use --force to replace it")
        if not target.is_dir():
            raise ValueError(f"{target} is not a skill directory")
        shutil.rmtree(target)
    shutil.copytree(source, target, ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
    return sorted(p for p in target.rglob("*") if p.is_file())
