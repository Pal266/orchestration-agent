"""Loopback-only dashboard."""
import argparse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import time
import webbrowser

import threading
from sources import Scanner, watch_processes

WEB = Path(__file__).parent / "web"


def demo_data(now):
    return dict(now=now, demo=True, invalid=0,
        catalogs={"codex": dict(status="active", pids=[4621]), "claude": dict(status="active", pids=[8323])},
        agents=[dict(provider="codex", permissions=[["config.toml","sandbox_mode","workspace-write"]]),
                dict(provider="claude", permissions=[["settings.json","allow","Read(./docs/**)"]])],
        rows=[dict(provider="codex", model="gpt-5-codex", source="Журнал", status="busy",
                   tasks=[dict(id="research-42", pid=4621, tokens=1200+now%300*17)]),
              dict(provider="codex", model="gpt-5", source="Кеш CLI", status="unknown", tasks=[]),
              dict(provider="claude", model="claude-sonnet-4-5", source="Журнал", status="free", tasks=[])])


def read_state(server):
    now = int(time.time())
    if server.demo:
        return demo_data(now)
    return server.scanner.snapshot(server.processes, now)


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_GET(self):
        if self.headers.get("Host") != f"127.0.0.1:{self.server.server_port}":
            return self.send_error(403)
        if self.path == "/state":
            body = json.dumps(read_state(self.server)).encode()
            mime = "application/json"
        elif self.path in ("/", "/app.js", "/style.css"):
            body = (WEB / (self.path[1:] or "index.html")).read_bytes()
            mime = {"/": "text/html", "/app.js": "text/javascript", "/style.css": "text/css"}[self.path]
        else:
            return self.send_error(404)
        self.send_response(200)
        self.send_header("Content-Type", mime + "; charset=utf-8")
        self.send_header("Content-Security-Policy", "default-src 'self'; frame-ancestors 'none'; base-uri 'none'")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--demo", action="store_true")
    parser.add_argument("--no-browser", action="store_true")
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--project", type=Path, action="append", default=[])
    options = parser.parse_args()
    with ThreadingHTTPServer(("127.0.0.1", options.port), Handler) as server:
        server.demo = options.demo
        server.scanner = Scanner(options.project)
        server.processes = {}
        if not options.demo:
            threading.Thread(target=watch_processes, args=(server,), daemon=True).start()
        url = f"http://127.0.0.1:{server.server_port}/"
        print(url, flush=True)
        if not options.no_browser:
            webbrowser.open(url)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
