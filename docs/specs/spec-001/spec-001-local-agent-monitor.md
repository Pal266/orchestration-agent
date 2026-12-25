# Monitor local Codex CLI and Claude Code activity

## Type

`feature`

## Requirements

1. Launch a Ukrainian read-only dashboard on Windows using Python 3.11–3.14 and its standard library for HTTP, process inspection and JSON/TOML parsing. Use Windows PowerShell 5.1 or later for process discovery and current Edge or Chrome for HTML, CSS and JavaScript. No third-party packages, API keys, model calls, remote assets or configuration writes are required. Bind only to IPv4 loopback and serve only the dashboard and its state. Use the included [markup](../../../web/index.html), [styles](../../../web/style.css) and [interaction logic](../../../web/app.js).
2. Show separate local status and detected PIDs for Codex CLI and Claude Code. Check native process names every five seconds. Distinguish missing processes from unavailable inspection and recent session evidence. Never infer account authentication or assign a PID to a task without a reliable association.
3. Display model IDs or aliases from local settings, visible Codex model cache entries and top-level CLI journals modified in the last 24 hours. Label sources and make clear that current subscription access is unverified. Support CODEX_HOME, CLAUDE_CONFIG_DIR and repeatable project paths. Allow filtering by agent, model text and state.
4. Read new local journal records approximately every second while the page is open. Discover new journals within the five-second scan interval plus one refresh. Show a separate row per running session, free after an observed finish with a detected process and no conflicting current activity, and unknown when evidence is insufficient or older than five minutes. Show pending activity without a model name explicitly.
5. For each active task display the latest observed token total or a dash when unavailable. Use Codex turn deltas and Claude input, output, cache creation and cache read counts once per message ID. Exclude prior tasks and never estimate missing streaming data. Ignore incomplete lines until complete and surface parse errors without exposing prompts or response text.
6. Display each observed permission rule with agent, source and value. Include Claude allow, ask, deny, additional directories and mode, Codex approval, sandbox, permission profiles, web search and project trust, plus recorded session policies. Distinguish configured rules from effective access. Do not expose unrelated configuration fields or credentials. Allow permission search. No editing or agent control.
7. Provide a labeled isolated demo, Windows launch instructions, limitations and automated regression tests using Python's standard unittest module from the runtime in requirement 1.

## Acceptance criteria

1. On Windows the documented launch opens a loopback dashboard with no key. Foreign Host headers, arbitrary files and POST requests fail. No external requests or agent file changes occur.
2. With native processes present the cards show their respective PIDs. Missing processes, inspection failure and journal-only activity are distinguishable. Session rows have no speculative PID.
3. With custom home paths and local fixtures only visible cache models, configured models and recent journal models appear with provenance. Search and filters narrow the results without changing the source files.
4. Appending start and completion records updates activity on the next local refresh. Two simultaneous sessions on one model yield two rows. A stale record alone yields unknown. A newly created journal appears within six seconds under normal local load.
5. Codex cumulative totals of 110 before and 150 during a turn show 40. Repeated Claude message IDs replace previous counts. A new task has no inherited count. Incomplete lines are retried and malformed lines show a warning. Prompt and response bodies are absent from dashboard JSON.
6. User and explicitly selected project settings and recent session policies display supported rules and their sources. Searching by rule narrows the list. Missing rules do not imply unrestricted or denied access. No edit control exists.
7. Demo mode works without installed agents or user data. The README documents startup, sources and limitations. The automated test suite passes.
