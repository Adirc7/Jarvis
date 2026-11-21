import json
import threading
import time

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
