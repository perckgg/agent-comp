"""ROLE-1 to ROLE-8 in docs/spec/01-features.md: who plays which role, with which model and effort."""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest

from agentflow import paths
from agentflow.agents.antigravity import AntigravityAgent, antigravity_effort
from agentflow.agents.base import Agent, AgentError
from agentflow.agents.claude_code import ClaudeCodeAgent, claude_effort, deepseek_effort
from agentflow.agents.registry import build_agent, build_agents
from agentflow.check import check
from agentflow.config import DEFAULT_ROLES, ROLES, ConfigError, RoleSpec
from agentflow.process import clean_env
from agentflow.profiles import independence_warnings, load_roles
from helpers import GOOD, GOOD_TEST, PLAN, Script, flow, say, write

ROOT = Path(__file__).parents[1]
PROFILES = """
default_profile = "careful"

[profiles.careful.roles]
tester = { agent = "claude", model = "sonnet" }
dev = { agent = "deepseek", model = "deepseek-v4-pro", effort = "max" }

[profiles.careful.instructions]
dev = "Đặt tên bằng tiếng Anh."

[profiles.cheap.roles]
reviewer = { effort = "low" }
"""


@pytest.fixture(autouse=True)
def no_real_key(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DEEPSEEK_API_KEY", "test-key")
    monkeypatch.delenv("DEEPSEEK_MODEL", raising=False)


def config(text: str) -> None:
    paths.config_file().parent.mkdir(parents=True, exist_ok=True)
    paths.config_file().write_text(text, encoding="utf-8-sig")  # as Notepad may save it


# --- choosing (ROLE-1, ROLE-2)


def test_without_a_config_file_nothing_changes() -> None:
    assert load_roles(None, []) == DEFAULT_ROLES


def test_profiles_and_overrides() -> None:
    config(PROFILES)
    roles = load_roles(None, [])
    assert roles["dev"] == RoleSpec("deepseek", "deepseek-v4-pro", "max", "Đặt tên bằng tiếng Anh.")
    assert roles["planner"] == DEFAULT_ROLES["planner"]
    assert load_roles("cheap", [])["reviewer"] == RoleSpec("claude", None, "low")
    assert load_roles(None, ["dev.effort=low"])["dev"].effort == "low"
    assert load_roles(None, ["dev.effort="])["dev"].effort is None


def test_another_agent_does_not_inherit_the_model_of_the_old_one() -> None:
    config(PROFILES)
    assert load_roles(None, ["dev.effort=high", "dev.agent=claude"])["dev"] == RoleSpec(
        "claude", None, "high", "Đặt tên bằng tiếng Anh.")


# --- mistakes are refused before any agent is called (ROLE-4)


@pytest.mark.parametrize("text, overrides, named", [
    ("", ["devv.effort=max"], "unknown `devv`.*planner, tester, dev, reviewer"),
    ("", ["dev.effort=cao"], "unknown `cao`.*low, medium, high, xhigh, max"),
    ("", ["dev.efort=max"], "unknown `efort`"),
    ("", ["dev=max"], "role.field=value"),
    ("[profiles.a.roles]\ndevv = { agent = 'claude' }\n", [], "profiles.a.roles: unknown `devv`"),
    ("[profiles.a.roles]\ndev = { effort = 'cao' }\n", [], "profiles.a.roles.dev.effort: unknown `cao`"),
    ("[profiles.a.roles]\ndev = { effort = 3 }\n", [], "must be text"),
    ("[profiles.a.roles]\ndev = { api_key = 'x' }\n", [], "unknown `api_key`"),
    ("[profiles.b.roles]\n", [], "no profile `a`.*profiles there: b"),
    ("[profiles.a.roles\n", [], "not valid TOML"),
])
def test_bad_configuration(text: str, overrides: list[str], named: str) -> None:
    if text:
        config(text)
    with pytest.raises(ConfigError, match=named):
        load_roles("a" if text else None, overrides)


@pytest.mark.parametrize("role, spec, named", [
    ("dev", RoleSpec("gpt"), "unknown agent `gpt`.*claude, deepseek, antigravity"),
    ("reviewer", RoleSpec("antigravity"), "antigravity can only be tester"),
    ("tester", RoleSpec("antigravity", "gemini-4-hydrogen-medium", "high"), "already names an effort"),
])
def test_impossible_combinations(role: str, spec: RoleSpec, named: str) -> None:
    with pytest.raises(ConfigError, match=named):
        build_agent(role, spec, "pytest")


def test_the_command_line_refuses_a_mistake_without_starting_a_run(repo: Path) -> None:
    args = [sys.executable, "-B", str(ROOT / "agentflow.py"), "--repo", str(repo), "--goal", "x", "--set", "dev.effort=cao"]
    done = subprocess.run(args, capture_output=True, encoding="utf-8", timeout=60)
    assert done.returncode == 1
    assert "Not started: --set dev.effort=cao" in done.stderr
    assert not paths.runs_root().exists()


# --- effort (ROLE-3)


@pytest.mark.parametrize("used, expected", [
    (claude_effort("opus", "xhigh"), "xhigh"),
    (claude_effort("claude-opus-5-6", "max"), "max"),
    (claude_effort("claude-opus-4-6", "xhigh"), "high"),
    (claude_effort("claude-sonnet-4-5-20250929", "high"), None),
    (claude_effort("claude-sonnet-4-20250514", "high"), None),
    (deepseek_effort("low"), "low"),
    (deepseek_effort("medium"), "high"),
    (deepseek_effort("xhigh"), "high"),
    (deepseek_effort("max"), "max"),
    (deepseek_effort(None), None),
    (antigravity_effort("gemini-4-hydrogen", "high"), "high"),
])
def test_the_effort_that_is_really_used(used: tuple[str | None, str], expected: str | None) -> None:
    assert used[0] == expected


def test_a_changed_effort_is_explained() -> None:
    agent = build_agent("dev", RoleSpec("deepseek", effort="medium"), "pytest")
    assert agent.effort == "high" and "medium" in agent.note
    assert build_agent("dev", RoleSpec("deepseek", effort="max"), "pytest").note == ""


def echo(tmp_path: Path, last_line: str) -> tuple[str, ...]:
    """A CLI that answers with the arguments it was given."""
    path = tmp_path / "echo.py"
    path.write_text(f"import json, sys\nargs = json.dumps(sys.argv[1:])\n{last_line}\n", encoding="utf-8")
    return (sys.executable, str(path))


def test_both_clis_are_told_the_model_and_the_effort(tmp_path: Path) -> None:
    wt = tmp_path / "wt"
    wt.mkdir()
    said = ("print(json.dumps({'type': 'assistant', 'message': {'model': 'm-1', 'content': []}}))\n"
            "print(json.dumps({'type': 'result', 'result': args}))")
    claude = ClaudeCodeAgent("c", [], [], clean_env(), model="m", effort="max", command=echo(tmp_path, said))
    out = claude.run("x", wt, None, print)
    args = json.loads(out["text"])
    assert args[args.index("--model") + 1] == "m" and args[args.index("--effort") + 1] == "max"
    assert out["_model"] == "m-1"
    assert "--no-session-persistence" in args  # STO-4
    assert "--restricted" in args  # SEC-3, tried with the real CLI

    said = "print(json.dumps({'event': 'result', 'result': {'status': 'SUCCESS', 'response': args}}))"
    agy = AntigravityAgent(model="g", effort="low", command=echo(tmp_path, said))
    args = json.loads(agy.run("x", wt, None, print)["text"])
    assert args[args.index("--model") + 1] == "g" and args[args.index("--effort") + 1] == "low"


# --- rights follow the role (ROLE-5)


@pytest.mark.parametrize("name", ["claude", "deepseek"])
def test_rights_follow_the_role_not_the_agent(name: str) -> None:
    agents = build_agents({role: RoleSpec(name) for role in ROLES}, "pytest -q")
    tools = {role: set(agent.allowed) for role, agent in agents.items() if isinstance(agent, ClaudeCodeAgent)}
    assert tools["planner"] == tools["reviewer"] == {"Read", "Grep", "Glob"}
    assert tools["tester"] == {"Read", "Grep", "Glob", "Edit", "Write"}
    assert tools["dev"] == tools["tester"] | {"Bash(pytest -q *)"}


def test_what_the_planner_or_reviewer_writes_is_undone(repo: Path) -> None:
    def meddle(answer: Any) -> Any:
        def step(cwd: Path) -> dict[str, Any]:
            (cwd / "meddled.py").write_text("x = 1\n")
            subprocess.run("git add -A . && git -c user.name=x -c user.email=x@x commit -qm x", shell=True, cwd=cwd, check=True)
            (cwd / "README.md").write_text("changed\n")
            return dict(answer(cwd))
        return step

    f = flow(repo, Script("t", write(tests__test_calc=GOOD_TEST)), Script("d", write(calc=GOOD)),
             Script("r", meddle(say("fix_code", "again")), meddle(say("approve"))))
    f.planner = Script("p", meddle(lambda _cwd: PLAN))
    f.dev = Script("d", write(calc=GOOD), write(calc=GOOD + "# 2\n"))
    assert f.run().status == "APPROVED"
    assert f.ws.git("ls-tree", "-r", "--name-only", "HEAD").split() == ["README.md", "calc.py", "tests/test_calc.py"]
    assert f.ws.git("show", "HEAD:README.md") == "app\n"
    undone = [e["reverted"] for e in events(f) if e["event"] == "violation"]
    assert undone == [["README.md", "meddled.py"]] * 3


# --- independence, instructions, log (ROLE-6, ROLE-7, ROLE-8)


def test_warns_when_dev_checks_its_own_work() -> None:
    assert independence_warnings(DEFAULT_ROLES) == []
    same = {role: RoleSpec("claude", "opus") for role in ROLES}
    assert [w.split()[1] for w in independence_warnings(same)] == ["tester", "reviewer"]
    assert independence_warnings(same | {"dev": RoleSpec("claude", "sonnet")}) == []


def events(f: Any) -> list[dict[str, Any]]:
    return [json.loads(line) for line in (f.dir / "events.jsonl").read_text("utf-8").splitlines()]


def test_instructions_reach_the_role_and_the_log_names_model_and_effort(repo: Path) -> None:
    prompts: dict[str, str] = {}

    class Recorder(Script):
        def run(self, prompt: str, *args: Any) -> dict[str, Any]:
            prompts[self.name] = prompt
            return super().run(prompt, *args) | {"_model": "m-actual"}

    dev = Recorder("dev", write(calc=GOOD))
    dev.model, dev.effort = "m", "low"  # type: ignore[assignment]
    f = flow(repo, Recorder("tester", write(tests__test_calc=GOOD_TEST)), dev, Recorder("reviewer", say("approve")),
             instructions={"dev": "Name things in English."})
    assert f.run().status == "APPROVED"
    assert "You are the DEVELOPER" in prompts["dev"] and prompts["dev"].endswith("Name things in English.")
    assert "Name things" not in prompts["tester"] + prompts["reviewer"]
    log = events(f)
    assert log[0]["roles"]["dev"] == {"agent": "dev", "model": "m", "effort": "low", "note": ""}
    start = next(e for e in log if e["event"] == "start" and e["role"] == "dev")
    done = next(e for e in log if e["event"] == "done" and e["role"] == "dev")
    assert (start["model"], start["effort"], done["model_used"]) == ("m", "low", "m-actual")


# --- --check (ROLE-4, RUN-4)


def test_check_goes_on_after_a_failure(capsys: pytest.CaptureFixture[str]) -> None:
    def ping(cwd: Path) -> dict[str, Any]:
        (cwd / "ping.txt").write_text("ping")
        return {"ok": True}

    def no_model(_cwd: Path) -> dict[str, Any]:
        raise AgentError("unknown model")

    def build(role: str, _spec: RoleSpec) -> Agent:
        if role == "tester":
            raise ConfigError("needs a key")
        return Script(role, no_model if role == "planner" else ping)

    assert not check(DEFAULT_ROLES, build)
    lines = [line.split(":")[0] for line in capsys.readouterr().out.splitlines()]
    assert lines == ["FAIL  planner, reviewer", "FAIL  tester", "PASS  dev"]
