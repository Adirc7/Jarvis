"""Trusted declarative skills load and select without becoming executable plugins."""

import math
from pathlib import Path

import pytest

import jarvis.skills.catalog as catalog_module
from jarvis.agent.router import RouteDecision
from jarvis.lesson_mode import LESSON_SPEC
from jarvis.problem_mode import SOLVE_SPEC
from jarvis.skills.catalog import (BUILTIN_SKILLS_ROOT, MAX_SKILL_BYTES, Skill, SkillCatalog,
                                   SkillCatalogError, _read_skill)
from jarvis.skills.router import SkillSelector
from jarvis.tools.info import InfoTools
from jarvis.tools.matlab import Engine, MatlabTools

STUDY_TOOLS = {"check_maths", "show_on_board", "show_lesson", "solve_problem", "run_matlab"}


def _manifest(name: str = "study", *, routes=("maths", "teach"),
              intents=("solve_problem",), tools=("check_maths",), extra: str = "") -> str:
    values = lambda items: ", ".join(f'"{item}"' for item in items)
    return ("+++\n"
            f'name = "{name}"\n'
            f'description = "{name} description"\n'
            f"routes = [{values(routes)}]\n"
            f"intents = [{values(intents)}]\n"
            f"tool_names = [{values(tools)}]\n"
            f"{extra}"
            "+++\n# Instructions\nUse only trusted existing tools.\n")


def _write(root: Path, folder: str, text: str) -> Path:
    path = root / folder / "SKILL.md"
    path.parent.mkdir(parents=True)
    path.write_text(text, encoding="utf-8")
    return path


def _skill(name: str, routes=("teach",), intents=("explain_concept",)) -> Skill:
    return Skill(name, f"{name} description", f"{name} instructions", frozenset(routes), frozenset(intents),
                 frozenset({"check_maths"}))


def test_repository_study_skill_loads_as_bounded_data_only():
    catalog = SkillCatalog.load(BUILTIN_SKILLS_ROOT, STUDY_TOOLS)
    study = catalog.get("study")
    assert len(catalog.skills) == 1 and study is not None
    assert study.routes == {"maths", "teach"} and study.tool_names == STUDY_TOOLS
    assert "Teach for understanding" in study.instructions and len(study.instructions.encode()) < MAX_SKILL_BYTES


def test_study_manifest_names_only_real_registered_tools(tmp_path):
    info = InfoTools(tmp_path / "Jarvis")
    matlab = MatlabTools(tmp_path / "Jarvis", Engine("octave", Path("octave-cli"), "Octave test"),
                         ask_first=False)
    known = set(info.registry.names()) | matlab.names() | {
        LESSON_SPEC["function"]["name"], SOLVE_SPEC["function"]["name"]
    }
    study = SkillCatalog.load(BUILTIN_SKILLS_ROOT, known).get("study")
    assert study is not None and study.tool_names <= known


@pytest.mark.parametrize("change, message", [
    (lambda text: text.replace("name = \"study\"\n", ""), "metadata keys differ"),
    (lambda text: text.replace("routes = [\"maths\", \"teach\"]", "routes = [\"unknown\"]"), "unknown routes"),
    (lambda text: text.replace("tool_names = [\"check_maths\"]", "tool_names = [\"delete_file\"]"),
     "unknown tools"),
    (lambda text: text.replace("+++\n", "---\n", 1), "must begin"),
    (lambda text: text.replace("name = \"study\"", "name = [broken"), "invalid TOML"),
])
def test_malformed_or_unknown_metadata_fails_closed(tmp_path, change, message):
    root = tmp_path / "skills"
    _write(root, "one", change(_manifest()))
    with pytest.raises(SkillCatalogError, match=message):
        SkillCatalog.load(root, {"check_maths"})


def test_duplicate_skill_names_and_oversized_files_are_rejected(tmp_path):
    with pytest.raises(SkillCatalogError, match="duplicate skill names"):
        SkillCatalog((_skill("same"), _skill("same")))

    large = tmp_path / "large"
    _write(large, "study", _manifest() + "x" * 200)
    with pytest.raises(SkillCatalogError, match="1-100 bytes"):
        SkillCatalog.load(large, {"check_maths"}, max_bytes=100)


def test_symlinked_and_escaping_paths_are_rejected(tmp_path, monkeypatch):
    root = tmp_path / "skills"
    folder = root / "linked"
    _write(root, "linked", _manifest())
    original = catalog_module._is_link_like
    monkeypatch.setattr(catalog_module, "_is_link_like",
                        lambda path, info: path == folder or original(path, info))
    with pytest.raises(SkillCatalogError, match="symlink"):
        SkillCatalog.load(root, {"check_maths"})

    trusted = tmp_path / "trusted"
    trusted.mkdir()
    outside = _write(tmp_path / "outside", "one", _manifest())
    with pytest.raises(SkillCatalogError, match="escapes"):
        _read_skill(trusted, outside, frozenset({"check_maths"}), MAX_SKILL_BYTES)


def test_root_and_manifest_link_like_entries_are_rejected(tmp_path, monkeypatch):
    root = tmp_path / "skills"
    manifest = _write(root, "study", _manifest())
    original = catalog_module._is_link_like

    monkeypatch.setattr(catalog_module, "_is_link_like",
                        lambda path, info: path == root or original(path, info))
    with pytest.raises(SkillCatalogError, match="symlink or junction"):
        SkillCatalog.load(root, {"check_maths"})

    monkeypatch.setattr(catalog_module, "_is_link_like",
                        lambda path, info: path == manifest or original(path, info))
    with pytest.raises(SkillCatalogError, match="non-symlink"):
        SkillCatalog.load(root, {"check_maths"})


