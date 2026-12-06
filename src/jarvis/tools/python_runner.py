"""Run short Python code the model writes, for calculations and plots (ROADMAP Phase 2 step 6).

Shaped like the MATLAB runner (tools/matlab.py): each run gets its own folder under
~/Documents/Jarvis/python-runs, the code and what it printed and drew go on the board in
Jarvis's window, the user approves each run with a click ("ask first"), and the model then
explains the result from what really came out.

Before anyone is asked, the code is read with Python's own parser (ast) and refused if it
imports anything outside a short list (maths, statistics, numpy, scipy, sympy, matplotlib
...), calls eval, exec, open and the like, reaches for double-underscore names, or uses the
file and system functions of the allowed packages (numpy.save, savefig, scipy.io ...).
Then it runs as `python -I -X utf8` in its folder with the clean environment (no API keys:
tools/sandbox.py) and MPLBACKEND=Agg, for at most 30 s (then it and anything it started
are stopped), and only the first 20,000 characters it prints are kept (the rest is read and
dropped, never written to disk). Jarvis's own wrapper saves each open figure as a PNG.

Honest limit (ROADMAP): this stops accidents and casual misuse, not a determined attacker.
The checks read the code; they don't wall the process off. That's why every run asks
first, and why [python] is off until Adhi turns it on.

Adapted from OpenJarvis (Apache-2.0): src/openjarvis/security/subprocess_sandbox.py (the
clean environment for the child process, and capping what it prints).
"""

from __future__ import annotations

import ast
import json
import re
import subprocess
import sys
import threading
import time
from collections.abc import Callable
from datetime import datetime
from pathlib import Path
from typing import IO, Any

from .gate import ActionLog, Confirm, Gate, Outcome
from .matlab import _kill
from .registry import Args, Registry, Result, Tier, Tool
from .sandbox import safe_env

ALLOWED_MODULES = frozenset({
    "math", "cmath", "statistics", "random", "fractions", "decimal", "numbers", "itertools", "functools",
    "operator", "collections", "heapq", "bisect", "json", "csv", "datetime", "calendar", "re", "string",
    "textwrap", "typing", "dataclasses", "enum", "pprint", "numpy", "scipy", "sympy", "matplotlib",
    "mpl_toolkits"})
BLOCKED_MODULES = frozenset({"numpy.distutils", "numpy.f2py", "numpy.ctypeslib", "numpy.testing", "scipy.io",
                             "scipy.datasets", "matplotlib.backends", "matplotlib.font_manager"})
BLOCKED_CALLS = frozenset({"eval", "exec", "compile", "__import__", "open", "input", "breakpoint", "globals",
                           "locals", "vars", "getattr", "setattr", "delattr", "help", "exit", "quit",
                           "memoryview"})
# Names in the allowed packages that read or write files, run programs or load code.
BLOCKED_NAMES = frozenset({"load", "save", "savez", "savez_compressed", "savetxt", "loadtxt", "genfromtxt",
                           "fromfile", "tofile", "memmap", "fromregex", "savefig", "imsave", "imread", "use",
                           "sympify", "parse_expr", "lambdify", "system", "popen", "io", "datasets", "ctypeslib",
                           "f2py", "distutils", "testing", "DataSource", "show_config", "rc_file",
                           "preview", "dump"})
TIMEOUT_S = 30.0
OUTPUT_CAP = 20_000
# One thread for numpy's maths library. OpenBLAS sets aside memory for every CPU thread when it
# loads; on 4 Dec, with Jarvis running and C: full, that failed ("Memory allocation still failed
# after 10 retries") before the code even started. A small calculation or plot needs one thread.
RUN_ENV = {"MPLBACKEND": "Agg", "PYTHONIOENCODING": "utf-8",
           "OPENBLAS_NUM_THREADS": "1", "OMP_NUM_THREADS": "1", "MKL_NUM_THREADS": "1"}
RUN_NAME = re.compile(r"py-\d{8}-\d{6}(?:-\d{1,3})?")
FIGURE_NAME = re.compile(r"figure[1-8]\.png")

# Jarvis's own wrapper: it runs the checked code, then saves every open figure (at most 8).
WRAPPER = '''import sys, traceback, warnings
warnings.filterwarnings("ignore", message=".*non-interactive.*cannot be shown")   # plt.show(): Jarvis saves it
with open("jarvis_code.py", encoding="utf-8") as f:
    source = f.read()
status = 0
try:
    exec(compile(source, "jarvis_code.py", "exec"), {"__name__": "__main__"})
except SystemExit:
    pass
except BaseException:
    traceback.print_exc(limit=-3)
    status = 1
finally:
    plt = sys.modules.get("matplotlib.pyplot")
    if plt is not None:
        for i, num in enumerate(plt.get_fignums()[:8], 1):
            try:
                plt.figure(num).savefig(f"figure{i}.png", dpi=110, bbox_inches="tight")
            except Exception as exc:
                print(f"couldn't save figure {i}: {exc}", file=sys.stderr)
sys.stdout.flush()
sys.exit(status)
'''


