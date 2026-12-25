"""The agents' copy of the repository: a git worktree on its own branch, and who may change what in it."""
from __future__ import annotations

import subprocess
from collections.abc import Sequence
from fnmatch import fnmatch
from pathlib import Path

from agentflow.config import BOARD
from agentflow.core.events import Log


class Workspace:
    def __init__(self, repo: Path, path: Path, branch: str, test_globs: Sequence[str], log: Log) -> None:
        self.repo, self.path, self.branch = repo, path, branch
        self.test_globs, self.log = test_globs, log
        self.board: dict[str, str] = {}

    def git(self, *args: str, cwd: Path | None = None) -> str:
        cmd = ["git", "-c", "user.name=agentflow", "-c", "user.email=agentflow@localhost", *args]
        p = subprocess.run(cmd, cwd=cwd or self.path, capture_output=True, text=True, encoding="utf-8", errors="replace")
        if p.returncode:
            raise RuntimeError(f"git {' '.join(args)}: {p.stderr.strip()}")
        return p.stdout

    def require_commit(self) -> None:
        """A clear error before anything is created."""
        self.git("rev-parse", "--verify", "HEAD", cwd=self.repo)

    def create(self) -> None:
        self.git("worktree", "add", "-q", "-b", self.branch, str(self.path), "HEAD", cwd=self.repo)

    def head(self) -> str:
        return self.git("rev-parse", "HEAD").strip()

    def diff(self, base: str) -> str:
        return self.git("diff", base, "HEAD")

    def discard_changes(self) -> None:
        self.git("reset", "--hard", "-q")

    def discard_everything_new(self) -> None:
        self.discard_changes()
        self.git("clean", "-fdq", "-e", BOARD)

    def publish(self, **files: str) -> None:
        """(Re)write the shared board, so an agent's edits to it never survive."""
        self.board |= {k: v for k, v in files.items()}
        folder = self.path / BOARD
        folder.mkdir(exist_ok=True)
        for name, text in self.board.items():
            (folder / f"{name}.md").write_text(text, encoding="utf-8")

    def is_test(self, path: str) -> bool:
        return any(fnmatch(path, g) for g in self.test_globs)

    def owns(self, role: str, path: str) -> bool:
        """The ownership rule: test files belong to the tester, everything else to the developer."""
        return self.is_test(path) == (role == "test")

    def commit(self, role: str, head: str, round_no: int) -> tuple[bool, list[str]]:
        """Commit what `role` owns, throw away the rest. Returns (changed, violations)."""
        self.git("reset", "--soft", head)  # undo commits an agent made on its own
        self.git("add", "-A", "--", ".", f":(exclude){BOARD}")
        names = [n for n in self.git("diff", "--cached", "--no-renames", "--name-only", "-z").split("\0") if n]
        bad = [n for n in names if not self.owns(role, n)]
        if bad:
            literal = [f":(literal){n}" for n in bad]
            self.git("restore", "--source=HEAD", "--staged", "--worktree", "--", *literal)
            self.log("violation", role=role, reverted=bad)
        if len(bad) == len(names):
            return False, bad
        self.git("commit", "--no-verify", "-q", "-m", f"agentflow({role}): round {round_no}")
        self.log("commit", role=role, files=[n for n in names if n not in bad])
        return True, bad
