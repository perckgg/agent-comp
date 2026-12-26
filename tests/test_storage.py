"""STO-1, STO-2, STO-3 in docs/spec/01-features.md: where data goes, and when a run may start."""
from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest

from agentflow import paths
from agentflow.check import check
from agentflow.config import DEFAULT_ROLES
from agentflow.core.preflight import PreflightError
from agentflow.process import clean_env, run_proc
from helpers import GOOD, GOOD_TEST, Script, flow, say, write

ROOT = Path(__file__).parents[1]
REAL_FREE_GB = paths.free_gb  # conftest replaces it while a test runs


def approved(repo: Path, **cfg: Any) -> Any:
    return flow(repo, Script("t", write(tests__test_calc=GOOD_TEST)), Script("d", write(calc=GOOD)),
                Script("r", say("approve")), **cfg)


# --- STO-1


@pytest.mark.skipif(sys.platform != "win32", reason="drives exist on Windows only")
def test_data_defaults_to_the_drive_agentflow_is_on(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("AGENTFLOW_HOME")
    assert paths.home() == Path(ROOT.anchor) / "agentflow-data"
    assert paths.runs_root() == Path(ROOT.anchor) / "agentflow-data" / "runs"


def test_agentflow_home_moves_everything(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("AGENTFLOW_HOME", str(tmp_path / "elsewhere"))
    assert paths.home() == tmp_path / "elsewhere"
    assert paths.runs_root() == tmp_path / "elsewhere" / "runs"


# --- STO-2


def test_every_child_process_gets_temp_and_caches_inside_the_data_folder(tmp_path: Path) -> None:
    wt = paths.runs_root() / "run" / "wt"
    wt.mkdir(parents=True)
    names = ["TEMP", "TMP", "TMPDIR", "PIP_CACHE_DIR", "NPM_CONFIG_CACHE"]
    show = f"import json, os, tempfile; print(json.dumps([os.environ[n] for n in {names}] + [tempfile.gettempdir()]))"
    code, out, err = run_proc([sys.executable, "-c", show], wt, clean_env(TEMP=str(tmp_path)), 30)
    assert code == 0, err
    tmp, home = str(wt.parent / "tmp"), paths.home()
    assert json.loads(out) == [tmp, tmp, tmp, str(home / "cache" / "pip"), str(home / "cache" / "npm"), tmp]


def test_a_run_removes_its_temp_folder_even_with_read_only_files(repo: Path) -> None:
    leave = "import os, tempfile; p = tempfile.mkstemp()[1]; os.chmod(p, 0o400); print('left', p)"
    (repo / "leave.py").write_text(leave)
    subprocess.run("git add . && git -c user.name=t -c user.email=t@t commit -qm leave", shell=True, cwd=repo, check=True)
    f = approved(repo, setup_cmd=f'"{sys.executable}" leave.py')
    assert f.run().status == "APPROVED"
    assert not (f.dir / "tmp").exists()
    assert (f.dir / "events.jsonl").exists()


def test_demo_writes_nothing_to_the_system_temp_folder(tmp_path: Path) -> None:
    system_temp = tmp_path / "system-temp"
    system_temp.mkdir()
    env = os.environ | {n: str(system_temp) for n in ("TEMP", "TMP", "TMPDIR")}
    args = [sys.executable, "-B", str(ROOT / "demo.py"), "--pace", "0"]
    done = subprocess.run(args, env=env, capture_output=True, encoding="utf-8", timeout=120)
    assert done.returncode == 0, done.stdout + done.stderr
    assert list(system_temp.iterdir()) == []
    assert len(list(paths.runs_root().glob("demo-*/events.jsonl"))) == 1


def test_check_works_inside_the_data_folder_and_cleans_up(runs_folder: Path) -> None:
    seen: list[Path] = []

    def ping(cwd: Path) -> dict[str, Any]:
        seen.append(cwd)
        (cwd / "ping.txt").write_text("ping")
        return {"ok": True, "text": ""}

    agent = Script("a", ping)
    assert check(DEFAULT_ROLES, lambda _role, _spec: agent)
    assert len(seen) == 3  # planner and reviewer are the same agent and model
    assert all(paths.home() in cwd.parents and not cwd.exists() for cwd in seen)


# --- STO-3


@pytest.mark.parametrize("data, system, named", [(4.9, 100, "--min-free-data"), (100, 1.9, "--min-free-system")])
def test_a_run_does_not_start_on_a_nearly_full_drive(
    repo: Path, monkeypatch: pytest.MonkeyPatch, data: float, system: float, named: str
) -> None:
    monkeypatch.setattr(paths, "free_gb", lambda p: data if p == paths.home() else system)
    f = approved(repo)
    with pytest.raises(PreflightError, match=named) as error:
        f.run()
    assert f"{min(data, system)} GB" in str(error.value)
    assert f.planner.calls == 0
    assert not f.dir.exists()
    assert "agentflow/" not in subprocess.run(["git", "branch"], cwd=repo, capture_output=True, text=True).stdout


def test_limits_are_inclusive_and_can_be_changed(repo: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(paths, "free_gb", lambda p: 5.0 if p == paths.home() else 2.0)
    assert approved(repo).run().status == "APPROVED"
    f = approved(repo, min_free_data=5.5)
    with pytest.raises(PreflightError):
        f.run()


def test_a_missing_drive_is_reported_by_name(repo: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    def gone(_path: Path) -> float:
        raise FileNotFoundError("no such drive")
    monkeypatch.setattr(paths, "free_gb", gone)
    with pytest.raises(PreflightError, match="AGENTFLOW_HOME"):
        approved(repo).run()


def test_free_space_is_read_before_the_data_folder_exists(tmp_path: Path) -> None:
    assert REAL_FREE_GB(tmp_path / "not" / "yet") == pytest.approx(REAL_FREE_GB(tmp_path), abs=1)


def test_command_line_reports_a_full_drive_without_a_traceback(repo: Path) -> None:
    args = [sys.executable, "-B", str(ROOT / "agentflow.py"), "--repo", str(repo), "--goal", "x",
            "--min-free-data", "999999"]
    done = subprocess.run(args, env=os.environ | {"DEEPSEEK_API_KEY": "test"}, capture_output=True,
                          encoding="utf-8", timeout=60)
    assert done.returncode == 1
    assert "--min-free-data" in done.stderr and "Traceback" not in done.stderr
