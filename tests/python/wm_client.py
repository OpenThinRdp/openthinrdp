"""A program with windows for test_wm.py: it opens and changes them as told on its input (one JSON list a line:
command, name, options) and says on its output what reaches them."""

import json
import os
import sys
from typing import Any

import gi

gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
gi.require_version("GdkX11", "3.0")
from gi.repository import Gdk, GdkX11, GLib, Gtk

windows: dict[str, Gtk.Window] = {}
unread = bytearray()  # the start of a command not whole yet


def say(*words: object) -> None:
    print(*words, flush=True)


def _delete(name: str, ignore: bool) -> bool:
    say("delete", name)
    if not ignore:
        windows.pop(name).destroy()
    return True


def open_window(
    name: str, at: tuple[int, int] | None = None, size: tuple[int, int] = (400, 300), **options: Any
) -> None:
    """AT where it asks to be (nowhere: the manager decides)."""
    window = windows[name] = Gtk.Window(title=name, decorated=options.get("decorated", True))
    if at:
        window.move(*at)
    window.set_default_size(*size)
    if parent := options.get("parent"):
        window.set_transient_for(windows[parent])
        window.set_type_hint(Gdk.WindowTypeHint.DIALOG)
        window.set_modal(options.get("modal", False))
    window.set_keep_below(options.get("below", False))
    window.add_events(Gdk.EventMask.SCROLL_MASK | Gdk.EventMask.BUTTON_PRESS_MASK)

    def key_pressed(_: Gtk.Widget, key: Gdk.EventKey) -> bool:
        say("key", name, Gdk.keyval_name(key.keyval))
        return True  # taken

    window.connect("key-press-event", key_pressed)
    window.connect("button-press-event", lambda *_: say("click", name))
    window.connect("scroll-event", lambda *_: say("wheel", name))
    window.connect("delete-event", lambda *_: _delete(name, options.get("ignore_close", False)))
    window.show_all()
    window.get_display().sync()
    say("open", name, GdkX11.X11Window.get_xid(window.get_window()))


def all_monitors(name: str) -> None:
    windows[name].get_window().set_fullscreen_mode(Gdk.FullscreenMode.ALL_MONITORS)
    windows[name].fullscreen()


def churn(name: str, times: int) -> None:
    """Windows opened and closed one after the other, some gone before anyone looked at them."""
    for turn in range(times):
        window = Gtk.Window(title=name)
        window.set_default_size(200, 100)
        window.show()
        if turn % 3:
            window.get_display().sync()
        while turn % 3 == 2 and Gtk.events_pending():
            Gtk.main_iteration_do(False)
        window.destroy()
        window.get_display().sync()
    say("churned", name)


def do(command: str, name: str, *values: Any) -> None:
    if command == "open":
        open_window(name, **(values[0] if values else {}))
    elif command == "churn":
        churn(name, values[0])
    elif command == "all_monitors":
        all_monitors(name)
    else:  # a method of Gtk.Window: fullscreen, maximize, iconify, present, destroy, set_title
        getattr(windows[name], command)(*values)
        windows[name].get_display().sync()


def read(source: int, _: GLib.IOCondition) -> bool:
    """Every command that has come: two sent together are both done, none waits for a third."""
    got = os.read(source, 65536)
    if not got:
        Gtk.main_quit()
        return False
    *lines, rest = (bytes(unread) + got).split(b"\n")
    unread[:] = rest
    for line in lines:
        do(*json.loads(line))
    return True


if __name__ == "__main__":
    GLib.io_add_watch(sys.stdin.fileno(), GLib.IOCondition.IN | GLib.IOCondition.HUP, read)
    Gtk.main()
