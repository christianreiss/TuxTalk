"""The AI paused from TuxTalk's menu (ai/pause.py): its engine ends, so a game
gets the graphics memory, and stays ended until it's resumed, whatever else
changes meanwhile. The engine here is a stand-in for llama-server that
answers as it does and uses no graphics card."""
import os
import sys
import time
import types

import pytest

from tuxtalk.ai import download as ai_download, pause as ai_pause
from tuxtalk.config import Settings
from tuxtalk.desktop import detect as desktop_detect
from tuxtalk.service import dictation_text, dictation_worker, engine, live_settings as live
from tuxtalk.service import tick as service_tick

LLAMA_SERVER = """#!{python}
import http.server, json, os, signal, sys, time

class Handler(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        self._answer({{"status": "ok"}})

    def do_POST(self):
        self.rfile.read(int(self.headers["Content-Length"]))
        self._answer({{"choices": [{{"message": {{"content": "Order three boxes."}}}}]}})

    def _answer(self, body):
        self.send_response(200)
        self.end_headers()
        self.wfile.write(json.dumps(body).encode())

    def log_message(self, *args):
        pass

def end(*_signal):
    time.sleep(float(os.environ.get("ENDS_AFTER_S", 0)))
    os._exit(0)

signal.signal(signal.SIGTERM, end)
port = int(sys.argv[sys.argv.index("--port") + 1])
http.server.HTTPServer(("127.0.0.1", port), Handler).serve_forever()
"""


def _until(condition, seconds=20):
    """Whether *condition*() comes true within *seconds*."""
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        if condition():
            return True
        time.sleep(0.02)
    return False


def _tick():
    """One pass of the dictation service's loop, its once-a-second look at
    the settings due."""
    cfg = types.SimpleNamespace(auto_timeout_enabled=False, auto_timeout_minutes=5)
    service_tick.tick(cfg, service_tick.ServiceState(cfg))


@pytest.fixture
def service(tmp_path, monkeypatch):
    """The dictation service's settings and AI engine, with the stand-in
    downloaded as llama-server and a speech model loaded; nothing is on yet."""
    binary = tmp_path / "llama-server"
    binary.write_text(LLAMA_SERVER.format(python=sys.executable))
    binary.chmod(0o755)
    monkeypatch.setattr(ai_download, "server_binary", lambda: str(binary))
    monkeypatch.setattr(ai_download, "model_path", lambda setting=None: f"/m/{setting}.gguf")
    monkeypatch.setattr(live, "ai_engine", None)
    monkeypatch.setattr(live, "ai_paused", False)
    monkeypatch.setattr(live, "config_file_changed", lambda: False)
    monkeypatch.setattr(engine, "model", object())
    yield live
    if live.ai_engine is not None:
        live.ai_engine.stop()


def _engine_process():
    """The engine's process, once its turn to start has come."""
    server = live.ai_engine.server
    assert _until(lambda: server._proc is not None)
    return server._proc


def test_pausing_ends_the_engine_and_resuming_starts_it_again(service):
    """The process has to go: its memory, on the graphics card or not, is
    free only then."""
    cfg = Settings(ai_corrections=True)
    live.apply(cfg)
    assert _until(live.ai_engine.is_ready)
    process = _engine_process()

    ai_pause.toggle(cfg)
    _tick()
    assert live.ai_engine is None and live.ai_paused
    assert _until(lambda: process.poll() is not None, seconds=6)

    ai_pause.toggle(cfg)
    _tick()
    assert not live.ai_paused
    assert _until(live.ai_engine.is_ready)
    assert _engine_process().pid != process.pid


def test_a_quick_resume_starts_the_ai_only_once_the_old_one_is_gone(service, monkeypatch):
    """llama-server puts on the graphics card what fits as it starts: beside
    the old one, still holding its 3 GB, that can be none of it."""
    monkeypatch.setenv("ENDS_AFTER_S", "1")
    cfg = Settings(ai_corrections=True)
    live.apply(cfg)
    assert _until(live.ai_engine.is_ready)
    old = _engine_process()
    for _pause_and_resume in range(2):
        ai_pause.toggle(cfg)
        _tick()
    new = _engine_process()
    assert old.poll() is not None and new.pid != old.pid
    assert _until(live.ai_engine.is_ready)


def test_resumed_while_the_speech_model_rests_that_loads_first(service, monkeypatch, ai_settled):
    """The AI takes what the graphics card has left, so the speech model
    Power Saving let go found no room on it at the next dictation (#62)."""
    cfg = Settings(ai_corrections=True)
    ai_pause.toggle(cfg)
    live.apply(cfg)
    power_saving = types.SimpleNamespace(auto_timeout_enabled=True, auto_timeout_minutes=5)
    svc = service_tick.ServiceState(power_saving)
    svc.last_activity -= 600                    # nothing dictated for 10 minutes
    service_tick.tick(power_saving, svc)
    assert engine.model is None

    ai_when_loading, speech_model = [], object()

    def build(_settings):
        ai_when_loading.append(live.ai_engine.server._proc)
        return speech_model
    monkeypatch.setattr(engine, "build", build)
    ai_pause.toggle(cfg)
    svc.last_config_check = 0
    service_tick.tick(power_saving, svc)
    ai_settled()
    assert ai_when_loading == [None] and _engine_process().poll() is None
    # Nor does Power Saving let it go again at once.
    service_tick.tick(power_saving, svc)
    assert engine.model is speech_model


