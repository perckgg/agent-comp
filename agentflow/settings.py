"""Everything a user can set once instead of on every command line: config.toml in the data folder.

    a flag on the command line   wins over
    config.toml                  wins over
    DEEPSEEK_MODEL and DEEPSEEK_BASE_URL in the environment, then the defaults below

config_template.toml is the commented file that `agentflow.py --settings` creates. The file never holds keys, and is
never read from the repository being worked on: an agent must not be able to change its own rules.
"""
from __future__ import annotations

import re
import tomllib
from collections.abc import Iterable
from dataclasses import dataclass, field, fields
from pathlib import Path
from typing import Any, TypeVar

from agentflow.config import DEFAULT_TEST_GLOBS, EFFORTS, Config, ConfigError
from agentflow.paths import config_file

TEMPLATE = Path(__file__).with_name("config_template.toml")
T = TypeVar("T")


@dataclass(frozen=True)
class RunSettings:
    test_cmd: str = "python -m pytest -q"
    setup_cmd: str | None = None
    test_globs: tuple[str, ...] = DEFAULT_TEST_GLOBS
    max_rounds: int = Config.max_rounds
    red_check: bool = Config.red_check
    allow_failing_baseline: bool = Config.allow_failing_baseline
    test_timeout_minutes: float = Config.test_timeout / 60
    retry_delay_seconds: float = Config.retry_delay


@dataclass(frozen=True)
class StorageSettings:
    min_free_data_gb: float = Config.min_free_data
    min_free_system_gb: float = Config.min_free_system


@dataclass(frozen=True)
class AgentSettings:
    """`model` and `effort` are for every role this agent plays, unless the role names its own."""

    model: str | None = None
    effort: str | None = None
    timeout_minutes: float = 30


@dataclass(frozen=True)
class ClaudeSettings(AgentSettings):
    command: str = "claude"


@dataclass(frozen=True)
class DeepSeekSettings(AgentSettings):
    """Runs in Claude Code, so it uses the command of [agents.claude]."""

    helper_model: str = "deepseek-flash"
    base_url: str | None = None


@dataclass(frozen=True)
class AntigravitySettings(AgentSettings):
    command: str = "agy"


@dataclass(frozen=True)
class AgentsSettings:
    claude: ClaudeSettings = ClaudeSettings()
    deepseek: DeepSeekSettings = DeepSeekSettings()
    antigravity: AntigravitySettings = AntigravitySettings()


@dataclass(frozen=True)
class MonitorSettings:
    port: int = 8765
    open_browser: bool = True


@dataclass(frozen=True)
class Settings:
    run: RunSettings = RunSettings()
    storage: StorageSettings = StorageSettings()
    agents: AgentsSettings = AgentsSettings()
    monitor: MonitorSettings = MonitorSettings()
    default_profile: str | None = None
    profiles: dict[str, Any] = field(default_factory=dict)  # checked in profiles.py, when one is chosen


def load_settings() -> Settings:
    data = _read_file()
    agents = table(data.get("agents", {}), "agents", [f.name for f in fields(AgentsSettings)])
    default_profile = data.get("default_profile")
    if default_profile is not None and not isinstance(default_profile, str):
        raise ConfigError("default_profile must be text in quotes")
    profiles = data.get("profiles", {})
    if not isinstance(profiles, dict):
        raise ConfigError("profiles must be a table")
    return Settings(
        run=_section(RunSettings, data.get("run", {}), "run"),
        storage=_section(StorageSettings, data.get("storage", {}), "storage"),
        agents=AgentsSettings(
            claude=_section(ClaudeSettings, agents.get("claude", {}), "agents.claude"),
            deepseek=_section(DeepSeekSettings, agents.get("deepseek", {}), "agents.deepseek"),
            antigravity=_section(AntigravitySettings, agents.get("antigravity", {}), "agents.antigravity"),
        ),
        monitor=_section(MonitorSettings, data.get("monitor", {}), "monitor"),
        default_profile=default_profile or None,
        profiles=profiles,
    )


def create_config_file() -> bool:
    """Returns False, and changes nothing, when there already is one."""
    path = config_file()
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        with path.open("x", encoding="utf-8") as f:
            f.write(TEMPLATE.read_text(encoding="utf-8"))
    except FileExistsError:
        return False
    return True


def table(value: Any, where: str, allowed: Iterable[str]) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise ConfigError(f"{where} must be a table")
    for key in value:
        known(key, allowed, where)
    return value


def known(key: str, allowed: Iterable[str], where: str) -> None:
    if key not in allowed:
        raise ConfigError(f"{where}: unknown `{key}`. Use one of: {', '.join(allowed)}")


def _read_file() -> dict[str, Any]:
    path = config_file()
    try:
        text = path.read_text(encoding="utf-8-sig")  # Notepad may add a byte order mark
    except FileNotFoundError:
        return {}
    except (OSError, UnicodeDecodeError) as exc:
        raise ConfigError(f"cannot read {path}: {exc}") from exc
    try:
        return table(tomllib.loads(text), str(path), [f.name for f in fields(Settings)])
    except tomllib.TOMLDecodeError as exc:
        raise ConfigError(f"{path} is not valid TOML: {exc}. Write Windows paths with / instead of \\") from exc


def _section(cls: type[T], value: Any, where: str) -> T:
    kinds = {f.name: str(f.type) for f in fields(cls)}  # type: ignore[arg-type]
    given = table(value, where, kinds)
    return cls(**{name: _checked(name, kinds[name], v, f"{where}.{name}") for name, v in given.items()})


def _checked(name: str, kind: str, value: Any, where: str) -> Any:
    if kind == "bool":
        if not isinstance(value, bool):
            raise ConfigError(f"{where} must be true or false")
        return value
    if kind in ("int", "float"):
        whole = kind == "int"
        if isinstance(value, bool) or not isinstance(value, int if whole else (int, float)):
            raise ConfigError(f"{where} must be a {'whole ' if whole else ''}number, without quotes")
        lowest = 0 if name.startswith(("min_free", "retry_delay")) else 1 if whole else 0.1
        highest = 65535 if name == "port" else 100_000
        if not lowest <= value <= highest:  # also refuses nan and inf
            raise ConfigError(f"{where} must be from {lowest} to {highest}")
        return value
    if kind.startswith("tuple"):
        if not isinstance(value, list) or not value or not all(isinstance(v, str) and v for v in value):
            raise ConfigError(f"{where} must be a list of texts, for example [\"tests/*\"]")
        return tuple(value)
    if not isinstance(value, str):
        raise ConfigError(f"{where} must be text in quotes")
    if not value.strip():
        if "None" not in kind:
            raise ConfigError(f"{where} must not be empty. Remove the line to use the default")
        return None  # empty means: the default
    if name == "effort":
        known(value, EFFORTS, where)
    if name == "base_url" and not re.match(r"https://|http://(localhost|127\.0\.0\.1)(:\d+)?(/|$)", value):
        raise ConfigError(f"{where} must start with https://, because the API key is sent there")
    return value
