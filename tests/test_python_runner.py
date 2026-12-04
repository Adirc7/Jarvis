"""The Python runner: code is checked before anyone is asked, runs only after a click, in its own
folder, with no API keys, a time limit and capped output (tools/python_runner.py). Runs are real."""

import json
from types import SimpleNamespace as NS

import pytest

import jarvis.tools.python_runner as runner
from jarvis.agent.llm import FallbackLLM, Provider
from jarvis.app import App
from jarvis.telemetry import Telemetry
from jarvis.tools.gate import ActionLog
from jarvis.tools.python_runner import PythonTools, refusals


class Click:
    def __init__(self, answer=True):
        self.answer, self.seen, self.last_how = answer, [], None

    def __call__(self, tool, args, words):
        self.seen.append(words)
        self.last_how = "click" if self.answer else None
        return self.answer


@pytest.fixture
def py(tmp_path):
    def build(click=True, timeout_s=60.0):
        boards = []
        box = Click(click)
        tools = PythonTools(tmp_path / "Jarvis", ActionLog(tmp_path / "logs"), box, timeout_s=timeout_s,
                            show_board=lambda board: boards.append(board) or True)
        return tools, box, boards
    return build


def run(tools, code, title="test"):
    return tools.call("run_python", json.dumps({"title": title, "code": code}))


# ---- read before running ------------------------------------------------------------------------
@pytest.mark.parametrize("code", [
    "import math\nprint(math.sqrt(2))",
    "import numpy as np\nfrom scipy import integrate\nprint(integrate.quad(np.sin, 0, np.pi))",
    "import sympy as sp\nx = sp.symbols('x')\nprint(sp.integrate(x**2, x))",
    "import matplotlib.pyplot as plt\nplt.plot([1, 2], [3, 4])\nplt.title('t')\nplt.show()",
    "if __name__ == '__main__':\n    print(type(3))",
    "from collections import Counter\nprint(Counter('hello').most_common(1))",
])
def test_ordinary_code_passes_the_check(code):
    assert refusals(code) == []


@pytest.mark.parametrize(("code", "why"), [
    ("import os\nos.remove('x')", "import os"),
    ("import subprocess", "import subprocess"),
    ("import socket", "import socket"),
    ("from pathlib import Path", "from pathlib import"),
    ("print(open('C:/Windows/win.ini').read())", "open"),
    ("__import__('os').system('dir')", "__import__"),
    ("eval('1+1')", "eval"),
    ("import numpy as np\nnp.save('x.npy', [1])", ".save"),
    ("import matplotlib.pyplot as plt\nplt.savefig('C:/x.png')", ".savefig"),
    ("from scipy import io", "scipy.io"),
    ("import scipy.io", "import scipy.io"),
    ("print(().__class__.__bases__[0].__subclasses__())", ".__class__"),
    ("x = getattr(print, 'x')", "getattr"),
    ("from math import *", "math.*"),
    ("from . import secret", "from . import"),
    ("import sympy\nsympy.sympify('x')", ".sympify"),
    ("print(1", "isn't valid Python"),
])
def test_code_that_reaches_outside_is_refused(code, why):
    found = refusals(code)
    assert found and any(why in f for f in found), found


def test_refused_code_is_never_asked_about_and_the_model_hears_why(py, tmp_path):
    tools, box, boards = py()
    out = run(tools, "import os\nprint(os.listdir('C:/'))")
    assert out.status == "refused" and box.seen == [] and boards == []
    assert "import os" in out.result.data["for_model"] and not (tmp_path / "Jarvis" / "python-runs").exists()


# ---- running --------------------------------------------------------------------------------------
def test_a_calculation_runs_after_a_click(py):
    tools, box, boards = py()
    out = run(tools, "import math\nprint('answer', 6 * 7, round(math.pi, 3))", "multiply")
    assert box.seen == ["Run 2 lines of Python: multiply. The code is on the board in Jarvis's window."]
    assert out.acted and out.text == "Ran it; the output and figures are on the board."
    assert "answer 42 3.142" in out.result.data["for_model"]
    assert boards[0]["steps"][0]["text"] == "Python code, waiting for your approval"
    assert {"text": "Output", "code": "answer 42 3.142"} in boards[-1]["steps"]


def test_no_click_no_run(py, tmp_path):
    tools, box, _ = py(click=False)
    out = run(tools, "print('hi')")
    assert out.status == "cancelled" and len(box.seen) == 1
    assert not (tmp_path / "Jarvis" / "python-runs").exists()


