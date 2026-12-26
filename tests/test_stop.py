"""CTL-1 in docs/spec/01-features.md: stopping leaves a clear state and no program behind."""
from __future__ import annotations

import json
import subprocess
import sys
import time
from pathlib import Path

import pytest

from agentflow.process import clean_env, run_proc

PROGRAMS = Path(__file__).parent / "programs"
windows_only = pytest.mark.skipif(sys.platform != "win32", reason="uses a Windows console")


def python(program: str, *args: object) -> list[str]:
    return [sys.executable, "-B", str(PROGRAMS / program), *map(str, args)]


def start_hidden(cmd: list[str], out: Path) -> subprocess.Popen[bytes]:
    """In a console of its own, so that Ctrl+C there does not reach pytest."""
    assert sys.platform == "win32"
    hidden = subprocess.STARTUPINFO(dwFlags=subprocess.STARTF_USESHOWWINDOW, wShowWindow=0)
    with out.open("wb") as f:
        return subprocess.Popen(cmd, stdout=f, stderr=f, startupinfo=hidden,
                                creationflags=subprocess.CREATE_NEW_CONSOLE)


def assert_nothing_ticks(folder: Path) -> None:
    """The child of hang.py adds a line every 0.05 s while it lives."""
    ticks = folder / "ticks"
    time.sleep(0.2)
    size = ticks.stat().st_size
    assert size, "the child never ran, so this test proved nothing"
    time.sleep(0.6)
    assert ticks.stat().st_size == size, "a program is still running"


@windows_only
@pytest.mark.parametrize("where, on_ctrl_c, presses", [
    ("agent", "obeys", 1),  # the agent is gone before we can ask Windows for its children
    ("agent", "ignores", 1),
    ("gate", "obeys", 1),
    ("agent", "obeys", 8),
])
def test_ctrl_c_stops_everything(
    repo: Path, tmp_path: Path, runs_folder: Path, where: str, on_ctrl_c: str, presses: int,
) -> None:
    run = python("stoppable_run.py", repo, tmp_path, where, on_ctrl_c)
    out = tmp_path / "out.txt"
    console = start_hidden(python("press_ctrl_c.py", tmp_path / "ticks", presses, *run), out)
    assert console.wait(timeout=60) == 0, out.read_text("utf-8", "replace")
    assert_nothing_ticks(tmp_path)

    (folder,) = runs_folder.iterdir()
    last = json.loads((folder / "events.jsonl").read_text("utf-8").splitlines()[-1])
    assert (last["event"], last["status"]) == ("finish", "STOPPED")
    assert not (folder / "alive").exists() and not (folder / "tmp").exists()


@windows_only
def test_closing_the_window_stops_the_agents_too(repo: Path, tmp_path: Path) -> None:
    """Closing it, or ending agentflow in Task Manager, gives agentflow no chance to clean up."""
    run = start_hidden(python("stoppable_run.py", repo, tmp_path, "agent", "ignores"), tmp_path / "out.txt")
    deadline = time.monotonic() + 30
    while not (tmp_path / "ticks").exists() and time.monotonic() < deadline:
        time.sleep(0.05)
    run.kill()
    run.wait()
    assert_nothing_ticks(tmp_path)


def test_a_finished_program_leaves_nothing_running(tmp_path: Path) -> None:
    """Otherwise a left-over program could still change files after they were checked."""
    code = ("import pathlib, subprocess, sys, time\n"
            f"subprocess.Popen({python('hang.py', tmp_path, 'child')!r})\n"
            f"while not pathlib.Path({str(tmp_path / 'ticks')!r}).exists(): time.sleep(0.05)\n"
            "print('done')")
    wt = tmp_path / "wt"
    wt.mkdir()
    t0 = time.monotonic()
    assert run_proc([sys.executable, "-c", code], wt, clean_env(), 30) == (0, "done\n", "")
    assert time.monotonic() - t0 < 10
    assert_nothing_ticks(tmp_path)