def test_paused_again_before_it_started_the_ai_never_starts(service, monkeypatch, ai_settled):
    monkeypatch.setenv("ENDS_AFTER_S", "1")
    cfg = Settings(ai_corrections=True)
    live.apply(cfg)
    assert _until(live.ai_engine.is_ready)
    ai_pause.toggle(cfg)
    _tick()
    ai_pause.toggle(cfg)
    _tick()
    resumed = live.ai_engine
    ai_pause.toggle(cfg)
    _tick()
    ai_settled()
    assert live.ai_engine is None and resumed.server._proc is None


def test_a_dictation_under_way_keeps_the_ai_until_its_typed(service, monkeypatch):
    cfg = Settings(ai_corrections=True)
    live.apply(cfg)
    running = live.ai_engine
    ai_pause.toggle(cfg)
    monkeypatch.setattr(dictation_worker, "idle", lambda: False)
    _tick()
    assert live.ai_engine is running and _engine_process().poll() is None
    monkeypatch.setattr(dictation_worker, "idle", lambda: True)
    _tick()
    assert live.ai_engine is None


def test_while_paused_a_self_correction_is_typed_as_said(service):
    cfg = Settings(ai_corrections=True, remove_fillers=True)
    ai_pause.toggle(cfg)
    live.apply(cfg)
    assert dictation_text.clean_up("Um, order two boxes, no wait, three boxes.", True, live) \
        == "Order two boxes, no wait, three boxes."


@pytest.mark.parametrize("changed", [
    {"voice_editing": True},                    # the other option turned on
    {"ai_corrections": False, "voice_editing": True},
    {"ai_model": "small"},                      # another model picked, and downloaded
    {"model": "tiny", "auto_timeout_minutes": 2},           # Battery saver
])
def test_a_changed_setting_doesnt_resume_the_ai(service, changed):
    """Taking the memory back in the middle of a game is what the pause is
    there to stop."""
    cfg = Settings(ai_corrections=True)
    live.apply(cfg)
    ai_pause.toggle(cfg)
    _tick()
    live.apply(Settings(**{"ai_corrections": True, **changed}))
    _tick()
    assert live.ai_engine is None and live.ai_paused


def test_a_restarted_service_leaves_the_ai_paused_and_logs_why(service, caplog):
    """A Performance preset or an update restarts it: the settings are
    applied, the speech model loads, then the AI would start."""
    cfg = Settings(ai_corrections=True)
    ai_pause.toggle(cfg)
    live.apply(cfg, start_ai=False)
    with caplog.at_level("INFO", logger=live.logger.name):
        live.start_ai()
    assert live.ai_engine is None and live.ai_paused
    assert "The AI is paused from the menu" in caplog.text


class Login:
    """Logging in: the desktop makes the sockets of its display anew."""

    def __init__(self, kind, sockets):
        self.kind, self.sockets = kind, sockets

    def again(self, at):
        for socket in self.sockets:
            socket.unlink(missing_ok=True)
            socket.touch()
            os.utime(socket, (at, at))


@pytest.fixture(params=["wayland", "x11", "flatpak"])
def login(request, tmp_path, monkeypatch):
    """A first login, whose runtime folder stays for the next, as for a user
    with lingering on."""
    x11, runtime = tmp_path / "X11-unix", tmp_path / "run"
    x11.mkdir()
    runtime.mkdir(mode=0o700)
    monkeypatch.setattr(desktop_detect, "X11_SOCKETS", str(x11))
    monkeypatch.setenv("XDG_RUNTIME_DIR", str(runtime))
    monkeypatch.setenv("DISPLAY", ":0")
    sockets = [x11 / "X0"]
    if request.param != "x11":
        monkeypatch.setenv("WAYLAND_DISPLAY", "wayland-0")
        sockets.append(runtime / "wayland-0")
    if request.param == "flatpak":
        monkeypatch.setenv("FLATPAK_ID", "io.github.ronb1964.TuxTalk")
    login = Login(request.param, sockets)
    login.again(at=1000)
    return login


def test_the_pause_ends_with_the_login_where_its_folder_stays(service, login):
    """With lingering on, the runtime folder is there until the computer is
    turned off: an AI paused for one evening was still paused days later,
    and self-corrections typed as said without a word why."""
    cfg = Settings(ai_corrections=True)
    ai_pause.toggle(cfg)
    login.again(at=2000)
    assert ai_pause.state(cfg) == "on"
    live.apply(cfg)             # the service, started at the login
    assert live.ai_engine is not None and not live.ai_paused
    # Pausing it in this login works as in the last.
    ai_pause.toggle(cfg)
    assert ai_pause.state(cfg) == "paused"