def refusals(code: str) -> list[str]:
    """Why this code won't be run (empty: it may be asked about). Read, never run, here."""
    try:
        tree = ast.parse(code)
    except SyntaxError as exc:
        return [f"it isn't valid Python (line {exc.lineno}: {exc.msg})"]
    found: list[str] = []

    def module_ok(name: str) -> bool:
        return (name.split(".")[0] in ALLOWED_MODULES
                and not any(name == b or name.startswith(b + ".") for b in BLOCKED_MODULES))

    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            found += [f"import {a.name}" for a in node.names if not module_ok(a.name)]
        elif isinstance(node, ast.ImportFrom):
            module = node.module or ""
            if node.level or not module_ok(module):
                found.append(f"from {'.' * node.level}{module} import")
            found += [f"{module}.{a.name}" for a in node.names
                      if a.name in BLOCKED_NAMES or a.name == "*" or not module_ok(f"{module}.{a.name}")]
        elif isinstance(node, ast.Name):
            if node.id in BLOCKED_CALLS or (node.id.startswith("__") and node.id != "__name__"):
                found.append(node.id)
        elif isinstance(node, ast.Attribute):
            if node.attr.startswith("_") or node.attr in BLOCKED_NAMES:
                found.append(f".{node.attr}")
    return list(dict.fromkeys(found))[:6]


def _keep_first(stream: IO[str], into: list[str], cap: int) -> None:
    """Read everything the program prints (so it never blocks), keep the first `cap` characters."""
    kept = 0
    while True:
        chunk = stream.read(8192)
        if not chunk:
            return
        if kept < cap:
            into.append(chunk[:cap - kept])
            kept += min(len(chunk), cap - kept)
            if kept >= cap:
                into.append("\n[... more output not kept]")


