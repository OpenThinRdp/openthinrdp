"""What the person sees when Windows is not on the screen. Every screen is a function that returns the answer."""

import os

import gi

# Nobody reads the screen of a kiosk aloud: without this GTK starts the accessibility bus (at-spi, three processes),
# for this program and for whatever it starts (the browser, FreeRDP). Set before GTK is imported.
os.environ["NO_AT_BRIDGE"] = "1"
gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
