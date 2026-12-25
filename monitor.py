#!/usr/bin/env python3
"""Live screen for agentflow runs. Read-only: it only tails events.jsonl and runs `git diff`.

    python monitor.py            # opens http://127.0.0.1:8765
"""
from __future__ import annotations

import argparse
import json
import re
import secrets
import subprocess
import sys
import time
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import unquote

from agentflow import runs_root, utf8_console

PAGE = Path(__file__).with_name("monitor.html")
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
            run = json.loads(f.readline())
        cmd = ["git", "diff", "--no-ext-diff", "--no-textconv", "--no-color", run["base"], run["branch"], "--"]
        p = subprocess.run(cmd, cwd=run["repo"], capture_output=True, text=True, encoding="utf-8", errors="replace")
        if p.returncode:
            raise RuntimeError(p.stderr.strip())
        return p.stdout if len(p.stdout) <= MAX_DIFF else p.stdout[:MAX_DIFF] + "\n(diff quá dài, đã cắt bớt)\n"


def make_handler(runs: Runs, poll: float = 0.3) -> type[BaseHTTPRequestHandler]:
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, format: str, *args: Any) -> None:
            pass

        def send(self, body: str, kind: str, status: int = 200, csp: str = "default-src 'none'") -> None:
            data = body.encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", f"{kind}; charset=utf-8")
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Security-Policy", csp)
            self.send_header("X-Content-Type-Options", "nosniff")
            self.end_headers()
            self.wfile.write(data)

        def do_GET(self) -> None:
            # Another website must not be able to read runs through DNS rebinding.
            host = self.headers.get("Host", "").rsplit(":", 1)[0]
            if host not in ("127.0.0.1", "localhost"):
                return self.send("forbidden", "text/plain", 403)
            parts = [unquote(p) for p in self.path.split("?")[0].split("/") if p]
            try:
                if not parts:
                    nonce = secrets.token_urlsafe(16)
                    csp = (f"default-src 'none'; script-src 'nonce-{nonce}'; style-src 'nonce-{nonce}'; "
                           "connect-src 'self'; img-src data:; base-uri 'none'; frame-ancestors 'none'")
                    return self.send(PAGE.read_text(encoding="utf-8").replace("__NONCE__", nonce), "text/html", csp=csp)
                if parts == ["api", "runs"]:
                    body = {"root": str(runs.root), "runs": runs.list()}
                    return self.send(json.dumps(body, ensure_ascii=False), "application/json")
                if len(parts) == 4 and parts[:2] == ["api", "runs"]:
                    folder = runs.folder(parts[2])
                    if folder and parts[3] == "events":
                        return self.stream(folder)
                    if folder and parts[3] == "diff":
                        return self.send(runs.diff(folder), "text/plain")
                self.send("not found", "text/plain", 404)
            except (ConnectionError, TimeoutError):
                pass  # the browser tab was closed
            except (OSError, RuntimeError, ValueError, KeyError) as exc:
                self.send(str(exc), "text/plain", 500)

        def stream(self, folder: Path) -> None:
            """Server-Sent Events: replay the log, then follow it. The event id is the byte offset."""
            last = self.headers.get("Last-Event-ID", "")
            offset = int(last) if last.isdigit() else 0
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            beat = 0.0
            with (folder / "events.jsonl").open("rb") as f:
                f.seek(offset)
                while True:
                    line = f.readline()
                    if line.endswith(b"\n"):
                        offset = f.tell()
                        self.wfile.write(b"id: %d\ndata: %s\n\n" % (offset, line.strip()))
                        continue
                    f.seek(offset)  # nothing new, or half a line
                    if time.monotonic() - beat > 3:
                        beat = time.monotonic()
                        self.wfile.write(b"event: alive\ndata: %d\n\n" % runs.alive(folder))
                    self.wfile.flush()
                    time.sleep(poll)

    return Handler


class Server(ThreadingHTTPServer):
    daemon_threads = True
    # On Windows this option would let two monitors share one port.
    allow_reuse_address = sys.platform != "win32"


def main() -> int:
    utf8_console()
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--port", type=int, default=8765)
    ap.add_argument("--no-browser", action="store_true")
    a = ap.parse_args()
    root = runs_root()
    root.mkdir(parents=True, exist_ok=True)
    try:
        server = Server(("127.0.0.1", a.port), make_handler(Runs(root)))
    except OSError as exc:
        raise SystemExit(f"Port {a.port} is not available ({exc}). Try --port {a.port + 1}.")
    url = f"http://127.0.0.1:{a.port}"
    print(f"Monitor: {url}\nRuns:    {root}\nCtrl+C to stop (this does not stop the agents).", flush=True)
    if not a.no_browser:
        webbrowser.open(url)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
