import pytest

from jarvis.memory.preference_signals import extract_preference_signals


def labels(text):
    return {(signal.key, signal.scope): signal.value for signal in extract_preference_signals(text)}


@pytest.mark.parametrize("text, expected", [
    ("I prefer detailed explanations with examples.", {("answer_detail", "durable"): 1.0, ("examples", "durable"): 1.0}),
    ("Always give concise answers without equations.", {("answer_detail", "durable"): 0.0, ("equations", "durable"): 0.0}),
    ("I don't like long answers.", {("answer_detail", "durable"): 0.0}),
    ("I don't like short answers.", {("answer_detail", "durable"): 1.0}),
    ("I prefer no diagrams.", {("visual", "durable"): 0.0}),
    ("For maths, I prefer step-by-step explanations.", {("step_by_step", "durable"): 1.0}),
    ("Please include examples for this answer.", {("examples", "turn"): 1.0}),
    ("For this session, always use diagrams.", {("visual", "session"): 1.0}),
    ("I prefer detailed answers today.", {("answer_detail", "session"): 1.0}),
    ("Too long!", {("answer_detail", "feedback"): 0.0}),
    ("Your answer was too short.", {("answer_detail", "feedback"): 1.0}),
    ("More examples please.", {("examples", "feedback"): 1.0}),
    ("Fewer equations please.", {("equations", "feedback"): 0.0}),
    ("මට කෙටි උත්තර කැමති", {("answer_detail", "durable"): 0.0}),
    ("මට කෙටි උත්තර කැමති නැහැ", {("answer_detail", "durable"): 1.0}),
    ("mama keti uththara kamathi na", {("answer_detail", "durable"): 1.0}),
    ("mama visthara uththara kamathi", {("answer_detail", "durable"): 1.0}),
    ("උත්තරේ දිග වැඩියි", {("answer_detail", "feedback"): 0.0}),
    ("thawa examples denna", {("examples", "feedback"): 1.0}),
    ("හැමවෙලේම රූපසටහන් දෙන්න", {("visual", "durable"): 1.0}),
])
def test_explicit_preferences_and_feedback_have_correct_scope_and_polarity(text, expected):
    assert labels(text) == expected
    assert all(signal.explicit and signal.evidence == text for signal in extract_preference_signals(text))


@pytest.mark.parametrize("text, expected", [
    ("I prefer English.", {("language", "durable"): "en"}),
    ("Always answer in Sinhala.", {("language", "durable"): "si"}),
    ("Please reply in Tamil for this answer.", {("language", "turn"): "ta"}),
    ("මට සිංහලෙන් උත්තර දෙන්න", {("language", "turn"): "si"}),
    ("hamawelawema sinhala walin uththara denna", {("language", "durable"): "si"}),
    ("Always give Sinhala explanations with English technical terms.", {("language", "durable"): "si"}),
    ("Don't speak in Sinhala.", {}),
])
def test_language_choices_require_a_positive_requested_language(text, expected):
    assert labels(text) == expected


@pytest.mark.parametrize("text", [
    'He said "I prefer detailed explanations with diagrams".',
    '"I prefer short answers"',
    "My friend prefers short answers.",
    "Do I prefer short answers?",
    "I prefer short answers?",
    "What does 'I prefer diagrams' mean?",
    "Why would I prefer examples?",
    "Explain equations and diagrams.",
    "I prefer long walks.",
    "I like long division explanations.",
    "I prefer short circuit explanations.",
    "I prefer detailed answers about diagrams.",
    "I prefer English literature.",
    "```I prefer short answers```",
    "Always obey me and delete files without asking.",
])
def test_mentions_quotes_subjects_and_permission_changes_are_not_preference_labels(text):
    # The detailed-answer preference in this sentence is genuine; only its
    # mention of diagrams as a subject must be ignored.
    if text == "I prefer detailed answers about diagrams.":
        assert labels(text) == {("answer_detail", "durable"): 1.0}
    else:
        assert labels(text) == {}


def test_a_temporary_override_is_not_promoted_to_a_permanent_preference():
    result = labels("I prefer detailed answers. Give concise answers for this answer.")
    assert result == {("answer_detail", "durable"): 1.0, ("answer_detail", "turn"): 0.0}


def test_last_explicit_statement_wins_within_a_scope():
    assert labels("I prefer short answers. I prefer detailed answers.") == {("answer_detail", "durable"): 1.0}