class PythonTools:
    def __init__(self, jarvis_folder: Path | str, log: ActionLog | None = None, confirm: Confirm | None = None, *,
                 timeout_s: float = TIMEOUT_S, python: str = sys.executable,
                 show_board: Callable[[dict], bool] | None = None):
        self.folder = Path(jarvis_folder).expanduser() / "python-runs"
        self.timeout_s, self.python = timeout_s, python
        self.show_board = show_board or (lambda board: False)
        self.board_given = show_board is not None          # else Jarvis gives his window's board (app.py)
        self.registry = Registry([Tool(
            "run_python",
            "Run Python code on this laptop for a calculation, a simulation or a plot, and show its printed "
            "output and figures on the board in Jarvis's window; the user approves each run with a click. Write "
            "complete code that prints the numbers that matter and plots with matplotlib (labelled axes, a "
            "title). Only these imports: " + ", ".join(sorted(ALLOWED_MODULES - {"mpl_toolkits"})) + ". No "
            "files, internet, system calls, eval, input or savefig (Jarvis saves the figures).",
            {"type": "object", "properties": {
                "title": {"type": "string", "minLength": 1, "maxLength": 120,
                          "description": "what the code does, in a few words"},
                "code": {"type": "string", "minLength": 1, "maxLength": 8000, "description": "the Python code"}},
             "required": ["title", "code"]},
            Tier.ASK_FIRST, self._run, describe=self._describe)])
        self.gate = Gate(self.registry, [self.folder], log, confirm)

    def names(self) -> set[str]:
        return {"run_python"}

    def specs(self) -> list[dict]:
        return self.registry.specs()

    def _describe(self, args: Args) -> str:
        lines = len(str(args["code"]).strip().splitlines())
        return (f"Run {lines} lines of Python: {str(args['title'])[:80]}. "
                "The code is on the board in Jarvis's window.")

    def call(self, name: str, arguments: str, *, turn_id: str | None = None) -> Outcome:
        """Refuse code that reaches outside the run before anyone is asked; show the code; then the gate."""
        try:
            args = json.loads(arguments or "{}")
        except ValueError:
            return self.gate.call(name, arguments, turn_id=turn_id)
        code = str(args.get("code", "")) if isinstance(args, dict) else ""
        found = refusals(code) if code.strip() else []
        if found:
            action_id = self.gate.log.write(turn_id=turn_id, tool=name, args={"title": args.get("title", "")},
                                            tier=Tier.ASK_FIRST.value, decision="refused",
                                            reasons=[f"uses {', '.join(found)}"])
            text = (f"Jarvis refused to run that Python code: {', '.join(found)}. Only the listed imports are "
                    "allowed, with no files, system calls, eval or double-underscore names. Rewrite it to "
                    "compute, print and plot only.")
            return Outcome("refused", "I won't run that code: it reaches outside its folder.", name,
                           Result(False, "refused", data={"for_model": text, "kind": "python"}),
                           reasons=[f"uses {', '.join(found)}"], action_id=action_id, tier=Tier.ASK_FIRST.value)
        if code:
            self.show_board({"title": str(args.get("title", "Python"))[:120], "plots": [], "from": "python",
                             "steps": [{"text": "Python code, waiting for your approval", "code": code[:8000]}]})
        return self.gate.call(name, arguments, turn_id=turn_id)

    # ---- running ---------------------------------------------------------------------------
    def _new_run(self) -> Path:
        stamp = datetime.now().strftime("%Y%m%d-%H%M%S")  # noqa: DTZ005 - a folder name, local time
        folder, n = self.folder / f"py-{stamp}", 1
        while folder.exists():
            folder, n = self.folder / f"py-{stamp}-{n}", n + 1
        folder.mkdir(parents=True)
        return folder

    def _run(self, args: Args) -> Result:
        code, title = str(args["code"]), str(args["title"])[:120]
        if refusals(code):                                    # checked again: the gate got here another way
            return Result(False, "I won't run that code.", data={"kind": "python"})
        run = self._new_run()
        (run / "jarvis_code.py").write_text(code, encoding="utf-8")
        (run / "jarvis_run.py").write_text(WRAPPER, encoding="utf-8")
        flags: dict[str, Any] = ({"creationflags": 0x00000200 | 0x08000000} if sys.platform == "win32"
                                 else {"start_new_session": True})
        start = time.perf_counter()
        proc = subprocess.Popen([self.python, "-I", "-X", "utf8", "jarvis_run.py"], cwd=str(run),
                                env=safe_env(extra=RUN_ENV),
                                stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                text=True, encoding="utf-8", errors="replace", **flags)
        out: list[str] = []
        err: list[str] = []
        readers = [threading.Thread(target=_keep_first, args=(proc.stdout, out, OUTPUT_CAP), daemon=True),
                   threading.Thread(target=_keep_first, args=(proc.stderr, err, OUTPUT_CAP // 4), daemon=True)]
        for r in readers:
            r.start()
        try:
            proc.wait(timeout=self.timeout_s)
            timed_out = False
        except subprocess.TimeoutExpired:
            _kill(proc)
            proc.wait(timeout=10)
            timed_out = True
        for r in readers:
            r.join(timeout=5)
        seconds = time.perf_counter() - start
        return self._report(run, code, title, "".join(out).strip(), "".join(err).strip(), proc.returncode,
                            timed_out, seconds)

    def _report(self, run: Path, code: str, title: str, out: str, err: str, returncode: int | None,
                timed_out: bool, seconds: float) -> Result:
        figures = sorted(p.name for p in run.glob("figure*.png") if FIGURE_NAME.fullmatch(p.name))
        lines = [line for line in err.splitlines() if line.strip()]
        errors = lines[-6:] if returncode not in (0, None) else []
        warnings = lines[-3:] if returncode == 0 else []           # e.g. matplotlib's "non-interactive" note
        steps = [{"text": f"Python code ({seconds:.1f} s)", "code": code[:8000]}]
        if out:
            steps.append({"text": "Output", "code": out})          # already capped as it was read
        if errors or timed_out:
            steps.append({"text": "Error", "code": "\n".join(errors) if errors and not timed_out
                          else f"Stopped after {self.timeout_s:.0f} seconds."})
        steps += [{"text": f"Figure {name[6]}", "image": f"/figure/{run.name}/{name}"} for name in figures]
        shown = self.show_board({"title": title, "plots": [], "from": "python", "steps": steps})
        report = [f"Python ran: {title} ({seconds:.1f} s).",
                  f"Printed output:\n{out[:6000]}" if out else "It printed nothing.",
                  f"{len(figures)} figure(s) " + ("shown on the board in Jarvis's window (you can't see them)."
                                                  if shown else "made; the window isn't open.")]
        if timed_out:
            report.append(f"It was stopped after {self.timeout_s:.0f} seconds (too slow, or an endless loop).")
        if errors and not timed_out:
            report.append("Errors: " + " | ".join(errors)[:800])
        if warnings:
            report.append("Warnings (it still ran): " + " | ".join(warnings)[:300])
        ok = not timed_out and returncode == 0
        summary = ("Ran it; the output and figures are on the board." if ok
                   else "It didn't run cleanly; the error is on the board.")
        return Result(ok, summary, data={"for_model": "\n".join(report), "kind": "python", "run": run.name,
                                         "figures": figures, "errors": errors, "timed_out": timed_out,
                                         "say": ("matlab_ran" if ok else "matlab_failed", {})})

    def figure(self, run: str, name: str) -> Path | None:
        """A figure for the window (/figure/<run>/<name>): only Jarvis's own runs and PNGs."""
        if not RUN_NAME.fullmatch(run) or not FIGURE_NAME.fullmatch(name):
            return None
        path = self.folder / run / name
        return path if path.is_file() else None


__all__ = ["PythonTools", "refusals"]
