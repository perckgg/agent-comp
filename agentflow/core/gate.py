"""Run the tests ourselves: an agent saying "tests pass" counts for nothing."""
from __future__ import annotations

import os
import subprocess
import time
from dataclasses import dataclass

from agentflow.config import LOG_TAIL, MAX_GATE_LINES
from agentflow.core.events import Log
from agentflow.core.workspace import Workspace
from agentflow.paths import temp_folder
from agentflow.process import clean_env, run_proc, split_command

NOT_STARTED, TIMED_OUT = 127, 124
NO_TESTS = 5  # pytest's own exit code
CUT_SHORT = ("\n\nThe command ended with exit 0, but pytest never reached its end. Something stopped it early, for "
             "example os._exit in the code under test. This does not count as passed.")


@dataclass
class TestRun:
    __test__ = False  # not a test class, whatever pytest thinks of the name

    code: int
    passed: bool
    text: str
    seconds: float


def run_tests(ws: Workspace, test_cmd: str, timeout: float, step: int, log: Log) -> TestRun:
    shown, t0 = 0, time.monotonic()
    log("start", role="gate", step=step, agent="Test")

    def on_line(line: str) -> None:
        nonlocal shown
        shown += 1
        if shown <= MAX_GATE_LINES and line.strip():
            log("activity", role="gate", step=step, kind="log", text=line.rstrip()[:500])

    env = clean_env()
    # pytest writes this file at the very end, so its absence tells a real pass from a process that just exited 0.
    report = temp_folder(ws.path) / "pytest-report.xml"
    wants_report = _is_pytest(test_cmd) and "junit" not in test_cmd
    if wants_report:
        report.unlink(missing_ok=True)
        env["PYTEST_ADDOPTS"] = f'{os.environ.get("PYTEST_ADDOPTS", "")} --junitxml="{report.as_posix()}"'.strip()
    try:
        code, out, err = run_proc(split_command(test_cmd), ws.path, env, timeout, on_line=on_line)
        text = (out + "\n" + err)[-LOG_TAIL:].strip()
    except subprocess.TimeoutExpired:
        code, text = TIMED_OUT, f"test command timed out after {timeout:.0f}s"
    except OSError as exc:
        code, text = NOT_STARTED, f"the test command could not be started: {exc}"
    passed = code == 0
    if passed and wants_report and not report.exists():
        passed, text = False, text + CUT_SHORT
    ws.discard_everything_new()  # whatever the test run wrote must not leak into the next commit
    return TestRun(code, passed, text, round(time.monotonic() - t0, 1))


def run_gate(ws: Workspace, test_cmd: str, timeout: float, step: int, log: Log) -> tuple[bool, str]:
    """Returns (passed, output)."""
    run = run_tests(ws, test_cmd, timeout, step, log)
    log("gate", step=step, passed=run.passed, exit=run.code, seconds=run.seconds, output=run.text)
    return run.passed, run.text


def baseline_problem(ws: Workspace, test_cmd: str, timeout: float, step: int, log: Log, allow_failing: bool) -> str:
    """Try the test command before any agent costs anything. Returns why the run cannot start, or an empty string."""
    run = run_tests(ws, test_cmd, timeout, step, log)
    no_tests = run.code == NO_TESTS and _is_pytest(test_cmd)
    reason = "" if run.passed or no_tests else _explain(run, allow_failing)
    log("preflight", step=step, ok=not reason, exit=run.code, seconds=run.seconds, output=run.text, reason=reason)
    if not reason:
        return ""
    return (f"No agent was called, because the test command does not work on the last commit.\n"
            f"Command: {test_cmd}\n{reason}\n\n{run.text[-1500:]}").strip()


def _is_pytest(test_cmd: str) -> bool:
    return "pytest" in test_cmd.lower()


def _explain(run: TestRun, allow_failing: bool) -> str:
    if run.code == NOT_STARTED:
        return "The program was not found. Correct --test-cmd, or test_cmd in config.toml."
    if run.code == TIMED_OUT:
        return "It took too long. Raise test_timeout_minutes in config.toml, or choose a faster command."
    if "No module named pytest" in run.text:
        return ("This Python has no pytest. Name the Python of your project, for example "
                '--test-cmd "C:/code/app/.venv/Scripts/python.exe -m pytest -q".')
    if run.code == 0:
        return "It ended before the tests did."
    if allow_failing:
        return ""
    return (f"Tests already fail (exit {run.code}), and agentflow could not tell those failures from new ones. Fix and "
            "commit them first. If it only fails because there are no tests yet, add --allow-failing-baseline.")
