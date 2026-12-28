"""Whether the desktop is light or dark, for GTK 3.

GTK 3 draws its windows in the theme the desktop names, and changes them when
that name or the theme's colours change (KDE, Cinnamon, Xfce, Ubuntu's GNOME).
GNOME's own Dark setting, and COSMIC's, is another thing: GTK 3 doesn't know
it, and a window would stay light on a dark desktop. The Settings portal has
it, in the Flatpak too, and says when it changes.
"""
import gi

gi.require_version("Gtk", "3.0")
from gi.repository import Gio, GLib, Gtk

from tuxtalk.logger import setup_logger

logger = setup_logger(__name__)

_NAME = "org.freedesktop.portal.Desktop"
_PATH = "/org/freedesktop/portal/desktop"
_INTERFACE = "org.freedesktop.portal.Settings"
_APPEARANCE = "org.freedesktop.appearance"
_KEY = "color-scheme"
_DARK, _LIGHT = 1, 2       # 0 is no preference


class _DesktopTheme:
    """The portal's answer, asked for once in a process and followed."""

    def __init__(self):
        self._bus = None        # kept, or the subscription ends with it

    def follow(self):
        """Draw this process's windows dark or light as the desktop asks.
        The portal is asked without waiting for it, and may answer as late as
        it likes: at login a slow computer can take half a minute to start it."""
        if self._bus is not None or Gtk.Settings.get_default() is None:
            return
        try:
            self._bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
        except GLib.Error as e:
            logger.info(f"No session bus to ask whether the desktop is dark: {e.message}")
            return
        self._bus.signal_subscribe(_NAME, _INTERFACE, "SettingChanged", _PATH, _APPEARANCE,
                                   Gio.DBusSignalFlags.NONE, self._on_changed)
        self._bus.call(_NAME, _PATH, _INTERFACE, "ReadAll", GLib.Variant("(as)", ([_APPEARANCE],)),
                       GLib.VariantType("(a{sa{sv}})"), Gio.DBusCallFlags.NONE,
                       GLib.MAXINT, None, self._on_answer)     # MAXINT: no time limit

    def _on_answer(self, bus, result):
        try:
            settings, = bus.call_finish(result).unpack()
        except GLib.Error as e:
            logger.info(f"No portal says whether the desktop is dark: {e.message}")
            return
        _apply(settings.get(_APPEARANCE, {}).get(_KEY))

    def _on_changed(self, _bus, _sender, _path, _interface, _signal, parameters):
        _namespace, key, value = parameters.unpack()
        if key == _KEY:
            _apply(value)


def _apply(scheme):
    """Draw every window of this process, the open ones too, in the theme's
    dark or light variant as *scheme* says, or as GTK's own settings have it
    for a desktop without a preference. A theme that is dark by itself stays
    dark."""
    settings = Gtk.Settings.get_default()
    if scheme in (_DARK, _LIGHT):
        settings.set_property("gtk-application-prefer-dark-theme", scheme == _DARK)
    else:
        settings.reset_property("gtk-application-prefer-dark-theme")


follow = _DesktopTheme().follow
