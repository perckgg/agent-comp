"""The monitor server, fed by a real demo run."""
from __future__ import annotations

import json
import re
import threading
import urllib.error
import urllib.request
from pathlib import Path

import pytest

from agentflow import demo
from agentflow.monitor.runs import Runs
from agentflow.monitor.server import STATIC, Server, make_handler


def test_monitor_serves_a_whole_run_and_nothing_else(repo: Path, runs_folder: Path) -> None:
    f = demo.build(repo, pace=0)
    assert f.run().status == "APPROVED"
    server = Server(("127.0.0.1", 0), make_handler(Runs(runs_folder), poll=0.01))
    threading.Thread(target=server.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{server.server_address[1]}"

    def get(path: str, **headers: str) -> str:
        with urllib.request.urlopen(urllib.request.Request(base + path, headers=headers), timeout=10) as r:
            return str(r.read().decode("utf-8"))

    try:
        page = get("/")
        for asset in STATIC.iterdir():  # every file is served, and every import between them resolves
            text = page if asset.name == "index.html" else get(f"/static/{asset.name}")
            for name in re.findall(r'"(?:/static|\.)/([\w.]+)"', text):
                assert (STATIC / name).is_file(), f"{asset.name} refers to {name}"
        (run,) = json.loads(get("/api/runs"))["runs"]
        assert run["alive"] is False
        assert "+def parse_duration" in get(f"/api/runs/{run['id']}/diff")
        events = []
        with urllib.request.urlopen(f"{base}/api/runs/{run['id']}/events", timeout=10) as stream:
            for raw in stream:
                if raw.startswith(b"data: {"):
                    events.append(json.loads(raw[6:]))
                    if events[-1]["event"] == "finish":
                        break
        assert events[0]["event"] == "run"
        assert [e["reverted"] for e in events if e["event"] == "violation"] == [["tests/test_duration.py"]]
        for path, headers in ((f"/api/runs/..%2F{f.dir.name}/diff", {}), ("/", {"Host": "evil.example"}),
                              ("/static/..%2Fserver.py", {})):
            with pytest.raises(urllib.error.HTTPError):
                get(path, **headers)
    finally:
        server.shutdown()
        server.server_close()
