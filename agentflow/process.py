"""Child processes: run them, stream their output, keep credentials out."""
from __future__ import annotations

import os
import shlex
import shutil
import signal
import subprocess
import sys
import threading
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

from agentflow.paths import child_env
from agentflow.process_tree import ProcessTree

SECRET_PREFIXES = ("ANTHROPIC_", "DEEPSEEK_", "GEMINI_", "GOOGLE_", "CLAUDE_CODE_")


def run_proc(
    cmd: list[str], cwd: Path, env: dict[str, str], timeout: float, stdin: str = "",
    on_line: Callable[[str], None] | None = None,
) -> tuple[int, str, str]:
    """Run to the end while passing stdout lines on. Nothing the program started outlives this call.

    Every agent, setup and test command starts here, so none of them can fill the system's temp folder.
    """
    tree = ProcessTree(
        cmd, cwd=cwd, env=env | child_env(cwd), text=True, encoding="utf-8", errors="replace", bufsize=1,
        stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
    )
    proc = tree.proc
    assert proc.stdin and proc.stdout and proc.stderr
    out: list[str] = []
    err: list[str] = []

    def pump(stream: Any, sink: list[str], callback: Callable[[str], None] | None) -> None:
        for line in stream:
            sink.append(line)
            if callback:
                callback(line)

    def feed(stream: Any) -> None:
        try:
            stream.write(stdin)
            stream.close()
        except OSError:
            pass  # the program exited without reading its input

    threads = [
        threading.Thread(target=pump, args=(proc.stdout, out, on_line), daemon=True),
        threading.Thread(target=pump, args=(proc.stderr, err, None), daemon=True),
        threading.Thread(target=feed, args=(proc.stdin,), daemon=True),
    ]
    try:
        for t in threads:
            t.start()
        # Short waits, because on Windows one long wait cannot be interrupted by Ctrl+C.
        deadline = time.monotonic() + timeout
        while True:
            try:
                code = proc.wait(timeout=0.25)
                break
            except subprocess.TimeoutExpired:
                if time.monotonic() > deadline:
                    raise
    finally:
        tree.kill()
        for t in threads:
            if t.ident:  # started
                t.join(timeout=5)
    return code, "".join(out), "".join(err)


@contextmanager
def only_first_ctrl_c() -> Iterator[None]:
    """The first Ctrl+C stops the work. Impatient further ones must not cut the cleanup short."""
    if threading.current_thread() is not threading.main_thread():
        yield  # Ctrl+C never arrives here
        return

    def stop(_signal: int, _frame: Any) -> None:
        signal.signal(signal.SIGINT, signal.SIG_IGN)
        raise KeyboardInterrupt

    before = signal.signal(signal.SIGINT, stop)
    try:
        yield
    finally:
        signal.signal(signal.SIGINT, before)


def split_command(command: str) -> list[str]:
    """Split a command line the way the platform writes paths, and resolve npm.cmd and friends."""
    if sys.platform == "win32":
        parts = [p.strip('"') for p in shlex.split(command, posix=False)]
    else:
        parts = shlex.split(command)
    if not parts:
        raise RuntimeError("empty command")
    return [shutil.which(parts[0]) or parts[0], *parts[1:]]


def clean_env(**extra: str) -> dict[str, str]:
    """Environment without any provider's credentials, plus `extra`."""
    env = {k: v for k, v in os.environ.items() if not k.startswith(SECRET_PREFIXES)}
    return env | {"PYTHONDONTWRITEBYTECODE": "1"} | extra
