import json
import threading
import time
from pathlib import Path

import pytest

from jarvis.runtime.context import TurnOutcome, TurnStage
from jarvis.telemetry import Telemetry, percentile, summarize


def test_span_and_turn_write_jsonl(tmp_path):
    tel = Telemetry(tmp_path / "t.jsonl")
    with tel.span("stt", model="small") as extra:
        time.sleep(0.01)
        extra["chars"] = 12
    turn = tel.turn(source="voice")
    with turn.bind():
        turn.bind_input(source="voice", chars=12, generation=3, language="en")
        turn.mark("first_token")
        tel.log("route", route="quick")
        turn.finish(kind="chat")
    lines = [json.loads(l) for l in (tmp_path / "t.jsonl").read_text().splitlines()]
    assert lines[0]["event"] == "stt" and lines[0]["ms"] >= 10 and lines[0]["chars"] == 12
    assert next(line for line in lines if line["event"] == "route")["turn"] == turn.id
    trace = next(line for line in lines if line["event"] == "turn_trace")
    assert trace["outcome"] == "completed" and trace["input_chars"] == 12
    assert trace["steps"][0]["stage"] == "received"
    terminal = next(line for line in lines if line["event"] == "turn")
    assert "first_token" in terminal["marks"] and terminal["turn"] == turn.id


def test_finish_is_idempotent_and_outcomes_are_explicit(tmp_path):
    tel = Telemetry(tmp_path / "t.jsonl")
    turn = tel.turn(source="keyboard")
    first = turn.cancel("before_start")
    second = turn.finish(kind="chat")
    lines = [json.loads(line) for line in (tmp_path / "t.jsonl").read_text().splitlines()]
    assert first is second and first.outcome is TurnOutcome.CANCELLED
    assert sum(line["event"] == "turn_trace" for line in lines) == 1
    assert sum(line["event"] == "turn" for line in lines) == 1


def test_deferred_terminal_includes_postprocessing_and_can_be_replaced(tmp_path):
    tel = Telemetry(tmp_path / "t.jsonl")
    turn = tel.turn(source="keyboard")
    turn.defer_terminal()
    turn.finish(kind="chat")
    turn.step(TurnStage.ARCHIVE, saved=True, store="conversation_archive")
    before = [json.loads(line) for line in (tmp_path / "t.jsonl").read_text().splitlines()]
    assert not any(line["event"] in {"turn", "turn_trace"} for line in before)
    turn.finalize()
    lines = [json.loads(line) for line in (tmp_path / "t.jsonl").read_text().splitlines()]
    trace = next(line for line in lines if line["event"] == "turn_trace")
    assert trace["steps"][-1]["stage"] == "archive" and trace["steps"][-1]["saved"] is True
    assert sum(line["event"] == "turn_trace" for line in lines) == 1

    failed = tel.turn(source="keyboard")
    failed.defer_terminal()
    failed.finish(kind="chat")
    failed.fail("postprocess", ValueError("private message must not be logged"))
    failed.finalize()
    assert failed.result.outcome is TurnOutcome.FAILED
    assert "private message" not in json.dumps(failed.trace)


def test_interleaved_bound_events_keep_their_turn_ids(tmp_path):
    tel = Telemetry(tmp_path / "t.jsonl")
    one, two = tel.turn(source="keyboard"), tel.turn(source="voice")
    with one.bind():
        tel.log("route", route="quick")
    with two.bind():
        tel.log("route", route="teach")
    one.finish(kind="chat")
    two.finish(kind="chat")
    routes = [line for line in map(json.loads, (tmp_path / "t.jsonl").read_text().splitlines())
              if line["event"] == "route"]
    assert [(line["turn"], line["route"]) for line in routes] == [(one.id, "quick"), (two.id, "teach")]


def test_marks_are_safe_from_worker_threads(tmp_path):
    turn = Telemetry(tmp_path / "t.jsonl").turn(source="voice")
    workers = [threading.Thread(target=turn.mark, args=(f"mark_{i}",)) for i in range(20)]
    for worker in workers:
        worker.start()
    for worker in workers:
        worker.join()
    turn.finish(kind="chat")
    assert len(turn.marks) == 20


def test_disabled_telemetry_still_produces_an_in_memory_trace():
    turn = Telemetry.disabled().turn(source="keyboard")
    turn.bind_input(source="keyboard", chars=9, language="en")
    turn.step(TurnStage.ROUTED, route="quick", reason_code="short")
    result = turn.finish(kind="chat", route="quick")
    assert result.outcome is TurnOutcome.COMPLETED
    assert turn.trace is not None and turn.trace["steps"][-1]["stage"] == "routed"
    assert "text" not in json.dumps(turn.trace)


