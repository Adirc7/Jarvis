"""Joules per request from the card's energy counter (gpu.py, telemetry.py), with a fake NVML."""

import json

import pytest

from jarvis.gpu import NVML_ERROR_NOT_SUPPORTED, GpuEnergy, Nvml, NvmlError, open_gpu_energy
from jarvis.telemetry import Telemetry, _main, energy_summary, format_energy, format_turns, turn_rows


class FakeNvml:
    """Hands out the readings it is given, one per energy_mj call (the last one repeats)."""

    def __init__(self, readings=(1000,), *, init_error=None, handle_error=None, read_error=None):
        self.readings = list(readings)
        self.init_error, self.handle_error, self.read_error = init_error, handle_error, read_error
        self.calls = []

    def init(self):
        self.calls.append("init")
        if self.init_error:
            raise self.init_error

    def handle(self, index):
        self.calls.append(f"handle {index}")
        if self.handle_error:
            raise self.handle_error
        return f"card{index}"

    def energy_mj(self, handle):
        self.calls.append("read")
        if self.read_error:
            raise self.read_error
        return self.readings.pop(0) if len(self.readings) > 1 else self.readings[0]

    def shutdown(self):
        self.calls.append("shutdown")


# ---- the counter -------------------------------------------------------------------------------
def test_a_card_with_a_counter_gives_joules():
    nvml = FakeNvml([5_000, 12_000, 54_500])          # the test read at open, then start and end
    energy, why = open_gpu_energy(nvml=nvml)
    assert why == "" and energy is not None
    start, end = energy.read_mj(), energy.read_mj()
    assert GpuEnergy.joules(start, end) == 42.5
    energy.close()
    energy.close()
    assert nvml.calls.count("shutdown") == 1 and energy.read_mj() is None


def test_a_counter_that_went_back_gives_nothing():
    assert GpuEnergy.joules(9_000_000, 1_200) is None           # the driver reloaded in between
    assert GpuEnergy.joules(None, 5_000) is None and GpuEnergy.joules(5_000, None) is None
    assert GpuEnergy.joules(5_000, 5_000) == 0.0


def test_a_failed_read_is_none_not_an_error():
    nvml = FakeNvml([1000])
    energy, _ = open_gpu_energy(nvml=nvml)
    nvml.read_error = NvmlError("nvmlDeviceGetTotalEnergyConsumption", 15)
    assert energy.read_mj() is None


@pytest.mark.parametrize(("nvml", "why"), [
    (FakeNvml(init_error=NvmlError("nvmlInit_v2", 9)), "NVML didn't start"),
    (FakeNvml(handle_error=NvmlError("nvmlDeviceGetHandleByIndex_v2", 2)), "couldn't read card 0"),
    (FakeNvml(read_error=NvmlError("nvmlDeviceGetTotalEnergyConsumption", NVML_ERROR_NOT_SUPPORTED)),
     "no energy counter"),
])
def test_no_counter_means_none_and_says_why(nvml, why):
    energy, reason = open_gpu_energy(nvml=nvml)
    assert energy is None and why in reason
    if "init" in nvml.calls and not nvml.init_error:
        assert nvml.calls[-1] == "shutdown"                   # NVML isn't left open


def test_no_driver_at_all(tmp_path, monkeypatch):
    import jarvis.gpu as gpu

    missing = str(tmp_path / "nvml.dll")
    with pytest.raises(OSError):
        Nvml([missing])
    monkeypatch.setattr(gpu, "Nvml", lambda: Nvml([missing]))
    assert open_gpu_energy() == (None, "no NVIDIA driver")


# ---- in the turn log ---------------------------------------------------------------------------
def lines(path):
    return [json.loads(l) for l in path.read_text(encoding="utf-8").splitlines()]


def test_each_turn_logs_its_joules(tmp_path):
    tel = Telemetry(tmp_path / "t.jsonl")
    tel.energy, _ = open_gpu_energy(nvml=FakeNvml([0, 100_000, 103_250]))
    tel.turn(source="text").finish(kind="chat")
    turn = next(l for l in lines(tmp_path / "t.jsonl") if l["event"] == "turn")
    trace = next(l for l in lines(tmp_path / "t.jsonl") if l["event"] == "turn_trace")
    assert turn["gpu_j"] == 3.25 and trace["gpu_j"] == 3.25


