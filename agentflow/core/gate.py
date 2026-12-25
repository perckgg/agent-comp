"""Run the tests ourselves: an agent saying "tests pass" counts for nothing."""
from __future__ import annotations

import subprocess
import time

from agentflow.config import LOG_TAIL, MAX_GATE_LINES
from agentflow.core.events import Log
from agentflow.core.workspace import Workspace
from agentflow.process import clean_env, run_proc, split_command


def run_gate(ws: Workspace, test_cmd: str, timeout: float, step: int, log: Log) -> tuple[bool, str]:
    """Returns (passed, output)."""
    shown, t0 = 0, time.monotonic()
    log("start", role="gate", step=step, agent="Test")

    def on_line(line: str) -> None:
        nonlocal shown
        shown += 1
        if shown <= MAX_GATE_LINES and line.strip():
            log("activity", role="gate", step=step, kind="log", text=line.rstrip()[:500])

    try:
        code, out, err = run_proc(split_command(test_cmd), ws.path, clean_env(), timeout, on_line=on_line)
        text = (out + "\n" + err)[-LOG_TAIL:].strip()
    except subprocess.TimeoutExpired:
        code, text = 124, f"test command timed out after {timeout:.0f}s"
    ws.discard_everything_new()  # whatever the test run wrote must not leak into the next commit
    log("gate", step=step, passed=code == 0, exit=code, seconds=round(time.monotonic() - t0, 1), output=text)
    return code == 0, text
