# The scale of the screens and the size of the main screen, in the units every size is written in.
import os
from gi.repository import Gdk

# Scale of these screens (DISPLAY_SCALE), in percent from kiosk.sh (OTR_UI_SCALE). Every size here is written for
# 100%: the pixels of the CSS, spacing, margins, fixed sizes, icons and pictures go through dp(), and SW/SH are the
# screen in those units. GTK alone scales only by whole numbers (GDK_SCALE), and its pixel font sizes ignore the DPI.
try:
    K = max(1.0, min(3.0, float(os.environ.get('OTR_UI_SCALE') or 100) / 100))
except ValueError:
    K = 1.0

def dp(n):
    return n if n < 0 else int(round(n * K))

screen = Gdk.Screen.get_default()
mon = screen.get_display().get_primary_monitor() or screen.get_display().get_monitor(0)
geo = mon.get_geometry(); SW, SH = int(geo.width / K), int(geo.height / K)   # in the units of the sizes here (K)
