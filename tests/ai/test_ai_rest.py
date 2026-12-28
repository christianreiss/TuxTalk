"""The AI at rest: its server lets the model go after a while without a
request (ai_server), loads it again for the next one without that request's
time limit running out, and is woken as a voice edit's recording starts."""
import io
import json
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from types import SimpleNamespace

import pytest

from tuxtalk.ai import server as ai_server
from tuxtalk.audio import mic_stream
from tuxtalk.ai import cleanup as ai_cleanup
from tuxtalk.commands import voice_edit
from tuxtalk.service import (dictation_worker, live_settings as live, pipeline, recording,
                             recording_state as rs, tray_link)
from type_at_pause_rig import SR, fake_pipeline, frames_of, speech

WARM_UP = [{"role": "user", "content": "warm up"}]
ASKED = [{"role": "user", "content": "one, no wait, two"}]
LOAD_S = 0.6        # how long the fake's model takes to load
LIMIT_S = 0.3       # the request's own time limit, shorter than that


class FakeEngine(ThreadingHTTPServer):
    """llama-server as far as resting goes: /props says whether it is
    asleep, and a chat sent then waits for the model to load first."""
    daemon_threads = True
    asleep = False
    loads = True

    def __init__(self):
        super().__init__(("127.0.0.1", 0), _Handler)
        self.chats = []


class _Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def _reply(self, status, body):
        self.send_response(status)
        self.end_headers()
        self.wfile.write(json.dumps(body).encode())

    def do_GET(self):
        self._reply(200, {"is_sleeping": self.server.asleep})

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        self.server.chats.append(body["messages"])
        if self.server.asleep:
            time.sleep(LOAD_S)
            if not self.server.loads:
                return self._reply(500, {})
            self.server.asleep = False
        self._reply(200, {"choices": [{"message": {"content": "two"}}]})


class _Running:
    returncode, pid = None, 42

    def poll(self):
        return None

    def terminate(self):
        pass

    def wait(self, timeout=None):
        return 0


@pytest.fixture
def engine():
    fake = FakeEngine()
    threading.Thread(target=fake.serve_forever, daemon=True).start()
    yield fake
    fake.shutdown()
    fake.server_close()


@pytest.fixture
def server(engine):
    """A ready AIServer talking to the fake."""
    e = ai_server.AIServer(warm_up=WARM_UP)
    e._proc, e._port, e._key = _Running(), engine.server_address[1], "k"
    e._ready.set()
    return e


def ask(server, load_wait=5.0):
    return server.ask(ASKED, 200, LIMIT_S, "test", load_wait)


def test_a_correction_after_a_rest_is_not_lost(engine, server):
    """The load takes longer than the request's time limit, which starts
    only once the model is there."""
    engine.asleep = True
    assert ask(server) == "two"
    assert engine.chats == [WARM_UP, ASKED]     # the warm-up loads and fills the cache


def test_an_engine_that_is_awake_is_asked_at_once(engine, server):
    assert ask(server) == "two"
    assert engine.chats == [ASKED]


def test_words_are_not_held_for_a_model_that_takes_too_long(engine, server):
    """They go in as said, and the model goes on loading for the next ones."""
    engine.asleep = True
    started = time.monotonic()
    assert ask(server, load_wait=0.2) is None
    assert time.monotonic() - started < LOAD_S
    assert ask(server) == "two"
    assert engine.chats == [WARM_UP, ASKED]


def test_several_corrections_in_one_dictation_share_the_wait(engine, server):
    engine.asleep = True
    with ai_server.giving_up_when(rs.Message()):
        assert ask(server, load_wait=0.3) is None
        started = time.monotonic()
        assert ask(server, load_wait=0.3) is None
        assert time.monotonic() - started < 0.2


def test_esc_ends_the_wait_for_the_model(engine, server):
    engine.asleep = True
    message = rs.Message()
    threading.Timer(0.1, setattr, (message, "cancelled", True)).start()
    started = time.monotonic()
    with ai_server.giving_up_when(message):
        assert ask(server) is None
        assert ai_server.gave_up()
    assert time.monotonic() - started < LOAD_S
    assert not ai_server.gave_up()


def test_turning_the_ai_off_ends_the_wait(engine, server):
    engine.asleep = True
    threading.Timer(0.1, server.stop).start()
    started = time.monotonic()
    assert ask(server) is None
    assert time.monotonic() - started < LOAD_S


def test_requests_while_it_loads_share_one_load(engine, server):
    engine.asleep = True
    server.wake()                       # a voice edit's recording starting
    server.wake()
    assert ask(server) == "two"
    assert engine.chats == [WARM_UP, ASKED]


def test_work_for_the_graphics_card_waits_while_the_ai_loads_again(engine, server):
    engine.asleep = True
    assert not server.starting()
    server.wake()
    assert server.starting()
    assert ask(server) == "two"
    assert not server.starting()


