"""The local AI paused from TuxTalk's menu: its server stops, so a game or
other heavy work gets the gigabytes it held on the graphics card, while the
settings of the features that use it stay as they are.

A pause is a file in the runtime folder, which the three processes that
need it share: the tray makes and removes it, the dictation service stops
and starts the server by it (live_settings.follow_ai_pause), and
Preferences says so beside the options. Kept there, a pause outlasts a
restart of the dictation service or of TuxTalk (a Performance preset, an
update), which would else take the memory back in the middle of a game,
and ends at logout, so an AI paused for one evening isn't missed weeks
later."""
import os

from tuxtalk.ai import download as ai_download
from tuxtalk.logger import setup_logger
from tuxtalk.single_instance import runtime_dir

logger = setup_logger(__name__)

# What the menus show (state).
OFF, ON, PAUSED = "off", "on", "paused"


def path() -> str:
    """The file that is there while the AI is paused. Raises OSError when
    there's no private folder for it."""
    return os.path.join(runtime_dir(), "tuxtalk-ai-paused")


def is_paused() -> bool:
    """Whether the menu paused the AI, whatever the settings say."""
    try:
        return os.path.exists(path())
    except OSError:
        return False        # toggle couldn't have made one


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
            with open(path(), "w"):
                pass
    except OSError as e:
        logger.error(f"Could not {'resume' if now == PAUSED else 'pause'} the AI: {e}")
        return
    logger.info("AI resumed from the menu" if now == PAUSED else "AI paused from the menu")