def test_a_plot_makes_a_figure_on_the_board(py):
    tools, _, boards = py()
    out = run(tools, "import numpy as np\nimport matplotlib.pyplot as plt\nx = np.linspace(0, 6, 50)\n"
                     "plt.plot(x, np.sin(x))\nplt.title('sine')\nplt.show()", "a sine wave")
    data = out.result.data
    assert out.acted and data["figures"] == ["figure1.png"], data
    assert "Warnings" not in data["for_model"]                       # plt.show()'s "non-interactive" note
    image = boards[-1]["steps"][-1]
    assert image == {"text": "Figure 1", "image": f"/figure/{data['run']}/figure1.png"}
    path = tools.figure(data["run"], "figure1.png")
    assert path is not None and path.stat().st_size > 1000
    assert tools.figure("../matlab", "figure1.png") is None and tools.figure(data["run"], "x.py") is None


def test_an_error_is_shown_and_explained(py):
    tools, _, _ = py()
    out = run(tools, "x = 1 / 0")
    assert out.status == "failed" and any("ZeroDivisionError" in e for e in out.result.data["errors"])
    assert "Errors:" in out.result.data["for_model"]


def test_an_endless_loop_is_stopped(py):
    tools, _, _ = py(timeout_s=3)
    out = run(tools, "while True:\n    pass")
    assert out.status == "failed" and out.result.data["timed_out"]
    assert "stopped after 3 seconds" in out.result.data["for_model"]


def test_a_flood_of_output_is_capped(py):
    tools, _, boards = py()
    out = run(tools, "for i in range(20000):\n    print('line', i)")
    shown = next(s["code"] for s in boards[-1]["steps"] if s["text"] == "Output")
    assert out.acted and len(shown) <= runner.OUTPUT_CAP + 40 and shown.endswith("[... more output not kept]")


def test_numpy_gets_one_thread(py, monkeypatch):
    monkeypatch.setattr(runner, "refusals", lambda code: [])        # let this one test look at os.environ
    tools, _, _ = py()
    out = run(tools, "import os\nprint(os.environ.get('OPENBLAS_NUM_THREADS'), os.environ.get('OMP_NUM_THREADS'))")
    assert "Printed output:\n1 1" in out.result.data["for_model"]


def test_the_code_sees_no_api_keys(py, monkeypatch):
    monkeypatch.setenv("GROQ_API_KEY", "gsk_secret")
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "123:abc")
    monkeypatch.setattr(runner, "refusals", lambda code: [])        # let this one test look at os.environ
    tools, _, _ = py()
    out = run(tools, "import os\nprint(sorted(k for k in os.environ if 'KEY' in k or 'TOKEN' in k))")
    assert "Printed output:\n[]" in out.result.data["for_model"]


# ---- in the app ---------------------------------------------------------------------------------------
class Stream:
    def __init__(self, chunks):
        self.chunks = chunks

    def __aiter__(self):
        return self._gen()

    async def _gen(self):
        for c in self.chunks:
            yield c


class Model:
    def __init__(self, steps):
        self.steps, self.requests = list(steps), []
        self.chat = NS(completions=NS(create=self.create))

    async def create(self, model, messages, stream=False, **kwargs):
        self.requests.append((messages, kwargs))
        step = self.steps.pop(0) if self.steps else "ok"
        if isinstance(step, tuple):
            return Stream([NS(choices=[NS(delta=NS(content=None, tool_calls=[NS(index=0, function=NS(
                name=step[0], arguments=step[1]))]))])])
        return Stream([NS(choices=[NS(delta=NS(content=step, tool_calls=None))])])


async def test_the_model_runs_python_and_explains_what_came_out(py, settings):
    tools, box, _ = py()
    code = json.dumps({"title": "sum of squares", "code": "print(sum(i * i for i in range(1, 11)))"})
    model = Model([("run_python", code), "The sum of the first ten squares is 385."])
    app = App(settings, Telemetry.disabled(), llm=FallbackLLM([Provider("f", "m", model)]),
              out=lambda *a, **k: None, python=tools)
    reply = await app.handle_text("use python to add up the squares from 1 to 10")
    assert reply == "The sum of the first ten squares is 385." and len(box.seen) == 1
    first, kwargs = model.requests[0]
    assert "run_python" in {s["function"]["name"] for s in kwargs["tools"]}
    framed = [m for m in model.requests[1][0] if m["role"] == "user" and "jarvis_untrusted_data" in m["content"]]
    assert "385" in framed[0]["content"]


def test_python_is_off_by_default(settings):
    app = App(settings, Telemetry.disabled(), llm=FallbackLLM([Provider("f", "m", Model([]))]),
              out=lambda *a, **k: None)
    assert app.python is None and app._figure("py-20261204-101010", "figure1.png") is None
