"""Every place agentflow writes to is decided here. No other module picks a folder.

    <home>/                     AGENTFLOW_HOME, or agentflow-data on the drive agentflow is on
      config.toml               the user's settings, see settings.py
      cache/pip, cache/npm      shared by all runs
      runs/<run>/               events.jsonl, alive
        wt/                     the agents' copy of the repository
        tmp/                    TEMP of everything started in wt, removed when the run ends
      check/, demo/             work folders of --check and demo.py
"""
from __future__ import annotations

import os
import shutil
import stat
import sys
import tempfile
from collections.abc import Callable, Iterator
from contextlib import contextmanager, suppress
from pathlib import Path


def home() -> Path:
    chosen = os.environ.get("AGENTFLOW_HOME")
    if chosen:
        return Path(chosen).resolve()
    # Drive C is often small, and a short path keeps node_modules below the 260 character limit.
    here = Path(__file__).resolve()
    return (Path(here.anchor) if sys.platform == "win32" else Path.home()) / "agentflow-data"


def config_file() -> Path:
    return home() / "config.toml"


def env_file() -> Path:
    """Next to agentflow.py. Never the .env of the repository being worked on."""
    return Path(__file__).resolve().parents[1] / ".env"


def runs_root() -> Path:
    return home() / "runs"


def temp_folder(cwd: Path) -> Path:
    """Processes that work in <folder>/wt have their temp folder in <folder>/tmp."""
    return cwd.with_name("tmp")


def child_env(cwd: Path) -> dict[str, str]:
    """Keeps temp files and download caches of a child process inside the data folder."""
    tmp = temp_folder(cwd)
    tmp.mkdir(parents=True, exist_ok=True)
    return {
        "TEMP": str(tmp), "TMP": str(tmp), "TMPDIR": str(tmp),
        "PIP_CACHE_DIR": str(home() / "cache" / "pip"),
        "NPM_CONFIG_CACHE": str(home() / "cache" / "npm"),  # npm accepts it in any case
    }


def new_folder(kind: str) -> Path:
    """A fresh folder in <home>/<kind> that stays."""
    parent = home() / kind
    parent.mkdir(parents=True, exist_ok=True)
    return Path(tempfile.mkdtemp(dir=parent))


@contextmanager
def scratch(kind: str) -> Iterator[Path]:
    """A fresh folder in <home>/<kind> that is removed afterwards."""
    folder = new_folder(kind)
    try:
        yield folder
    finally:
        remove_tree(folder)


def remove_tree(folder: Path) -> None:
    """Delete what can be deleted. A file that is still in use is not worth failing a run for."""
    def retry(func: Callable[[str], object], name: str, _error: object) -> None:
        with suppress(OSError):  # Windows refuses to delete read-only files, and git makes those
            os.chmod(name, stat.S_IRWXU)
            func(name)

    if sys.version_info >= (3, 12):
        shutil.rmtree(folder, onexc=retry)
    else:
        shutil.rmtree(folder, onerror=retry)


def free_gb(path: Path) -> float:
    """Free space on the drive that holds `path`, which need not exist yet."""
    while not path.exists() and path != path.parent:
        path = path.parent
    return shutil.disk_usage(path).free / 1024**3
