"""Reads runs from disk. Read-only: events.jsonl, the heartbeat file and `git diff`."""
from __future__ import annotations

import json
import re
import subprocess
import time
from pathlib import Path
from typing import Any

STALE_AFTER = 15.0  # seconds without a heartbeat
MAX_DIFF = 400_000


class Runs:
    def __init__(self, root: Path) -> None:
        self.root = root

    def folder(self, run_id: str) -> Path | None:
        """Only names that are direct children of the runs folder are ever opened."""
        if not re.fullmatch(r"[\w.\- ]+", run_id) or run_id.startswith("."):
            return None
        path = self.root / run_id
        return path if (path / "events.jsonl").is_file() else None

    def alive(self, folder: Path) -> bool:
        try:
            return time.time() - (folder / "alive").stat().st_mtime < STALE_AFTER
        except OSError:
            return False

    def list(self) -> list[dict[str, Any]]:
        found = []
        for log in self.root.glob("*/events.jsonl"):
            try:
                with log.open(encoding="utf-8") as f:
                    first = json.loads(f.readline())
                found.append({"id": log.parent.name, "ts": first["ts"], "goal": first.get("goal", ""),
                              "alive": self.alive(log.parent)})
            except (OSError, ValueError, KeyError):
                continue  # a run that is only just being created
        return sorted(found, key=lambda r: float(r["ts"]), reverse=True)

    def diff(self, folder: Path) -> str:
        with (folder / "events.jsonl").open(encoding="utf-8") as f:
            lines = f.readlines()
        run, last = json.loads(lines[0]), json.loads(lines[-1]) if lines[-1].endswith("\n") else {}
        if last.get("event") == "finish" and last.get("kept") is False:
            return ""  # the run ended before any agent worked, and its branch is gone
        cmd = ["git", "diff", "--no-ext-diff", "--no-textconv", "--no-color", run["base"], run["branch"], "--"]
        p = subprocess.run(cmd, cwd=run["repo"], capture_output=True, text=True, encoding="utf-8", errors="replace")
        if p.returncode:
            raise RuntimeError(p.stderr.strip())
        return p.stdout if len(p.stdout) <= MAX_DIFF else p.stdout[:MAX_DIFF] + "\n(diff quá dài, đã cắt bớt)\n"