def test_exact_intent_precedes_route_and_keyword_route_must_be_unambiguous():
    study = _skill("study", routes=("maths", "teach"), intents=("solve_problem",))
    writing = _skill("writing", routes=("teach",), intents=("summarize_document",))
    selector = SkillSelector(SkillCatalog((study, writing)))

    exact = selector.select(RouteDecision("maths", "intent solve_problem", "solve_problem", 0.92))
    assert exact is not None and exact.skill is study and exact.reason == "intent solve_problem"
    assert selector.select(RouteDecision("maths", "formula")) is not None
    assert selector.select(RouteDecision("teach", "word explain")) is None


def test_low_confidence_ambiguity_and_distress_never_select_a_skill():
    first = _skill("first", intents=("solve_problem", "feeling_low"))
    second = _skill("second", intents=("solve_problem",))
    selector = SkillSelector(SkillCatalog((first, second)), min_confidence=0.6)

    assert selector.select(RouteDecision("maths", "unsure", "solve_problem", 0.59)) is None
    assert selector.select(RouteDecision("maths", "ambiguous", "solve_problem", 0.9)) is None
    assert selector.select(RouteDecision("talk", "distress", "feeling_low", 0.99)) is None


@pytest.mark.parametrize("confidence", [math.nan, math.inf, -0.1, 1.1, True])
def test_invalid_confidence_never_selects_a_skill(confidence):
    selector = SkillSelector(SkillCatalog((_skill("study", routes=("maths",)),)))
    assert selector.select(RouteDecision("maths", "invalid confidence", None, confidence)) is None


def test_folder_name_must_match_metadata_and_intents_are_known(tmp_path):
    mismatched = tmp_path / "mismatched"
    _write(mismatched, "other", _manifest())
    with pytest.raises(SkillCatalogError, match="does not match folder"):
        SkillCatalog.load(mismatched, {"check_maths"})

    unknown = tmp_path / "unknown"
    _write(unknown, "study", _manifest(intents=("invented_intent",)))
    with pytest.raises(SkillCatalogError, match="unknown intents"):
        SkillCatalog.load(unknown, {"check_maths"})

    mismatched_route = tmp_path / "mismatched-route"
    _write(mismatched_route, "study", _manifest(routes=("teach",), intents=("solve_problem",)))
    with pytest.raises(SkillCatalogError, match="intent routes are not declared"):
        SkillCatalog.load(mismatched_route, {"check_maths"})


def test_duplicate_metadata_values_missing_file_and_empty_instructions_fail_closed(tmp_path):
    duplicate = tmp_path / "duplicate"
    _write(duplicate, "study", _manifest(routes=("maths", "maths")))
    with pytest.raises(SkillCatalogError, match="routes contains a duplicate"):
        SkillCatalog.load(duplicate, {"check_maths"})

    missing = tmp_path / "missing-file"
    (missing / "study").mkdir(parents=True)
    with pytest.raises(SkillCatalogError, match="readable regular file"):
        SkillCatalog.load(missing, {"check_maths"})

    empty = tmp_path / "empty"
    _write(empty, "study", _manifest().split("# Instructions", 1)[0])
    with pytest.raises(SkillCatalogError, match="instructions are empty"):
        SkillCatalog.load(empty, {"check_maths"})


def test_missing_catalog_is_an_empty_safe_default(tmp_path):
    catalog = SkillCatalog.load(tmp_path / "missing", STUDY_TOOLS)
    assert catalog.skills == () and SkillSelector(catalog).select(RouteDecision("teach", "word explain")) is None


def test_invalid_utf8_unexpected_entries_and_order_fail_or_load_deterministically(tmp_path):
    invalid = tmp_path / "invalid-utf8"
    path = _write(invalid, "study", _manifest())
    path.write_bytes(b"+++\nname = \xff\n+++")
    with pytest.raises(SkillCatalogError, match="UTF-8"):
        SkillCatalog.load(invalid, {"check_maths"})

    unexpected = tmp_path / "unexpected"
    unexpected.mkdir()
    (unexpected / "notes").write_text("not a skill folder", encoding="utf-8")
    with pytest.raises(SkillCatalogError, match="unexpected entry"):
        SkillCatalog.load(unexpected, {"check_maths"})

    ordered = tmp_path / "ordered"
    _write(ordered, "zeta", _manifest("zeta", intents=("solve_problem",)))
    _write(ordered, "alpha", _manifest("alpha", intents=("check_answer",)))
    catalog = SkillCatalog.load(ordered, {"check_maths"})
    assert [skill.name for skill in catalog.skills] == ["alpha", "zeta"]


@pytest.mark.parametrize("decision", [
    RouteDecision("invented", "bad route"),
    RouteDecision("general", "unknown intent", "invented_intent", 0.9),
    RouteDecision("teach", "mismatched intent", "solve_problem", 0.9),
])
def test_unknown_or_inconsistent_route_decisions_fail_closed(decision):
    selector = SkillSelector(SkillCatalog((_skill("study", routes=("general", "maths", "teach")),)))
    assert selector.select(decision) is None


@pytest.mark.parametrize("minimum", [math.nan, math.inf, -0.1, 1.1, True, "0.6"])
def test_invalid_selector_minimum_is_rejected(minimum):
    with pytest.raises(ValueError, match="between 0 and 1"):
        SkillSelector(SkillCatalog(), min_confidence=minimum)