def test_the_engine_is_started_to_rest(monkeypatch):
    """Without it the model keeps its graphics memory all session."""
    started = []
    monkeypatch.setattr(ai_server.ai_download, "is_installed", lambda setting=None: True)
    monkeypatch.setattr(ai_server.ai_download, "server_binary", lambda: "/x/llama-server")
    monkeypatch.setattr(ai_server.ai_download, "model_path", lambda setting=None: "/x/m.gguf")
    monkeypatch.setattr(ai_server, "kill_orphaned_engines", lambda: 0)
    monkeypatch.setattr(ai_server.subprocess, "Popen",
                        lambda argv, **k: started.append(argv) or SimpleNamespace(
                            pid=42, stderr=io.BytesIO()))
    e = ai_server.AIServer(warm_up=WARM_UP)
    monkeypatch.setattr(e, "_wait_until_ready", lambda proc, output: None)
    e.start()
    argv = started[0]
    assert argv[argv.index("--sleep-idle-seconds") + 1] == "300"


@pytest.fixture
def woken(monkeypatch):
    """start_recording with no microphone or desktop: what it woke, in order."""
    woke, done = [], threading.Event()

    class AI:
        def wake(self):
            woke.append("ai")
            done.set()

    monkeypatch.setattr("tuxtalk.audio.beeps.beep", lambda *a, **k: None)
    monkeypatch.setattr("tuxtalk.ui.notify.notify", lambda *a, **k: None)
    monkeypatch.setattr(tray_link, "notify_recording_state", lambda *a, **k: None)
    monkeypatch.setattr(mic_stream, "input_samplerate", lambda idx, rate: 16000)
    monkeypatch.setattr(recording, "indicator", None)
    monkeypatch.setattr(recording, "open_input_stream", lambda *a: None)
    monkeypatch.setattr(recording, "pause_media_players", lambda: None)
    monkeypatch.setattr(recording.engine, "wake", lambda **k: woke.append("speech"))
    monkeypatch.setattr(recording.engine, "model", object())
    monkeypatch.setattr(recording.live, "ai_engine", AI())
    yield woke, done
    rs.state.is_recording = False


def test_a_voice_edit_wakes_the_ai_as_you_start_talking(woken):
    woke, done = woken
    recording.start_recording(False, False, 0, edit_mode=True)
    assert done.wait(5)
    assert woke == ["speech", "ai"]     # the speech model gets its memory first


def test_dictating_leaves_the_ai_resting(woken):
    woke, done = woken
    recording.start_recording(False, False, 0)
    assert not done.wait(0.2)
    assert woke == []


@pytest.fixture
def dictation(server, monkeypatch):
    """dictation(message): one phrase of *message*'s recording, with a
    self-correction, through the real pipeline to the fake AI; how long it
    took and what was typed."""
    texts, typed, _ = fake_pipeline(monkeypatch)
    monkeypatch.setattr(live, "ai_corrections", True)
    monkeypatch.setattr(live, "ai_engine", ai_cleanup.CorrectionEngine(server))

    def dictate(message):
        texts.append("Meet at three, no wait, four.")
        started = time.monotonic()
        pipeline.transcribe_and_inject(frames_of(speech(1.0)), SR, False, False, False, None,
                                       True, True, "type", message=message)
        return time.monotonic() - started, typed
    return dictate


def test_esc_frees_a_dictation_waiting_for_the_model(engine, dictation, monkeypatch):
    monkeypatch.setitem(globals(), "LOAD_S", 3.0)
    engine.asleep = True
    message = rs.state.current.message
    monkeypatch.setattr(message, "cancelled", False)
    monkeypatch.setattr(message, "ai_waited", 0.0)
    threading.Timer(0.3, setattr, (message, "cancelled", True)).start()
    took, typed = dictation(message)
    assert took < 2.0 and typed == []


def test_type_at_pause_phrases_share_one_wait(engine, dictation, monkeypatch):
    monkeypatch.setitem(globals(), "LOAD_S", 3.0)
    monkeypatch.setattr(ai_cleanup, "LOAD_WAIT_S", 0.5)
    engine.asleep = True
    message = rs.state.current.message
    monkeypatch.setattr(message, "ai_waited", 0.0)
    assert dictation(message)[0] >= 0.5
    took, typed = dictation(message)
    assert took < 0.4
    assert len(typed) == 2 and "no wait" in typed[1]        # typed as said


@pytest.mark.parametrize("queued, answer", [(1, "two"), (2, None)])
def test_a_voice_edit_stops_waiting_once_a_dictation_queues_behind_it(
        engine, server, monkeypatch, queued, answer):
    """Esc reaches only the newest recording, so it couldn't free the worker."""
    answers = []
    engine.asleep = True
    monkeypatch.setattr(recording, "finish_capture", lambda *a: ([b""], 16000))
    monkeypatch.setattr(pipeline.focused_window, "look", lambda: None)
    monkeypatch.setattr(voice_edit, "transcribe_and_edit",
                        lambda *a: answers.append(ask(server)))
    monkeypatch.setattr(dictation_worker, "submit", lambda job: job())
    monkeypatch.setattr(dictation_worker, "unfinished", lambda: queued)
    monkeypatch.setattr(rs.state.current, "edit_mode", True)
    monkeypatch.setattr(rs.state.current.message, "ai_waited", 0.0)
    pipeline.stop_recording(False, False, False)
    assert answers == [answer]
