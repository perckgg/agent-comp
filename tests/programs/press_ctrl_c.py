"""Windows only. Run a command and press Ctrl+C once <file> exists: press_ctrl_c.py <file> <times> <command...>

Must be started in a console of its own, because Ctrl+C reaches every program in the console.
"""
import ctypes
import subprocess
import sys
import time
from pathlib import Path

if __name__ == "__main__":
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.SetConsoleCtrlHandler(None, False)  # "ignore Ctrl+C" is inherited, so clear it for the command
    command = subprocess.Popen(sys.argv[3:])
    kernel32.SetConsoleCtrlHandler(None, True)  # and set it for ourselves
    while not Path(sys.argv[1]).exists() and command.poll() is None:
        time.sleep(0.05)
    time.sleep(0.3)
    for _ in range(int(sys.argv[2])):
        if not kernel32.GenerateConsoleCtrlEvent(0, 0):
            raise ctypes.WinError(ctypes.get_last_error())
        time.sleep(0.05)
    sys.exit(command.wait(timeout=30))
