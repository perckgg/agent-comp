"""CLI adapters, against fake executables that print the documented stream formats."""
from __future__ import annotations

import sys
import time
from pathlib import Path

import pytest

from agentflow.agents.antigravity import AntigravityAgent
from agentflow.agents.base import AgentError
from agentflow.agents.claude_code import ClaudeCodeAgent, claude_env
from agentflow.process import clean_env


def fake_cli(tmp_path: Path, body: str) -> tuple[str, ...]:
    path = tmp_path / "fake.py"
    path.write_text("import json, os, sys, time\nsys.stdin.reconfigure(encoding='utf-8')\n"
                    "def say(**e): print(json.dumps(e), flush=True)\n" + body, encoding="utf-8")
    return (sys.executable, str(path))


def claude(command: tuple[str, ...], timeout: float = 30) -> ClaudeCodeAgent:
    return ClaudeCodeAgent("c", ["Read"], ["Read"], clean_env(), command=command, timeout=timeout)


def test_claude_adapter(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DEEPSEEK_API_KEY", "secret")
    seen: list[tuple[str, str]] = []
    cli = fake_cli(tmp_path, """
print('not json')
say(type='assistant', message={'content': [{'type': 'text', 'text': 'Hi'},
    {'type': 'tool_use', 'name': 'Read', 'input': {'file_path': os.path.join(os.getcwd(), 'a.py')}}]})
say(type='user', message={'content': [{'type': 'tool_result', 'is_error': True, 'content': 'denied'}]})
say(type='result', is_error=False, structured_output={'prompt': sys.stdin.read(), 'leak': 'DEEPSEEK_API_KEY' in os.environ})
""")
    out = claude(cli).run("xin chào", tmp_path, {"type": "object"}, lambda k, t: seen.append((k, t)))
    assert (out["prompt"], out["leak"]) == ("xin chào", False)
    assert seen == [("text", "Hi"), ("tool", "Read  a.py"), ("error", "denied")]
    cli = fake_cli(tmp_path, "say(type='result', is_error=True, subtype='success', result='limit')")
    with pytest.raises(AgentError, match="limit"):
        claude(cli).run("x", tmp_path, None, print)


def test_claude_uses_the_plan_login_unless_told_otherwise(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ANTHROPIC_API_KEY", "key")
    monkeypatch.setenv("CLAUDE_CODE_OAUTH_TOKEN", "plan")
    monkeypatch.delenv("AGENTFLOW_USE_API_KEY", raising=False)
    env = claude_env()
    assert "ANTHROPIC_API_KEY" not in env and env["CLAUDE_CODE_OAUTH_TOKEN"] == "plan"
    monkeypatch.setenv("AGENTFLOW_USE_API_KEY", "1")
    env = claude_env()
    assert env["ANTHROPIC_API_KEY"] == "key" and "CLAUDE_CODE_OAUTH_TOKEN" not in env


def test_antigravity_adapter(tmp_path: Path) -> None:
    seen: list[tuple[str, str]] = []
    cli = fake_cli(tmp_path, """
def step(**s): say(event='step_update', step_update=s)
tool = {'name': 'run_command', 'parameters': {'CommandLine': 'ls'}}
step(step_index=1, state='ACTIVE', step_type='agent_response', text_delta='Hel')
step(step_index=1, state='DONE', step_type='agent_response', text_delta='lo')
step(step_index=2, state='ACTIVE', step_type='tool', tool_name='run_command', tool_info=tool)
step(step_index=2, state='DONE', step_type='tool', tool_name='run_command', tool_info=tool)
say(event='result', result={'status': 'SUCCESS', 'response': sys.argv[2]})
""")
    agent = AntigravityAgent(command=cli, timeout=30)
    assert agent.run("hi", tmp_path, None, lambda k, t: seen.append((k, t)))["text"] == "hi"
    assert seen == [("text", "Hello"), ("tool", "run_command  ls")]
    cli = fake_cli(tmp_path, "print('authentication required', file=sys.stderr); sys.exit(1)")
    with pytest.raises(AgentError, match="authentication required"):
        AntigravityAgent(command=cli).run("hi", tmp_path, None, print)


def test_timeout_kills_the_agent(tmp_path: Path) -> None:
    t0 = time.monotonic()
    with pytest.raises(AgentError, match="timed out"):
        claude(fake_cli(tmp_path, "time.sleep(60)"), timeout=1).run("x", tmp_path, None, print)
    assert time.monotonic() - t0 < 15
