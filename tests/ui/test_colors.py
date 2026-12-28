"""TuxTalk's windows take their colours from the desktop's theme, can be read
in it whether it's light or dark, and change with it while they're open."""
import gc
from collections import Counter

import gi
import pytest

gi.require_version("Gtk", "3.0")
from gi.repository import Gdk, Gtk  # noqa: E402

from gtk_colors import KDE_COLORS, contrast, drawn_again, named, shown_on, theme  # noqa: E402
from gtk_text import find, widgets  # noqa: E402
from tuxtalk.ui import colors, style as ui_style  # noqa: E402

# Themes' own colours: the window, what's written on it, a field.
THEMES = {
    "Breeze": ("#eff0f1", "#232629", "#ffffff"),
    "Breeze Dark": ("#202326", "#fcfcfc", "#141618"),
    "Adwaita": ("#f6f5f4", "#2e3436", "#ffffff"),
    "Adwaita Dark": ("#353535", "#eeeeec", "#2d2d2d"),
    "Yaru": ("#fafafa", "#3d3d3d", "#ffffff"),
    "Yaru Dark": ("#2c2c2c", "#f7f7f7", "#272727"),
}
ACCENTS = ("#000000", "#000080", "#613583", "#a51d2d", "#3daee9", "#3584e4", "#e95420", "#f6d32d")
GROUPS = ("dictation", "fixing", "editing", "apps", "keys", "sound")


def _named(name, accent="#3daee9"):
    """The theme *name*'s colours, on its windows as Breeze has them."""
    window, words, field = THEMES[name]
    return ("window { background-color: @theme_bg_color; color: @theme_fg_color; } "
            f"@define-color theme_bg_color {window}; @define-color theme_fg_color {words}; "
            f"@define-color theme_base_color {field}; "
            f"@define-color theme_selected_bg_color {accent};")


@pytest.fixture(autouse=True)
def colors_on_the_screen():
    assert ui_style.add_sheet("colors.css")


@pytest.mark.parametrize("name", THEMES)
@pytest.mark.parametrize("accent", ACCENTS)
def test_words_and_controls_can_be_seen_in_a_light_and_a_dark_theme(name, accent):
    """WCAG asks 4.5:1 of words and 3:1 of the edges that show a control."""
    with theme(_named(name, accent), KDE_COLORS):
        for behind in ("tt_window", "tt_card"):
            for words in ("text", "dim", "link", "good", "warning", "bad"):
                assert contrast(named(f"tt_{words}"), named(behind)) >= 4.5, (words, behind)
            for edge in ("edge", "mark"):
                assert contrast(named(f"tt_{edge}"), named(behind)) >= 3, (edge, behind)
        for behind in ("button", "button_hover", "chosen", "chosen_hover"):
            assert contrast(named("tt_text"), named(f"tt_{behind}")) >= 4.5, behind
        for group in GROUPS:
            for behind in (f"tt_{group}_band", "tt_window"):
                assert contrast(named(f"tt_{group}"), named(behind)) >= 4.5, (group, behind)


@pytest.fixture
def dark_or_light():
    """dark_or_light("Adwaita Dark"): the desktop changes to that theme."""
    settings = Gtk.Settings.get_default()
    # The desktop's own may not be installed here, and has no dark variant then.
    settings.set_property("gtk-theme-name", "Adwaita")

    def change(name):
        settings.set_property("gtk-application-prefer-dark-theme", name.endswith("Dark"))
        drawn_again()
    yield change
    for name in ("gtk-theme-name", "gtk-application-prefer-dark-theme"):
        settings.reset_property(name)


def _unreadable(window):
    """The words in *window*, shown or not, under 4.5:1 on what's behind
    them, but for what can't be used now."""
    found = []
    for label in widgets(window):
        if not isinstance(label, Gtk.Label) or not label.get_text().strip():
            continue
        style = label.get_style_context()
        if style.get_state() & Gtk.StateFlags.INSENSITIVE:
            continue
        number = colors.SPAN.search(label.get_label()) if label.get_use_markup() else None
        words = Gdk.RGBA()
        if number:
            words.parse(number[0])
        else:
            words = style.get_color(style.get_state())
        ratio = contrast(words, shown_on(label))
        if ratio < 4.5:
            found.append((label.get_text()[:40], round(ratio, 1)))
    return found


