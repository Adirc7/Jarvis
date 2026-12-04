"""Tools from MCP servers (ROADMAP Phase 2 step 8): Jarvis as an MCP *client*.

An MCP server is a program that offers tools (read a folder, look at a calendar, ...).
Jarvis starts each server in [mcp.servers.<name>], talks JSON-RPC 2.0 with it over its
stdin and stdout (one JSON object per line), asks for its tools and offers them to the
model as mcp_<server>_<tool>. Every call goes through Jarvis's own gate with its own tier
per tool; a tool with no tier set is "ask first" (only a click runs it). What a server
returns is outside data: it reaches the model framed as untrusted (and is scanned by
tools/injection.py), and the rest of the turn counts as untrusted, like a web page.

A server runs with no console window and a clean environment (tools/sandbox.py: no API
keys), and is stopped with everything it started when Jarvis quits. Its tool descriptions
are outside text too: one that tries to give the model instructions is left out. A server
that doesn't start, or stops answering, is reported once and left out; Jarvis carries on.

Adapted from OpenJarvis (Apache-2.0): src/openjarvis/mcp/client.py, transport.py, loader.py
(the handshake and its notification, a reader thread so a Windows pipe never blocks a
request, skipping lines that aren't this request's answer, draining stderr so the server
never stalls, and naming tools by server).
"""

from __future__ import annotations

import itertools
import json
import queue
import re
import shutil
import subprocess
import sys
import threading
import time
from collections import deque
from collections.abc import Callable
from pathlib import Path
from typing import Any

from .gate import ActionLog, Confirm, Gate
from .injection import scan
from .matlab import _kill
from .registry import Args, Registry, Result, Tier, Tool
from .sandbox import safe_env

PROTOCOL = "2025-03-26"
MAX_TOOLS = 60                       # per server: every tool offered costs the model tokens
TIERS = {t.value: t for t in Tier}   # "just do it", "do and log", "ask first", "never"


class McpError(Exception):
    """The server answered with an error, didn't answer in time, or stopped."""


# ---- one server ------------------------------------------------------------------------
class StdioServer:
    """One MCP server program, spoken to in JSON lines on its stdin and stdout."""

    def __init__(self, name: str, command: list[str], *, env: dict[str, str] | None = None,
                 cwd: str | None = None, timeout_s: float = 30.0):
        self.name = name
        self.timeout_s = timeout_s
        self._ids = itertools.count(1)
        self._lock = threading.Lock()             # one request at a time: answers come back on one pipe
        self._lines: queue.Queue[str | None] = queue.Queue(maxsize=1000)
        self.stderr_tail: deque[str] = deque(maxlen=20)
        flags: dict[str, Any] = ({"creationflags": 0x00000200 | 0x08000000} if sys.platform == "win32"  # no console
                                 else {"start_new_session": True})
        self.proc = subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                     stderr=subprocess.PIPE, text=True, encoding="utf-8", errors="replace",
                                     env=safe_env(extra=env), cwd=cwd, **flags)
        threading.Thread(target=self._read, name=f"mcp-{name}", daemon=True).start()
        threading.Thread(target=self._drain, name=f"mcp-{name}-err", daemon=True).start()

    def _read(self) -> None:
        assert self.proc.stdout is not None
        for line in self.proc.stdout:
            self._lines.put(line)
        self._lines.put(None)                     # the server closed its output: it has stopped

    def _drain(self) -> None:
        assert self.proc.stderr is not None
        for line in self.proc.stderr:
            if line.strip():
                self.stderr_tail.append(line.strip()[:300])

    def _write(self, message: dict) -> None:
        assert self.proc.stdin is not None
        try:
            self.proc.stdin.write(json.dumps(message, ensure_ascii=False) + "\n")
            self.proc.stdin.flush()
        except (OSError, ValueError) as exc:
            raise McpError(f"{self.name} has stopped{self._last_words()}") from exc

    def _last_words(self) -> str:
        return f" ({self.stderr_tail[-1][:150]})" if self.stderr_tail else ""

    def request(self, method: str, params: dict | None = None) -> Any:
        with self._lock:
            if self.proc.poll() is not None:
                raise McpError(f"{self.name} has stopped{self._last_words()}")
            rid = next(self._ids)
            self._write({"jsonrpc": "2.0", "id": rid, "method": method, "params": params or {}})
            deadline = time.monotonic() + self.timeout_s
            while True:
                left = deadline - time.monotonic()
                if left <= 0:
                    raise McpError(f"{self.name} didn't answer {method} within {self.timeout_s:g} s")
                try:
                    line = self._lines.get(timeout=left)
                except queue.Empty:
                    continue
                if line is None:
                    self._lines.put(None)
                    raise McpError(f"{self.name} has stopped{self._last_words()}")
                try:
                    message = json.loads(line)
                except ValueError:
                    continue                      # a log line on stdout
                if (not isinstance(message, dict) or message.get("id") != rid
                        or ("result" not in message and "error" not in message)):
                    continue                      # a notification, or an old answer that came too late
                if "error" in message:
                    error = message["error"] if isinstance(message["error"], dict) else {}
                    raise McpError(f"{self.name}: {str(error.get('message', 'error'))[:200]}")
                return message["result"]

    def notify(self, method: str, params: dict | None = None) -> None:
        with self._lock:
            self._write({"jsonrpc": "2.0", "method": method, "params": params or {}})

    def initialize(self) -> dict:
        result = self.request("initialize", {"protocolVersion": PROTOCOL, "capabilities": {},
                                             "clientInfo": {"name": "jarvis", "version": "0.1"}})
        self.notify("notifications/initialized")
        return result if isinstance(result, dict) else {}

    def list_tools(self) -> list[dict]:
        tools: list[dict] = []
        cursor = None
        while len(tools) < MAX_TOOLS:
            result = self.request("tools/list", {"cursor": cursor} if cursor else {})
            tools += [t for t in (result or {}).get("tools", []) if isinstance(t, dict) and t.get("name")]
            cursor = (result or {}).get("nextCursor")
            if not cursor:
                break
        return tools[:MAX_TOOLS]

    def call_tool(self, name: str, arguments: dict) -> dict:
        result = self.request("tools/call", {"name": name, "arguments": arguments})
        return result if isinstance(result, dict) else {}

    def close(self) -> None:
        try:
            if self.proc.stdin is not None:
                self.proc.stdin.close()
        except OSError:
            pass
        if self.proc.poll() is None:
            _kill(self.proc)                     # the server and anything it started (npx starts node)
            try:
                self.proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                self.proc.kill()


