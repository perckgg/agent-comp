"""CFG-1 to CFG-5 in docs/spec/01-features.md: config.toml."""
from __future__ import annotations

import re
import sys
import tomllib
from dataclasses import fields
from pathlib import Path
from typing import Any

import pytest

from agentflow import cli, paths
from agentflow.agents.antigravity import AntigravityAgent
from agentflow.agents.claude_code import ClaudeCodeAgent
from agentflow.agents.registry import build_agent
from agentflow.config import DEFAULT_ROLES, Config, ConfigError, RoleSpec
from agentflow.monitor import server
from agentflow.profiles import load_roles
from agentflow.settings import TEMPLATE, Settings, create_config_file, load_settings


@pytest.fixture(autouse=True)
def key(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setenv("DEEPSEEK_API_KEY", "test-key")
    monkeypatch.delenv("DEEPSEEK_MODEL", raising=False)
    monkeypatch.delenv("DEEPSEEK_BASE_URL", raising=False)
    monkeypatch.setattr("agentflow.env_file.env_file", lambda: tmp_path / "no.env")


def config(text: str) -> None:
    paths.config_file().parent.mkdir(parents=True, exist_ok=True)
    paths.config_file().write_text(text, encoding="utf-8")


# --- the file agentflow creates (CFG-1)


def test_the_template_says_what_the_defaults_are() -> None:
    assert load_settings() == Settings()
    assert create_config_file()
    made = load_settings()
    assert (made.run, made.storage, made.agents, made.monitor) == tuple(
        getattr(Settings(), name) for name in ("run", "storage", "agents", "monitor"))
    assert load_roles(None, []) == DEFAULT_ROLES
    assert load_roles("khong-agy", [])["tester"].agent == "claude"


def test_the_template_names_every_setting_and_its_examples_are_valid() -> None:
    text = TEMPLATE.read_text("utf-8")
    config(re.sub(r"^# (?=[a-z_]+ = |\[profiles)", "", text, flags=re.M))  # every example switched on
    load_settings()
    assert load_roles("khong-agy", [])["dev"].instructions
    data = tomllib.loads(paths.config_file().read_text("utf-8"))
    settings = Settings()
    for name, part in [("run", settings.run), ("storage", settings.storage), ("monitor", settings.monitor)]:
        assert set(data[name]) == {f.name for f in fields(part)}
    assert set(data["agents"]["deepseek"]) == {f.name for f in fields(settings.agents.deepseek)}


def test_an_existing_file_is_never_overwritten() -> None:
    config("default_profile = ''\n")
    assert not create_config_file()
    assert paths.config_file().read_text("utf-8") == "default_profile = ''\n"


# --- mistakes (CFG-2)


@pytest.mark.parametrize("text, named", [
    ("[runn]\n", "unknown `runn`.*run, storage"),
    ("[run]\nmax_round = 3\n", "run: unknown `max_round`"),
    ("[run]\nmax_rounds = '3'\n", "run.max_rounds must be a whole number"),
    ("[run]\nmax_rounds = true\n", "run.max_rounds must be a whole number"),
    ("[run]\nmax_rounds = 0\n", "run.max_rounds must be from 1"),
    ("[run]\ntest_timeout_minutes = nan\n", "must be from 0.1"),
    ("[run]\nred_check = 'no'\n", "must be true or false"),
    ("[run]\ntest_globs = 'tests/*'\n", "must be a list"),
    ("[run]\ntest_globs = []\n", "must be a list"),
    ("[run]\ntest_cmd = ''\n", "must not be empty"),
    ("[monitor]\nport = 70000\n", "from 1 to 65535"),
    ("[agents.gpt]\n", "agents: unknown `gpt`"),
    ("[agents.deepseek]\napi_key = 'x'\n", "unknown `api_key`"),
    ("[agents.deepseek]\ncommand = 'x'\n", "unknown `command`"),
    ("[agents.deepseek]\nbase_url = 'http://example.com'\n", "must start with https://"),
    ("[agents.deepseek]\nbase_url = 'http://localhost.example.com'\n", "must start with https://"),
    ("[agents.claude]\neffort = 'cao'\n", "unknown `cao`"),
    ('[agents.claude]\ncommand = "D:\\tools\\claude.exe"\n', "not valid TOML.*Windows paths"),
])
def test_a_mistake_is_named(text: str, named: str) -> None:
    config(text)
    with pytest.raises(ConfigError, match=named):
        load_settings()


# --- agents (CFG-3)


def test_agent_settings_reach_the_agent() -> None:
    config("""
        [agents.claude]
        command = "D:/tools/claude.exe"
        timeout_minutes = 5
        [agents.deepseek]
        base_url = "https://example.com/anthropic"
        helper_model = "small"
        timeout_minutes = 7
        [agents.antigravity]
        command = "D:/tools/agy.exe"
        timeout_minutes = 9
    """)
    agents = load_settings().agents
    claude = build_agent("planner", RoleSpec("claude"), "pytest", agents)
    dev = build_agent("dev", RoleSpec("deepseek"), "pytest", agents)
    agy = build_agent("tester", RoleSpec("antigravity"), "pytest", agents)
    assert isinstance(claude, ClaudeCodeAgent) and isinstance(dev, ClaudeCodeAgent) and isinstance(agy, AntigravityAgent)
    assert claude.command == dev.command == ("D:/tools/claude.exe",) and agy.command == ("D:/tools/agy.exe",)
    assert (claude.timeout, dev.timeout, agy.timeout) == (300, 420, 540)
    assert dev.env["ANTHROPIC_BASE_URL"] == "https://example.com/anthropic"
    assert dev.env["CLAUDE_CODE_SUBAGENT_MODEL"] == dev.env["ANTHROPIC_DEFAULT_HAIKU_MODEL"] == "small"
    assert "ANTHROPIC_BASE_URL" not in claude.env


def test_the_model_of_an_agent_is_used_by_roles_that_name_none() -> None:
    config("""
        [agents.claude]
        model = "opus"
        effort = "high"
        [profiles.a.roles]
        reviewer = { model = "sonnet" }
    """)
    roles = load_roles("a", ["tester.agent=claude", "tester.effort=low"])
    assert (roles["planner"].model, roles["planner"].effort) == ("opus", "high")
    assert (roles["reviewer"].model, roles["reviewer"].effort) == ("sonnet", "high")
    assert (roles["tester"].model, roles["tester"].effort) == ("opus", "low")
    assert roles["dev"] == DEFAULT_ROLES["dev"]


# --- the command line (CFG-4)


def started_with(monkeypatch: pytest.MonkeyPatch, repo: Path, *args: str) -> Config:
    seen: list[Config] = []

    class NoFlow:
        def __init__(self, cfg: Config, *_agents: Any) -> None:
            seen.append(cfg)

        def run(self) -> Any:
            raise SystemExit(0)

    monkeypatch.setattr(cli, "Flow", NoFlow)
    monkeypatch.setattr(sys, "argv", ["agentflow.py", "--repo", str(repo), "--goal", "x", *args])
    with pytest.raises(SystemExit):
        cli.main()
    return seen[0]


def test_the_file_sets_the_run_and_a_flag_wins(monkeypatch: pytest.MonkeyPatch, repo: Path) -> None:
    plain = started_with(monkeypatch, repo)
    assert plain == Config(repo, "x", "python -m pytest -q")
    config("""
        [run]
        test_cmd = "npm test"
        setup_cmd = "npm ci"
        test_globs = ["spec/*"]
        max_rounds = 3
        red_check = false
        allow_failing_baseline = true
        test_timeout_minutes = 2
        retry_delay_seconds = 1
        [storage]
        min_free_data_gb = 8
        min_free_system_gb = 0
    """)
    cfg = started_with(monkeypatch, repo)
    assert cfg == Config(repo, "x", "npm test", "npm ci", ("spec/*",), 3, 120, False, True, 1, 8, 0)
    cfg = started_with(monkeypatch, repo, "--test-cmd", "make test", "--max-rounds", "9", "--red-check", "--min-free-data", "0")
    assert (cfg.test_cmd, cfg.max_rounds, cfg.red_check, cfg.min_free_data) == ("make test", 9, True, 0)
    assert not started_with(monkeypatch, repo, "--no-red-check").red_check


def test_settings_creates_the_file_and_shows_no_key(monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    monkeypatch.setattr(sys, "argv", ["agentflow.py", "--settings"])
    assert cli.main() == 0
    out = capsys.readouterr().out
    assert paths.config_file().exists() and str(paths.config_file()) in out
    assert "test-key" not in out


# --- the monitor (CFG-5)


def test_the_monitor_uses_its_settings(monkeypatch: pytest.MonkeyPatch) -> None:
    ports: list[int] = []

    class NoServer:
        def __init__(self, address: tuple[str, int], _handler: Any) -> None:
            ports.append(address[1])

        def serve_forever(self) -> None:
            raise KeyboardInterrupt

    opened: list[str] = []
    monkeypatch.setattr(server, "Server", NoServer)
    monkeypatch.setattr(server.webbrowser, "open", opened.append)
    config("[monitor]\nport = 9001\nopen_browser = false\n")
    for args in ([], ["--port", "9002"]):
        monkeypatch.setattr(sys, "argv", ["monitor.py", *args])
        assert server.main() == 0
    assert ports == [9001, 9002] and opened == []
    config("[monitor]\nport = 'x'\n")
    with pytest.raises(SystemExit, match="monitor.port"):
        server.main()