def test_more_than_the_card_can_draw_is_dropped_not_counted(tmp_path):
    tel = Telemetry(tmp_path / "t.jsonl")
    tel.energy, _ = open_gpu_energy(nvml=FakeNvml([0, 100_000, 159_000]))   # 59 J in a blink: a wake-up
    tel.turn(source="text").finish(kind="chat")
    turn = next(l for l in lines(tmp_path / "t.jsonl") if l["event"] == "turn")
    assert "gpu_j" not in turn and turn["gpu_j_dropped"] == 59.0
    meter = GpuEnergy(FakeNvml(), "card0", max_watts=150)
    assert meter.plausible(450.0, 4.0) and not meter.plausible(700.0, 4.0)
    assert meter.plausible(14.0, 0.01) and not meter.plausible(16.0, 0.01)   # counts as 0.1 s
    assert GpuEnergy(FakeNvml(), "card0", max_watts=None).plausible(1e9, 0.01)


def test_without_a_counter_the_turn_has_no_gpu_field(tmp_path):
    tel = Telemetry(tmp_path / "t.jsonl")
    tel.turn(source="text").finish(kind="chat")
    reset = Telemetry(tmp_path / "r.jsonl")
    reset.energy, _ = open_gpu_energy(nvml=FakeNvml([0, 900_000, 4_000]))   # reset during the turn
    reset.turn(source="text").finish(kind="chat")
    for path in (tmp_path / "t.jsonl", tmp_path / "r.jsonl"):
        assert all("gpu_j" not in l for l in lines(path))


def test_a_meter_closed_mid_turn_does_not_break_the_turn(tmp_path):
    tel = Telemetry(tmp_path / "t.jsonl")
    tel.energy, _ = open_gpu_energy(nvml=FakeNvml([0, 100]))
    turn = tel.turn(source="text")
    tel.energy.close()
    tel.energy = None
    assert turn.finish(kind="chat").kind == "chat"
    assert "gpu_j" not in next(l for l in lines(tmp_path / "t.jsonl") if l["event"] == "turn")


# ---- the summary ---------------------------------------------------------------------------------
def write_session(path, joules):
    events = []
    for provider, j in joules:
        events.append({"event": "llm_first_token", "ms": 300.0, "provider": provider})
        turn = {"event": "turn", "source": "text", "kind": "chat", "marks": {"first_audio": 700.0}}
        if isinstance(j, tuple):
            turn["gpu_j_dropped"] = j[0]
        elif j is not None:
            turn["gpu_j"] = j
        events.append(turn)
    path.write_text("".join(json.dumps(e) + "\n" for e in events), encoding="utf-8")


def test_the_summary_gives_joules_per_request_and_per_provider(tmp_path, capsys):
    path = tmp_path / "session-20261204-120000.jsonl"
    write_session(path, [("ollama", 80.0), ("ollama", 120.0), ("groq", 4.0), ("groq", None), ("groq", (900.0,))])
    summary = energy_summary(turn_rows(path))
    assert summary["all requests"]["n"] == 3 and summary["all requests"]["p50"] == 80.0
    assert summary["ollama"]["mean"] == 100.0 and summary["groq"]["p95"] == 4.0
    assert _main([], log_dir=tmp_path) == 0
    out = capsys.readouterr().out
    assert "p50 J" in out and "ollama" in out and "GPU J" in out and "120.0" in out
    assert "1 left out" in out and "900" not in out


def test_an_old_log_has_no_energy_section(tmp_path):
    path = tmp_path / "session-20261021-041323.jsonl"
    write_session(path, [("groq", None)])
    rows = turn_rows(path)
    assert energy_summary(rows) == {} and format_energy({}) == []
    table = format_turns(rows)
    assert table[-2].rstrip().endswith("GPU J") and table[-1].rstrip().endswith("-")
