"""Local metadata only. Never invoke either agent or open credential stores."""
import json
import os
from pathlib import Path
import subprocess
import threading
import time
import tomllib

NAMES = {"codex": "Codex CLI", "claude": "Claude Code"}


def roots():
    return {
        "codex": Path(os.getenv("CODEX_HOME") or Path.home() / ".codex"),
        "claude": Path(os.getenv("CLAUDE_CONFIG_DIR") or Path.home() / ".claude"),
    }


def process_scan():
    if os.name == "nt":
        command = ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command",
                   "Get-Process -Name codex,claude -ErrorAction SilentlyContinue | "
                   "ForEach-Object { Write-Output ($_.Id.ToString() + ' ' + $_.ProcessName) }; exit 0"]
    else:
        command = ["ps", "-A", "-o", "pid=,comm="]
    result = subprocess.run(command, capture_output=True, timeout=4, check=True)
    found = {key: [] for key in NAMES}
    for line in result.stdout.decode(errors="replace").splitlines():
        parts = line.strip().split(maxsplit=1)
        if len(parts) == 2 and parts[1].lower() in found and parts[0].isdigit():
            found[parts[1].lower()].append(int(parts[0]))
    return found


def watch_processes(server):
    while True:
        try:
            server.processes = process_scan()
        except (OSError, subprocess.SubprocessError):
            server.processes = {}
        time.sleep(5)


def read(path):
    if not path.is_file():
        return {}
    raw = path.read_text(encoding="utf-8-sig")
    value = tomllib.loads(raw) if path.suffix == ".toml" else json.loads(raw)
    if not isinstance(value, dict):
        raise ValueError()
    return value


def metadata(key, root, projects):
    models, rules, errors = {}, [], 0
    files = [root / ("config.toml" if key == "codex" else "settings.json")]
    for project in projects:
        if key == "codex":
            files.append(project / ".codex/config.toml")
        else:
            files.extend(project / ".claude" / name for name in ("settings.json", "settings.local.json"))
    for path in files:
        try:
            cfg = read(path)
            if isinstance(cfg.get("model"), str):
                models[cfg["model"]] = "Налаштування"
            if key == "claude":
                perms = cfg.get("permissions", {})
                for mode in ("allow", "ask", "deny"):
                    entries = perms.get(mode, [])
                    if not isinstance(entries, list):
                        raise ValueError()
                    for value in entries:
                        if isinstance(value, str):
                            rules.append((str(path), mode, value))
                for field in ("additionalDirectories", "defaultMode"):
                    if field in perms:
                        rules.append((str(path), field, json.dumps(perms[field], ensure_ascii=False)))
            else:
                for field in ("approval_policy", "sandbox_mode", "sandbox_workspace_write",
                              "permissions", "default_permissions", "web_search"):
                    if field in cfg:
                        rules.append((str(path), field, json.dumps(cfg[field], ensure_ascii=False, default=str)))
                for project, settings in cfg.get("projects", {}).items():
                    if "trust_level" in settings:
                        rules.append((str(path), "trust_level", project + " · " + str(settings["trust_level"])))
        except (ValueError, OSError, TypeError, AttributeError):
            errors += 1
    if key == "codex":
        try:
            for item in read(root / "models_cache.json").get("models", []):
                if item.get("visibility", "list") == "list" and isinstance(item.get("slug"), str):
                    models.setdefault(item["slug"], "Кеш CLI")
        except (ValueError, OSError, TypeError, AttributeError):
            errors += 1
    return models, rules, errors


def valid_count(n):
    return type(n) is int and n >= 0


