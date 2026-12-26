"""The agents' copy of the repository: a git worktree on its own branch, and who may change what in it."""
from __future__ import annotations

import subprocess
from pathlib import Path

from agentflow.config import BOARD
from agentflow.core.events import Log
from agentflow.core.ownership import Ownership
from agentflow.paths import remove_tree


class Workspace:
    def __init__(self, repo: Path, path: Path, branch: str, rules: Ownership, log: Log) -> None:
        self.repo, self.path, self.branch = repo, path, branch
        self.rules, self.log = rules, log
        self.board: dict[str, str] = {}
        self.config_changes: set[str] = set()
        self._installed: set[str] | None = None  # guarded files git ignores that were there before any agent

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

    def remove(self) -> None:
        """Only for a run in which no agent has worked: there is nothing in it to keep."""
        remove_tree(self.path)  # git gives up on the long paths in node_modules
        self.git("worktree", "remove", "--force", str(self.path), cwd=self.repo)
        self.git("branch", "-q", "-D", self.branch, cwd=self.repo)

    def head(self) -> str:
        return self.git("rev-parse", "HEAD").strip()

    def diff(self, base: str) -> str:
        return self.git("diff", base, "HEAD")

    def discard_changes(self) -> None:
        self.git("reset", "--hard", "-q")

    def discard_everything_new(self) -> None:
        self.discard_changes()
        self.git("clean", "-fdq", "-e", BOARD)
        self._remove_hidden()

    def remember_installed(self) -> None:
        """After setup: what git ignores now came from the user's own command, such as node_modules."""
        self._installed = self._ignored_and_guarded()

    def _ignored_and_guarded(self) -> set[str]:
        names = self.git("ls-files", "-z", "--others", "--ignored", "--exclude-standard").split("\0")
        return {n for n in names if n and not n.startswith(f"{BOARD}/") and self.rules.is_guarded(n)}

    def _remove_hidden(self) -> list[str]:
        """A test file or test tool that git ignores would decide the test run and never show in the diff."""
        if self._installed is None:
            return []
        new = sorted(self._ignored_and_guarded() - self._installed)
        for name in new:
            (self.path / name).unlink(missing_ok=True)
        return [n for n in new if "cache" not in n]

    def publish(self, **files: str) -> None:
        """(Re)write the shared board, so an agent's edits to it never survive."""
        self.board |= {k: v for k, v in files.items()}
        folder = self.path / BOARD
        folder.mkdir(exist_ok=True)
        for name, text in self.board.items():
            (folder / f"{name}.md").write_text(text, encoding="utf-8")

    def _changes_test_settings(self, path: str) -> bool:
        """In a file such as pyproject.toml, dev may change everything but how the tests run."""
        if not self.rules.is_notable(path):
            return False
        file = self.path / path
        new = file.read_text(encoding="utf-8", errors="replace") if file.is_file() else None
        old = self.git("show", f"HEAD:{path}") if self.git("ls-tree", "HEAD", "--", f":(literal){path}") else None
        return bool(self.rules.test_settings(path, old) != self.rules.test_settings(path, new))

    def _stage_since(self, head: str) -> list[str]:
        """Stage everything that changed, also what an agent committed on its own. Returns the file names."""
        self.git("reset", "-q", head)  # also unstages the board, if the agent added it
        self.git("add", "-A", "--", ".", f":(exclude){BOARD}")
        return [n for n in self.git("diff", "--cached", "--no-renames", "--name-only", "-z").split("\0") if n]

    def undo(self, role: str, head: str) -> None:
        """After a role that may only read: nothing it changed stays."""
        changed = self._stage_since(head)
        self.discard_everything_new()
        if changed:
            self.log("violation", role=role, reverted=changed)

    def commit(self, role: str, head: str, round_no: int) -> tuple[bool, list[str]]:
        """Commit what `role` owns, throw away the rest. Returns (changed, violations)."""
        names = self._stage_since(head)
        bad = [n for n in names if not self.rules.owns(role, n) or self._changes_test_settings(n)]
        if bad:
            literal = [f":(literal){n}" for n in bad]
            self.git("restore", "--source=HEAD", "--staged", "--worktree", "--", *literal)
        kept = [n for n in names if n not in bad]
        bad += self._remove_hidden()
        if bad:
            self.log("violation", role=role, reverted=bad)
        if not kept:
            return False, bad
        self.git("commit", "--no-verify", "-q", "-m", f"agentflow({role}): round {round_no}")
        self.log("commit", role=role, files=kept)
        notable = [n for n in kept if self.rules.is_notable(n)]
        if notable:
            self.config_changes.update(notable)
            self.log("config_changed", role=role, files=notable)
        return True, bad
