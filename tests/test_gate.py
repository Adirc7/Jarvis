"""The safety gate with made-up tools: nothing here touches the real PC (tools/gate.py, tools/registry.py)."""

import json
import os
import threading

import pytest

from jarvis.tools.confirm import Asker
from jarvis.tools.gate import ActionLog, Gate, schema_problems
from jarvis.tools.registry import Registry, Result, Tier, Tool

NOTE_SCHEMA = {"type": "object", "properties": {"path": {"type": "string", "maxLength": 300},
                                                 "text": {"type": "string", "maxLength": 2000}},
               "required": ["path", "text"]}


class Fake:
    """Made-up tools that only remember what they were asked to do."""

    def __init__(self):
        self.ran = []
        self.verify_says = True

    def tool(self, name, tier, schema=None, verify=True, undo=False, paths=(), boom=False, describe=None):
        def run(args):
            if boom:
                raise OSError("disk on fire")
            self.ran.append((name, dict(args)))
            return Result(True, f"{name} done", undo_data=args.get("path"))

        return Tool(name, f"fake {name}", schema or {"type": "object", "properties": {}}, tier, run,
                    verify=(lambda a, r: self.verify_says) if verify else None,
                    undo=(lambda a, r: Result(True, f"undid {name}")) if undo else None,
                    path_params=paths, describe=describe)


@pytest.fixture
def world(tmp_path):
    allowed = tmp_path / "allowed"
    allowed.mkdir()
    fake = Fake()
    asked = []
    answer = {"click": True, "how": "click"}

    def confirm(tool, args, words):
        asked.append(words)
        confirm.last_how = answer["how"]
        return answer["click"]
    confirm.last_how = None

    registry = Registry([
        fake.tool("open_app", Tier.JUST_DO, {"type": "object", "properties": {
            "name": {"type": "string", "enum": ["chrome", "vscode"]}}, "required": ["name"]}),
        fake.tool("set_volume", Tier.JUST_DO, {"type": "object", "properties": {
            "percent": {"type": "integer", "minimum": 0, "maximum": 100}}, "required": ["percent"]}, verify=False),
        fake.tool("create_note", Tier.DO_AND_LOG, NOTE_SCHEMA, undo=True, paths=("path",)),
        fake.tool("delete_file", Tier.ASK_FIRST, {"type": "object", "properties": {"path": {"type": "string"}},
                                                  "required": ["path"]}, paths=("path",),
                  describe=lambda a: f"Move {os.path.basename(a['path'])} to Jarvis's recycle folder"),
        fake.tool("raw_shell", Tier.NEVER, {"type": "object", "properties": {"cmd": {"type": "string"}}}),
        fake.tool("broken", Tier.JUST_DO, boom=True),
    ])
    logs = tmp_path / "logs"
    gate = Gate(registry, [allowed], ActionLog(logs), confirm=confirm)
    return gate, fake, asked, answer, allowed, logs, tmp_path


def log_lines(logs):
    return [json.loads(line) for f in sorted(logs.glob("actions-*.jsonl")) for line in f.read_text().splitlines()]


# ---- refusals --------------------------------------------------------------------
def test_only_registered_tools_run(world):
    gate, fake, *_ , logs, _ = world
    out = gate.call("format_disk", "{}")
    assert out.status == "refused" and fake.ran == [] and log_lines(logs)[-1]["decision"] == "refused"


def test_never_tools_are_not_offered_and_never_run(world):
    gate, fake, *_ = world
    assert "raw_shell" not in [s["function"]["name"] for s in gate.registry.specs()]
    assert gate.call("raw_shell", '{"cmd": "del /s C:\\\\"}').status == "refused" and fake.ran == []


@pytest.mark.parametrize("arguments, why", [
    ("not json", "valid JSON"),
    ("[1, 2]", "should be object"),
    ("{}", "missing 'name'"),
    ('{"name": "regedit"}', "one of"),
    ('{"name": "chrome", "admin": true}', "unknown 'admin'"),
])
def test_bad_arguments_are_refused(world, arguments, why):
    gate, fake, *_ = world
    out = gate.call("open_app", arguments)
    assert out.status == "refused" and fake.ran == [] and any(why in r for r in out.reasons)