class Session:
    def __init__(self):
        self.offset = 0
        self.model = self.tokens = self.total = self.baseline = None
        self.status = "unknown"
        self.messages = {}
        self.bad = False
        self.stamp = 0
        self.identity = None
        self.policy = {}

    def codex(self, event):
        p = event.get("payload") or {}
        if event.get("type") == "turn_context":
            self.policy = {k: json.dumps(p[k], ensure_ascii=False)
                           for k in ("sandbox_policy", "approval_policy") if k in p}
            if isinstance(p.get("model"), str):
                self.model = p["model"]
        if event.get("type") != "event_msg":
            return
        kind = p.get("type")
        if kind in ("task_started", "turn_started"):
            self.status = "busy"
            self.baseline = self.total
            self.tokens = None
        elif kind in ("task_complete", "turn_complete", "turn_completed", "turn_aborted", "task_aborted"):
            self.status = "free"
            self.tokens = None
        elif kind == "token_count":
            info = p.get("info") or {}
            total = (info.get("total_token_usage") or {}).get("total_tokens")
            if valid_count(total):
                if self.status == "busy":
                    if self.baseline is not None and total < self.baseline:
                        self.tokens = None
                    elif self.baseline is not None:
                        self.tokens = total - self.baseline
                    else:
                        last = (info.get("last_token_usage") or {}).get("total_tokens")
                        if valid_count(last) and total >= last:
                            self.baseline = total - last
                            self.tokens = last
                self.total = total

    def claude(self, event):
        kind = event.get("type")
        msg = event.get("message") or {}
        if kind == "user" and not event.get("isMeta"):
            if isinstance(event.get("permissionMode"), str):
                self.policy = {"permissionMode": event["permissionMode"]}
            blocks = msg.get("content")
            if isinstance(blocks, list) and any(b.get("type") == "tool_result" for b in blocks):
                return
            if isinstance(blocks, (str, list)):
                self.messages.clear()
                self.tokens = None
                self.status = "busy"
        elif kind == "assistant":
            model = msg.get("model")
            if isinstance(model, str) and not model.startswith("<"):
                self.model = model
            usage = msg.get("usage") or {}
            parts = [usage.get("input_tokens"), usage.get("output_tokens"),
                     usage.get("cache_creation_input_tokens", 0), usage.get("cache_read_input_tokens", 0)]
            if self.status == "busy" and isinstance(msg.get("id"), str) and all(map(valid_count, parts)):
                self.messages[msg["id"]] = sum(parts)
                self.tokens = sum(self.messages.values())
            if msg.get("stop_reason") in ("end_turn", "max_tokens", "stop_sequence", "refusal") or event.get("isApiErrorMessage"):
                self.status = "free"
        elif kind == "system" and event.get("subtype") in ("turn_duration", "stop_hook_summary"):
            self.status = "free"

    def update(self, path, key):
        stat = path.stat()
        if self.identity != stat.st_ino or self.offset > stat.st_size or (
                self.stamp != stat.st_mtime and self.offset == stat.st_size):
            self.__init__()
        self.stamp, self.identity = stat.st_mtime, stat.st_ino
        if stat.st_size == self.offset:
            return
        with path.open("rb") as stream:
            stream.seek(self.offset)
            for raw in stream:
                if not raw.endswith(b"\n"):
                    break
                self.offset += len(raw)
                try:
                    event = json.loads(raw)
                    if key == "codex":
                        self.codex(event)
                    else:
                        self.claude(event)
                except (ValueError, AttributeError, TypeError, RecursionError):
                    self.status = "unknown"
                    self.bad = True


class Scanner:
    def __init__(self, projects=()):
        self.projects = projects
        self.lock = threading.Lock()
        self.sessions = {}
        self.next_scan = 0
        self.paths = {}
        self.errors = 0

    def scan(self, now):
        self.errors = 0
        for key, root in roots().items():
            pattern = "sessions/**/rollout-*.jsonl" if key == "codex" else "projects/*/*.jsonl"
            paths = []
            for path in root.glob(pattern):
                try:
                    if path.stat().st_mtime >= now - 86400 and path.is_file() and not path.is_symlink():
                        paths.append(path)
                except OSError:
                    self.errors += 1
            self.paths[key] = paths
        keep = set(sum(self.paths.values(), []))
        self.sessions = {p: s for p, s in self.sessions.items() if p in keep}
        self.next_scan = now + 5

    def snapshot(self, processes, now):
        with self.lock:
            if now >= self.next_scan:
                self.scan(now)
            result = dict(catalogs={}, rows=[], agents=[], invalid=self.errors, now=now, demo=False)
            for key, root in roots().items():
                models, rules, errors = metadata(key, root, self.projects)
                result["invalid"] += errors
                result["agents"].append(dict(provider=key, permissions=rules))
                pids = processes.get(key)
                activity = {}
                for path in self.paths[key]:
                    session = self.sessions.setdefault(path, Session())
                    try:
                        session.update(path, key)
                    except OSError:
                        result["invalid"] += 1
                        continue
                    result["invalid"] += int(session.bad)
                    if now - session.stamp <= 300:
                        for field, value in session.policy.items():
                            rules.append(("Сеанс · " + path.stem[-12:], field, value))
                    mid = session.model
                    if not mid:
                        if session.status != "busy" or now-session.stamp > 300:
                            continue
                        mid = "Модель ще невідома"
                    models.setdefault(mid, "Журнал")
                    activity.setdefault(mid, []).append((path, session))
                connected = bool(pids)
                status = "active" if connected else "unknown" if pids is None else "offline"
                result["catalogs"][key] = dict(status=status, pids=pids, models=models)
                for mid, source in sorted(models.items()):
                    tasks, idle, uncertain = [], False, False
                    for path, s in activity.get(mid, []):
                        if now - s.stamp > 300:
                            continue
                        if s.status == "unknown":
                            uncertain = True
                        elif s.status == "busy":
                            tasks.append(dict(id=path.stem[-12:], tokens=s.tokens, pid=None))
                        else:
                            idle = True
                    if tasks and not connected:
                        result["catalogs"][key]["status"] = "observed"
                    status = "busy" if tasks else "free" if connected and idle and not uncertain else "unknown"
                    result["rows"].append(dict(provider=key, model=mid, source=source, status=status, tasks=tasks))
            return result
