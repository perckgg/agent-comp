"""Settings of one run."""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

BOARD = ".agentflow"  # shared files the agents read; never committed
LOG_TAIL = 8_000
MAX_GATE_LINES = 300

DEFAULT_TEST_GLOBS = (
    "tests/*", "*/tests/*", "test_*.py", "*/test_*.py", "conftest.py", "*/conftest.py",
    "*.test.ts", "*.test.tsx", "*.spec.ts",
)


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
    retry_delay: float = 20