def test_numbers_are_checked(world):
    gate, fake, *_ = world
    assert gate.call("set_volume", '{"percent": 400}').status == "refused"
    assert gate.call("set_volume", '{"percent": true}').status == "refused"     # True is not a number here
    assert gate.call("set_volume", '{"percent": 40}').acted and fake.ran == [("set_volume", {"percent": 40})]


@pytest.mark.parametrize("path", [
    "../outside.txt", "notes/../../outside.txt", "/etc/passwd",
    pytest.param("C:/Windows/System32/x.txt", marks=pytest.mark.skipif(os.name != "nt", reason="a Windows path")),
])
def test_paths_outside_the_allowed_folders_are_refused(world, path):
    gate, fake, *_ = world
    out = gate.call("create_note", {"path": path, "text": "hi"})
    assert out.status == "refused" and fake.ran == [] and "outside" in out.reasons[0]


def test_a_link_pointing_outside_is_refused(world):
    gate, _, _, _, allowed, _, tmp = world
    (tmp / "secret").mkdir()
    try:
        (allowed / "sneaky").symlink_to(tmp / "secret", target_is_directory=True)
    except OSError:
        pytest.skip("this system can't make links")
    assert gate.call("create_note", {"path": str(allowed / "sneaky" / "x.txt"), "text": "hi"}).status == "refused"


def test_a_relative_path_lands_in_the_first_allowed_folder(world):
    gate, fake, _, _, allowed, _, _ = world
    assert gate.call("create_note", {"path": "notes/today.txt", "text": "hi"}).acted
    assert fake.ran[-1][1]["path"] == str((allowed / "notes" / "today.txt").resolve())


# ---- tiers and confirming ------------------------------------------------------------
def test_just_do_it_runs_without_asking(world):
    gate, _, asked, *_ = world
    out = gate.call("open_app", '{"name": "chrome"}')
    assert out.status == "done" and out.text == "open_app done" and asked == []


def test_do_and_log_asks_when_the_turn_holds_outside_text(world):
    gate, fake, asked, answer, allowed, *_ = world
    note = {"path": str(allowed / "a.txt"), "text": "hi"}
    assert gate.call("create_note", note).acted and asked == []
    answer["click"] = False
    assert gate.call("create_note", note, untrusted=True).status == "cancelled"
    assert len(asked) == 1 and len(fake.ran) == 1


def test_from_the_phone_only_just_do_it_runs_and_the_box_never_opens(world):
    """ROADMAP Phase 1.6: nobody is at the laptop to click, so the box isn't shown, even if a click would come."""
    from jarvis.tools.gate import AT_THE_LAPTOP, REMOTE_TURN
    gate, fake, asked, answer, allowed, *_ = world
    answer["click"] = True
    note = {"path": str(allowed / "a.txt"), "text": "hi"}
    out = gate.call("create_note", note, remote=True)
    assert out.status == "cancelled" and out.reasons == ["remote"] and out.text == AT_THE_LAPTOP
    assert gate.call("delete_file", {"path": str(allowed / "old.txt")}, remote=True).status == "cancelled"
    assert gate.call("open_app", '{"name": "chrome"}', remote=True).status == "done"
    marked = REMOTE_TURN.set(True)                      # a Telegram turn: the caller needn't say remote=True
    try:
        assert gate.call("create_note", note).reasons == ["remote"]
    finally:
        REMOTE_TURN.reset(marked)
    assert asked == [] and [name for name, _ in fake.ran] == ["open_app"]


def test_ask_first_runs_only_after_a_trusted_click(world):
    gate, fake, asked, answer, allowed, *_ = world
    target = {"path": str(allowed / "old.txt")}
    answer["click"] = False
    assert gate.call("delete_file", target).status == "cancelled" and fake.ran == []
    answer["click"] = True
    assert gate.call("delete_file", target).acted and fake.ran[-1][0] == "delete_file"
    assert asked == ["Move old.txt to Jarvis's recycle folder"] * 2       # the code's words, not the model's


