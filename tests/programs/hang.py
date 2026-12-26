"""Stands in for an agent or a test command that hangs: hang.py <folder> obeys|ignores [...]

It starts a child that ignores Ctrl+C, like a dev server left running, which adds a line to <folder>/ticks
for as long as it lives. `obeys` and `ignores` say what this program itself does on Ctrl+C.
"""
import signal
import subprocess
import sys
import time
from pathlib import Path

LIFETIME = 40  # seconds, so that a failing test leaves nothing behind for long

if __name__ == "__main__":
    folder, mode = Path(sys.argv[1]), sys.argv[2]
    if mode != "obeys":
        signal.signal(signal.SIGINT, signal.SIG_IGN)
    if mode == "child":
        end = time.monotonic() + LIFETIME
        while time.monotonic() < end:
            with (folder / "ticks").open("a") as f:
                f.write("tick\n")
            time.sleep(0.05)
    else:
        subprocess.Popen([sys.executable, __file__, str(folder), "child"])
        time.sleep(LIFETIME)