@pytest.mark.parametrize("first, then", [("Adwaita", "Adwaita Dark"), ("Adwaita Dark", "Adwaita")])
def test_open_preferences_follow_the_desktop_with_the_changes_made_in_them(
        prefs_window, dark_or_light, first, then):
    """A desktop turns dark in the evening, and light in the morning, under
    a window left open."""
    dark_or_light(first)
    prefs = prefs_window(model="tiny", device="cpu")
    prefs.update_config("beeps", not prefs.config["beeps"])
    prefs.system_tab._handle_update_result({"success": False, "error": "no network"}, Gtk.Button())
    assert _unreadable(prefs.window) == []
    behind = shown_on(prefs.window).to_string()
    dark_or_light(then)
    assert shown_on(prefs.window).to_string() != behind
    assert _unreadable(prefs.window) == []
    assert prefs.has_unapplied_changes()


@pytest.mark.parametrize("first, then", [("Breeze", "Breeze Dark"), ("Breeze Dark", "Breeze")])
def test_a_warning_follows_kdes_colours_changing_under_the_same_theme(first, then):
    """KDE keeps the theme's name and puts new colours over it."""
    window = Gtk.Window()
    label = Gtk.Label()
    window.add(label)
    with theme(_named(first), KDE_COLORS):
        label.set_markup(colors.colored("warning", "Can't type <b>yet</b>"))
        window.show_all()
        drawn_again()
        before = label.get_label()
        with theme(_named(then), KDE_COLORS + 1):
            drawn_again()
            assert label.get_label() != before
            assert label.get_text() == "Can't type yet"
            words = Gdk.RGBA()
            words.parse(colors.SPAN.search(label.get_label())[0])
            assert contrast(words, named("tt_window")) >= 4.5
    window.destroy()


@pytest.mark.parametrize("first, then", [("Adwaita", "Adwaita Dark"), ("Adwaita Dark", "Adwaita")])
def test_links_in_release_notes_follow_too(dark_or_light, first, then):
    from tuxtalk.help.notes_text import NotesView
    dark_or_light(first)
    notes = NotesView("Read [more](https://example.org)")
    window = Gtk.Window()
    window.add(notes.view)
    window.show_all()
    dark_or_light(then)
    link = notes.view.get_buffer().get_tag_table().lookup(next(iter(notes.links)))
    assert contrast(link.props.foreground_rgba, named("tt_card")) >= 4.5
    window.destroy()


def test_python_collects_no_garbage_while_the_open_windows_are_listed(dark_or_light, monkeypatch):
    """A collection there can free a window still in the list, a closed menu
    say, and the tray or the service was gone when the desktop turned dark."""
    collecting, list_windows = [], Gtk.Window.list_toplevels
    window = Gtk.Window()
    label = Gtk.Label()
    window.add(label)
    dark_or_light("Adwaita")
    label.set_markup(colors.colored("warning", "Can't type yet"))
    window.show_all()
    monkeypatch.setattr(Gtk.Window, "list_toplevels",
                        lambda: collecting.append(gc.isenabled()) or list_windows())
    before = label.get_label()
    dark_or_light("Adwaita Dark")
    assert label.get_label() != before
    assert collecting and not any(collecting)
    assert gc.isenabled()
    window.destroy()


def _pixels(window):
    """Every pixel of the Gtk.OffscreenWindow *window*, as (red, green, blue)."""
    picture = window.get_pixbuf()
    pixels, stride, step = picture.get_pixels(), picture.get_rowstride(), picture.get_n_channels()
    return [[tuple(pixels[at:at + 3])
             for at in range(y * stride, y * stride + picture.get_width() * step, step)]
            for y in range(picture.get_height())]


def _rgba(pixel):
    return Gdk.RGBA(*(part / 255 for part in pixel), 1)


@pytest.mark.parametrize("desktop", ["Adwaita", "Adwaita Dark"])
def test_the_hint_in_an_empty_text_box_can_be_read(dark_or_light, desktop):
    dark_or_light(desktop)
    window = Gtk.OffscreenWindow()
    # The focus is on the button: a box with it shows no hint.
    row = Gtk.Box()
    row.add(Gtk.Button(label="x"))
    box = Gtk.Entry(placeholder_text="MMMM")
    row.add(box)
    window.add(row)
    # Large, so that most of a letter isn't blended into what's behind it.
    with theme("entry { font-size: 40px; }", KDE_COLORS):
        window.show_all()
        drawn_again()
        place = box.get_allocation()
        inside = [color for line in _pixels(window)[place.y + 6:place.y + place.height - 6]
                  for color in line[place.x + 6:place.x + place.width - 6]]
    (behind, _count), (hint, _count) = Counter(inside).most_common(2)
    assert contrast(_rgba(hint), _rgba(behind)) >= 4.5
    window.destroy()


