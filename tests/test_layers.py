"""Keeps the module boundaries described in agentflow/__init__.py from eroding."""
from __future__ import annotations

import ast
from pathlib import Path

import pytest

PACKAGE = Path(__file__).parents[1] / "agentflow"
# Which parts of agentflow each part may import.
ALLOWED = {
    "paths": set(), "config": set(), "console": set(), "process": set(), "prompts": {"config"},
    "agents": {"process", "agents"},
    "core": {"config", "paths", "process", "prompts", "agents.base", "core"},
    "monitor": {"console", "paths", "monitor"},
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
