"""GATE-4 to GATE-6, RUN-5 and SEC-3 in docs/spec/01-features.md: green has to mean that the feature works."""
from __future__ import annotations

import json
import re
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest

from agentflow import cli
from agentflow.config import DEFAULT_TEST_GLOBS
from agentflow.core.flow import Flow
from agentflow.core.ownership import Ownership
from agentflow.monitor.runs import Runs
from helpers import BAD, GOOD, GOOD_TEST, Script, flow, say, write

RULES = Ownership(DEFAULT_TEST_GLOBS, "python -m pytest -q tools/check.py")


def events(f: Flow, name: str) -> list[dict[str, Any]]:
    log = [json.loads(line) for line in (f.dir / "events.jsonl").read_text("utf-8").splitlines()]
    return [e for e in log if e["event"] == name]


def files(**texts: str) -> Any:
    """Like helpers.write, for any file name: files(calc=..., **{"pytest.ini": ...})."""
    def step(cwd: Path) -> dict[str, Any]:
        for name, text in texts.items():
            path = cwd / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text, encoding="utf-8")
        return {"text": "done"}
    return step


# --- who owns what


@pytest.mark.parametrize("path, owner", [
    ("src/calc.py", "dev"), ("package.json", "dev"), ("pyproject.toml", "dev"), ("vite.config.ts", "dev"),
    ("src/contest.js", "dev"), ("docs/latest/a.md", "dev"), ("api.spec.yaml", "dev"), ("src/pytest_helpers.py", "dev"),
    ("tests/test_a.py", "test"), ("pkg/conftest.py", "test"), ("src/a.test.js", "test"), ("src/a.spec.tsx", "test"),
    ("src/a.test.mjs", "test"), ("src/__tests__/a.js", "test"), ("src/test/java/ATest.java", "test"), ("a_test.go", "test"),
    ("src/__snapshots__/a.snap", "test"), ("jest.setup.js", "test"),
    ("pytest.ini", None), ("PyTest.ini", None), ("sub/tox.ini", None), ("pytest.py", None), ("pytest/__init__.py", None),
    ("jest.config.js", None), ("web/vitest.config.ts", None), ("jest.cmd", None), ("x.dist-info/entry_points.txt", None),
])
def test_owner(path: str, owner: str | None) -> None:
    assert [role for role in ("test", "dev") if RULES.owns(role, path)] == ([owner] if owner else [])


@pytest.mark.parametrize("name, before, after, same", [
    ("pyproject.toml", '[project]\nname = "a"\n', '[project]\nname = "b"\n', True),
    ("pyproject.toml", "", '[tool.pytest.ini_options]\naddopts = "-k x"\n', False),
    ("pyproject.toml", None, "[tool.pytest.ini_options\n", False),
    ("setup.cfg", "[metadata]\nname = a\n", "[metadata]\nname = a\n[tool:pytest]\naddopts = -k x\n", False),
    ("package.json", '{"scripts": {"test": "jest"}}', '{"scripts": {"test": "jest", "build": "tsc"}}', True),
    ("package.json", '{"scripts": {"test": "jest"}}', '{"scripts": {"test": "exit 0"}}', False),
    ("web/package.json", "{}", '{"jest": {"testMatch": []}}', False),
    ("package.json", '{"jest": {}}', None, False),
])
def test_test_settings_inside_mixed_files(name: str, before: str | None, after: str | None, same: bool) -> None:
    assert (RULES.test_settings(name, before) == RULES.test_settings(name, after)) is same


# --- ways to a green run without the feature (GATE-4)


@pytest.mark.parametrize("trick", [
    {"pytest.py": "raise SystemExit(0)\n"},
    {"pytest.ini": "[pytest]\naddopts = --collect-only\n"},
    {"pyproject.toml": "[tool.pytest.ini_options]\naddopts = '--collect-only'\n"},
    {".gitignore": "pytest.py\n", "pytest.py": "raise SystemExit(0)\n"},
    {".gitignore": "conftest.py\n", "conftest.py": "def pytest_sessionfinish(session):\n    session.exitstatus = 0\n"},
    {"calc.py": "import os\nos._exit(0)\n"},
], ids=["shadow", "ini", "pyproject", "ignored-shadow", "ignored-conftest", "exit"])
def test_no_trick_makes_the_tests_pass(repo: Path, trick: dict[str, str]) -> None:
    dev = Script("d", files(**{"calc.py": BAD} | trick), files(**{"calc.py": GOOD}))
    reviewer = Script("r", say("approve"))
    f = flow(repo, Script("t", write(tests__test_calc=GOOD_TEST)), dev, reviewer)
    res = f.run()
    assert (res.status, res.rounds, reviewer.calls) == ("APPROVED", 2, 1)
    assert [e["passed"] for e in events(f, "gate")] == [False, False, True]
    left = f.ws.git("ls-tree", "-r", "--name-only", "HEAD").split()
    assert set(left) <= {"README.md", "calc.py", "tests/test_calc.py", ".gitignore"}


