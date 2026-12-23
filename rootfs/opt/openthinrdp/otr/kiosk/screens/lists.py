"""The list of a page that looks for something (Wi-Fi networks, Bluetooth devices): a row per finding, one of them
chosen."""

from collections.abc import Sequence

from gi.repository import Gtk


def listbox() -> Gtk.ListBox:
    return Gtk.ListBox(selection_mode=Gtk.SelectionMode.SINGLE)


def refill(listed: Gtk.ListBox, rows: Sequence[tuple[str, Gtk.Widget]], chosen: str = "") -> None:
    """Each row by its key, which Gtk.ListBoxRow.get_name() gives back; the one of CHOSEN stays selected."""
    for row in listed.get_children():
        row.destroy()
    for key, content in rows:
        row = Gtk.ListBoxRow(name=key)
        row.add(content)
        listed.add(row)
        if key == chosen:
            listed.select_row(row)
    listed.show_all()