def test_every_tuxtalk_process_of_one_login_sees_the_pause(login, monkeypatch):
    """The tray may be started by the desktop, by its extension or from a
    terminal, and Preferences by any of them: their session variables
    differ."""
    monkeypatch.setattr(ai_download, "is_installed", lambda setting=None: True)
    monkeypatch.delenv("XDG_SESSION_ID", raising=False)
    ai_pause.toggle(Settings(ai_corrections=True))
    monkeypatch.setenv("XDG_SESSION_ID", "7")
    assert ai_pause.is_paused()
    if login.kind == "flatpak":     # each start of the app has its own Wayland socket
        os.utime(login.sockets[1], (1500, 1500))
        assert ai_pause.is_paused()


def test_a_display_socket_gone_mid_session_doesnt_resume_the_ai(login, monkeypatch):
    """Something can clear /tmp while the X server runs on."""
    monkeypatch.setattr(ai_download, "is_installed", lambda setting=None: True)
    ai_pause.toggle(Settings(ai_corrections=True))
    for socket in login.sockets:
        socket.unlink()
    assert ai_pause.is_paused()


def test_turned_off_while_paused_the_ai_stays_off_when_resumed(service):
    cfg = Settings(ai_corrections=True)
    live.apply(cfg)
    ai_pause.toggle(cfg)
    _tick()
    live.apply(Settings())
    os.remove(ai_pause.path())
    _tick()
    assert live.ai_engine is None and not live.ai_paused


@pytest.mark.parametrize("settings, downloaded, shown", [
    ({}, True, "off"),
    ({"ai_corrections": True}, True, "on"),
    ({"voice_editing": True}, True, "on"),
    ({"ai_corrections": True}, False, "off"),   # a backup loaded on another computer
])
def test_the_menus_offer_the_pause_only_while_the_ai_can_run(monkeypatch, settings, downloaded,
                                                             shown):
    monkeypatch.setattr(ai_download, "is_installed", lambda setting=None: downloaded)
    cfg = Settings(**settings)
    assert ai_pause.state(cfg) == shown
    ai_pause.toggle(cfg)
    assert ai_pause.state(cfg) == ("paused" if shown == "on" else shown)
    # Nothing left behind to surprise whoever turns the AI on later.
    assert ai_pause.is_paused() == (shown == "on")
    ai_pause.toggle(cfg)
    assert ai_pause.state(cfg) == shown


def test_a_pause_that_cant_be_kept_leaves_the_menu_offering_it(monkeypatch, caplog):
    """No private runtime folder: the menu mustn't say paused with the AI
    still running."""
    def no_folder():
        raise OSError("not private")
    monkeypatch.setattr(ai_pause, "runtime_dir", no_folder)
    monkeypatch.setattr(ai_download, "is_installed", lambda setting=None: True)
    cfg = Settings(ai_corrections=True)
    ai_pause.toggle(cfg)
    assert ai_pause.state(cfg) == "on"
    assert "Could not pause the AI" in caplog.text


# --- over D-Bus, for the GNOME extension's item ------------------------------------------

def _bus_service(app):
    """The D-Bus service in front of *app*, with no bus; what's asked of the
    app runs at once."""
    from tuxtalk.tray import dbus_service
    svc = dbus_service.TuxTalkDBusService.__new__(dbus_service.TuxTalkDBusService)
    svc.app, svc.running_engine, svc.wake_state, svc.claimed_hotkeys = app, None, "off", []
    svc._dispatch = lambda method, *args: getattr(svc.app, method)(*args)
    return svc


@pytest.mark.parametrize("holder", ["tray", "service"])
def test_the_extension_pauses_the_ai_with_or_without_the_tray(monkeypatch, holder):
    """With no tray running the dictation service answers the extension."""
    from tuxtalk import config
    from tuxtalk.service.dbus import AppInstance
    from tuxtalk.tray import tray
    from tuxtalk.tray.dbus_app import TrayAppInstance
    monkeypatch.setattr(ai_download, "is_installed", lambda setting=None: True)
    cfg = Settings(ai_corrections=True)
    monkeypatch.setattr(config, "load_config", lambda: cfg)
    if holder == "tray":
        menu_tray = types.SimpleNamespace(_quitting=False, update_menu_display=lambda: None,
                                          is_service_running=lambda: True)
        menu_tray.toggle_ai_pause = lambda: tray.DictationTray.toggle_ai_pause(menu_tray)
        app = TrayAppInstance(menu_tray)
    else:
        app = AppInstance(cfg, None, None, None)
    svc = _bus_service(app)
    shown = [svc.GetStatus()["ai"]]
    for _click in range(2):
        svc.ToggleAiPause()
        shown.append(svc.GetStatus()["ai"])
    assert shown == ["on", "paused", "on"]
