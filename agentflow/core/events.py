"""events.jsonl: the only thing a run tells the outside world. The monitor reads nothing else."""
from __future__ import annotations

import json
import os
import threading
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

Log = Callable[..., None]  # log(event, **data)


class EventLog:
    def __init__(self, folder: Path) -> None:
        self.folder = folder
        self.lock = threading.Lock()

    def write(self, event: str, round_no: int, data: dict[str, Any]) -> None:
        record = {"ts": round(time.time(), 3), "event": event, "round": round_no, **data}
        with self.lock:
            with (self.folder / "events.jsonl").open("a", encoding="utf-8", newline="\n") as f:
                f.write(json.dumps(record, ensure_ascii=False) + "\n")
            if data.get("kind") == "log":
                return  # test output: in the monitor and events.jsonl, too noisy here
            brief = " ".join(f"{k}={' '.join(str(v).split())[:110]!r}" for k, v in data.items() if k != "step")
            print(f"[{time.strftime('%H:%M:%S')}] {event:<9} {brief}", flush=True)

    @contextmanager
    def heartbeat(self) -> Iterator[None]:
        """Touch a file while we live, so the monitor can tell a long step from a dead process."""
        stop = threading.Event()

        def beat() -> None:
            while not stop.is_set():
                (self.folder / "alive").write_text(str(os.getpid()))
                stop.wait(3)

        thread = threading.Thread(target=beat, daemon=True)
        thread.start()
        try:
            yield
        finally:
            stop.set()
            thread.join()
            (self.folder / "alive").unlink(missing_ok=True)