def test_colored_words_are_plain_without_a_screen(monkeypatch):
    monkeypatch.setattr(Gdk.Screen, "get_default", lambda: None)
    monkeypatch.setattr(colors, "_words", colors._ColoredWords())
    assert colors.colored("bad", "Failed") == "Failed"


@pytest.fixture
def theme_without_names(monkeypatch, tmp_path):
    """A desktop theme that gives its colours no names, as few do."""
    sheet = tmp_path / "share/themes/Nameless/gtk-3.0/gtk.css"
    sheet.parent.mkdir(parents=True)
    sheet.write_text("window { background-color: #222222; color: #eeeeee; }")
    monkeypatch.setenv("GTK_DATA_PREFIX", str(tmp_path))
    monkeypatch.setattr(ui_style, "_sheets_on_screen", set())
    settings = Gtk.Settings.get_default()
    settings.set_property("gtk-theme-name", "Nameless")
    yield
    settings.reset_property("gtk-theme-name")


def test_a_theme_that_names_no_colours_keeps_its_own_look(theme_without_names):
    """TuxTalk's are made of the theme's: words and backgrounds came out
    black, or not at all."""
    window = Gtk.OffscreenWindow()
    ui_style.use_tuxtalk_style(window)
    assert not window.get_style_context().has_class(ui_style.STYLE_CLASS)
    assert colors.colored("bad", "Failed") == "Failed"
    assert ui_style.desktop_accent_rgb() == ui_style.FALLBACK_ACCENT
    from tuxtalk.sound.mic_test import SegmentedVUMeter
    meter = SegmentedVUMeter(num_segments=2)
    window.add(meter)
    window.show_all()
    meter.set_value(0.5)
    drawn_again()
    line = _pixels(window)[10]
    assert line[20] == (0xee,) * 3 and line[-20] != line[20]
    window.destroy()


def test_the_indicators_system_accent_is_as_bright_on_a_dark_desktop(dark_or_light):
    """Adwaita's dark variant has a dark blue, for white words on it, which
    was hard to see on the dark the indicator is drawn on."""
    dark_or_light("Adwaita")
    accent = ui_style.desktop_accent_rgb()
    dark_or_light("Adwaita Dark")
    assert named("theme_selected_bg_color").to_string() != Gdk.RGBA(*accent, 1).to_string()
    assert ui_style.desktop_accent_rgb() == accent
    with theme("@define-color theme_selected_bg_color #ff0000;", KDE_COLORS):
        assert ui_style.desktop_accent_rgb() == (1, 0, 0)


def test_the_download_windows_button_text_and_state_can_be_read(dark_or_light):
    from tuxtalk.ui.download_progress_dialog import DownloadTask, UnifiedDownloadDialog
    dark_or_light("Adwaita Dark")
    window = UnifiedDownloadDialog(title="Downloading")
    task = DownloadTask("AI model", "2.7 GB", None)
    window.add_task(task)
    window._build_dialog()
    window._cancel_task(task)
    window.dialog.show_all()
    try:
        for desktop in ("Adwaita Dark", "Adwaita"):
            dark_or_light(desktop)
            assert _unreadable(window.dialog) == []
            assert find(window.dialog, Gtk.Label, "Downloading")
    finally:
        window.dialog.destroy()


@pytest.mark.parametrize("desktop", ["Adwaita", "Adwaita Dark"])
def test_the_level_meters_lights_can_be_told_from_the_dark_ones(dark_or_light, desktop):
    from tuxtalk.sound.mic_test import SegmentedVUMeter
    dark_or_light(desktop)
    meter = SegmentedVUMeter(num_segments=2)
    window = Gtk.OffscreenWindow()
    window.add(meter)
    window.show_all()
    meter.set_value(0.5)
    drawn_again()
    line = _pixels(window)[10]
    assert contrast(_rgba(line[20]), _rgba(line[-20])) >= 3
    window.destroy()
