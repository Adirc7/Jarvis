# Third-party notices

Jarvis is written for this project, with ideas and small pieces of code from
the projects below. Each file that follows one of them says so in a line at
its top.

## OpenJarvis

- Source: https://github.com/open-jarvis/OpenJarvis (copy used: `OpenJarvis-main.zip`, 15 Nov 2026)
- Copyright: the OpenJarvis authors
- Licence: Apache License 2.0 (https://www.apache.org/licenses/LICENSE-2.0)

Adapted in Jarvis (docs/IMPLEMENTATION_PLAN.md, section O):

| Jarvis file | OpenJarvis file | What was taken |
|---|---|---|
| `src/jarvis/tools/injection.py` | `security/injection_scanner.py`, `security/credential_stripper.py` | the injection patterns (extended) and the idea of redacting key shapes |
| `src/jarvis/tools/sandbox.py` | `security/subprocess_sandbox.py` | passing a child process only an allow-list of environment variables |
| `src/jarvis/tools/python_runner.py` | `security/subprocess_sandbox.py` | the clean environment for the child process and capping what it prints |
| `src/jarvis/tools/mcp.py` | `mcp/client.py`, `mcp/transport.py`, `mcp/loader.py` | the MCP handshake, a reader thread for the server's output, skipping lines that aren't the answer, draining stderr, naming tools by server |
| `src/jarvis/channels/telegram.py` | `channels/telegram.py` | the allow-list of chat ids and splitting replies at 4,096 characters (rewritten with urllib long polling) |
| `src/jarvis/proactive/reminders.py` | `scheduler/scheduler.py`, `scheduler/store.py` | a persisted store of due tasks and one background thread with a stop event (rewritten: a JSON file instead of SQLite) |
| `src/jarvis/gpu.py` (`GpuEnergy`) | `telemetry/energy_nvidia.py` | reading NVML's total-energy counter at the start and end and taking the difference, and one test read to see the card has it (rewritten with ctypes instead of pynvml) |
| `src/jarvis/ui/index.html` | `frontend/src` (its window: `index.css`, the sidebar, chat and system panel) | the idea only, no code copied: saved chats on the left, the chat in the middle, a "System" panel of numbers on the right, a light theme with its cyan accent (`#0891b2`), Chakra Petch and IBM Plex Mono (both SIL Open Font License, loaded from Google Fonts) and a 720 px chat column |
