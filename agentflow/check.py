"""`--check`: is every agent signed in and able to work unattended?"""
from __future__ import annotations

import subprocess
import tempfile
from pathlib import Path

from agentflow.agents.base import Agent, AgentError


def check(agents: dict[str, Agent]) -> bool:
    """One tiny real call per provider: sign-in, structured output, unattended file writes."""
    ok = True

    def emit(kind: str, text: str) -> None:
        if kind == "error":
            print(f"      {text}")

    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        cwd = Path(tmp)
        subprocess.run(["git", "init", "-q"], cwd=cwd, check=True)
        schema = {"type": "object", "properties": {"ok": {"type": "boolean"}}, "required": ["ok"]}
        for role in ("planner", "tester", "dev"):
            agent = agents[role]
            target = cwd / f"{role}.txt"
            try:
                if role == "planner":
                    good = agent.run("Return ok=true.", cwd, schema, emit).get("ok") is True
                else:
                    agent.run(f"Create a file named {target.name} in the current folder containing: ping", cwd, None, emit)
                    good = target.exists()
                msg = "ok" if good else "replied, but did not do the task (permission denied?)"
            except AgentError as exc:
                good, msg = False, str(exc)
            ok &= good
            print(f"{'PASS' if good else 'FAIL'}  {role:<8} {agent.name:<12} {msg}")
    return ok
