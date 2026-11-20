import asyncio
from types import SimpleNamespace

from conftest import FakeClient
from test_personalization import make_app

from jarvis.memory.personalization import Personalization


def test_one_context_supplies_saved_preferences_without_neural_inference(tmp_path, monkeypatch):
    learner = Personalization(tmp_path / "p.json")
    try:
        learner.completed("I prefer detailed answers with examples")
        assert learner.flush()

        def unexpected(*args):
            raise AssertionError("One context is insufficient for neural estimates")

        monkeypatch.setattr(learner._snapshot, "predict", unexpected)
        text, trace = learner.guidance("Explain gravity")
        assert trace["source"] == "saved" and not trace["neural_evaluated"]
        assert {row["key"] for row in trace["applied"]} == {"answer_detail", "examples"}
        assert all(row["description"] in text for row in trace["applied"])
        assert "currently 1" in trace["reason"]
    finally:
        learner.close()


def test_neural_and_saved_sources_are_reported_from_the_exact_prompt_snapshot(tmp_path):
    learner = Personalization(tmp_path / "p.json", min_examples=3)
    try:
        learner.completed("I prefer detailed answers")
        for request in ("Explain calculus derivatives", "Teach calculus derivatives", "Explain calculus differentiation"):
            learner.completed(request)
            learner.completed("More examples please")
        assert learner.flush()
        text, trace = learner.guidance("Explain calculus derivatives")
        assert trace["source"] == "mixed" and trace["neural_evaluated"]
        example = next(row for row in trace["applied"] if row["key"] == "examples")
        assert example["source"] == "neural" and example["support"] == 3 and example["score"] > .85
        assert "Learned estimate for similar requests" in text
        text, trace = learner.guidance("Explain calculus derivatives without examples")
        assert all(row["key"] != "examples" for row in trace["applied"])
        assert "Include a worked" not in text
        _, trace = learner.guidance("Weather forecast for Colombo")
        assert trace["source"] == "saved" and not trace["neural_evaluated"]
    finally:
        learner.close()


async def test_window_trace_is_cached_and_training_does_not_change_last_usage(settings, monkeypatch):
    app, client = make_app(settings)
    try:
        app.personalization.completed("I prefer detailed answers with examples")
        assert await asyncio.to_thread(app.personalization.flush)
        await app.handle_text("Explain gravity")
        assert await asyncio.to_thread(app.personalization.flush)
        state = app._snapshot()["personalization"]
        assert state["usage"]["source"] == "saved" and state["usage"]["phase"] == "complete"
        assert state["usage"]["supplied"] and state["usage"]["stages"] == ["answer"]
        assert all(item["description"] in client.last_messages[0]["content"] for item in state["usage"]["applied"])
        assert state["usage"]["model_updates"] < state["updates"]

        def forbidden(*args):
            raise AssertionError("Polling must not run inference")

        monkeypatch.setattr(app.personalization, "guidance", forbidden)
        app.personalization.completed("A different finished exchange")
        assert await asyncio.to_thread(app.personalization.flush)
        after = app._snapshot()["personalization"]
        assert after["updates"] > state["updates"] and after["usage"] == state["usage"]
        assert "evidence" not in str(after["usage"])
    finally:
        await asyncio.to_thread(app.personalization.close)


async def test_built_in_lesson_does_not_inherit_previous_guidance(settings):
    app, client = make_app(settings)
    try:
        app.personalization.completed("I prefer detailed answers")
        assert await asyncio.to_thread(app.personalization.flush)
        await app.handle_text("Explain gravity")
        assert app._snapshot()["personalization"]["usage"]["source"] == "saved"
        calls = client.calls
        app.view = SimpleNamespace(viewers=1, url="http://127.0.0.1:1/", publish=lambda *a, **kw: None)

        async def no_pause(*args):
            await asyncio.sleep(0)

        app._reading_pause = no_pause
        await app.handle_text("Visualise supervised learning in 3D")
        await app._lesson_task
        usage = app._snapshot()["personalization"]["usage"]
        assert not usage["supplied"] and usage["source"] == "none" and usage["phase"] == "bypassed"
        assert client.calls == calls
    finally:
        app._stop_lesson_task()
        await asyncio.to_thread(app.personalization.close)


async def test_cancel_and_forget_clear_usage_and_old_sketch_repairs_do_not_replace_it(settings):
    app, _ = make_app(settings)
    try:
        app.personalization.completed("I prefer detailed answers")
        assert await asyncio.to_thread(app.personalization.flush)
        await app.handle_text("Explain gravity")
        original = app._snapshot()["personalization"]["usage"]
        assert original["supplied"]
        app._personalization_note("Old DNA lesson", stage="sketch", record=False)
        assert app._snapshot()["personalization"]["usage"] == original
        app.state.cancel_all()
        usage = app._snapshot()["personalization"]["usage"]
        assert usage["phase"] == "cancelled" and not usage["supplied"]
        await app._command("/forget")
        state = app._snapshot()["personalization"]
        assert not state["usage"]["supplied"] and not state["usage"]["applied"] and state["examples"] == 0
    finally:
        await asyncio.to_thread(app.personalization.close)


async def test_unavailable_llm_fallback_does_not_claim_guided_answer(settings):
    app, _ = make_app(settings, FakeClient(error=ConnectionError("offline")))
    try:
        app.personalization.completed("I prefer detailed answers")
        assert await asyncio.to_thread(app.personalization.flush)
        await app.handle_text("Explain gravity")
        usage = app._snapshot()["personalization"]["usage"]
        assert usage["phase"] == "bypassed" and not usage["supplied"] and usage["source"] == "none"
    finally:
        await asyncio.to_thread(app.personalization.close)


async def test_late_background_prompt_from_an_old_turn_cannot_change_new_usage(settings, monkeypatch):
    app, _ = make_app(settings)
    release = asyncio.Event()
    late = None

    async def answer(text, *args):
        nonlocal late
        app._personalization_note(text, stage="answer")
        if text == "First request":
            async def old_prompt():
                await release.wait()
                app._personalization_note("Old lesson", stage="sketch")
            late = asyncio.create_task(old_prompt())
        return "A reply"

    monkeypatch.setattr(app, "_answer_text", answer)
    try:
        app.personalization.completed("I prefer detailed answers")
        assert await asyncio.to_thread(app.personalization.flush)
        await app.handle_text("First request")
        await app.handle_text("Second request")
        previous = app._snapshot()["personalization"]["usage"]
        release.set()
        await late
        assert app._snapshot()["personalization"]["usage"] == previous
        assert previous["stages"] == ["answer"]
    finally:
        release.set()
        if late:
            await late
        await asyncio.to_thread(app.personalization.close)
