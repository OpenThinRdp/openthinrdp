"""The title bar of the windows that are not full screen and draw no frame of their own: the title, drag to move, a
button to close. A GTK window of the kiosk in its style, kept right above its window by the manager. No button to
minimize: a window put away could not be brought back."""

from collections.abc import Callable
from typing import TYPE_CHECKING

import gi

gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
gi.require_version("GdkX11", "3.0")
from gi.repository import Gdk, GdkX11, Gtk, Pango  # noqa: E402

from ..screens.style import dp  # noqa: E402
from ..screens.widgets import row, styled  # noqa: E402

if TYPE_CHECKING:
    from .geometry import Rect
    from .manager import Manager
    from .window import Window

HEIGHT = 34  # at 100%


class Bar:
    def __init__(self, manager: "Manager", window: "Window") -> None:
        self.manager, self.number, self.at = manager, window.id, window.at
        self.grabbed: tuple[float, float] | None = None  # the pointer within the window when the drag began
        self.label = Gtk.Label(label=window.title, ellipsize=Pango.EllipsizeMode.END, xalign=0, hexpand=True)
        close = Gtk.Button(label="✕", can_focus=False)
        close.connect("clicked", lambda _: self._ask(manager.close))
        drag = Gtk.EventBox()
        drag.add(self.label)
        drag.connect("button-press-event", self._press)
        drag.connect("button-release-event", self._release)
        drag.connect("motion-notify-event", self._motion)
        self.window = Gtk.Window(type=Gtk.WindowType.POPUP)
        self.window.add(styled(row(drag, close, gap=8), "wmbar"))
        self.window.get_child().show_all()
        self.window.realize()
        self.id = GdkX11.X11Window.get_xid(self.window.get_window())

    def _ask(self, action: Callable[[int], None]) -> None:
        action(self.number)
        self.manager.pump()

    def _press(self, _: Gtk.Widget, event: Gdk.EventButton) -> bool:
        if event.button == Gdk.BUTTON_PRIMARY:
            self.grabbed = (event.x_root - self.at.x, event.y_root - self.at.y)
        self._ask(self.manager.activate)
        return True

    def _release(self, *_: object) -> bool:
        self.grabbed = None
        return True

    def _motion(self, _: Gtk.Widget, event: Gdk.EventMotion) -> bool:
        if self.grabbed:
            self.manager.drag(self.number, int(event.x_root - self.grabbed[0]), int(event.y_root - self.grabbed[1]))
            self.manager.pump()
        return True

    def title(self, text: str) -> None:
        self.label.set_text(text)

    def place(self, at: "Rect") -> None:
        """Over the window at AT; there, for the X server too, when this returns (the manager restacks it at once)."""
        self.at = at
        self.window.set_size_request(at.width, dp(HEIGHT))
        self.window.resize(at.width, dp(HEIGHT))
        self.window.move(at.x, at.y - dp(HEIGHT))
        self.window.show()
        self.window.get_display().sync()

    def destroy(self) -> None:
        self.window.destroy()


class Bars:
    @property
    def height(self) -> int:
        return dp(HEIGHT)

    def make(self, manager: "Manager", window: "Window") -> Bar:
        return Bar(manager, window)
