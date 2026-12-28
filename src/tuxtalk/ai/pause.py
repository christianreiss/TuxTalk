"""The local AI paused from TuxTalk's menu: its server stops, so a game or
other heavy work gets the gigabytes it held on the graphics card, while the
settings of the features that use it stay as they are.

A pause is a file in the runtime folder, which the three processes that
need it share: the tray makes and removes it, the dictation service stops
and starts the server by it (live_settings.follow_ai_pause), and
Preferences says so beside the options. A pause outlasts a restart of the
dictation service or of TuxTalk (a Performance preset, an update), which
would else take the memory back in the middle of a game, and ends at
logout, so an AI paused for one evening isn't missed weeks later.

The folder itself can outlast the logout (a user with lingering on, the
fallback in /tmp), so the file says which login it was made in (_login)."""
import os

from tuxtalk.ai import download as ai_download
from tuxtalk.desktop import detect as desktop_detect
from tuxtalk.logger import setup_logger
from tuxtalk.single_instance import runtime_dir

logger = setup_logger(__name__)

# What the menus show (state).
OFF, ON, PAUSED = "off", "on", "paused"


def path() -> str:
    """The file a pause is kept in. Raises OSError when there's no private
    folder for it."""
    return os.path.join(runtime_dir(), "tuxtalk-ai-paused")


def _login() -> str:
    """What tells this login from the next one: its display's socket, made
    anew at each. "" when there's none to look at. Not XDG_SESSION_ID: a
    program the desktop starts through systemd can be without it (GNOME's
    shell is, and so the tray its extension starts), one from a terminal
    has it."""
    try:
        socket = os.stat(desktop_detect.display_socket(os.environ))
    except OSError:
        return ""
    return f"{socket.st_ino} {socket.st_mtime_ns}"


def is_paused() -> bool:
    """Whether the menu paused the AI since this login, whatever the settings
    say. A login that can't be told counts as the same one: the file of an X
    socket can go while the session runs, and a game keeps its memory."""
    try:
        with open(path()) as pause:
            paused_in = pause.read()
    except OSError:
        return False
    login = _login()
    return paused_in == login or not (paused_in and login)


def state(cfg) -> str:
    """What the menus show with the settings *cfg*: OFF while no feature that
    uses the AI is on or its files aren't here, when nothing runs to pause,
    else ON or PAUSED."""
    wanted = any(getattr(cfg, feature, False) for feature in ai_download.FEATURES)
    if not wanted or not ai_download.is_installed(cfg.ai_model):
        return OFF
    return PAUSED if is_paused() else ON


def toggle(cfg) -> None:
    """Pause the AI, or resume it: the menus' item. Nothing while it's OFF:
    the item is hidden then, and a pause left by a stray call would surprise
    whoever turns the AI on later."""
    now = state(cfg)
    if now == OFF:
        logger.info("Pausing the AI ignored: nothing that uses it is on")
        return
    try:
        if now == PAUSED:
            os.remove(path())
        else:
            with open(path(), "w") as pause:
                pause.write(_login())
    except OSError as e:
        logger.error(f"Could not {'resume' if now == PAUSED else 'pause'} the AI: {e}")
        return
    logger.info("AI resumed from the menu" if now == PAUSED else "AI paused from the menu")
