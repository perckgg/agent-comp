"""Every place agentflow writes to is decided here."""
from __future__ import annotations

import os
from pathlib import Path


def runs_root() -> Path:
    return Path(os.environ.get("AGENTFLOW_HOME") or Path.home() / "agentflow-runs").resolve()