def test_live_snapshot_is_strict_and_available_without_disk_logging():
    secret = "PRIVATE_TRANSCRIPT_PATH_EXCEPTION_92af"
    tel = Telemetry.disabled()
    turn = tel.turn(source=secret, kind=secret)

    initial = tel.turn_snapshot()
    assert initial is not None
    assert set(initial) == {"id", "state", "kind", "elapsed_ms", "stages"}
    assert initial["id"] == turn.id and initial["state"] == "active"
    assert initial["kind"] == "request" and initial["stages"] == []

    turn.step(TurnStage.MODEL, status=secret, transcript=secret, path=f"C:/{secret}",
              exception=f"ValueError: {secret}")
    active = tel.turn_snapshot()
    assert active is not None and active["state"] == "active"
    assert active["stages"] == [{
        "stage": "model", "status": "completed", "elapsed_ms": active["stages"][0]["elapsed_ms"],
    }]
    assert set(active["stages"][0]) == {"stage", "status", "elapsed_ms"}
    assert secret not in json.dumps(active)

    turn.finish(kind=secret, prompt=secret, error_type=secret)
    final = tel.turn_snapshot()
    assert final is not None and final["state"] == "completed" and final["kind"] == "request"
    assert secret not in json.dumps(final)


@pytest.mark.parametrize(("finish", "expected"), [
    (lambda turn: turn.finish(kind="chat"), "completed"),
    (lambda turn: turn.cancel("private cancellation stage"), "cancelled"),
    (lambda turn: turn.fail("private failure stage", ValueError("private exception")), "failed"),
])
def test_live_snapshot_uses_only_fixed_terminal_states(finish, expected):
    tel = Telemetry.disabled()
    turn = tel.turn(source="keyboard")
    turn.step(TurnStage.RECEIVED)
    finish(turn)

    snapshot = tel.turn_snapshot()
    assert snapshot is not None
    assert snapshot["state"] == expected
    assert snapshot["kind"] in {"chat", "cancelled", "failed"}
    assert "private" not in json.dumps(snapshot)


def test_interleaved_live_turns_never_cross_link_and_active_wins_over_latest_result():
    tel = Telemetry.disabled()
    first = tel.turn(source="keyboard")
    second = tel.turn(source="voice")
    assert tel.turn_snapshot()["id"] == second.id

    first.step(TurnStage.ROUTED, route="quick")
    assert tel.turn_snapshot()["id"] == first.id
    second.step(TurnStage.TRANSCRIBED, transcript="must stay private")
    assert tel.turn_snapshot()["id"] == second.id

    second.finish(kind="chat")
    # The older request is still active, so it remains the truthful current request.
    snapshot = tel.turn_snapshot()
    assert snapshot["id"] == first.id and snapshot["state"] == "active"
    assert [stage["stage"] for stage in snapshot["stages"]] == ["routed"]

    first.cancel("cancelled later")
    latest = tel.turn_snapshot()
    assert latest["id"] == first.id and latest["state"] == "cancelled"
    assert [stage["stage"] for stage in latest["stages"]] == ["routed"]


def test_live_snapshot_bounds_repeated_stages():
    tel = Telemetry.disabled()
    turn = tel.turn(source="keyboard")
    for index in range(24):
        turn.step(TurnStage.TOOL, status="completed", private_index=index)

    snapshot = tel.turn_snapshot()
    assert snapshot is not None and len(snapshot["stages"]) == 16
    assert all(set(stage) == {"stage", "status", "elapsed_ms"} for stage in snapshot["stages"])


def test_deferred_turn_stays_active_through_postprocessing_until_finalize():
    tel = Telemetry.disabled()
    turn = tel.turn(source="keyboard")
    turn.defer_terminal()
    turn.finish(kind="chat")
    assert tel.turn_snapshot()["state"] == "active"
    turn.step(TurnStage.ARCHIVE, status="completed", private_store="do not expose")
    active = tel.turn_snapshot()
    assert active["state"] == "active" and active["kind"] == "chat"
    assert active["stages"][-1]["stage"] == "archive"
    assert "private_store" not in json.dumps(active)
    turn.finalize()
    assert tel.turn_snapshot()["state"] == "completed"


def test_live_snapshot_elapsed_time_is_finite_non_negative_and_final_value_is_frozen(monkeypatch):
    clock = iter([10.0, 10.025, 10.040, 99.0])
    monkeypatch.setattr("jarvis.telemetry.time.perf_counter", lambda: next(clock))
    tel = Telemetry.disabled()
    turn = tel.turn(source="keyboard")
    active = tel.turn_snapshot()
    assert active["elapsed_ms"] == 25.0
    turn.finish(kind="chat")
    final = tel.turn_snapshot()
    assert final["elapsed_ms"] == 40.0
    assert tel.turn_snapshot()["elapsed_ms"] == 40.0


def test_span_records_errors(tmp_path):
    tel = Telemetry(tmp_path / "t.jsonl")
    with pytest.raises(ValueError):
        with tel.span("tool"):
            raise ValueError("boom")
    rec = json.loads((tmp_path / "t.jsonl").read_text())
    assert rec["ok"] is False and "boom" in rec["error"]


def test_percentile_nearest_rank():
    data = list(range(1, 101))            # 1..100
    assert percentile(data, 50) == 50
    assert percentile(data, 95) == 95
    assert percentile([7], 95) == 7


