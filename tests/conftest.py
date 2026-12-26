from __future__ import annotations

import os
import subprocess
from pathlib import Path

import pytest

from agentflow import paths

# pytest's own temp folders go to the data folder too, not to %TEMP% on drive C.
TEST_TEMP = paths.home() / "tests"
TEST_TEMP.mkdir(parents=True, exist_ok=True)
os.environ.setdefault("PYTEST_DEBUG_TEMPROOT", str(TEST_TEMP))


@pytest.fixture(autouse=True)
def runs_folder(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """A private data folder, and enough free space whatever this machine has."""
    monkeypatch.setenv("AGENTFLOW_HOME", str(tmp_path / "data"))
    monkeypatch.setattr(paths, "free_gb", lambda _path: 100.0)
    return tmp_path / "data" / "runs"


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    path = tmp_path / "app"
    path.mkdir()
    (path / "README.md").write_text("app\n")
    git = ["git", "-c", "user.name=t", "-c", "user.email=t@t"]
    for args in (["init", "-q"], ["add", "."], ["commit", "-qm", "init"]):
        subprocess.run([*git, *args], cwd=path, check=True)
    return path
