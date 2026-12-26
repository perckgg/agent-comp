"""Live screen for agentflow runs. Read-only: it only follows events.jsonl and runs `git diff`.

    python monitor.py            # opens http://127.0.0.1:8765
"""
from __future__ import annotations

import argparse
import json
import sys
import time
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import unquote

from agentflow.console import utf8_console
from agentflow.monitor.runs import Runs
from agentflow.paths import runs_root
from agentflow.settings import load_settings

STATIC = Path(__file__).with_name("static")
KINDS = {".html": "text/html", ".css": "text/css", ".js": "text/javascript"}
PAGE_CSP = ("default-src 'none'; script-src 'self'; style-src 'self'; connect-src 'self'; img-src data:; "
            "base-uri 'none'; frame-ancestors 'none'")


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

        def send_static(self, name: str) -> None:
            """Only files that sit directly in static/ can be named."""
            file = next((f for f in STATIC.iterdir() if f.name == name and f.suffix in KINDS), None)
            if file is None:
                return self.send("not found", "text/plain", 404)
            self.send(file.read_text(encoding="utf-8"), KINDS[file.suffix], csp=PAGE_CSP)

        def do_GET(self) -> None:
            # Another website must not be able to read runs through DNS rebinding.
            host = self.headers.get("Host", "").rsplit(":", 1)[0]
            if host not in ("127.0.0.1", "localhost"):
                return self.send("forbidden", "text/plain", 403)
            parts = [unquote(p) for p in self.path.split("?")[0].split("/") if p]
            try:
                if not parts:
                    return self.send_static("index.html")
                if len(parts) == 2 and parts[0] == "static":
                    return self.send_static(parts[1])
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
    ap.add_argument("--port", type=int, help="default: [monitor] in config.toml, or 8765")
    ap.add_argument("--no-browser", action="store_true")
    a = ap.parse_args()
    try:
        settings = load_settings().monitor
    except ValueError as exc:
        raise SystemExit(f"Not started: {exc}")
    port = settings.port if a.port is None else a.port
    root = runs_root()
    root.mkdir(parents=True, exist_ok=True)
    try:
        server = Server(("127.0.0.1", port), make_handler(Runs(root)))
    except OSError as exc:
        raise SystemExit(f"Port {port} is not available ({exc}). Try --port {port + 1}.")
    url = f"http://127.0.0.1:{port}"
    print(f"Monitor: {url}\nRuns:    {root}\nCtrl+C to stop (this does not stop the agents).", flush=True)
    if settings.open_browser and not a.no_browser:
        webbrowser.open(url)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    return 0