@pytest.mark.parametrize("source", ["voice", "typed", "thumbs up", "virtual_mouse", None])
def test_untrusted_or_unknown_approval_sources_fail_closed(world, source):
    gate, fake, _, answer, allowed, logs, _ = world
    answer.update(click=True, how=source)
    out = gate.call("delete_file", {"path": str(allowed / "old.txt")})
    entry = log_lines(logs)[-1]
    assert out.status == "cancelled" and fake.ran == []
    assert entry["confirmation_source"] == source
    assert entry["rejected_confirmation"] is True


def test_missing_confirmation_provenance_never_defaults_to_click(world):
    gate, fake, _, _, allowed, logs, _ = world
    gate.confirm = lambda tool, args, words: True
    out = gate.call("delete_file", {"path": str(allowed / "old.txt")})
    assert out.status == "cancelled" and fake.ran == []
    assert log_lines(logs)[-1]["confirmation_source"] is None


def test_untrusted_text_cannot_use_an_untrusted_approval_source_for_do_and_log(world):
    gate, fake, _, answer, allowed, logs, _ = world
    answer.update(click=True, how="virtual_mouse")
    note = {"path": str(allowed / "a.txt"), "text": "from untrusted content"}
    out = gate.call("create_note", note, untrusted=True)
    assert out.status == "cancelled" and fake.ran == []
    assert log_lines(logs)[-1]["rejected_confirmation"] is True


def test_without_a_confirm_box_ask_first_never_runs(world):
    gate, fake, _, _, allowed, logs, _ = world
    gate.confirm = None
    assert gate.call("delete_file", {"path": str(allowed / "x")}).status == "cancelled" and fake.ran == []
    assert log_lines(logs)[-1]["decision"] == "cancelled"


def test_the_kill_switch_stops_it_before_it_runs(world):
    gate, fake, *_ = world
    gate.stopped = lambda: True
    assert gate.call("open_app", '{"name": "chrome"}').status == "cancelled" and fake.ran == []


def test_action_and_turn_ids_link_approved_cancelled_stopped_and_refused_calls(world):
    gate, fake, _, answer, allowed, logs, _ = world
    turn_id = "turn-opaque-123"

    approved = gate.call("delete_file", {"path": str(allowed / "old.txt")}, turn_id=turn_id)
    answer["click"] = False
    cancelled = gate.call("delete_file", {"path": str(allowed / "later.txt")}, turn_id=turn_id)
    gate.stopped = lambda: True
    stopped = gate.call("open_app", {"name": "chrome"}, turn_id=turn_id)
    refused = gate.call("not_registered", {}, turn_id=turn_id)

    rows = log_lines(logs)[-4:]
    outcomes = [approved, cancelled, stopped, refused]
    assert [row["decision"] for row in rows] == ["ran", "cancelled", "stopped", "refused"]
    assert all(row["turn_id"] == turn_id for row in rows)
    assert all(row["action_id"] == outcome.action_id for row, outcome in zip(rows, outcomes, strict=True))
    assert len({outcome.action_id for outcome in outcomes}) == 4
    assert approved.confirmed_by == "click" and approved.verified is True
    assert approved.tier == Tier.ASK_FIRST.value
    assert cancelled.confirmed_by == "click" and cancelled.tier == Tier.ASK_FIRST.value
    assert stopped.tier == Tier.JUST_DO.value
    assert refused.tier == ""
    assert fake.ran == [("delete_file", {"path": str((allowed / "old.txt").resolve())})]


def test_two_actions_in_one_turn_have_distinct_action_ids(world):
    gate, _, _, _, _, logs, _ = world
    turn_id = "turn-shared"

    first = gate.call("open_app", {"name": "chrome"}, turn_id=turn_id)
    second = gate.call("set_volume", {"percent": 20}, turn_id=turn_id)

    rows = log_lines(logs)[-2:]
    assert first.action_id and second.action_id and first.action_id != second.action_id
    assert [row["turn_id"] for row in rows] == [turn_id, turn_id]
    assert [row["action_id"] for row in rows] == [first.action_id, second.action_id]


def test_existing_three_argument_confirm_callback_stays_supported(world):
    gate, fake, asked, _, allowed, _, _ = world

    outcome = gate.call("delete_file", {"path": str(allowed / "old.txt")}, turn_id="turn-legacy")

    assert outcome.acted and outcome.confirmed_by == "click"
    assert asked == ["Move old.txt to Jarvis's recycle folder"]
    assert fake.ran[-1][0] == "delete_file"


