"""Run three agents on one goal, with nobody answering questions in between.

Usage (a role that uses deepseek needs DEEPSEEK_API_KEY, in .env next to agentflow.py or in the environment):
    python agentflow.py --settings   # create config.toml if there is none, and show what it sets
    python agentflow.py --check
    python agentflow.py --repo path/to/app --goal-file goal.md --test-cmd "python -m pytest -q"
    python agentflow.py ... --set tester.agent=claude --set reviewer.model=opus --set dev.effort=max
    python monitor.py            # in a second terminal: live screen

The result is left on a branch `agentflow/<run-id>`. Nothing is merged or pushed.
Every step is appended to runs/<run>/events.jsonl in the data folder, which is all the monitor reads.
Settings that stay the same go into config.toml in the data folder; a flag here wins over that file.
The data folder is agentflow-data on the drive agentflow is on, or AGENTFLOW_HOME.
"""
from __future__ import annotations

import argparse
import subprocess
from dataclasses import asdict
from pathlib import Path
from typing import TypeVar

from agentflow.agents.registry import build_agent, build_agents
from agentflow.check import check, describe
from agentflow.config import Config, ConfigError, RoleSpec
from agentflow.console import utf8_console
from agentflow.core.flow import Flow
from agentflow.core.preflight import PreflightError
from agentflow.env_file import load_env_file
from agentflow.paths import config_file
from agentflow.profiles import independence_warnings, load_roles
from agentflow.settings import Settings, create_config_file, load_settings

T = TypeVar("T")


def main() -> int:
    utf8_console()
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--settings", action="store_true", help="create config.toml if there is none, show the settings and exit")
    ap.add_argument("--check", action="store_true", help="make one tiny call to every chosen agent and exit")
    ap.add_argument("--profile", help="who plays which role, from config.toml in the data folder")
    ap.add_argument("--set", action="append", default=[], metavar="ROLE.FIELD=VALUE",
                    help="change one role for this run: agent, model, effort or instructions (repeatable)")
    ap.add_argument("--repo", type=Path, default=Path.cwd())
    what = ap.add_mutually_exclusive_group()
    what.add_argument("--goal", help="what to build")
    what.add_argument("--goal-file", type=Path, help="read the goal from a file")
    ap.add_argument("--test-cmd", help="how to run the tests, e.g. 'npm test'")
    ap.add_argument("--setup-cmd", help="run once in the fresh worktree, e.g. 'npm ci'")
    ap.add_argument("--test-glob", action="append", help="files the tester owns (repeatable)")
    ap.add_argument("--max-rounds", type=int)
    ap.add_argument("--red-check", action=argparse.BooleanOptionalAction,
                    help="new tests must fail first; turn off for refactors, where they may already pass")
    ap.add_argument("--allow-failing-baseline", action=argparse.BooleanOptionalAction,
                    help="start even if the test command already fails, e.g. because there are no tests yet")
    ap.add_argument("--min-free-data", type=float, metavar="GB",
                    help="do not start with less free space for agentflow's data")
    ap.add_argument("--min-free-system", type=float, metavar="GB",
                    help="do not start with less free space on the system drive")
    a = ap.parse_args()

    try:
        load_env_file()
        if a.settings and create_config_file():
            print("Created a new file with the default settings.")
        settings = load_settings()
        roles = load_roles(a.profile, a.set, settings)
        if a.settings:
            _show(settings, roles)
            return 0
        test_cmd = _first(a.test_cmd, settings.run.test_cmd)
        if a.check:
            return 0 if check(roles, lambda role, spec: build_agent(role, spec, test_cmd, settings.agents)) else 1
        agents = build_agents(roles, test_cmd, settings.agents)
    except ConfigError as exc:
        raise SystemExit(f"Not started: {exc}")
    goal = a.goal_file.read_text(encoding="utf-8-sig") if a.goal_file else a.goal
    if not goal or not goal.strip():
        ap.error("--goal or --goal-file is required")
    run, storage = settings.run, settings.storage
    cfg = Config(a.repo, goal, test_cmd, _first(a.setup_cmd, run.setup_cmd), tuple(a.test_glob or run.test_globs),
                 _first(a.max_rounds, run.max_rounds), test_timeout=run.test_timeout_minutes * 60,
                 red_check=_first(a.red_check, run.red_check),
                 allow_failing_baseline=_first(a.allow_failing_baseline, run.allow_failing_baseline), retry_delay=run.retry_delay_seconds,
                 min_free_data=_first(a.min_free_data, storage.min_free_data_gb),
                 min_free_system=_first(a.min_free_system, storage.min_free_system_gb),
                 instructions={role: spec.instructions for role, spec in roles.items() if spec.instructions})
    status = subprocess.run(["git", "status", "--porcelain"], cwd=a.repo, capture_output=True, text=True)
    if status.returncode:
        raise SystemExit(f"{a.repo} is not a git repository")
    if status.stdout.strip():
        print("Note: uncommitted changes in your repo are NOT part of this run (it starts from HEAD).")
    for role, agent in agents.items():
        print(f"{role + ':':<10}{describe(agent)}")
    for warning in independence_warnings(roles):
        print(warning)
    try:
        res = Flow(cfg, agents["planner"], agents["tester"], agents["dev"], agents["reviewer"]).run()
    except PreflightError as exc:
        raise SystemExit(str(exc))
    if not res.branch:
        raise SystemExit(f"\nNot started: {res.detail}")
    print(f"\n{res.status} after {res.rounds} round(s)\nbranch:   {res.branch}\nworktree: {res.worktree}\n{res.detail}")
    if res.config_changes:
        print(f"Look at these files before merging, they can influence the tests: {', '.join(res.config_changes)}")
    return 0 if res.status == "APPROVED" else 1


def _first(flag: T | None, setting: T) -> T:
    return setting if flag is None else flag


def _show(settings: Settings, roles: dict[str, RoleSpec]) -> None:
    print(f"{config_file()}\n")
    parts = {"run": settings.run, "storage": settings.storage, "monitor": settings.monitor,
             "agents.claude": settings.agents.claude, "agents.deepseek": settings.agents.deepseek,
             "agents.antigravity": settings.agents.antigravity}
    for name, part in parts.items():
        print(f"[{name}]")
        for key, value in asdict(part).items():
            print(f"  {key:<22}{'(not set)' if value is None else ', '.join(value) if isinstance(value, tuple) else value}")
    print("[roles]")
    for role, spec in roles.items():
        print(f"  {role:<22}{spec.agent}, model {spec.model or 'default'}, effort {spec.effort or 'default'}")
