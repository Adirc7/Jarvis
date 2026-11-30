import json

import pytest

from test_lessons import kinds, lesson_app


@pytest.mark.parametrize("topic", ["un-supervised learning", "self-supervised learning", "semi-supervised learning",
                                    "weakly supervised learning"])
def test_related_but_different_learning_topics_are_not_replaced_by_a_plane_demo(topic):
    from jarvis.knowledge.lessons import learning_lesson
    assert learning_lesson("Visualise " + topic) is None


@pytest.mark.parametrize("question", ["Visualise supervised learning in 3D",
                                      "ඇනිමේෂන් එකක් එක්ක supervised learning පෙන්නන්න"])
async def test_supervised_learning_has_a_tested_visual_for_each_narrated_step(settings, question):
    app, model, _, events = lesson_app(settings)
    await app.handle_text(question)
    await app._lesson_task
    lesson = kinds(events, "lesson")[0]
    assert len(model.requests) == 0
    assert [s["visual"]["params"]["phase"] for s in lesson["steps"]] == ["data", "prediction", "loss", "train", "predict"]
    assert all(s["visual"]["name"] == "supervised_learning" for s in lesson["steps"])
    assert len({s["say"] for s in lesson["steps"]}) == 5


async def test_a_specific_training_request_reaches_the_planner_in_full_instead_of_a_fixed_demo(settings):
    question = "Visualise gradient descent. " + "I want to understand each update. " * 20
    question += "Use learning rate 0.2 and exactly five iterations, starting at x=4."
    plan = {"title": "Five gradient updates", "steps": [{
        "say": "Use the supplied initial value and five updates with learning rate zero point two.",
        "show": {"diagram": "flowchart LR\n A[Initial value] --> B[Five updates]"}}]}
    app, model, _, events = lesson_app(settings, json.dumps(plan))
    await app.handle_text(question)
    await app._lesson_task
    assert len(model.requests) == 1
    assert question in model.requests[0]["messages"][0]["content"]
    assert kinds(events, "lesson")[0]["title"] == "Five gradient updates"


async def test_truncated_drawings_are_retried_then_replaced_by_a_related_diagram(settings):
    plan = {"title": "DNA base pairs", "steps": [{"say": "A pairs with T; G pairs with C.",
                                                   "show": {"sketch": "draw labelled base pairs"}}]}
    broken = '<canvas></canvas><script>const label = "unfinished'
    app, model, _, events = lesson_app(settings, json.dumps(plan), broken, broken)
    await app.handle_text("Visualise DNA base pairs")
    await app._lesson_task
    visual = kinds(events, "lesson")[0]["steps"][0]["visual"]
    assert visual["kind"] == "diagram" and "A pairs with T" in visual["mermaid"]
    assert "DNA base pairs" in visual["mermaid"] and "fallback_note" in visual
    assert len(model.requests) == 3


async def test_an_unavailable_picture_has_a_step_specific_visual_summary(settings):
    plan = {"title": "A plant cell", "steps": [{"say": "The cell wall supports the cell.",
                                                 "show": {"image": "Plant cell"}},
                                                {"say": "Chloroplasts absorb light for photosynthesis.",
                                                 "show": {"image": "Chloroplast"}}]}
    app, _, _, events = lesson_app(settings, json.dumps(plan))
    await app.handle_text("Visualise a plant cell")
    await app._lesson_task
    steps = kinds(events, "lesson")[0]["steps"]
    assert all(s["visual"]["kind"] == "diagram" for s in steps)
    assert "cell wall" in steps[0]["visual"]["mermaid"]
    assert "Chloroplasts" in steps[1]["visual"]["mermaid"]
    assert steps[0]["visual"] != steps[1]["visual"]


async def test_an_empty_visual_plan_never_opens_a_blank_stage(settings):
    plan = {"title": "Diffusion", "steps": [{"say": "Particles spread from crowded to less crowded regions."}]}
    app, _, _, events = lesson_app(settings, json.dumps(plan))
    await app.handle_text("Visualise diffusion")
    await app._lesson_task
    visual = kinds(events, "lesson")[0]["steps"][0]["visual"]
    assert visual["kind"] == "diagram" and "Particles spread" in visual["mermaid"]


@pytest.mark.parametrize("cancel", [False, True])
async def test_a_late_sketch_repair_does_not_overwrite_fallback_or_publish_after_cancel(settings, monkeypatch, cancel):
    import asyncio

    plan = {"title": "DNA", "steps": [{"say": "Base pairs connect the strands.",
                                       "show": {"sketch": "DNA strands"}}]}
    app, _, _, events = lesson_app(settings, json.dumps(plan), '<canvas></canvas><script>draw()</script>')
    await app.handle_text("Visualise DNA strands")
    await app._lesson_task
    entered, release = asyncio.Event(), asyncio.Event()
    app._teachable = ("A different topic", "Unrelated answer")

    async def repair(visual, title, token, **kwargs):
        assert kwargs["question"] == "Visualise DNA strands"
        entered.set()
        await release.wait()
        visual["code"] = '<canvas></canvas><script>fixed()</script>'
        return True

    monkeypatch.setattr(app, "_write_sketch", repair)
    task = asyncio.create_task(app._fix_sketch(0, "drawing failed"))
    try:
        await asyncio.wait_for(entered.wait(), 1)
        if cancel:
            app.state.cancel_all()
        else:
            await app._fix_sketch(0, "second failure")
            assert app.lesson.steps[0].visual["kind"] == "diagram"
        before = len(kinds(events, "lesson_patch"))
        release.set()
        await asyncio.wait_for(task, 1)
        assert len(kinds(events, "lesson_patch")) == before
    finally:
        task.cancel()
