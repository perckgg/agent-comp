"""Control-flow tests with scripted agents: no network, no API cost.  Run: python -m pytest -q"""
from __future__ import annotations

import json
import threading
import urllib.error
import urllib.request
import subprocess
import sys
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

import demo
from agentflow import AgentError, AntigravityAgent, ClaudeCodeAgent, Config, Emit, Flow, claude_env, clean_env
from monitor import Runs, Server, make_handler

GOOD_TEST = "from calc import add\n\ndef test_add():\n    assert add(2, 3) == 5\n"
WRONG_TEST = "from calc import add\n\ndef test_add():\n    assert add(2, 3) == 6\n"
GOOD = "def add(a, b):\n    return a + b\n"
BAD = "def add(a, b):\n    return a - b\n"
PLAN = {"summary": "s", "interfaces": ["calc.add"], "acceptance_criteria": ["2+3=5"], "steps": [], "out_of_scope": []}

Step = Callable[[Path], dict[str, Any]]


class Script:
    """Plays one step per call and repeats the last one."""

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


@pytest.fixture(autouse=True)
def runs_folder(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.setenv("AGENTFLOW_HOME", str(tmp_path / "runs"))
    return tmp_path / "runs"


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    path = tmp_path / "app"
    path.mkdir()
    (path / "README.md").write_text("app\n")
    git = ["git", "-c", "user.name=t", "-c", "user.email=t@t"]
    for args in (["init", "-q"], ["add", "."], ["commit", "-qm", "init"]):
        subprocess.run([*git, *args], cwd=path, check=True)
    return path


def flow(repo: Path, tester: Script, dev: Script, reviewer: Script, **cfg: Any) -> Flow:
    # -c / rootdir keep pytest from picking up this project's own config
    cmd = f'"{sys.executable}" -B -m pytest -q --rootdir . -p no:cacheprovider'
    return Flow(Config(repo, "add()", cmd, retry_delay=0, **cfg), Script("p", lambda _c: PLAN), tester, dev, reviewer)


def test_happy_path_fixes_a_red_run_without_the_reviewer(repo: Path) -> None:
    dev, rev = Script("d", write(calc=BAD), write(calc=GOOD)), Script("r", say("approve"))
    f = flow(repo, Script("t", write(tests__test_calc=GOOD_TEST)), dev, rev)
    res = f.run()
    assert (res.status, res.rounds, rev.calls) == ("APPROVED", 2, 1)
    files = f.git("ls-tree", "-r", "--name-only", "HEAD").split()
    assert files == ["README.md", "calc.py", "tests/test_calc.py"]  # no board, no caches
    assert not (repo / "calc.py").exists()  # the user's checkout is untouched
    events = [json.loads(line)["event"] for line in (f.dir / "events.jsonl").read_text().splitlines()]
    assert events[0] == "run" and events[-1] == "finish"


def test_dev_cannot_weaken_the_tests(repo: Path) -> None:
    cheat = write(calc=BAD, tests__test_calc="def test_add():\n    pass\n", tests__test_new="def test_x():\n    pass\n")
    f = flow(repo, Script("t", write(tests__test_calc=GOOD_TEST)), Script("d", cheat, write(calc=GOOD)),
             Script("r", say("approve")))
    assert f.run().status == "APPROVED"
    assert (f.wt / "tests/test_calc.py").read_text() == GOOD_TEST
    assert not (f.wt / "tests/test_new.py").exists()


def test_tester_cannot_write_the_feature(repo: Path) -> None:
    f = flow(repo, Script("t", write(tests__test_calc=GOOD_TEST, calc=GOOD)), Script("d", write(calc=GOOD)),
             Script("r", say("approve")))
    res = f.run()
    assert (res.status, res.rounds) == ("APPROVED", 1)
    assert "agentflow(dev)" in f.git("log", "--format=%s", "-1", "--", "calc.py")


def test_agent_commits_are_not_a_way_around_ownership(repo: Path) -> None:
    def sneaky(cwd: Path) -> dict[str, Any]:
        write(calc=GOOD, tests__test_calc="def test_add():\n    pass\n")(cwd)
        subprocess.run("git add -A . && git -c user.name=x -c user.email=x@x commit -qm x", shell=True, cwd=cwd, check=True)
        return {"text": ""}
    f = flow(repo, Script("t", write(tests__test_calc=GOOD_TEST)), Script("d", sneaky), Script("r", say("approve")))
    assert f.run().status == "APPROVED"
    assert (f.wt / "tests/test_calc.py").read_text() == GOOD_TEST


def test_vacuous_tests_are_rejected(repo: Path) -> None:
    dev = Script("d", write(calc=GOOD))
    f = flow(repo, Script("t", write(tests__test_calc="def test_ok():\n    pass\n")), dev, Script("r", say("approve")))
    assert f.run().status == "STUCK"
    assert dev.calls == 0


def test_approve_is_ignored_while_tests_are_red(repo: Path) -> None:
    versions = [write(calc=BAD + f"# {i}\n") for i in range(9)]
    f = flow(repo, Script("t", write(tests__test_calc=GOOD_TEST)), Script("d", *versions), Script("r", say("approve")),
             max_rounds=4)
    res = f.run()
    assert (res.status, res.rounds) == ("MAX_ROUNDS", 4)


def test_reviewer_routes_a_wrong_test_back_to_the_tester(repo: Path) -> None:
    tester = Script("t", write(tests__test_calc=WRONG_TEST), write(tests__test_calc=GOOD_TEST))
    dev = Script("d", write(calc=GOOD))
    res = flow(repo, tester, dev, Script("r", say("fix_tests", "2+3 is 5"), say("approve"))).run()
    assert res.status == "APPROVED"
    assert tester.calls == 2


def test_stops_when_an_agent_makes_no_progress(repo: Path) -> None:
    f = flow(repo, Script("t", write(tests__test_calc=GOOD_TEST)), Script("d", lambda _c: {"text": "?"}),
             Script("r", say("fix_code")))
    assert f.run().status == "STUCK"


def test_escalates_and_reports_errors(repo: Path) -> None:
    tester = Script("t", write(tests__test_calc=GOOD_TEST))
    f = flow(repo, tester, Script("d", write(calc=GOOD)), Script("r", say("escalate", "ambiguous goal")))
    res = f.run()
    assert (res.status, res.detail) == ("ESCALATED", "- ambiguous goal")
    broken = Script("d", fail)
    g = flow(repo, tester, broken, Script("r", say("approve")))
    g.run_id = "second"
    g.__post_init__()
    assert g.run().status == "ERROR"
    assert broken.calls == 2  # retried once


def test_approval_needs_every_criterion(repo: Path) -> None:
    unmet: Step = lambda _c: {"verdict": "approve", "issues": [], "criteria": [{"number": 1, "met": False, "why": "no"}]}
    versions = [write(calc=GOOD + f"# {i}\n") for i in range(3)]
    dev = Script("d", *versions)
    res = flow(repo, Script("t", write(tests__test_calc=GOOD_TEST)), dev, Script("r", unmet, say("approve"))).run()
    assert (res.status, res.rounds) == ("APPROVED", 2)


# --- CLI adapters, against fake executables that print the documented stream formats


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


# --- monitor


def test_monitor_serves_a_whole_run_and_nothing_else(repo: Path, runs_folder: Path) -> None:
    f = demo.build(repo, pace=0)
    assert f.run().status == "APPROVED"
    server = Server(("127.0.0.1", 0), make_handler(Runs(runs_folder), poll=0.01))
    threading.Thread(target=server.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{server.server_address[1]}"

    def get(path: str, **headers: str) -> str:
        with urllib.request.urlopen(urllib.request.Request(base + path, headers=headers), timeout=10) as r:
            return str(r.read().decode("utf-8"))

    try:
        assert "__NONCE__" not in get("/")
        (run,) = json.loads(get("/api/runs"))["runs"]
        assert run["alive"] is False
        assert "+def parse_duration" in get(f"/api/runs/{run['id']}/diff")
        events = []
        with urllib.request.urlopen(f"{base}/api/runs/{run['id']}/events", timeout=10) as stream:
            for raw in stream:
                if raw.startswith(b"data: {"):
                    events.append(json.loads(raw[6:]))
                    if events[-1]["event"] == "finish":
                        break
        assert events[0]["event"] == "run"
        assert [e["reverted"] for e in events if e["event"] == "violation"] == [["tests/test_duration.py"]]
        for path, headers in ((f"/api/runs/..%2F{f.dir.name}/diff", {}), ("/", {"Host": "evil.example"})):
            with pytest.raises(urllib.error.HTTPError):
                get(path, **headers)
    finally:
        server.shutdown()
        server.server_close()
