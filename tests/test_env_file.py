"""Keys in the .env file next to agentflow.py (SEC-1, SEC-2)."""
from __future__ import annotations

import os
from pathlib import Path

import pytest

from agentflow import paths
from agentflow.agents.claude_code import claude_env, deepseek_env
from agentflow.config import ConfigError
from agentflow.env_file import load_env_file
from agentflow.process import clean_env

ROOT = Path(__file__).parents[1]


@pytest.fixture
def env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.setattr("agentflow.env_file.env_file", lambda: tmp_path / ".env")
    monkeypatch.setenv("DEEPSEEK_API_KEY", "")  # so that pytest puts it back afterwards
    return tmp_path / ".env"


@pytest.mark.parametrize("line", ["DEEPSEEK_API_KEY=k-1", ' DEEPSEEK_API_KEY = "k-1" ', "export DEEPSEEK_API_KEY='k-1'"])
def test_only_deepseek_gets_the_key(env: Path, line: str) -> None:
    env.write_text(f"# note\n\n{line}\n", encoding="utf-8-sig")
    load_env_file()
    assert deepseek_env("m")["ANTHROPIC_AUTH_TOKEN"] == "k-1"
    assert "k-1" not in [*claude_env().values(), *clean_env().values()]


def test_the_environment_wins_and_a_missing_or_empty_key_is_no_key(env: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    load_env_file()
    env.write_text("DEEPSEEK_API_KEY=\n")
    load_env_file()
    with pytest.raises(ConfigError, match="needs an API key"):
        deepseek_env("m")
    monkeypatch.setenv("DEEPSEEK_API_KEY", "from-window")
    env.write_text("DEEPSEEK_API_KEY=from-file\n")
    load_env_file()
    assert os.environ["DEEPSEEK_API_KEY"] == "from-window"


@pytest.mark.parametrize("text", ["sk-secret\n", "sk-secret=\n", "PATH=sk-secret\n"])
def test_a_mistake_is_reported_without_showing_the_key(env: Path, text: str) -> None:
    env.write_text(text)
    with pytest.raises(ConfigError, match="line 1") as error:
        load_env_file()
    assert "sk-secret" not in str(error.value)


def test_git_ignores_the_file() -> None:
    assert paths.env_file() == ROOT / ".env"
    assert ".env" in (ROOT / ".gitignore").read_text("utf-8").splitlines()
