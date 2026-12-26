"""The state machine: plan, tests first, then develop / test / review until something says stop."""
from __future__ import annotations

import json
import time
from contextlib import suppress
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from agentflow import prompts
from agentflow.agents.base import Agent, AgentError
from agentflow.config import LOG_TAIL, Config
from agentflow.core.events import EventLog
from agentflow.core.gate import baseline_problem, run_gate
from agentflow.core.ownership import Ownership
from agentflow.core.preflight import require_disk_space
from agentflow.core.workspace import Workspace
from agentflow.paths import remove_tree, runs_root, temp_folder
from agentflow.process import clean_env, only_first_ctrl_c, run_proc, split_command


@dataclass
class Result:
    status: str  # APPROVED | ESCALATED | STUCK | MAX_ROUNDS | ERROR | STOPPED
    branch: str  # empty when no agent was called, so there is nothing to look at
    worktree: Path
    rounds: int
    detail: str = ""
    config_changes: list[str] = field(default_factory=list)  # for the user to look at before merging


@dataclass
class Flow:
    cfg: Config
    planner: Agent
    tester: Agent
    dev: Agent
    reviewer: Agent
    run_id: str = field(default_factory=lambda: time.strftime("%Y%m%d-%H%M%S"))

    def __post_init__(self) -> None:
        self.cfg.repo = self.cfg.repo.resolve()
        self.dir = runs_root() / f"{self.cfg.repo.name}-{self.run_id}"
        self.events = EventLog(self.dir)
        self.ws = Workspace(
            self.cfg.repo, self.dir / "wt", f"agentflow/{self.run_id}",
            Ownership(self.cfg.test_globs, self.cfg.test_cmd), self.log,
        )
        self.rounds = 0
        self.step = 0
        self.criteria = 0
        self.agents_called = False

    def log(self, event: str, **data: Any) -> None:
        self.events.write(event, self.rounds, data)

    # -- one step

    def ask(self, agent: Agent, role: str, prompt: str, schema: dict[str, Any] | None = None) -> dict[str, Any]:
        """Give an agent its turn, with one retry."""
        self.agents_called = True
        for attempt in (1, 2):
            self.step += 1
            step = self.step
            self.log("start", role=role, step=step, agent=agent.name, attempt=attempt, model=agent.model,
                     effort=agent.effort)
            t0 = time.monotonic()

            def emit(kind: str, text: str, step: int = step) -> None:
                self.log("activity", role=role, step=step, kind=kind, text=text.strip()[:2000])

            try:
                out = agent.run(prompt, self.ws.path, schema, emit)
            except AgentError as exc:
                self.log("error", role=role, step=step, error=str(exc), will_retry=attempt == 1)
                if attempt == 2:
                    raise
                time.sleep(self.cfg.retry_delay)
            else:
                self.log("done", role=role, step=step, seconds=round(time.monotonic() - t0, 1),
                         usage=out.pop("_usage", None), model_used=out.pop("_model", None))
                return out
        raise AssertionError("unreachable")

    def prompt(self, role: str, text: str) -> str:
        return prompts.with_instructions(text, self.cfg.instructions.get(role))

    def gate(self) -> tuple[bool, str]:
        self.step += 1
        return run_gate(self.ws, self.cfg.test_cmd, self.cfg.test_timeout, self.step, self.log)

    def work(self, role: str, feedback: str) -> tuple[bool, list[str]]:
        """Let the tester or the developer change files. Returns (changed, violations)."""
        self.ws.publish(feedback=feedback or "(none)")
        head = self.ws.head()
        if role == "test":
            self.ask(self.tester, role, self.prompt("tester", prompts.tester(self.cfg.test_globs)))
        else:
            reply = self.ask(self.dev, role, self.prompt("dev", prompts.developer(self.cfg.test_cmd)))
            self.ws.board["dev_notes"] = str(reply["text"])[-LOG_TAIL:]
        return self.ws.commit(role, head, self.rounds)

    def review(self, base: str, passed: bool, gate_log: str) -> dict[str, Any]:
        warning = ""
        if self.ws.config_changes:
            warning = (f"The developer changed files that can influence the test run: {sorted(self.ws.config_changes)}. "
                       "Check in diff.md that they do not skip, replace or weaken any test.\n\n")
        self.ws.publish(diff=self.ws.diff(base), gate=f"{warning}passed: {passed}\n\n{gate_log}")
        head = self.ws.head()
        out = self.ask(self.reviewer, "review", self.prompt("reviewer", prompts.reviewer()), prompts.REVIEW_SCHEMA)
        self.ws.undo("review", head)
        # An approval has to be backed criterion by criterion.
        met = {c["number"] for c in out["criteria"] if c["met"]}
        open_items = [n for n in range(1, self.criteria + 1) if n not in met]
        if out["verdict"] == "approve" and open_items:
            out = out | {"verdict": "fix_code", "issues": [*out["issues"], f"Criteria not shown to be met: {open_items}"]}
        self.log("review", step=self.step, verdict=out["verdict"], issues=out["issues"], criteria=out["criteria"])
        return out

    # -- the whole run

    def run(self) -> Result:
        require_disk_space(self.cfg)
        self.ws.require_commit()
        self.dir.mkdir(parents=True)
        self.ws.create()
        with only_first_ctrl_c(), self.events.heartbeat():
            self.log(
                "run", goal=self.cfg.goal, repo=str(self.cfg.repo), branch=self.ws.branch, worktree=str(self.ws.path),
                base=self.ws.head(), max_rounds=self.cfg.max_rounds, test_cmd=self.cfg.test_cmd,
                agents={"plan": self.planner.name, "test": self.tester.name, "dev": self.dev.name,
                        "review": self.reviewer.name},
                roles={role: {"agent": a.name, "model": a.model, "effort": a.effort, "note": a.note} for role, a in
                       (("plan", self.planner), ("test", self.tester), ("dev", self.dev), ("review", self.reviewer))},
            )
            try:
                status, detail = self._phases()
            except (AgentError, RuntimeError, OSError) as exc:
                status, detail = "ERROR", str(exc)
            except KeyboardInterrupt:
                status, detail = "STOPPED", "Stopped with Ctrl+C."
            remove_tree(temp_folder(self.ws.path))
            branch = self.ws.branch
            if not self.agents_called:
                with suppress(RuntimeError):
                    self.ws.remove()
                    branch = ""
            changes = sorted(self.ws.config_changes)
            self.log("finish", status=status, rounds=self.rounds, detail=detail, kept=bool(branch), config_changes=changes)
        return Result(status, branch, self.ws.path, self.rounds, detail, changes)

    def _phases(self) -> tuple[str, str]:
        failure = self._setup()
        if failure:
            return "ERROR", f"setup failed: {failure}"
        self.ws.remember_installed()
        self.step += 1
        problem = baseline_problem(self.ws, self.cfg.test_cmd, self.cfg.test_timeout, self.step, self.log,
                                   self.cfg.allow_failing_baseline)
        if problem:
            return "ERROR", problem
        base = self.ws.head()
        self._plan()
        ready, text = self._tests_first()
        if not ready:
            return "STUCK", text
        return self._develop(base, text)

    def _setup(self) -> str:
        """Returns what went wrong, or an empty string."""
        if not self.cfg.setup_cmd:
            return ""
        code, out, err = run_proc(split_command(self.cfg.setup_cmd), self.ws.path, clean_env(), self.cfg.test_timeout)
        if code:
            return (out + err)[-600:] or f"exit {code}"
        self.ws.discard_everything_new()  # or the planner would be blamed for it
        return ""

    def _plan(self) -> None:
        head = self.ws.head()
        plan = self.ask(self.planner, "plan", self.prompt("planner", prompts.planner(self.cfg.goal)), prompts.PLAN_SCHEMA)
        self.ws.undo("plan", head)
        self.criteria = len(plan["acceptance_criteria"])
        self.log("plan", plan=plan)
        self.ws.publish(goal=self.cfg.goal, plan=json.dumps(plan, indent=2, ensure_ascii=False))

    def _tests_first(self) -> tuple[bool, str]:
        """The new tests must fail before the feature exists. Returns (ready, test output or reason)."""
        feedback = ""
        for _ in range(2):
            changed, _ = self.work("test", feedback)
            passed, gate_log = self.gate()
            if changed and not (self.cfg.red_check and passed):
                return True, gate_log
            feedback = ("Your tests already pass without the feature, so they prove nothing. Make them exercise it."
                        if changed else "You changed no test files. Create them.")
        return False, feedback

    def _develop(self, base: str, gate_log: str) -> tuple[str, str]:
        """Returns (status, detail)."""
        role, idle, red = "dev", 0, 0
        feedback = f"The tests fail because the feature is missing:\n{gate_log}"
        while self.rounds < self.cfg.max_rounds:
            self.rounds += 1
            changed, bad = self.work(role, feedback)
            idle = 0 if changed else idle + 1
            if idle == 2:
                return "STUCK", f"{role} changed nothing twice in a row"
            passed, gate_log = self.gate()
            red = 0 if passed else red + 1
            note = (f"\nThese edits were reverted. Tests, test configuration and files named like a test tool are not yours to "
                    f"change: {bad}" if bad else "")

            # A plain red run goes straight back to dev. The reviewer (expensive) is asked
            # when tests are green, or on every second red run to decide whose fault it is.
            if not passed and red % 2:
                role, feedback = "dev", f"Tests fail:\n{gate_log}{note}"
                continue
            review = self.review(base, passed, gate_log)
            verdict, issues = review["verdict"], "\n".join(f"- {i}" for i in review["issues"])
            if verdict == "approve" and passed:
                return "APPROVED", issues
            if verdict == "escalate":
                return "ESCALATED", issues
            role = "test" if verdict == "fix_tests" else "dev"
            feedback = f"Reviewer issues:\n{issues}{note}" + ("" if passed else f"\n\nTests fail:\n{gate_log}")
        return "MAX_ROUNDS", feedback
