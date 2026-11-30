import asyncio
import json
import threading
import time
from pathlib import Path

import pytest

from conftest import FakeClient
from jarvis.agent.llm import FallbackLLM, Provider
from jarvis.app import App
from jarvis.memory.personalization import Personalization
from jarvis.memory.preference_model import PreferenceModel
from jarvis.telemetry import Telemetry


def test_real_neural_updates_and_explicit_defaults_survive_restart_and_correction(tmp_path):
    path = tmp_path / "personalization.json"
    learner = Personalization(path)
    try:
        learner.completed("I prefer detailed answers with examples")
        assert learner.flush()
        stats = learner.status()
        assert stats["examples"] == 1 and stats["updates"] > 0
        assert "Give detailed explanations" in learner.prompt_block("Explain inertia")
        assert "Include a worked" in learner.prompt_block("Explain inertia")
    finally:
        learner.close()
    back = Personalization(path)
    try:
        assert back.status()["updates"] == stats["updates"]
        back.completed("I prefer concise answers")
        assert back.flush()
        note = back.prompt_block("Explain inertia")
        assert "Keep explanations concise" in note and "Give detailed explanations" not in note
        # The present instruction wins over stored defaults.
        assert "Keep explanations concise" not in back.prompt_block("Give detailed answers for this answer")
    finally:
        back.close()


def test_feedback_trains_against_previous_request_and_one_off_choices_are_not_labels(tmp_path):
    learner = Personalization(tmp_path / "p.json")
    try:
        for question in ("Explain electric fields", "More examples please", "Fewer equations please",
                         "For this answer, always use diagrams", "For this session, always give short answers"):
            learner.completed(question)
            assert learner.flush()
        state = json.loads(learner.path.read_text(encoding="utf-8"))
        rows = state["model"]["examples"]
        assert len(rows) == 1 and rows[0]["context"] == "explain electric fields"
        assert rows[0]["targets"] == {"examples": 1.0, "equations": 0.0}
        assert state["profile"] == {}
    finally:
        learner.close()


@pytest.mark.parametrize("statement", ["I prefer diagrams for mathematics",
                                      "I prefer short answers when I ask about definitions",
                                      "For physics, I prefer equations",
                                      "හැමවෙලේම physics ගැන රූපසටහන් දෙන්න"])
def test_conditional_preferences_are_not_promoted_to_global_defaults(tmp_path, statement):
    learner = Personalization(tmp_path / "p.json")
    try:
        learner.completed(statement)
        assert learner.flush()
        assert learner.status()["preferences"] == {}
        assert learner.status()["examples"] == 1
        assert learner.prompt_block("Tell me the weather") == ""
    finally:
        learner.close()


def test_background_model_restoration_does_not_hold_the_prompt_reader_lock(tmp_path, monkeypatch):
    path = tmp_path / "p.json"
    original = Personalization(path)
    original.completed("I prefer short answers")
    original.close()
    learner = Personalization(path)
    entered, release = threading.Event(), threading.Event()
    restore = PreferenceModel.from_state

    def blocked(cls, state):
        entered.set()
        assert release.wait(5)
        return restore(state)

    monkeypatch.setattr(PreferenceModel, "from_state", classmethod(blocked))
    try:
        learner.completed("Explain inertia")
        assert entered.wait(2)
        started = time.perf_counter()
        assert "Keep explanations concise" in learner.prompt_block("Explain torque")
        assert learner.status()["examples"] == 1
        assert time.perf_counter() - started < 0.2
    finally:
        release.set()
        learner.close()


def test_neural_estimates_need_distinct_similar_evidence_and_abstain_on_unrelated_requests(tmp_path):
    learner = Personalization(tmp_path / "p.json", min_examples=3)
    try:
        for question in ("Explain calculus derivatives", "Teach calculus derivatives", "Explain calculus differentiation"):
            learner.completed(question)
            learner.completed("More examples please")
        assert learner.flush()
        assert "Learned estimate for similar requests" in learner.prompt_block("Explain calculus derivatives")
        assert learner.prompt_block("weather forecast for Colombo tomorrow") == ""
        assert "Include a worked" not in learner.prompt_block("Explain calculus derivatives without examples")
    finally:
        learner.close()


def test_training_does_not_block_submission_and_forget_prevents_a_late_commit(tmp_path, monkeypatch):
    entered, release = threading.Event(), threading.Event()
    train = PreferenceModel.train

    def slow(self, **kwargs):
        entered.set()
        assert release.wait(5)
        return train(self, **kwargs)

    monkeypatch.setattr(PreferenceModel, "train", slow)
    learner = Personalization(tmp_path / "p.json")
    try:
        started = time.perf_counter()
        learner.completed("I prefer detailed answers")
        assert time.perf_counter() - started < 0.2
        assert entered.wait(2)
        learner.forget()
        release.set()
        assert learner.flush()
        state = json.loads(learner.path.read_text(encoding="utf-8"))
        assert state["profile"] == {} and state["model"]["examples"] == []
        assert learner.status()["updates"] == learner.status()["completed"] == 0
        assert learner.prompt_block("Explain inertia") == ""
    finally:
        release.set()
        learner.close()


