"""prefs_style.css must actually reach the widgets it styles.

In GTK3 a provider attached to a *window's* style context does not reach that
window's children — measured with a real widget: a child button kept the theme
default (50,50,50) under a window-scoped provider that set it red, and took the
colour correctly from a screen-wide one. Window-scoped, every rule in the file
except `window` silently does nothing.

So two things are required, and BOTH matter:

  1. install the provider screen-wide, so it reaches child widgets at all
  2. scope every selector to .talktype-prefs, so it styles only the windows
     that carry the class (Preferences and Help, ui_style.use_tuxtalk_style)
     and no other GTK window in the process

Half of this is worse than none: screen-wide with unscoped selectors would
repaint unrelated windows.
"""

import re
import time

import pytest
from conftest import unscoped_selectors
from gtk_colors import background, contrast, drawn, font, named, shown_on, theme
from places import SRC

CSS = SRC / "prefs_style.css"

SCOPE_CLASS = "talktype-prefs"


def test_every_selector_is_scoped_to_the_prefs_window():
    """An unscoped selector would repaint unrelated windows in this process."""
    unscoped = unscoped_selectors(CSS.read_text(), SCOPE_CLASS)
    assert not unscoped, (
        f"These selectors are not scoped to .{SCOPE_CLASS}, so once the "
        f"provider is installed screen-wide they would restyle every GTK "
        f"window in the process: {unscoped}"
    )


@pytest.mark.parametrize("css, unscoped", [
    (".talktype-prefs label, button { color: red; }", ["button"]),
    ("* { color: red; }", ["*"]),
    (".talktype-prefs-old label { color: red; }", [".talktype-prefs-old label"]),
    ("window:not(.talktype-prefs) { color: red; }", ["window:not(.talktype-prefs)"]),
    ("window.talktype-prefs { color: red; }", []),
    ("window.talktype-prefs:not(.dialog) label { color: red; }", []),
])
def test_the_scope_check_catches_each_unscoped_selector(css, unscoped):
    assert unscoped_selectors(css, SCOPE_CLASS) == unscoped


def test_stylesheet_reaches_the_widgets_inside_the_window(prefs_window):
    """A window-scoped provider never reaches child widgets: a button would
    keep the theme's padding instead of the sheet's."""
    from gi.repository import Gtk
    from gtk_text import find
    style = find(prefs_window().window, Gtk.Button, "Test Hotkeys").get_style_context()
    assert style.get_padding(Gtk.StateFlags.NORMAL).left == 14


def test_every_color_the_stylesheet_names_is_one_of_colors_css(prefs_window):
    """GTK draws a colour it doesn't know as if the rule weren't there."""
    named = set(re.findall(r"@(tt_\w+)", CSS.read_text()))
    look = prefs_window().window.get_style_context()
    assert named and [name for name in sorted(named) if not look.lookup_color(name)[0]] == []


def test_prefs_window_carries_the_scope_class(prefs_window):
    """Without the class, every scoped selector matches nothing."""
    assert prefs_window().window.get_style_context().has_class(SCOPE_CLASS)


def test_stylesheet_parses():
    """A syntax error would silently drop the rest of the file."""
    from gi.repository import Gtk

    provider = Gtk.CssProvider()
    try:
        provider.load_from_path(str(CSS))
    except Exception as exc:  # GLib.Error
        pytest.fail(f"prefs_style.css does not parse: {exc}")


def _node(widget, names, state):
    """The style in *state* of the parts *names* of *widget*, each in the one
    before: a tab and a scrollbar's slider are CSS nodes, not widgets."""
    from gi.repository import Gtk
    path = widget.get_path().copy()
    for name in names:
        path.iter_set_object_name(path.append_type(Gtk.Widget), name)
    style = Gtk.StyleContext()
    style.set_screen(widget.get_screen())
    style.set_path(path)
    style.set_state(state)
    return style


def _tab(notebook, state):
    return _node(notebook, ("header", "tabs", "tab"), state)