def test_summarize(tmp_path):
    tel = Telemetry(tmp_path / "t.jsonl")
    for ms in (100, 200, 300):
        tel.log("stt", ms=ms)
    stats = summarize(tmp_path / "t.jsonl")
    assert stats["stt"]["n"] == 3 and stats["stt"]["p50"] == 200


def test_disabled_telemetry_writes_nothing(tmp_path):
    tel = Telemetry.disabled()
    tel.log("anything", ms=1)
    with tel.span("x"):
        pass
    assert list(tmp_path.iterdir()) == []


def test_mkdir_failure_disables_disk_logging_but_keeps_live_trace(monkeypatch, tmp_path):
    secret = "PRIVATE_TELEMETRY_PATH_6f1e"

    def fail_mkdir(_path, *args, **kwargs):
        raise PermissionError(secret)

    monkeypatch.setattr(Path, "mkdir", fail_mkdir)
    tel = Telemetry(tmp_path / secret / "turns.jsonl")

    assert tel.path is None
    assert tel.write_error == "PermissionError"
    assert secret not in tel.write_error

    turn = tel.turn(source="keyboard")
    turn.step(TurnStage.RECEIVED)
    turn.finish(kind="chat")
    snapshot = tel.turn_snapshot()
    assert snapshot is not None and snapshot["state"] == "completed"


@pytest.mark.parametrize("failure_point", ["open", "write"])
def test_log_io_failure_is_swallowed_once_and_disables_later_writes(
        monkeypatch, tmp_path, failure_point):
    secret = "PRIVATE_TELEMETRY_WRITE_9a2c"
    calls = 0

    class BrokenFile:
        def __enter__(self):
            return self

        def __exit__(self, exc_type, exc, traceback):
            return False

        def write(self, _line):
            raise OSError(secret)

    def broken_open(*args, **kwargs):
        nonlocal calls
        calls += 1
        if failure_point == "open":
            raise PermissionError(secret)
        return BrokenFile()

    tel = Telemetry(tmp_path / "turns.jsonl")
    monkeypatch.setattr("builtins.open", broken_open)
    tel.log("first")
    tel.log("second")

    assert calls == 1
    assert tel.path is None
    assert tel.write_error == ("PermissionError" if failure_point == "open" else "OSError")
    assert secret not in tel.write_error

    turn = tel.turn(source="keyboard")
    turn.step(TurnStage.ROUTED)
    turn.finish(kind="chat")
    assert tel.turn_snapshot()["state"] == "completed"


def test_span_preserves_application_exception_when_telemetry_write_fails(monkeypatch, tmp_path):
    tel = Telemetry(tmp_path / "turns.jsonl")

    def broken_open(*args, **kwargs):
        raise OSError("PRIVATE_DISK_FAILURE")

    monkeypatch.setattr("builtins.open", broken_open)
    with pytest.raises(ValueError, match="original application failure"):
        with tel.span("tool"):
            raise ValueError("original application failure")

    assert tel.write_error == "OSError"
    assert tel.path is None


def test_session_summary_counts_this_run_with_numbers_only(tmp_path):
    # The window's System panel (6 Dec): requests, time to the first word, GPU joules; never text.
    counter = iter(range(0, 10_000_000, 20_000))                     # the card's energy counter, in mJ

    class Meter:
        def read_mj(self):
            return next(counter)

        def joules(self, start, end):
            return (end - start) / 1000

        def plausible(self, joules, seconds):
            return True

    tel = Telemetry(tmp_path / "t.jsonl")
    assert tel.session_summary() == {"requests": 0, "answered": 0, "cancelled": 0, "failed": 0,
                                     "first_ms_last": None, "first_ms_median": None, "gpu": False,
                                     "gpu_j_last": None, "gpu_j_total": None}
    tel.energy = Meter()
    for first in (1200.0, 800.0, 3000.0):
        turn = tel.turn(source="keyboard")
        turn.marks["first_token"] = first                            # as Turn.mark would have set it
        turn.finish(kind="chat", provider="groq")
    tel.turn(source="voice").cancel("speech")
    tel.turn(source="voice").fail("stt", "no audio")
    summary = tel.session_summary()
    assert summary["requests"] == 5 and summary["answered"] == 3
    assert summary["cancelled"] == 1 and summary["failed"] == 1
    assert summary["first_ms_last"] == 3000 and summary["first_ms_median"] == 1200
    assert summary["gpu"] is True and summary["gpu_j_last"] == 20.0 and summary["gpu_j_total"] == 100.0
    assert all(value is None or isinstance(value, (bool, int, float)) for value in summary.values())


def test_session_summary_falls_back_to_the_whole_turn_without_marks():
    tel = Telemetry.disabled()
    turn = tel.turn(source="keyboard")
    turn.finish(kind="built_in")
    summary = tel.session_summary()
    assert summary["answered"] == 1 and summary["first_ms_last"] is not None and summary["gpu"] is False