def test_saved_user_preferences_are_seeded_once_and_not_resurrected_after_forget(tmp_path):
    path = tmp_path / "p.json"
    learner = Personalization(path)
    try:
        learner.seed(lambda: ["Explain inertia", "I prefer short answers"], ["I prefer detailed answers"])
        assert learner.flush() and learner.status()["seeded"]
        assert "Keep explanations concise" in learner.prompt_block("Explain torque")
        assert "Give detailed explanations" not in learner.prompt_block("Explain torque")
        updates = learner.status()["updates"]
        learner.seed(lambda: ["I prefer detailed answers"])
        assert learner.flush() and learner.status()["updates"] == updates
        learner.forget()
    finally:
        learner.close()
    back = Personalization(path)
    try:
        back.seed(lambda: ["I prefer detailed answers"])
        assert back.flush()
        assert back.status()["examples"] == 0 and back.prompt_block("Explain inertia") == ""
    finally:
        back.close()


def test_close_joins_worker_and_refuses_new_updates_and_bad_state_is_recoverable(tmp_path):
    path = tmp_path / "p.json"
    path.write_text("{bad json", encoding="utf-8")
    learner = Personalization(path)
    assert learner.status()["error"]
    learner.completed("I prefer short answers")
    learner.close()
    assert learner.flush() and not learner.completed("I prefer detailed answers")
    assert not any(thread.name.startswith("preference-learning") and thread.is_alive()
                   for thread in learner._executor._threads)


def make_app(settings, client=None):
    settings.raw["personalization"]["enabled"] = True
    client = client or FakeClient(["Understood."])
    return App(settings, Telemetry.disabled(), llm=FallbackLLM([Provider("fake", "m", client)]),
               out=lambda *a, **kw: None), client


async def test_completed_answers_train_and_capability_and_preferences_reach_answer_models(settings):
    app, client = make_app(settings)
    try:
        await app.handle_text("I prefer detailed answers with examples")
        assert await asyncio.to_thread(app.personalization.flush)
        await app.handle_text("Explain torque")
        prompt = client.last_messages[0]["content"]
        assert "separate local two-hidden-layer neural model" in prompt and "Give detailed explanations" in prompt
        assert "Include a worked" in prompt and app.personalization.status()["updates"] > 0
        token = app.state.token()
        app.state.cancel_all()
        await app.handle_text("I prefer short answers", token=token)
        assert await asyncio.to_thread(app.personalization.flush)
        assert "Give detailed explanations" in app.personalization.prompt_block("Explain torque")
    finally:
        await asyncio.to_thread(app.personalization.close)


async def test_lesson_sketch_and_problem_planners_receive_the_same_preferences(settings, monkeypatch):
    app, _ = make_app(settings)
    try:
        app.personalization.completed("I prefer detailed answers with examples")
        assert await asyncio.to_thread(app.personalization.flush)
        requests = []
        replies = [json.dumps({"title": "DNA", "steps": [{"say": "Base pairs connect the strands.",
                    "show": {"diagram": "flowchart LR\n A --> B"}}]}),
                   '<canvas></canvas><script>draw()</script>',
                   (Path(__file__).parent / "problems" / "car.json").read_text(encoding="utf-8")]

        async def collect(messages, *args):
            requests.append(messages[0]["content"])
            return replies.pop(0)

        monkeypatch.setattr(app, "_collect", collect)
        await app._plan_lesson("Visualise DNA", "", app.lang.current, app.state.token())
        await app._write_sketch({"description": "DNA strands"}, "DNA", app.state.token(), question="Visualise DNA")
        await app._plan_problem("A car travels for 8 seconds", app.lang.current, app.state.token())
        assert len(requests) == 3
        assert all("Give detailed explanations" in prompt and "Include a worked" in prompt for prompt in requests)
    finally:
        await asyncio.to_thread(app.personalization.close)


async def test_forget_during_an_in_flight_answer_cannot_restore_archive_or_training(settings):
    entered, release = asyncio.Event(), asyncio.Event()
    client = FakeClient(["A late answer"])
    create = client.create

    async def blocked(**kwargs):
        entered.set()
        await release.wait()
        return await create(**kwargs)

    client.chat.completions.create = blocked
    app, _ = make_app(settings, client)
    task = asyncio.create_task(app.handle_text("I prefer detailed answers with examples"))
    try:
        await asyncio.wait_for(entered.wait(), 2)
        await app._command("/forget")
        release.set()
        await asyncio.wait_for(task, 2)
        assert await asyncio.to_thread(app.personalization.flush)
        assert app.archive.stats()["count"] == 0
        assert app.personalization.status()["examples"] == 0
        assert app.personalization.prompt_block("Explain torque") == ""
    finally:
        release.set()
        task.cancel()
        await asyncio.to_thread(app.personalization.close)
