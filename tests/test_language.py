import pytest

from jarvis.language import LanguageManager, normalize


@pytest.fixture
def lm(settings):
    return LanguageManager(settings.languages, "en")


@pytest.mark.parametrize(
    "text, expected",
    [
        ("Switch to Sinhala", "si"),
        ("Jarvis, speak Tamil please.", "ta"),
        ("can you talk to me in sinhalese", "si"),
        ("reply in English", "en"),
        ("Sinhala please", "si"),
        ("සිංහලෙන් කතා කරන්න", "si"),                 # "speak in Sinhala"
        ("ඉංග්‍රීසියෙන් කතා කරන්න", "en"),            # "speak in English" (with ZWJ)
        ("ඉංග්රීසියෙන් කතා කරන්න", "en"),             # same, ZWJ dropped by STT
        ("தமிழில் பேசு", "ta"),                        # "speak in Tamil"
        ("ஆங்கிலத்தில் பேசுங்கள்", "en"),              # "please speak in English"
    ],
)
def test_detects_switch(lm, text, expected):
    assert lm.detect_switch(text) == expected


@pytest.mark.parametrize(
    "text",
    [
        "translate this sentence to Tamil",          # no command word
        "how do you say thank you in Sinhala",       # 'say' is deliberately not a command word
        "translate English to Tamil",                # two languages named
        "open the browser",
        "what is the weather today",
        "speak",                                     # command word, no language
        "please speak slowly and tell me a long story about the history of the english language in detail",
    ],
)
def test_ignores_non_switch(lm, text):
    assert lm.detect_switch(text) is None


def test_normalize_keeps_vowel_signs():
    # \w-based cleaning would strip these combining marks and break matching
    assert normalize("සිංහලෙන්!") == "සිංහලෙන්"
    assert normalize("தமிழில்?") == "தமிழில்"


def test_set_and_on_change(settings):
    seen = []
    lm = LanguageManager(settings.languages, "en", on_change=seen.append)
    ev = lm.set("si", source="test")
    assert lm.current.code == "si"
    assert ev.old == "en" and ev.new == "si"
    assert seen == [ev]
    assert lm.set("si", source="test") is None      # no change, no event
    with pytest.raises(ValueError):
        lm.set("xx", source="test")


def test_retranscribe_decision(settings):
    lm = LanguageManager(settings.languages, "si", retranscribe_threshold=0.8)
    assert lm.needs_retranscribe("en", 0.95) == "en"   # heard English in Sinhala mode
    assert lm.needs_retranscribe("en", 0.55) is None   # not confident enough
    assert lm.needs_retranscribe("si", 0.99) is None   # same language
    assert lm.needs_retranscribe("fr", 0.99) is None   # language Jarvis doesn't have
    assert lm.needs_retranscribe(None, None) is None


def test_llm_instruction_mentions_script(settings):
    lm = LanguageManager(settings.languages, "ta")
    assert "Tamil" in lm.llm_instruction() and "தமிழ்" in lm.llm_instruction()


@pytest.mark.parametrize("text, expected", [
    ("Friday", "si"), ("Friday. Friday. Friday. Friday. Friday.", "si"), ("hey Friday", "si"),
    ("I need to talk Friday", "si"), ("can I talk to Friday now", "si"), ("Friday ekka katha karanna", "si"),
    ("ෆ්‍රයිඩේ එක්ක කතා කරන්න", "si"), ("ෆ්රයිඩේ", "si"),
    ("Jarvis", "en"), ("can I talk to Jarvis now", "en"), ("ජාවිස්", "en"),
    ("Jarvis, switch to Sinhala", "si"),                         # a language named wins over the name
])
def test_calling_the_assistant_by_name_switches(lm, text, expected):
    assert lm.detect_switch(text) == expected


# Talking to her by name switches too, so the orb turns Friday's colour (18 Dec, Adhi: "when I address
# Friday, the colour must change"). Before, "friday are u there" stayed with Jarvis, and the model played
# Friday in words, adding "(changing colours isn't essential)".
@pytest.mark.parametrize("text", [
    "friday are u there", "Friday, are you there?", "hey friday you there", "Friday can you help me",
    "friday oya innawada", "Friday, explain entropy for me", "ok Friday tell me a joke",
    "friday what are you doing", "Friday how are you", "Friday please help me with this integral",
])
def test_talking_to_friday_by_name_switches(lm, text):
    assert lm.detect_switch(text) == "si"


@pytest.mark.parametrize("text", [
    "Jarvis, are you there", "jarvis are u there", "Jarvis open Chrome",
    # These two used to stay put; in Sinhala, calling Jarvis now brings him back. In English the app
    # ignores a switch to the language it's already in (app.py, "already Jarvis, just answer").
    "Jarvis, what time is it", "Jarvis, open Chrome",
])
def test_talking_to_jarvis_by_name_switches_back(settings, text):
    assert LanguageManager(settings.languages, "si").detect_switch(text) == "en"


@pytest.mark.parametrize("text", [
    "What do I have on Friday?", "Can you change my meeting to Friday?", "remind me on Friday",
    "Friday's lecture is cancelled", "I want the notes by Friday", "let's talk about Friday",
    "Friday is a holiday", "Friday morning lecture", "is Friday a holiday", "see you Friday",
    "Friday what time is the lecture", "Friday do I have class", "Friday are we meeting",
    "Friday, 18 December", "Friday, the 13th", "Friday can I submit it late",
])
def test_the_day_friday_does_not_switch(lm, text):
    assert lm.detect_switch(text) is None


def test_script_language(lm):
    assert lm.script_language("ඔව්, අපි සිංහලෙන් කතා කරමු") == "si"
    assert lm.script_language("தமிழில் பேசு") == "ta"
    assert lm.script_language("mata help ekak one") is None            # Singlish could be either
    assert lm.script_language("Fourier series එක explain කරන්න") == "si"
    assert lm.script_language("12 + 7") is None
