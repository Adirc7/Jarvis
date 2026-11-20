import copy
import json

import numpy as np
import pytest

from jarvis.memory.preference_model import MAX_CONTEXT, PreferenceModel


def test_actual_backpropagation_learns_contextual_preferences_and_generalizes_to_similar_requests():
    model = PreferenceModel(["detailed", "visual"])
    for request in ("explain calculus derivatives", "teach calculus differentiation", "explain calculus integrals"):
        model.add_example(request, {"detailed": 1, "visual": 1})
    for request in ("weather forecast today", "today weather temperature", "weather tomorrow forecast"):
        model.add_example(request, {"detailed": 0, "visual": 0})
    question = "explain calculus derivatives with an example"
    before = model.predict(question)["visual"]
    weights = copy.deepcopy(model.state_dict()["parameters"])
    for _ in range(3):
        loss = model.train(steps=24)
    assert loss < 0.05
    assert model.predict(question)["visual"] > max(before + 0.25, 0.85)
    assert model.predict("today weather forecast temperature")["visual"] < 0.15
    for key in ("w1", "w2", "w3"):
        assert not np.array_equal(weights[key], model.state_dict()["parameters"][key])


def test_save_load_preserves_predictions_optimizer_and_replay_for_continued_training(tmp_path):
    model = PreferenceModel(["examples", "equations"])
    model.add_example("explain pendulum physics", {"examples": 1, "equations": 1})
    model.add_example("tell me a story", {"equations": 0})
    model.train(steps=24)
    path = tmp_path / "preferences.json"
    model.save(path)
    restored = PreferenceModel.load(path)
    assert restored.predict("explain physics") == model.predict("explain physics")
    assert restored.updates == model.updates and restored.observations == model.observations
    assert restored.example_count == 2
    model.train(steps=12)
    restored.train(steps=12)
    assert restored.predict("explain physics") == model.predict("explain physics")
    assert not path.with_suffix(".json.tmp").exists()


def test_exact_context_corrections_replace_targets_instead_of_reinforcing_old_feedback():
    model = PreferenceModel(["visual", "examples"])
    model.add_example("explain electronics", {"visual": 1, "examples": 1})
    model.train(steps=24)
    assert model.predict("explain electronics")["visual"] > 0.9
    model.add_example("Explain electronics", {"visual": 0})
    assert model.example_count == 1
    assert model.examples[0]["targets"] == {"visual": 0, "examples": 1}
    for _ in range(3):
        model.train(steps=24)
    assert model.predict("explain electronics")["visual"] < 0.1
    assert model.predict("explain electronics")["examples"] > 0.9


def test_multilingual_features_are_stable_bounded_and_sensitive_to_context():
    a, b = PreferenceModel(["visual"]), PreferenceModel(["visual"])
    sinhala = "මට විදුලිය ගැන පැහැදිලි කරන්න"
    assert np.array_equal(a.features(sinhala), b.features(sinhala))
    assert np.linalg.norm(a.features(sinhala)) == pytest.approx(1)
    assert not np.array_equal(a.features(sinhala), a.features("විදුලිය ගැන උදාහරණයක්"))
    assert np.array_equal(a.features("a" * 100_000), a.features("a" * MAX_CONTEXT))
    for score in a.predict("").values():
        assert 0 <= score <= 1


def test_replay_is_bounded_and_empty_labels_never_train():
    model = PreferenceModel(["visual"], max_examples=3)
    assert not model.add_example("hello", {})
    assert model.train() is None
    for i in range(6):
        model.add_example(f"topic {i}", {"visual": i % 2})
    assert model.example_count == len(model._feature_cache) == 3
    assert [row["context"] for row in model.examples] == ["topic 3", "topic 4", "topic 5"]
    model.train(steps=3)
    assert model.updates == 3


@pytest.mark.parametrize("bad", [float("nan"), float("inf"), -0.01, 1.01])
def test_invalid_targets_are_not_accepted(bad):
    model = PreferenceModel(["visual"])
    with pytest.raises(ValueError):
        model.add_example("topic", {"visual": bad})


@pytest.mark.parametrize("damage", ["weights", "shape", "version", "example", "optimizer"])
def test_invalid_model_files_are_rejected_without_executing_serialized_code(tmp_path, damage):
    model = PreferenceModel(["visual"])
    model.add_example("physics", {"visual": 1})
    state = model.state_dict()
    if damage == "weights":
        state["parameters"]["w1"][0][0] = float("nan")
    elif damage == "shape":
        state["parameters"]["w1"] = [[1]]
    elif damage == "version":
        state["version"] = 900
    elif damage == "example":
        state["examples"][0]["targets"] = {"run_a_command": 1}
    else:
        state["second_moments"]["w1"][0][0] = -1
    path = tmp_path / "bad.json"
    path.write_text(json.dumps(state), encoding="utf-8")
    with pytest.raises(ValueError):
        PreferenceModel.load(path)