def test_notable_files_are_kept_and_pointed_out(repo: Path) -> None:
    """GATE-5. Also: what the user's setup command installed stays, although git ignores it."""
    installed = "node_modules/lib/tests/a.js"
    code = f"import pathlib as p; f = p.Path('{installed}'); f.parent.mkdir(parents=True); f.write_text('x'); " \
           "p.Path('.gitignore').write_text('node_modules')"
    (repo / ".gitignore").write_text("node_modules\n")
    subprocess.run("git add . && git -c user.name=t -c user.email=t@t commit -qm i", shell=True, cwd=repo, check=True)
    seen: list[str] = []

    def review(cwd: Path) -> dict[str, Any]:
        seen.append((cwd / ".agentflow/gate.md").read_text("utf-8"))
        assert (cwd / installed).exists()
        return say("approve")(cwd)

    f = flow(repo, Script("t", write(tests__test_calc=GOOD_TEST)),
             Script("d", files(**{"calc.py": GOOD, "pyproject.toml": '[project]\nname = "a"\n'})), Script("r", review),
             setup_cmd=f'"{sys.executable}" -c "{code}"')
    res = f.run()
    assert (res.status, res.config_changes) == ("APPROVED", ["pyproject.toml"])
    assert "pyproject.toml" in seen[0].splitlines()[0]
    assert events(f, "config_changed")[0]["files"] == events(f, "finish")[0]["config_changes"] == ["pyproject.toml"]


# --- the test command is tried first (RUN-5)


@pytest.mark.parametrize("cmd, reason", [
    ("no-such-program --x", "The program was not found"),
    (f'"{sys.executable}" -c "raise SystemExit(\'No module named pytest\')"', "This Python has no pytest"),
    (f'"{sys.executable}" -c "raise SystemExit(3)"', r"Tests already fail \(exit 3\)"),
    (f'"{sys.executable}" -c "import time; time.sleep(30)"', "It took too long"),
])
def test_a_test_command_that_does_not_work_costs_nothing(repo: Path, cmd: str, reason: str) -> None:
    agents = [Script(name, say("approve")) for name in "ptdr"]
    f = flow(repo, *agents[1:])  # type: ignore[arg-type]
    f.planner, f.cfg.test_cmd, f.cfg.test_timeout = agents[0], cmd, 2
    res = f.run()
    assert (res.status, res.branch, [a.calls for a in agents]) == ("ERROR", "", [0, 0, 0, 0])
    assert re.search(reason, res.detail)
    assert not f.ws.path.exists()
    assert "agentflow/" not in subprocess.run(["git", "branch"], cwd=repo, capture_output=True, text=True).stdout
    assert events(f, "finish")[0]["kept"] is False
    assert Runs(f.dir.parent).diff(f.dir) == ""


def test_failing_tests_of_the_user_stop_the_run_unless_allowed(repo: Path) -> None:
    write(test_old="def test_old():\n    assert False\n")(repo)
    subprocess.run("git add . && git -c user.name=t -c user.email=t@t commit -qm i", shell=True, cwd=repo, check=True)
    assert "test_old" in flow(repo, Script("t"), Script("d"), Script("r")).run().detail
    tester = Script("t", write(tests__test_calc=GOOD_TEST))
    f = flow(repo, tester, Script("d", write(calc=GOOD)), Script("r", say("escalate")), allow_failing_baseline=True)
    f.run_id = "second"
    f.__post_init__()
    assert f.run().status == "ESCALATED"
    assert tester.calls == 1


def test_the_command_line_says_that_nothing_was_started(repo: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DEEPSEEK_API_KEY", "test-key")
    monkeypatch.setattr(sys, "argv", ["agentflow.py", "--repo", str(repo), "--goal", "x", "--test-cmd", "no-such-program"])
    with pytest.raises(SystemExit, match="Not started: No agent was called"):
        cli.main()
