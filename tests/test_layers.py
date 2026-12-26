"""Keeps the module boundaries described in agentflow/__init__.py from eroding."""
from __future__ import annotations

import ast
from pathlib import Path

import pytest

PACKAGE = Path(__file__).parents[1] / "agentflow"
# Which parts of agentflow each part may import.
ALLOWED = {
    "paths": set(), "config": set(), "console": set(), "process": {"paths", "process_tree"}, "process_tree": set(), "prompts": {"config"},
    "agents": {"config", "process", "settings", "agents"}, "settings": {"config", "paths"},
    "profiles": {"config", "paths", "settings"},
    "env_file": {"config", "paths", "process"},
    "core": {"config", "paths", "process", "prompts", "agents.base", "core"},
    "monitor": {"console", "paths", "settings", "monitor"},
}


def imports(file: Path) -> set[str]:
    found = set()
    for node in ast.walk(ast.parse(file.read_text(encoding="utf-8"))):
        names = [a.name for a in node.names] if isinstance(node, ast.Import) else []
        if isinstance(node, ast.ImportFrom) and node.module:
            names = [f"agentflow.{a.name}" for a in node.names] if node.module == "agentflow" else [node.module]
        found |= {n.removeprefix("agentflow.") for n in names if n.startswith("agentflow.")}
    return found


@pytest.mark.parametrize("part", ALLOWED)
def test_part_only_imports_what_it_may(part: str) -> None:
    files = list((PACKAGE / part).glob("*.py")) if (PACKAGE / part).is_dir() else [PACKAGE / f"{part}.py"]
    assert files
    for file in files:
        for name in imports(file):
            assert {name, name.split(".")[0]} & ALLOWED[part], f"{file.name} must not import agentflow.{name}"


def test_only_paths_decides_where_files_go() -> None:
    """STO-1, STO-2: nobody else asks the system for a temp or home folder."""
    for file in PACKAGE.rglob("*.py"):
        if file.name == "paths.py":
            continue
        tree = ast.parse(file.read_text(encoding="utf-8"))
        used = {a.name for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names}
        used |= {n.module for n in ast.walk(tree) if isinstance(n, ast.ImportFrom) and n.module}
        used |= {ast.unparse(n) for n in ast.walk(tree) if isinstance(n, ast.Attribute)}
        bad = {u for u in used if u == "tempfile" or u == "Path.home" or u.endswith("expanduser")}
        assert not bad, f"{file.name} must ask agentflow.paths instead of using {bad}"
