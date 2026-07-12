# OpenClaw — File-bridge Integration Guide

This guide describes a simple file-based bridge between your Python "commander" and OpenClaw agents.

Architecture
- Python writes JSON commands to `openclaw_bridge/commands/`.
- OpenClaw-side agent (or local agent) polls that folder, processes commands, and writes responses to `openclaw_bridge/responses/`.
- Filenames use UUIDs; responses are `<id>.response.json`.

Files added
- `openclaw_file_bridge.py` — Python helper to send commands and wait for responses.
- `openclaw_file_agent.py` — PoC agent that polls commands and writes responses (`--once` or long-running).
- `openclaw_bridge/commands/` and `openclaw_bridge/responses/` — folders used for exchange.

Quick start
1. From your Python commander (same machine), send a command:

```py
from openclaw_file_bridge import FileBridge
b = FileBridge("./openclaw_bridge")
resp = b.send_command({"command":"analyze_file","params":{"path":"C:/projects/data.csv"},"context":"Потрібно знайти аномалії"}, wait_for_response=True, timeout=30)
print(resp)
```

2. Start the OpenClaw agent (on same machine) to process commands:

```bash
python openclaw_file_agent.py
# or once
python openclaw_file_agent.py --once
```

Automate processing in OpenClaw
- Add to `HEARTBEAT.md` tasks to check `openclaw_bridge/commands/` and process.
- Or create a cron job on the OpenClaw host:

```bash
openclaw cron create --name "python_commands" --schedule "*/2 * * * *" --command "python /path/to/openclaw_file_agent.py --once"
```

Notes
- This PoC uses simple JSON echo processing; replace `process_command()` in `openclaw_file_agent.py` with real logic.
- Use atomic writes (implemented) to avoid half-written files.
- Ensure both sides use UTF-8.

Next steps
- Replace PoC processing with real handlers (callers, analyzers).
- Optionally switch to sessions_send via OpenClaw API or WebSocket for lower latency and direct session integration.
