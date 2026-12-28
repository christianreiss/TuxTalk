"""TuxTalk is dark on a dark desktop and light on a light one, and changes
with it. GTK 3 follows a theme's name by itself, but not GNOME's and COSMIC's
Dark setting, which the settings portal has."""
import time

import gi
import pytest

gi.require_version("Gtk", "3.0")
from gi.repository import Gtk  # noqa: E402

from gtk_keys import settle  # noqa: E402
from tuxtalk.ui.desktop_theme import _DesktopTheme  # noqa: E402

NO_PREFERENCE, DARK, LIGHT = 0, 1, 2


@pytest.fixture(autouse=True)
def the_themes_own_light_or_dark():
    yield
    Gtk.Settings.get_default().reset_property("gtk-application-prefer-dark-theme")


def _is_dark():
    return Gtk.Settings.get_default().get_property("gtk-application-prefer-dark-theme")


def _becomes(dark):
    """Whether GTK draws dark (or light) within a few seconds."""
    end = time.monotonic() + 5
    while _is_dark() != dark and time.monotonic() < end:
        settle()
        time.sleep(0.01)
    return _is_dark() == dark


def test_a_dark_desktop_gets_a_dark_tuxtalk(settings_portal):
    settings_portal(DARK)
    _DesktopTheme().follow()
    assert _becomes(dark=True)


@pytest.mark.parametrize("day", [NO_PREFERENCE, LIGHT])
def test_tuxtalk_follows_a_desktop_that_turns_dark_and_light_again(settings_portal, day):
    desktop = settings_portal(day)
    following = _DesktopTheme()
    following.follow()
    assert _becomes(dark=False)
    for _day in range(2):
        desktop.set(DARK)
        assert _becomes(dark=True)
        desktop.set(day)
        assert _becomes(dark=False)


def test_a_desktop_without_the_portal_keeps_its_themes_own():
    """No portal answers on the tests' bus: TuxTalk neither waits nor changes."""
    began = time.monotonic()
    _DesktopTheme().follow()
    assert time.monotonic() - began < 1
    settle()
    assert not _is_dark()
