"""The contract every agent adapter fulfils, and helpers shared by adapters."""
from __future__ import annotations

import json
import shutil
import subprocess
from collections.abc import Callable
from pathlib import Path
from typing import Any, Protocol

from agentflow.process import run_proc

Emit = Callable[[str, str], None]  # (kind, text); kind is text | tool | error | log


class AgentError(RuntimeError):
    """The agent did not finish its turn (auth, rate limit, timeout, bad output)."""


class Agent(Protocol):
    name: str
    model: str | None  # None: whatever the CLI uses by default
    effort: str | None  # the level that is really used, which may differ from the one asked for
    note: str  # why it differs, for the user

    def run(self, prompt: str, cwd: Path, schema: dict[str, Any] | None, emit: Emit) -> dict[str, Any]: ...


def stream_json(
    cmd: list[str], cwd: Path, env: dict[str, str], timeout: float, on_event: Callable[[dict[str, Any]], None],
    stdin: str = "",
) -> str:
    """Run an agent CLI that prints one JSON object per line. Returns what to show if it said nothing useful."""
    exe = shutil.which(cmd[0])
    if exe is None:
        raise AgentError(f"`{cmd[0]}` is not on PATH")
    if exe.lower().endswith((".cmd", ".bat")):
        # cmd.exe mangles the quotes in a JSON argument.
        raise AgentError(f"{exe} is a batch shim; install the native {cmd[0]}.exe (see HANDOFF.md)")

    def on_line(line: str) -> None:
        try:
            event = json.loads(line)
        except json.JSONDecodeError:
            return
        if isinstance(event, dict):
            on_event(event)

    try:
        code, out, err = run_proc([exe, *cmd[1:]], cwd, env, timeout, stdin, on_line)
    except subprocess.TimeoutExpired as exc:
        raise AgentError(f"{cmd[0]} timed out after {timeout:.0f}s") from exc
    return f"exit {code}: {(err.strip() or out.strip())[-600:]}"


def describe_tool(name: str, args: Any, cwd: Path) -> str:
    """One line for the monitor: the tool and the argument that matters."""
    if not isinstance(args, dict):
        return name
    keys = ("file_path", "filePath", "path", "TargetFile", "AbsolutePath", "command", "CommandLine", "pattern", "Query")
    values = [args[k] for k in keys if isinstance(args.get(k), str)]
    values += [v for v in args.values() if isinstance(v, str)]
    if not values:
        return name
    text = values[0]
    for root in (str(cwd), cwd.as_posix()):
        text = text.replace(root + "\\", "").replace(root + "/", "")
    return f"{name}  {text}"[:400]


def flat_text(value: Any) -> str:
    return (value if isinstance(value, str) else json.dumps(value, ensure_ascii=False))[:600]


def structured(name: str, result: dict[str, Any], schema: dict[str, Any]) -> dict[str, Any]:
    out = result.get("structured_output")
    if not isinstance(out, dict):
        raise AgentError(f"{name}: no structured output")
    missing = [k for k in schema.get("required", []) if k not in out]
    if missing:
        raise AgentError(f"{name}: structured output lacks {missing}")
    return out