def test_every_tab_has_a_line_of_its_own_not_only_the_open_one(prefs_window):
    """Closed tabs drew no edge at all, so on Breeze dark the row read as
    words run together, not tabs."""
    from gi.repository import Gtk
    notebook = prefs_window().notebook
    for state in (Gtk.StateFlags.NORMAL, Gtk.StateFlags.CHECKED):
        tab = _tab(notebook, state)
        assert tab.get_border(state).bottom >= 1
        line = drawn(tab, state, 30, 29)
        assert line.alpha == 1 and contrast(line, shown_on(notebook)) >= 1.5
        assert tab.get_margin(state).left + tab.get_margin(state).right >= 2


def test_the_words_of_the_tabs_keep_their_place_when_another_is_opened(prefs_window):
    """The open tab's words were bolder, and so wider, than the closed ones':
    the row shifted with every click."""
    from gi.repository import Gtk

    def room(state):
        tab = _tab(notebook, state)
        sides = [getattr(tab, f"get_{part}")(state) for part in ("margin", "border", "padding")]
        return [(side.top, side.right, side.bottom, side.left) for side in sides]
    notebook = prefs_window().notebook
    assert room(Gtk.StateFlags.NORMAL) == room(Gtk.StateFlags.CHECKED)
    opened, closed = (notebook.get_tab_label(notebook.get_nth_page(number)) for number in (0, 1))
    assert font(opened) == font(closed)


def test_the_open_tabs_words_stand_out_more_than_the_others(prefs_window):
    from gi.repository import Gtk
    notebook = prefs_window().notebook
    opened, closed = (
        contrast(notebook.get_tab_label(notebook.get_nth_page(number)).get_style_context()
                 .get_color(Gtk.StateFlags.NORMAL), shown_on(notebook)) for number in (0, 1))
    assert opened > closed


# Desktop accents from black through dark ones to the light yellow.
ACCENTS = ["#000000", "#000080", "#1c2b5a", "#613583", "#a51d2d", "#3daee9", "#f6d32d"]


@pytest.mark.parametrize("accent", ACCENTS)
def test_links_are_readable_whatever_the_accent(prefs_window, accent):
    """A navy or dark purple desktop accent was 1.2:1 to 2.3:1 on
    Preferences' background: hard to read. WCAG asks 4.5:1 for text."""
    from gi.repository import Gtk
    window = prefs_window().window
    link = next(w for w in _all_widgets(window) if isinstance(w, Gtk.LinkButton)).get_child()
    with theme(f"@define-color theme_selected_bg_color {accent};"):
        text = link.get_style_context().get_color(Gtk.StateFlags.NORMAL)
        assert contrast(text, shown_on(link)) >= 4.5


@pytest.mark.parametrize("accent", ACCENTS)
def test_the_line_under_the_open_tab_shows_whatever_the_accent(prefs_window, accent):
    """It says which tab is open: WCAG asks 3:1 of such a part."""
    from gi.repository import Gtk
    prefs = prefs_window()
    opened = Gtk.StateFlags.CHECKED
    with theme(f"@define-color theme_selected_bg_color {accent};"):
        line = drawn(_tab(prefs.notebook, opened), opened, 30, 29)
        assert contrast(line, shown_on(prefs.notebook)) >= 3


@pytest.mark.parametrize("state", ["NORMAL", "PRELIGHT"])
def test_the_scrollbars_slider_shows_on_the_page_and_on_a_list(prefs_window, state):
    from gi.repository import Gtk
    window = prefs_window().window
    state = getattr(Gtk.StateFlags, state)
    slider = background(_node(window, ("scrollbar", "trough", "slider"), state), state)
    for page in ("tt_window", "tt_card"):
        assert slider.alpha == 1 and contrast(slider, named(page)) >= 3


def test_the_button_to_go_on_with_stands_out_in_a_window_of_any_look(prefs_window):
    """Continue, OK, Report a Problem: a tint of the accent, in the windows
    with TuxTalk's own look and in the others."""
    from gi.repository import Gtk
    look, others = prefs_window().window, Gtk.Window()
    for window in (look, others):
        button = Gtk.Button(label="Continue")
        button.get_style_context().add_class("suggested-action")
        if window is look:
            next(w for w in _all_widgets(look) if isinstance(w, Gtk.Grid)).add(button)
        else:
            window.add(button)
        assert contrast(background(button.get_style_context()), named("tt_chosen")) < 1.02
    others.destroy()