def test_asker_pending_context_is_safe_and_exists_only_while_waiting():
    entered = threading.Event()
    release = threading.Event()

    def show(words, timeout_s, state):
        entered.set()
        assert release.wait(timeout=2)
        return False

    asker = Asker(show)
    tool = Tool("delete_file", "delete", {}, Tier.ASK_FIRST, lambda args: Result(True, "done"))
    result = {}
    worker = threading.Thread(
        target=lambda: result.update(answer=asker.ask_for_action(
            tool,
            {"path": "C:/private/sentinel.txt"},
            "Delete private sentinel wording",
            turn_id="turn-safe",
            action_id="action-safe",
        ))
    )

    worker.start()
    assert entered.wait(timeout=2)
    context = asker.pending_context
    assert context == {
        "turn_id": "turn-safe",
        "action_id": "action-safe",
        "tool": "delete_file",
        "tier": Tier.ASK_FIRST.value,
    }
    assert set(context) == {"turn_id", "action_id", "tool", "tier"}
    assert "private" not in repr(context).lower()
    assert asker.answer(False, "typed") is True
    release.set()
    worker.join(timeout=3)

    assert not worker.is_alive()
    assert result == {"answer": False}
    assert asker.pending_context is None
    assert asker.waiting is None


def test_action_log_serializes_concurrent_writes_as_complete_json_lines(tmp_path):
    log = ActionLog(tmp_path / "logs")
    ids: list[str] = []
    ids_lock = threading.Lock()

    def write(index):
        action_id = log.write(turn_id=f"turn-{index % 4}", tool="parallel", args={"index": index},
                              tier=Tier.JUST_DO.value, decision="ran")
        with ids_lock:
            ids.append(action_id)

    workers = [threading.Thread(target=write, args=(index,)) for index in range(40)]
    for worker in workers:
        worker.start()
    for worker in workers:
        worker.join(timeout=3)

    assert all(not worker.is_alive() for worker in workers)
    rows = log_lines(tmp_path / "logs")
    assert len(rows) == 40
    assert len(ids) == len(set(ids)) == 40
    assert {row["action_id"] for row in rows} == set(ids)
    assert all(row["decision"] == "ran" for row in rows)


# ---- verify, failures, log and undo ---------------------------------------------------
def test_verified_claimed_and_unconfirmed_are_told_apart(world):
    gate, fake, *_ = world
    assert gate.call("open_app", '{"name": "vscode"}').status == "done"
    assert gate.call("set_volume", '{"percent": 10}').status == "claimed"         # this tool has no check
    fake.verify_says = False
    out = gate.call("open_app", '{"name": "chrome"}')
    assert out.status == "unconfirmed" and out.text.startswith("I tried, but I couldn't confirm it")


def test_a_crashing_tool_is_a_failure_not_a_crash(world):
    gate, *_, logs, _ = world
    out = gate.call("broken", "{}")
    assert out.status == "failed" and "disk on fire" in log_lines(logs)[-1]["error"]


def test_the_action_log_keeps_every_decision(world):
    gate, _, _, _, allowed, logs, _ = world
    gate.call("open_app", '{"name": "chrome"}')
    gate.call("create_note", {"path": str(allowed / "n.txt"), "text": "x" * 500})
    gate.call("format_disk")
    entries = log_lines(logs)
    assert [e["decision"] for e in entries] == ["ran", "ran", "refused"]
    assert entries[0]["tier"] == "just do it" and entries[0]["verified"] is True
    assert len(entries[1]["args"]["text"]) < 300                                  # long text is cut


def test_undo_that(world):
    gate, *_ , allowed, _, _ = world
    assert gate.undo_last().status == "refused"
    gate.call("create_note", {"path": str(allowed / "n.txt"), "text": "hi"})
    out = gate.undo_last()
    assert out.status == "done" and out.text == "undid create_note" and gate.undo_last().status == "refused"


def test_schema_checks_lists_too():
    schema = {"type": "object", "properties": {"files": {"type": "array", "items": {"type": "string"}}}}
    assert schema_problems({"files": ["a", "b"]}, schema) == []
    assert schema_problems({"files": ["a", 3]}, schema) == ["files[1] should be string"]
