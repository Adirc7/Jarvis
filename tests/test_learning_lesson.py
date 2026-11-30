import json

import pytest

from jarvis.knowledge.lessons import SCENES, learning_lesson, parse_plan, sketch_html, sketch_prompt


@pytest.mark.parametrize("question", [
    "Supervised learning overview in 3D visual",
    "Visualise linear regression training",
    "Show gradient descent",
    "අධීක්ෂිත ඉගෙනීම පෙන්නන්න",
])
def test_learning_overview_uses_tested_topic_specific_phases(question):
    lesson = learning_lesson(question)
    assert lesson is not None and len(lesson.steps) == 5
    visuals = [step.visual for step in lesson.steps]
    assert [v["params"]["phase"] for v in visuals] == ["data", "prediction", "loss", "train", "predict"]
    assert all(v["kind"] == "scene" and v["name"] == "supervised_learning" for v in visuals)
    assert [v["params"]["iterations"] for v in visuals] == [0, 0, 0, 40, 40]
    assert all(v["params"]["learning_rate"] == 0.08 for v in visuals)
    assert "synthetic" in lesson.steps[0].say and "two input features" in lesson.steps[0].say
    assert "w_1x_1+w_2x_2+b" in lesson.steps[1].formula
    assert "{9}" in lesson.steps[2].formula and "gradient" in lesson.steps[3].say
    assert "2.5" in lesson.steps[-1].formula


@pytest.mark.parametrize("question", [
    "Explain DNA visually", "Show supervised learning classification",
    "Animate neural network backpropagation with gradient descent",
    "Compare supervised learning and reinforcement learning",
    "Show Adam gradient descent with momentum", "Show linear regression confidence intervals",
    "Fit linear regression to x=[1,2,3] and y=[4,5,6]",
    "Show gradient descent for f(x,y)=x^2+y^2", "Derive the gradient descent update rule",
    "Show gradient descent with learning rate 0.2 for 5 iterations",
    "Show gradient descent with a large learning rate so it diverges",
    "Show linear regression for my data", "Show linear regression in one dimension",
    "Visualise supervised learning for predicting house prices",
    "Compare gradient descent and linear regression",
    "Show supervised learning without a bias",
    "Show gradient descent for my example", "Show gradient descent with my training example",
])
def test_curated_example_does_not_replace_other_topics_or_supplied_data(question):
    assert learning_lesson(question, "We just discussed supervised learning") is None


def test_only_a_referential_request_uses_the_previous_topic():
    assert learning_lesson("Can you show that in 3D?", "We just discussed supervised learning") is not None
    assert learning_lesson("Show me DNA in 3D", "We just discussed supervised learning") is None


@pytest.mark.parametrize("language, phrase", [("English", "synthetic"), ("Sinhala", "කෘත්‍රිම"), ("Tamil", "செயற்கை")])
def test_learning_narration_is_localized_and_explicit_about_toy_data(language, phrase):
    lesson = learning_lesson("Show supervised learning", language=language)
    assert phrase in lesson.steps[0].say
    assert all(step.say and step.formula for step in lesson.steps)


def test_learning_scene_params_are_checked_by_the_normal_plan_parser():
    lesson = parse_plan(json.dumps({"steps": [{"say": "Training.", "show": {
        "scene": "supervised_learning", "params": {"phase": "imaginary", "learning_rate": 100, "iterations": -2}}}]}))
    assert lesson.steps[0].visual["params"] == {"phase": "data", "learning_rate": 0.3, "iterations": 0}
    assert SCENES["supervised_learning"][1]["phase"][1] == ("data", "prediction", "loss", "train", "predict")


@pytest.mark.parametrize("code", [
    '<canvas id="c"></canvas><script>const basis = new THREE.Group(); const label = "Gradient',
    '<canvas></canvas><script></script>',
    '<canvas></canvas><script>/* drawing goes here */ // no implementation</script>',
    '<div></div><script src="https://example.org/renderer.js"></script>',
    '<div></div><script src="renderer.js">draw()</script>',
    '<div></div><script type="application/json">{"drawing":true}</script>',
    '<canvas/><script>draw()</script>',
    '<script>draw()</script>',
    '<div><canvas></div><script>draw()</script>',
    '<canvas></canvas><script>draw()',
])
def test_incomplete_or_non_inline_sketches_are_rejected(code):
    assert sketch_html(code) == ""


def test_complete_canvas_and_svg_sketches_survive_structure_validation():
    canvas = '<canvas id="c"></canvas><script>draw()</script>'
    svg = '<svg viewBox="0 0 100 100"><circle cx="50" cy="50" r="10"/></svg><script>animate()</script>'
    assert sketch_html(canvas) == canvas
    assert sketch_html(svg) == svg


def test_sketch_generation_is_grounded_in_the_question_and_spoken_step():
    prompt = sketch_prompt("a fitting plane", "Supervised learning", question="Show training in 3D",
                           narration="Watch the residuals shrink", formula=r"J=\frac1n\sum e_i^2")
    assert "Show training in 3D" in prompt and "Watch the residuals shrink" in prompt and "sum e_i" in prompt
    assert "visible first frame immediately" in prompt and "Close every element and the script" in prompt


def test_long_requests_keep_their_final_conditions_in_the_planner_and_drawing_prompt():
    from jarvis.knowledge.lessons import plan_prompt

    question = "Visualise gradient descent. " + "Here is some background. " * 30
    question += "Use learning rate 0.2 and exactly five iterations, starting at x=4."
    assert question in plan_prompt(question, "", "English")
    assert question in sketch_prompt("the requested updates", "Gradient descent", question=question)