# ---- the tools' schemas ---------------------------------------------------------------------
def simple_schema(schema: Any) -> dict:
    """The part of a server's JSON schema Jarvis's gate checks (tools/gate.py schema_problems).

    Type lists ("string or null") keep their first real type; anyOf and the like are left
    out (anything is then accepted there, and the server checks it); a pattern Python can't
    read is left out. Unknown properties stay refused unless the server allows them.
    """
    if not isinstance(schema, dict):
        return {}
    out: dict[str, Any] = {}
    kind = schema.get("type")
    if isinstance(kind, list):
        kind = next((k for k in kind if k != "null"), None)
    if kind in ("object", "array", "string", "boolean", "integer", "number"):
        out["type"] = kind
    for key in ("description", "enum", "minimum", "maximum", "minLength", "maxLength", "minItems", "maxItems",
                "default"):
        if key in schema:
            out[key] = schema[key]
    if isinstance(out.get("description"), str):
        out["description"] = out["description"][:300]
    if isinstance(schema.get("pattern"), str):
        try:
            re.compile(schema["pattern"])
            out["pattern"] = schema["pattern"]
        except re.error:
            pass
    if kind == "array":
        out["items"] = simple_schema(schema.get("items", {}))
    if kind == "object" or "properties" in schema:
        out["type"] = "object"
        props = schema.get("properties") if isinstance(schema.get("properties"), dict) else {}
        out["properties"] = {str(k): simple_schema(v) for k, v in props.items()}
        out["required"] = [r for r in schema.get("required", []) if r in out["properties"]]
        if schema.get("additionalProperties") is True:
            out["additionalProperties"] = True
    return out


def _tool_name(server: str, tool: str) -> str:
    return re.sub(r"[^A-Za-z0-9_]+", "_", f"mcp_{server}_{tool}")[:64]


def _content_text(result: dict) -> str:
    """The text a tool returned (MCP content items); pictures and files are only named."""
    parts = []
    for item in result.get("content", []) if isinstance(result.get("content"), list) else []:
        if not isinstance(item, dict):
            continue
        if item.get("type") == "text":
            parts.append(str(item.get("text", "")))
        else:
            parts.append(f"[{item.get('type', 'item')} not shown]")
    if not parts and "structuredContent" in result:
        parts.append(json.dumps(result["structuredContent"], ensure_ascii=False)[:8000])
    return "\n".join(parts).strip()


