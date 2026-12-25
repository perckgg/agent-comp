"""Child processes: run them, stream their output, kill the whole tree, keep credentials out."""
from __future__ import annotations

import os
import shlex
import shutil
import signal
import subprocess
import sys
import threading
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

SECRET_PREFIXES = ("ANTHROPIC_", "DEEPSEEK_", "GEMINI_", "GOOGLE_", "CLAUDE_CODE_")


def kill_tree(proc: subprocess.Popen[str]) -> None:
    if proc.poll() is not None:
        return
    if sys.platform == "win32":
        subprocess.run(["taskkill", "/F", "/T", "/PID", str(proc.pid)], capture_output=True)
    else:
        os.killpg(proc.pid, signal.SIGKILL)
    proc.wait()


def run_proc(
    cmd: list[str], cwd: Path, env: dict[str, str], timeout: float, stdin: str = "",
    on_line: Callable[[str], None] | None = None,
) -> tuple[int, str, str]:
    """Run to the end while passing stdout lines on. Timeout and Ctrl+C kill the whole process tree."""
    proc = subprocess.Popen(
        cmd, cwd=cwd, env=env, text=True, encoding="utf-8", errors="replace", bufsize=1,
        stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
        start_new_session=sys.platform != "win32",
    )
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
    for t in threads:
        t.start()
    try:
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
        kill_tree(proc)
        for t in threads:
            t.join(timeout=5)
    return code, "".join(out), "".join(err)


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