@pytest.mark.parametrize("kind", ["suggested-action", "destructive-action"])
def test_a_button_that_cant_be_used_yet_looks_like_it(prefs_window, kind):
    """Always Fix This before a word is picked, in Preferences' look and in
    a window without it."""
    from gi.repository import Gtk
    off = Gtk.StateFlags.INSENSITIVE
    look, others = prefs_window().window, Gtk.Window()
    grid = next(w for w in _all_widgets(look) if isinstance(w, Gtk.Grid))
    others.add(Gtk.Grid())
    for around in (grid, others.get_child()):
        button, plain = Gtk.Button(label="Always fix this"), Gtk.Button(label="Close")
        button.get_style_context().add_class(kind)
        for each in (button, plain):
            each.set_sensitive(False)
            around.add(each)
        greyed = [(background(each.get_style_context(), off).to_string(),
                   each.get_style_context().get_color(off).to_string()) for each in (button, plain)]
        assert greyed[0] == greyed[1]
        button.set_sensitive(True)
        assert background(button.get_style_context()).to_string() != greyed[0][0]
    others.destroy()


def test_a_light_themes_shadows_leave_no_white_edges(prefs_window):
    """Breeze under KDE's light colours draws light edges, most of them as
    shadows, which stayed on this dark window: a white line on every button
    and dropdown, under the tabs and beside the scrollbar."""
    prefs = prefs_window()
    for tab in ("dictation", "sound"):
        prefs.select_tab(tab)
        plain = _picture(prefs.window)
        with theme("notebook, header, tab, button, entry, spinbutton, check, trough, slider "
                   "{ box-shadow: inset 0 0 0 1px white; } "
                   "scrollbar { border-left: 1px solid white; }"):
            assert _picture(prefs.window) == plain, tab


def test_the_focus_is_marked_once_and_a_found_setting_stays_outlined(prefs_window):
    """A theme's shadow on the focused control gives way to TuxTalk's ring
    (test_prefs_keyboard_focus.py). The search's outline is a shadow too, on
    a control that has lost the focus as well."""
    from gi.repository import Gdk, Gtk
    window = prefs_window().window
    focused, red = Gtk.StateFlags.FOCUSED, Gdk.RGBA(1, 0, 0, 1)

    def first(kind):
        return next(w for w in _all_widgets(window) if isinstance(w, kind))
    with theme("*:focus { box-shadow: inset 0 0 0 9px red; }"):
        tick = _node(first(Gtk.CheckButton), ("check",), focused)
        assert not drawn(tick, focused, 5, 15).equal(red)
        for kind in (Gtk.Button, Gtk.Entry, Gtk.SpinButton):
            style = first(kind).get_style_context()
            assert not drawn(style, focused, 5, 15).equal(red), kind
            style.add_class("prefs-found")
            outline = drawn(style, Gtk.StateFlags.NORMAL, -1, 15)
            assert contrast(outline, named("tt_mark")) < 1.02, kind


def _picture(window):
    """The bytes of *window* as it's drawn now. GTK draws nothing until it has
    laid the window out, in a frame that can come after its last event."""
    import cairo
    from gtk_keys import settle
    deadline = time.monotonic() + 5
    while True:
        settle()
        surface = cairo.ImageSurface(cairo.FORMAT_RGB24, window.get_allocated_width(),
                                     window.get_allocated_height())
        window.draw(cairo.Context(surface))
        drawn_now = bytes(surface.get_data())
        if any(drawn_now):
            return drawn_now
        assert time.monotonic() < deadline, "the window was never drawn"


def _all_widgets(widget):
    """*widget* and everything inside it, including notebook pages not shown."""
    yield widget
    if hasattr(widget, "get_children"):
        for child in widget.get_children():
            yield from _all_widgets(child)
