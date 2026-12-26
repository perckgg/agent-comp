"""Settings of one run, and the words used to describe them."""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

BOARD = ".agentflow"  # shared files the agents read; never committed
LOG_TAIL = 8_000
MAX_GATE_LINES = 300

# `*` also matches `/`, and upper and lower case are the same (core/ownership.py).
DEFAULT_TEST_GLOBS = (
    "tests/*", "*/tests/*", "test/*", "*/test/*", "test_*.py", "*/test_*.py", "*_test.py", "conftest.py", "*/conftest.py",
    "*.test.[jt]s", "*.test.[jt]sx", "*.test.[cm][jt]s", "*.spec.[jt]s", "*.spec.[jt]sx", "*.spec.[cm][jt]s",
    "__tests__/*", "*/__tests__/*", "__mocks__/*", "*/__mocks__/*", "__snapshots__/*", "*/__snapshots__/*",
    "jest.setup.*", "*/jest.setup.*", "vitest.setup.*", "*/vitest.setup.*", "*_test.go", "*_spec.rb",
)

ROLES = ("planner", "tester", "dev", "reviewer")
EFFORTS = ("low", "medium", "high", "xhigh", "max")


class ConfigError(ValueError):
    """The user asked for something that cannot work. The message says what and where."""


@dataclass(frozen=True)
class RoleSpec:
    """Who plays a role. None leaves the choice to the agent's own CLI."""

    agent: str
    model: str | None = None
    effort: str | None = None
    instructions: str | None = None


DEFAULT_ROLES = {
    "planner": RoleSpec("claude"), "tester": RoleSpec("antigravity"),
    "dev": RoleSpec("deepseek"), "reviewer": RoleSpec("claude"),
}


@dataclass
class Config:
    repo: Path
    goal: str
    test_cmd: str
    setup_cmd: str | None = None
    test_globs: tuple[str, ...] = DEFAULT_TEST_GLOBS
    max_rounds: int = 6
    test_timeout: float = 600
    red_check: bool = True
    allow_failing_baseline: bool = False
    retry_delay: float = 20
    min_free_data: float = 5  # GB on the drive with the data folder
    min_free_system: float = 2  # GB on the system drive
    instructions: dict[str, str] = field(default_factory=dict)  # role to the user's own additions
