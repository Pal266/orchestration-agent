import json
import os
from pathlib import Path
import tempfile
import threading
import time
import unittest
from unittest.mock import patch
from urllib.request import build_opener, ProxyHandler, Request
from urllib.error import HTTPError

import monitor
from sources import Scanner, process_scan


def codex(kind, **kwargs):
    return dict(type="event_msg", payload=dict(type=kind, **kwargs))


def count(total, last):
    return codex("token_count", info=dict(total_token_usage=dict(total_tokens=total),
                                          last_token_usage=dict(total_tokens=last)))


def assistant(tokens, reason="tool_use"):
    return dict(type="assistant", message=dict(id="id1", model="sonnet", stop_reason=reason,
                usage=dict(input_tokens=8, cache_read_input_tokens=5, cache_creation_input_tokens=2,
                           output_tokens=tokens)))


class Tests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.codex = self.root / "sessions/2026/rollout-one.jsonl"
        self.claude = self.root / "projects/project/session.jsonl"
        self.codex.parent.mkdir(parents=True)
        self.claude.parent.mkdir(parents=True)
        self.enterContext(patch.dict(os.environ, CODEX_HOME=tmp.name, CLAUDE_CONFIG_DIR=tmp.name))
        self.scanner = Scanner([self.root])
        self.now = time.time()
        self.pids = dict(codex=[312], claude=[568])

    def add(self, path, *events):
        with path.open("a", encoding="utf-8") as file:
            for event in events:
                file.write(json.dumps(event)+"\n")

    def snapshot(self, seconds=0):
        return self.scanner.snapshot(self.pids, self.now+seconds)

    def test_codex_delta(self):
        self.add(self.codex, count(110, 30), codex("task_started"),
                 dict(type="turn_context", payload=dict(model="alpha", approval_policy="never")),
                 count(132, 22), count(150, 18))
        result = self.snapshot()
        self.assertEqual(result["rows"][0]["tasks"][0]["tokens"], 40)
        self.assertIn("approval_policy", str(result["agents"]))
        self.add(self.codex, codex("turn_aborted"))
        self.assertEqual(self.snapshot()["rows"][0]["status"], "free")
        self.add(self.codex, codex("turn_started"))
        self.assertIsNone(self.snapshot()["rows"][0]["tasks"][0]["tokens"])

    def test_parallel(self):
        for path in (self.codex, self.codex.with_name("rollout-two.jsonl")):
            self.add(path, codex("task_started"), dict(type="turn_context", payload=dict(model="m")))
        self.assertEqual(len(self.snapshot()["rows"][0]["tasks"]), 2)
        self.assertEqual(self.snapshot(305)["rows"][0]["status"], "unknown")

    def test_claude(self):
        prompt = dict(type="user", message=dict(content="PRIVATE PROMPT"), permissionMode="default")
        self.add(self.claude, prompt, assistant(2), assistant(5),
                 dict(type="user", message=dict(content=[dict(type="tool_result")])))
        result = self.snapshot()
        self.assertEqual(result["rows"][0]["tasks"][0]["tokens"], 20)
        self.assertNotIn("PRIVATE PROMPT", str(result))
        self.add(self.claude, assistant(6, "end_turn"))
        self.assertEqual(self.snapshot()["rows"][0]["status"], "free")
        self.pids["claude"] = []
        self.assertEqual(self.snapshot()["rows"][0]["status"], "unknown")

    def test_settings(self):
        (self.root / "config.toml").write_text('sandbox_mode="read-only"\nsecret="HIDDEN"')
        (self.root / "models_cache.json").write_text('{"models":[{"slug":"x"},{"slug":"y","visibility":"hide"}]}')
        (self.root / ".claude").mkdir()
        (self.root / ".claude/settings.local.json").write_text('{"permissions":{"allow":["Read"],"deny":["Bash"],"ask":["WebFetch"]}}')
        result = self.snapshot()
        self.assertEqual(len(result["agents"][1]["permissions"]), 3)
        self.assertNotIn("HIDDEN", str(result))
        self.assertEqual([r["model"] for r in result["rows"]], ["x"])
        self.assertEqual(result["rows"][0]["status"], "unknown")

    def test_partial(self):
        self.codex.write_bytes(b'bad\n{"type":"event_msg",')
        self.assertEqual(self.snapshot()["invalid"], 1)
        with self.codex.open("ab") as file:
            file.write(b'"payload":{"type":"task_started"}}\n')
        self.assertEqual(self.snapshot()["rows"][0]["status"], "busy")

    def test_processes(self):
        with patch("sources.subprocess.run") as run:
            run.return_value.stdout = b" 35 codex\n60 Claude\n33 other\n"
            self.assertEqual(process_scan(), dict(codex=[35], claude=[60]))

    def test_http(self):
        server = self.enterContext(monitor.ThreadingHTTPServer(("127.0.0.1", 0), monitor.Handler))
        server.demo = True
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.shutdown)
        url = f"http://127.0.0.1:{server.server_port}/"
        fetch = build_opener(ProxyHandler({})).open
        for path in ("", "style.css", "app.js", "state"):
            with fetch(url+path) as response:
                self.assertEqual(response.status, 200)
                if path == "state":
                    self.assertTrue(json.load(response)["demo"])
        for request in [Request(url+"state", method="POST"), Request(url, headers={"Host":"other"}),
                        Request(url+"sources.py")]:
            with self.assertRaises(HTTPError):
                fetch(request)
