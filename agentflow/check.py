"""`--check`: is every agent signed in, does it know the chosen model, and can it work unattended?"""
from __future__ import annotations

import subprocess
from collections.abc import Callable
from pathlib import Path

from agentflow.agents.base import Agent, AgentError
from agentflow.config import ConfigError, RoleSpec
from agentflow.paths import scratch

Build = Callable[[str, RoleSpec], Agent]


def check(roles: dict[str, RoleSpec], build: Build) -> bool:
    """One tiny real call per agent, model and effort in use. One that fails does not hide the others."""
    calls: dict[tuple[object, ...], list[str]] = {}
    for role, spec in roles.items():
        kind = "write" if role in ("tester", "dev") else "read"
        calls.setdefault((kind, spec.agent, spec.model, spec.effort), []).append(role)
    ok = True
    with scratch("check") as folder:
        for (kind, *_), names in calls.items():
            cwd = folder / names[0] / "wt"
            cwd.mkdir(parents=True)
            subprocess.run(["git", "init", "-q"], cwd=cwd, check=True)
            what = roles[names[0]].agent
            try:
                agent = build(names[0], roles[names[0]])
                what = describe(agent)
                good = _reads(agent, cwd) if kind == "read" else _writes(agent, cwd)
                msg = "ok" if good else "replied, but did not do the task (permission denied?)"
            except (AgentError, ConfigError) as exc:
                good, msg = False, str(exc)
            ok &= good
            print(f"{'PASS' if good else 'FAIL'}  {', '.join(names)}: {what}: {msg}", flush=True)
    return ok


def describe(agent: Agent) -> str:
    text = f"{agent.name}, {agent.model or 'default model'}, effort {agent.effort or 'default'}"
    return f"{text} ({agent.note})" if agent.note else text


def _emit(kind: str, text: str) -> None:
    if kind == "error":
        print(f"      {text}")


def _reads(agent: Agent, cwd: Path) -> bool:
    schema = {"type": "object", "properties": {"ok": {"type": "boolean"}}, "required": ["ok"]}
    return agent.run("Return ok=true.", cwd, schema, _emit).get("ok") is True


def _writes(agent: Agent, cwd: Path) -> bool:
    agent.run("Create a file named ping.txt in the current folder containing: ping", cwd, None, _emit)
    return (cwd / "ping.txt").exists()
