"""What has to be true before a run starts. Nothing is created and no agent is called until it is."""
from __future__ import annotations

import os
from pathlib import Path

from agentflow import paths
from agentflow.config import Config


class PreflightError(RuntimeError):
    """The run was not started. The message says what to do."""


def require_disk_space(cfg: Config) -> None:
    home = paths.home()
    # Windows itself and the agents' own programs need room on the system drive, wherever our data is.
    system = Path(os.environ.get("SystemDrive", "") + os.sep)
    for path, needed, holds, option in (
        (home, cfg.min_free_data, f"agentflow data, {home}", "--min-free-data"),
        (system, cfg.min_free_system, "system drive", "--min-free-system"),
    ):
        try:
            free = paths.free_gb(path)
        except OSError as exc:
            raise PreflightError(f"Not started: cannot read {path} ({exc}). Check AGENTFLOW_HOME.") from exc
        if free < needed:
            raise PreflightError(
                f"Not started: {path.drive or path} has {free:.1f} GB free and needs {needed:g} GB ({holds}). "
                f"Free some space, or change the limit with {option}."
            )
