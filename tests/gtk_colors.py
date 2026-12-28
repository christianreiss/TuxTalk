"""The colours GTK draws a window's parts in, and a desktop's theme to draw
them with. They're read from the pixels: a colour asked of a style by name
(get_property) comes back as memory already freed with the PyGObject of
Ubuntu 22.04."""
import time
from contextlib import contextmanager

import cairo
import gi

gi.require_version("Gdk", "3.0")
gi.require_version("Gtk", "3.0")
from gi.repository import Gdk, Gtk  # noqa: E402

# Where KDE's GTK module puts the colours of the desktop's colour scheme, over
# the user's own stylesheet.
KDE_COLORS = Gtk.STYLE_PROVIDER_PRIORITY_USER + 1
_WIDTH, _HEIGHT, _AROUND = 60, 30, 4


def drawn(style, state, x, y):
    """The colour at *x*, *y* of a box 60 by 30 pixels drawn in *style* and
    *state*; -1 is just beside it."""
    surface = cairo.ImageSurface(cairo.FORMAT_ARGB32, _WIDTH + 2 * _AROUND, _HEIGHT + 2 * _AROUND)
    context = cairo.Context(surface)
    # A style made for a CSS node, not a widget's, has the state already, and
    # save() would empty it.
    changed = style.get_state() != state
    if changed:
        style.save()
        style.set_state(state)
    for render in (Gtk.render_background, Gtk.render_frame):
        render(style, context, _AROUND, _AROUND, _WIDTH, _HEIGHT)
    if changed:
        style.restore()
    surface.flush()
    at = (_AROUND + y) * surface.get_stride() + 4 * (_AROUND + x)
    blue, green, red, alpha = bytes(surface.get_data())[at:at + 4]
    # Cairo keeps a colour multiplied by its alpha.
    return Gdk.RGBA(*(part / (alpha or 1) for part in (red, green, blue)), alpha / 255)


def background(style, state=Gtk.StateFlags.NORMAL):
    return drawn(style, state, _WIDTH // 2, _HEIGHT // 2)


def shown_on(widget):
    """The background *widget*'s text is drawn on: its own, or the nearest
    widget's around it that has one."""
    while widget is not None:
        color = background(widget.get_style_context())
        if color.alpha > 0.5:
            return color
        widget = widget.get_parent()
    raise AssertionError("nothing under it has a background")


def contrast(one, other):
    """WCAG's contrast ratio of two Gdk.RGBAs."""
    def luminance(color):
        linear = [c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4
                  for c in (color.red, color.green, color.blue)]
        return 0.2126 * linear[0] + 0.7152 * linear[1] + 0.0722 * linear[2]
    light, dark = sorted((luminance(one), luminance(other)), reverse=True)
    return (light + 0.05) / (dark + 0.05)


def font(widget):
    """The size and weight *widget*'s words are drawn in."""
    shown = widget.get_pango_context().get_font_description()
    return shown.get_size(), shown.get_weight()


def named(color):
    """The colour colors.css or the theme calls *color*, as a Gdk.RGBA."""
    found, rgba = Gtk.Label().get_style_context().lookup_color(color)
    assert found, f"no colour is called {color}"
    return rgba


@contextmanager
def theme(css, priority=Gtk.STYLE_PROVIDER_PRIORITY_SETTINGS):
    """The desktop's theme with *css* added, for as long as this is open."""
    provider = Gtk.CssProvider()
    provider.load_from_data(css.encode())
    screen = Gdk.Screen.get_default()
    Gtk.StyleContext.add_provider_for_screen(screen, provider, priority)
    try:
        yield
    finally:
        Gtk.StyleContext.remove_provider_for_screen(screen, provider)


def drawn_again():
    """Let the windows on the screen draw themselves anew: GTK gives them a
    changed theme with their next frame."""
    end = time.monotonic() + 0.2
    while Gtk.events_pending() or time.monotonic() < end:
        Gtk.main_iteration_do(False)
