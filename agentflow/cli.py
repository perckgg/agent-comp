"""Run three agents on one goal, with nobody answering questions in between.

Usage (DEEPSEEK_API_KEY must be set):
    python agentflow.py --check
    python agentflow.py --repo path/to/app --goal-file goal.md --test-cmd "python -m pytest -q"
    python monitor.py            # in a second terminal: live screen

The result is left on a branch `agentflow/<run-id>`. Nothing is merged or pushed.
Every step is appended to <runs>/<run>/events.jsonl, which is all the monitor reads.
"""
from __future__ import annotations

import argparse
import subprocess
from pathlib import Path

from agentflow.agents.registry import build_agents
from agentflow.check import check
from agentflow.config import DEFAULT_TEST_GLOBS, Config
from agentflow.console import utf8_console
from agentflow.core.flow import Flow


def main() -> int:
    utf8_console()
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--check", action="store_true", help="test the three agents and exit")
    ap.add_argument("--repo", type=Path, default=Path.cwd())
    what = ap.add_mutually_exclusive_group()
    what.add_argument("--goal", help="what to build")
    what.add_argument("--goal-file", type=Path, help="read the goal from a file")
    ap.add_argument("--test-cmd", default="python -m pytest -q")
    ap.add_argument("--setup-cmd", help="run once in the fresh worktree, e.g. 'npm ci'")
    ap.add_argument("--test-glob", action="append", help="files the tester owns (repeatable)")
    ap.add_argument("--max-rounds", type=int, default=6)
    ap.add_argument("--no-red-check", action="store_true", help="for refactors, where new tests may already pass")
    a = ap.parse_args()

    if a.check:
        return 0 if check(build_agents(a.test_cmd)) else 1
    goal = a.goal_file.read_text(encoding="utf-8-sig") if a.goal_file else a.goal
    if not goal or not goal.strip():
        ap.error("--goal or --goal-file is required")
    cfg = Config(a.repo, goal, a.test_cmd, a.setup_cmd, tuple(a.test_glob or DEFAULT_TEST_GLOBS),
                 a.max_rounds, red_check=not a.no_red_check)
    status = subprocess.run(["git", "status", "--porcelain"], cwd=a.repo, capture_output=True, text=True)
    if status.returncode:
        raise SystemExit(f"{a.repo} is not a git repository")
    if status.stdout.strip():
        print("Note: uncommitted changes in your repo are NOT part of this run (it starts from HEAD).")
    agents = build_agents(a.test_cmd)
    res = Flow(cfg, agents["planner"], agents["tester"], agents["dev"], agents["reviewer"]).run()
    print(f"\n{res.status} after {res.rounds} round(s)\nbranch:   {res.branch}\nworktree: {res.worktree}\n{res.detail}")
    return 0 if res.status == "APPROVED" else 1
