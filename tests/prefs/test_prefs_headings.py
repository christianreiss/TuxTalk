"""Preferences' headings and cards stand out from the settings in them.

Plain bold headings ran together with the settings, so a page read as a
blur of words. Every card's title is drawn by prefs_tab.Page.card, every
small heading by prefs_tab.subheading, and each setting's name and the line
saying what it does by prefs_tab.setting, all with style classes that
prefs_style.css colours and sizes.
"""

from gi.repository import Gtk
from gtk_colors import contrast, font, shown_on
from gtk_text import widgets
from tuxtalk.ui.style import Fold

SECTION_TITLES = ("Dictation keys", "Language", "Speech model", "Start-up and power",
                  "Microphone", "While you dictate", "Typing your words", "Fine-tuning",
                  "Your Words", "Snippets", "Editing by voice", "Controlling your computer",
                  "Seeing your words as you talk", "Your Dictation Stats", "System check",
                  "Updates", "Backup")
SUBHEADINGS = ("Formatting", "Inserting text", "Accessibility", "Privacy", "AI",
               "Graphics card", "Typing setup", "GNOME extension", "Earlier settings",
               "Words per day, last 2 weeks")


def _labels_with(widget, style):
    """The text of every label under *widget* with the style class *style*."""
    found = []
    if isinstance(widget, Gtk.Label) and widget.get_style_context().has_class(style):
        found.append(widget.get_text())
    if isinstance(widget, Gtk.Container):
        for child in widget.get_children():
            found += _labels_with(child, style)
    return found


def test_every_section_title_and_small_heading_has_its_style(prefs_window, monkeypatch):
    # Accessibility shows only where the desktop has the switch.
    from tuxtalk.desktop import a11y_switch
    monkeypatch.setattr(a11y_switch, "is_on", lambda: False)
    window = prefs_window().window
    titles = _labels_with(window, "section-title")
    assert [t for t in SECTION_TITLES if t not in titles] == []
    subheadings = _labels_with(window, "subheading")
    assert [h for h in SUBHEADINGS if h not in subheadings] == []


def _first(window, style):
    return next(w for w in widgets(window) if w.get_style_context().has_class(style))


def _stands_out(widget):
    """How far *widget*'s words stand out from what's behind them."""
    return contrast(widget.get_style_context().get_color(Gtk.StateFlags.NORMAL), shown_on(widget))


def test_a_title_is_larger_and_bolder_than_the_settings_under_it(prefs_window):
    window = prefs_window().window
    title, name, line = (_first(window, style) for style in (
        "section-title", "setting-name", "setting-description"))
    size, weight = font(title)
    assert size > font(name)[0] and weight > font(name)[1]
    assert font(name)[0] > font(line)[0] and font(name)[1] > font(line)[1]
    assert _stands_out(name) > _stands_out(line)


def test_a_small_heading_is_bolder_than_the_settings_and_has_a_line_under_it(prefs_window):
    """Bold alone ran together with the settings around it."""
    heading = _first(prefs_window().window, "subheading")
    beside = Gtk.Label(label="Period at the end")
    heading.get_parent().add(beside)
    assert font(heading)[1] > font(beside)[1]
    assert heading.get_style_context().get_border(Gtk.StateFlags.NORMAL).bottom >= 1


def test_a_card_is_set_apart_by_its_background_alone(prefs_window):
    window = prefs_window().window
    card = _first(window, "prefs-card")
    assert contrast(shown_on(card), shown_on(window)) > 1.03
    edge = card.get_style_context().get_border(Gtk.StateFlags.NORMAL)
    assert (edge.top, edge.right, edge.bottom, edge.left) == (0, 0, 0, 0)


def test_every_setting_in_a_card_says_what_it_does(prefs_window, monkeypatch):
    """The line under each setting is what makes a tab readable at a glance."""
    from tuxtalk.desktop import a11y_switch
    monkeypatch.setattr(a11y_switch, "is_on", lambda: False)
    window = prefs_window().window
    # Outside the folds: in one, a name is often all a setting needs.
    names = [w for w in widgets(window) if w.get_style_context().has_class("setting-name")
             and w.get_ancestor(Fold) is None]
    assert len(names) >= 15
    for name in names:
        line = name.get_parent().description
        assert line.get_text(), name
