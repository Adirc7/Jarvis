"""Saying an action was done when nothing did it (claims.py, App._unbacked_claim).

6 Dec 2026: "yes please" went to the model with no tools, and it answered "The board is now displayed"
with nothing on the screen.
"""

from types import SimpleNamespace as NS

import pytest

from jarvis.claims import claimed_action
from jarvis.said import said
from test_lessons import lesson_app


@pytest.mark.parametrize(("reply", "kind"), [
    ("Of course, sir. The board is now displayed.", "show"),                     # 6 Dec
    ("Sure! I've opened the lesson on Hawking radiation.", "show"),
    ("I’ve put the diagram on the board for you.", "show"),                  # a curly apostrophe
    ("It's on the screen now.", "show"),
    ("Here it is on the board.", "show"),
    ("Displaying it on the screen now.", "show"),
    ("Done, I've plotted it.", "run"),                                          # 1 Nov, MATLAB never ran
    ("I have just run the code in MATLAB and the plot looks right.", "run"),
    ("I've set a reminder for 5 pm to call Amma.", "remind"),                   # 5 Dec
    ("Reminder set for 5 pm.", "remind"),
    ("Your timer is set for 10 minutes.", "remind"),
    ("I'll remind you at 5 to call Amma.", "remind"),
    ("Okay, playing Believer on YouTube now.", "play"),
    ("Now playing your focus playlist.", "play"),
    ("I've opened Chrome for you.", "open"),
    ("Opening Spotify now.", "open"),
    ("I've turned the volume down.", "pc"),
    ("Volume set to 50 percent.", "pc"),
    ("I've saved the file to your Documents folder.", "pc"),
    ("I've sent the message to Kamal.", "send"),
    ("I've searched the web and found three gateways.", "search"),
    ("LoRa reaches about 10 km.\n\n**Done** - I've opened the map in the window.", "show"),
])
def test_a_finished_action_is_a_claim(reply, kind):
    assert claimed_action(reply) == kind


@pytest.mark.parametrize("reply", [
    "Would you like me to display that visual now?",
    "Shall I open it on the board?",
    "I can show it on the board if you like.",
    "If you want, I'll set a timer for you.",
    "Let me know if you want me to open the map.",
    "Once I've plotted it, you'll see the peak.",
    "You can say 'show me' and I'll put it on the board.",
    "I'll explain it step by step.",
    "The board shows the field lines around the dipole.",
    "Hawking showed that black holes emit radiation.",
    "I've shown that the series converges.",
    "I've shown you how the formula works.",
    "The graph is shown as a parabola opening upwards.",
    "A timer is set by calling start() on it.",
    "The timer is set by the operating system.",
    "I'll remind you that entropy always increases.",
    "Playing football is good exercise.",
    "In Python, `plt.show()` opens a window with the plot.",
    "```python\n# I've opened the file\nopen('notes.txt')\n```",
    "I opened Chrome yesterday for you.",
    "I haven't opened anything yet.",
    "I've explained the idea in three steps.",
    "I've run through the main steps above.",
    "I've calculated the result: x equals 2 or 3.",
    "The volume is at its maximum when the piston is fully out.",
    "It's up to you, sir.",
    "Your message was clear, thanks.",
])
def test_offers_plans_and_explanations_are_not_claims(reply):
    assert claimed_action(reply) is None


async def test_a_board_it_never_showed_is_put_right(settings):
    app, model, said_lines, events = lesson_app(settings, "Of course, sir. The board is now displayed.")
    logged = []
    app.telemetry.log = lambda event, **fields: logged.append((event, fields))
    reply = await app.handle_text("yes please")
    line = said("claimed_show", "en")
    assert said_lines == [line]                                             # said straight after it
    assert reply == "Of course, sir. The board is now displayed.\n\n" + line
    assert app.history[-1] == {"role": "assistant", "content": reply}         # the next turn knows
    assert ("claimed_action", {"kind": "show", "route": app._last_route, "tools_offered": False}) in logged


async def test_what_is_in_the_window_or_waiting_backs_a_claim(settings):
    app, model, said_lines, events = lesson_app(
        settings, "It's on the board now.", "Reminder set for 5 pm.", "Reminder set for 5 pm.")
    app.panel = "lesson"                                                      # something is on the window
    assert await app.handle_text("where did it go") == "It's on the board now."
    app.panel = ""
    app.reminders = NS(pending=lambda: ["call Amma at 5"])                    # a reminder is waiting
    assert await app.handle_text("and the other thing") == "Reminder set for 5 pm."
    app.reminders = NS(pending=lambda: [])
    assert (await app.handle_text("and the other thing")).endswith(said("claimed_remind", "en"))
    assert said_lines == [said("claimed_remind", "en")]


async def test_a_claim_about_the_action_just_before_stands(settings):
    app, model, said_lines, events = lesson_app(
        settings, "You're welcome, sir. I've closed it for you.", "I've closed it for you.")
    await app.handle_text("hide the conversation")                            # a real action, by a tool
    assert app._acted_last_turn
    assert await app.handle_text("thanks") == "You're welcome, sir. I've closed it for you."
    assert not app._acted_last_turn
    assert (await app.handle_text("thanks again")).endswith(said("claimed_did", "en"))   # nothing did it now


async def test_explanations_and_offers_are_left_alone(settings):
    answer = "Hawking showed that black holes slowly lose mass. Want me to show it on the board?"
    app, model, said_lines, events = lesson_app(settings, answer)
    assert await app.handle_text("explain Hawking radiation") == answer
    assert said_lines == []


async def test_friday_puts_it_right_in_sinhala(settings):
    app, model, said_lines, events = lesson_app(settings, "The board is now displayed.")
    app.lang.set("si", source="keyboard_command")
    reply = await app.handle_text("ow")
    assert reply.endswith(said("claimed_show", "si")) and said("claimed_show", "si") != said("claimed_show", "en")
