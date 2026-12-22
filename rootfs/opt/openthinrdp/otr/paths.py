"""Where things are on the device."""
from pathlib import Path

HOME = Path("/opt/openthinrdp")
ETC = Path("/etc/openthinrdp")
STATE = Path("/var/lib/openthinrdp")
LOG = Path("/var/log/openthinrdp")
RUN = Path("/run")
KIOSK_RUN = RUN / "openthinrdp/kiosk"   # the kiosk's own, read by the programs of root

CONF = ETC / "openthinrdp.conf"      # this device
SITE = ETC / "site.conf"             # the organization, built into the image
DEFAULTS = HOME / "defaults.conf"    # the project
SCHEMA = HOME / "settings.schema"
EVENTS = LOG / "events.log"

KIOSK_USER = "kiosk"
