"""Words in TuxTalk's colours: a warning in amber, "ready" in green, a hint
in grey.

colors.css names the colours and takes them from the desktop's theme, but
Pango's markup knows a colour only by its number. colored() writes in the
number a name has now, and when the theme changes under an open window (a
desktop that turns dark in the evening), the words on the screen follow.
"""
import re

import gi

gi.require_version("Gtk", "3.0")
from gi.repository import GLib, GObject, Gtk

from tuxtalk.ui.style import add_sheet, theme_color, toplevels

# colors.css's names for words, without their tt_.
_NAMES = ("dim", "good", "warning", "bad", "link")
# The number in a span colored() wrote.
SPAN = re.compile(r'(?<=<span color=")#[0-9a-f]{6}(?=">)')


def rgba(name):
    """The colour colors.css calls tt_*name*, in the theme there is now: for
    what's drawn. None without a screen to have a theme, or in one that
    doesn't name the colours it's made of."""
    return theme_color(f"tt_{name}") if add_sheet("colors.css") else None


def number(name):
    """That colour as Pango writes it (#6db896), "" if there is none."""
    color = rgba(name)
    if color is None:
        return ""
    return "#" + "".join(f"{round(part * 255):02x}"
                         for part in (color.red, color.green, color.blue))


def colored(name, markup):
    """*markup* in the colour called *name*: "dim", "good", "warning", "bad"
    or "link". Plain if the theme has none."""
    value = _words.number_of(name)
    return f'<span color="{value}">{markup}</span>' if value else markup


class _ColoredWords:
    """The words colored() wrote, which get new numbers when the theme
    changes."""

    def __init__(self):
        self._names = {}        # each number written, in any theme there was: its name
        self._shown = None      # every name's number in the theme last seen

    def number_of(self, name):
        """The number to write for *name*, "" if there is none. The first one
        asked for starts watching the theme: one hook for the process, which
        hears of every widget whose look changes."""
        value = number(name)
        if value:
            self._names[value] = name
            if self._shown is None:
                self._shown = [number(each) for each in _NAMES]
                GObject.add_emission_hook(Gtk.Widget, "style-updated", self._on_style_updated)
        return value

    def _on_style_updated(self, widget, *_args):
        """*widget* looks different: a button under the pointer, a window
        that lost the focus, or every window when the theme changed. Only
        then are the colours new, and the words looked through, but not in
        the middle of GTK's own update of the windows."""
        if isinstance(widget, Gtk.Window):
            now = [number(name) for name in _NAMES]
            if now != self._shown:
                self._shown = now
                GLib.idle_add(self._recolor)
        return True     # keep the hook

    def _recolor(self):
        """Write today's numbers into every label."""
        for window in toplevels():
            for label in _labels(window):
                markup = label.get_label()
                recolored = SPAN.sub(self._todays, markup)
                if recolored != markup:
                    label.set_markup(recolored)
        return False    # once

    def _todays(self, written):
        """The number to write instead of the one matched as *written*:
        the same where the new theme has none."""
        name = self._names.get(written[0])
        return (name and self.number_of(name)) or written[0]


_words = _ColoredWords()


def _labels(widget):
    """Every label with markup in *widget*."""
    if isinstance(widget, Gtk.Label) and widget.get_use_markup():
        yield widget
    if isinstance(widget, Gtk.Container):
        for child in widget.get_children():
            yield from _labels(child)
