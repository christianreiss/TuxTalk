"""A voice edit while the AI's model is still loading after a rest (ai_server):
"edit that" and a tone wait before they select anything, and only briefly; an
edit whose model didn't come says so."""
import types

import pytest

from tuxtalk.ai import cleanup as ai_cleanup, server as ai_server
from tuxtalk.commands import voice_commands, voice_edit
from tuxtalk.desktop import focused_window
from tuxtalk.output import backends as output_backends
from tuxtalk.output import keyboard_output
from tuxtalk.service import live_settings as live
from tuxtalk.service import notices
from tuxtalk.service import recording_state as rs
from voice_edit_rig import fake_edit_world


@pytest.fixture
def edit_env(monkeypatch):
    """A voice edit's surroundings (voice_edit_rig), on a dictation on screen:
    seen["selected"] is the keys pressed to select it."""
    seen = fake_edit_world(monkeypatch)
    said = seen["selection"]["text"]
    pressed = seen["selected"] = []
    monkeypatch.setattr(output_backends, "output_backend", lambda: types.SimpleNamespace(
        press_keys=lambda chords, claim=None: pressed.append(chords) or True))
    monkeypatch.setattr(live, "voice_editing", True)
    monkeypatch.setattr(voice_commands, "spoken_edit_target", lambda: said)
    monkeypatch.setattr(keyboard_output, "not_where_typed", lambda *a: False)
    monkeypatch.setattr(focused_window, "look", lambda: ("org.kde.kwrite", None))
    monkeypatch.setattr(notices, "edit_problem",
                        lambda kind, beeps: seen["notices"].append(kind))
    monkeypatch.setattr(rs.state.current.message, "cancelled", False)
    return seen


EDITS_WHAT_IT_SELECTS = [
    lambda how: voice_edit.handle_spoken_edit(f"edit that, {how}", None, False, "type",
                                              rs.state.current.message),
    lambda how: voice_edit.edit_last_dictation(how, False, "type", rs.state.current.message),
]


@pytest.mark.parametrize("edit", EDITS_WHAT_IT_SELECTS, ids=["edit that", "tone at the end"])
def test_nothing_is_selected_while_the_ai_is_still_loading(edit_env, edit):
    """A key typed with the dictation selected would replace it, so the wait
    comes first, and is as short as a correction's."""
    edit_env["engine"].awake = False
    edit("make it more professional")
    assert edit_env["selected"] == [] and edit_env["typed"] == []
    assert edit_env["notices"] == ["not_ready"]
    assert edit_env["engine"].waits == [ai_cleanup.LOAD_WAIT_S]


@pytest.mark.parametrize("edit", EDITS_WHAT_IT_SELECTS, ids=["edit that", "tone at the end"])
def test_an_edit_done_in_code_doesnt_wait_for_the_ai(edit_env, edit):
    edit_env["engine"].awake = False
    edit("make it uppercase")
    assert edit_env["engine"].waits == []
    assert edit_env["typed"] == [edit_env["selection"]["text"].upper()]


def _voice_edit():
    voice_edit.edit_selection(lambda: "make it more professional", False, "type",
                              "org.kde.kwrite", 0.0, rs.state.current.message)


def test_a_voice_edit_whose_model_didnt_load_says_the_ai_is_starting(edit_env):
    """Not "the text may already read that way": nothing read it."""
    edit_env["engine"].awake, edit_env["engine"].answer = False, None
    _voice_edit()
    assert edit_env["notices"] == ["not_ready"] and edit_env["typed"] == []


@pytest.mark.parametrize("edit", [
    lambda: EDITS_WHAT_IT_SELECTS[0]("make it more professional"), _voice_edit],
    ids=["edit that", "voice edit"])
def test_an_ai_paused_during_the_wait_is_said_to_be_paused(edit_env, monkeypatch, edit):
    """Not still starting, nor "the text may already read that way": it comes
    back only once it's resumed. Pausing stops the engine, so it isn't
    starting any more either."""
    engine = edit_env["engine"]

    def paused_meanwhile(*a, **k):
        monkeypatch.setattr(live, "ai_paused", True)
    monkeypatch.setattr(engine, "wait_for_model", paused_meanwhile)
    monkeypatch.setattr(engine, "edit", paused_meanwhile)
    edit()
    assert edit_env["notices"] == ["paused"] and edit_env["typed"] == []


def test_esc_during_a_voice_edits_wait_isnt_followed_by_a_failure_notice(edit_env, monkeypatch):
    def cancelled_while_loading(*a, **k):
        rs.state.current.message.cancelled = True
    monkeypatch.setattr(edit_env["engine"], "edit", cancelled_while_loading)
    edit_env["engine"].awake = False
    with ai_server.giving_up_when(rs.state.current.message):
        _voice_edit()
    assert edit_env["notices"] == [] and edit_env["typed"] == []


def test_a_tone_said_before_typing_waits_as_briefly_as_a_correction(edit_env, monkeypatch):
    """The words aren't on screen yet: they can't be held for long."""
    waits = []
    monkeypatch.setattr(edit_env["engine"], "edit",
                        lambda text, instruction, keep_lines, load_wait=None:
                        waits.append(load_wait))
    voice_edit.restyle("see you at noon", "make it more formal", False)
    assert waits == [ai_cleanup.LOAD_WAIT_S]
