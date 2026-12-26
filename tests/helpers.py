"""Scripted agents shared by the tests. No network, no API cost."""
from __future__ import annotations

import sys
from collections.abc import Callable
from pathlib import Path
from typing import Any

from agentflow.agents.base import AgentError, Emit
from agentflow.config import Config
from agentflow.core.flow import Flow

GOOD_TEST = "from calc import add\n\ndef test_add():\n    assert add(2, 3) == 5\n"
WRONG_TEST = "from calc import add\n\ndef test_add():\n    assert add(2, 3) == 6\n"
GOOD = "def add(a, b):\n    return a + b\n"
BAD = "def add(a, b):\n    return a - b\n"
PLAN = {"summary": "s", "interfaces": ["calc.add"], "acceptance_criteria": ["2+3=5"], "steps": [], "out_of_scope": []}

Step = Callable[[Path], dict[str, Any]]


class Script:
    """Plays one step per call and repeats the last one."""

    model = effort = None
    note = ""

    def __init__(self, name: str, *steps: Step) -> None:
        self.name, self.steps, self.calls = name, list(steps), 0

    def run(self, prompt: str, cwd: Path, schema: dict[str, Any] | None, emit: Emit) -> dict[str, Any]:
        step = self.steps[min(self.calls, len(self.steps) - 1)]
        self.calls += 1
        return step(cwd)


def write(**files: str) -> Step:
    def step(cwd: Path) -> dict[str, Any]:
        for key, text in files.items():
            path = cwd / (key.replace("__", "/") + ".py")
            path.parent.mkdir(exist_ok=True)
            path.write_text(text)
        return {"text": "done"}
    return step


def say(verdict: str, *issues: str) -> Step:
    return lambda _cwd: {"verdict": verdict, "issues": list(issues), "criteria": [{"number": 1, "met": True, "why": ""}]}


def fail(_cwd: Path) -> dict[str, Any]:
    raise AgentError("rate limited")


def flow(repo: Path, tester: Script, dev: Script, reviewer: Script, **cfg: Any) -> Flow:
    # --rootdir keeps pytest from picking up this project's own config
    cmd = f'"{sys.executable}" -B -m pytest -q --rootdir . -p no:cacheprovider'
    return Flow(Config(repo, "add()", cmd, retry_delay=0, **cfg), Script("p", lambda _c: PLAN), tester, dev, reviewer)