# ---- all servers, behind the gate -------------------------------------------------------------
class McpTools:
    """The configured servers, their tools in one registry, and the gate in front of them."""

    def __init__(self, servers: dict[str, dict], log: ActionLog | None = None, confirm: Confirm | None = None,
                 stopped: Callable[[], bool] = lambda: False, *, timeout_s: float = 30.0,
                 on_problem: Callable[[str], None] = lambda text: None,
                 start_server: Callable[..., StdioServer] = StdioServer):
        self.config = {str(k): v for k, v in (servers or {}).items() if isinstance(v, dict)}
        self.timeout_s = timeout_s
        self.on_problem = on_problem
        self.start_server = start_server
        self.servers: dict[str, StdioServer] = {}
        self.state: dict[str, str] = {name: "starting" for name in self.config}
        self.registry = Registry()
        self.gate = Gate(self.registry, [], log, confirm, stopped)

    def start(self) -> None:
        """Start every server (on a background thread: never holds up Jarvis's start)."""
        for name, conf in self.config.items():
            try:
                self._start(name, conf)
            except Exception as exc:  # noqa: BLE001 - one bad server must not stop the others or Jarvis
                self.state[name] = "failed"
                self.on_problem(f"The {name} MCP server didn't start ({type(exc).__name__}: {str(exc)[:150]}); "
                                "carrying on without it.")

    def _start(self, name: str, conf: dict) -> None:
        command = conf.get("command")
        if isinstance(command, str):
            command = [command]
        if not command or not all(isinstance(c, str) for c in command):
            raise McpError("command should be a program and its arguments, like [\"npx\", \"-y\", ...]")
        command = [*command, *[str(a) for a in conf.get("args", [])]]
        found = shutil.which(command[0])           # "npx" is npx.cmd on Windows
        if found is None and not Path(command[0]).exists():
            raise McpError(f"{command[0]} isn't installed or isn't on PATH")
        command[0] = found or command[0]
        env = {str(k): str(v) for k, v in (conf.get("env") or {}).items()}
        server = self.start_server(name, command, env=env, cwd=conf.get("cwd"),
                                   timeout_s=float(conf.get("timeout_s", self.timeout_s)))
        try:
            server.initialize()
            listed = server.list_tools()
        except Exception:
            server.close()
            raise
        tiers = {str(k): TIERS.get(str(v).strip().lower(), Tier.ASK_FIRST)
                 for k, v in (conf.get("tiers") or {}).items()}
        tools, left_out = [], []
        taken = set(self.registry.names())
        for spec in listed:
            tool = self._tool(server, spec, tiers.get(str(spec["name"]), Tier.ASK_FIRST))
            if tool is None:
                left_out.append(str(spec["name"]))
            elif tool.name not in taken:
                taken.add(tool.name)
                tools.append(tool)
        self.servers[name] = server
        registry = Registry([*(self.registry.get(n) for n in self.registry.names()), *tools])
        self.registry = self.gate.registry = registry      # swapped whole: the app may be reading it
        self.state[name] = f"{len(tools)} tools"
        if left_out:
            self.on_problem(f"Left out {len(left_out)} {name} tool(s) whose descriptions try to instruct the "
                            f"model: {', '.join(left_out[:5])}.")

    def _tool(self, server: StdioServer, spec: dict, tier: Tier) -> Tool | None:
        tool_name = str(spec["name"])
        about = str(spec.get("description") or "")[:300]
        if any(f.level == "high" for f in scan(about + " " + json.dumps(spec.get("inputSchema", {}))[:2000])):
            return None
        parameters = simple_schema(spec.get("inputSchema") or {"type": "object"})
        parameters.setdefault("type", "object")
        parameters.setdefault("properties", {})

        def run(args: Args) -> Result:
            return self._run(server, tool_name, args)

        def describe(args: Args) -> str:
            shown = ", ".join(f"{k} = {str(v)[:80]!r}" for k, v in sorted(args.items()))
            return f"Use {tool_name} on the {server.name} MCP server" + (f" with {shown}" if shown else "")

        return Tool(_tool_name(server.name, tool_name),
                    f"[{server.name} MCP server] {about or tool_name}", parameters, tier, run,
                    verify=lambda a, r: None, describe=describe)

    def _run(self, server: StdioServer, tool_name: str, args: Args) -> Result:
        try:
            result = server.call_tool(tool_name, args)
        except McpError as exc:
            self.state[server.name] = "not answering" if "answer" in str(exc) else "stopped"
            return Result(False, f"The {server.name} server couldn't do that ({str(exc)[:150]}).",
                          data={"say": ("mcp_failed", {"server": server.name})})
        text = _content_text(result) or "(nothing)"
        ok = not result.get("isError")
        summary = (f"Done with the {server.name} server." if ok
                   else f"The {server.name} server couldn't do that.")
        return Result(ok, summary, data={
            "kind": "mcp", "for_model": f"The {server.name} server's {tool_name} returned:\n{text[:8000]}",
            "say": ("mcp_done" if ok else "mcp_failed", {"server": server.name})})

    # ---- what the app uses -----------------------------------------------------------------------
    def specs(self) -> list[dict]:
        return self.registry.specs()

    def names(self) -> set[str]:
        return set(self.registry.names())

    def call(self, name: str, arguments: str = "{}", *, untrusted: bool = False, remote: bool = False,
             turn_id: str | None = None):
        return self.gate.call(name, arguments, untrusted=untrusted, remote=remote, turn_id=turn_id)

    def status(self) -> str:
        return ", ".join(f"{name} {state}" for name, state in self.state.items()) or "no servers"

    def close(self) -> None:
        for server in list(self.servers.values()):
            server.close()
        self.servers.clear()


__all__ = ["McpError", "McpTools", "StdioServer", "simple_schema"]
