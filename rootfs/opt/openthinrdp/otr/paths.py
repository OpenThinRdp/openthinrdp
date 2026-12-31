"""Where things are on the device."""

from pathlib import Path

HOME = Path("/opt/openthinrdp")
ETC = Path("/etc/openthinrdp")
STATE = Path("/var/lib/openthinrdp")
LOG = Path("/var/log/openthinrdp")
RUN = Path("/run")
PCSCD = RUN / "pcscd/pcscd.comm"  # the socket of PC/SC: there once a reader was plugged in (need.py)
KIOSK_RUN = RUN / "openthinrdp/kiosk"  # the kiosk's own, read by the programs of root

CONF = ETC / "openthinrdp.conf"  # this device
SITE = ETC / "site.conf"  # the organization, built into the image
DEFAULTS = HOME / "defaults.conf"  # the project
SCHEMA = HOME / "settings.schema"
EVENTS = LOG / "events.log"
SELFTEST_LOG = "selftest.md"  # in LOG: the last hardware test
FREERDP_LOGS = "freerdp"  # in LOG, of the kiosk account: the logs kept by session.log_archive

# what one program leaves for another: who writes it -> who reads it
NEW_KIOSK = RUN / "openthinrdp/new-kiosk"  # an update (install.sh) -> the kiosk: it runs, but is not the one installed
STATUS = RUN / "openthinrdp-status.txt"  # the report -> the diagnostics
PERSIST = RUN / "openthinrdp-persist"  # the start of a live stick -> the kiosk: whether it keeps what is written
TAILSCALE = RUN / "openthinrdp-tailscale"  # the VPN -> the settings page: "kind data"
NOTICE = RUN / "openthinrdp-notice"  # the updater -> the sign-in screen: a security notice
NEWER = RUN / "openthinrdp-newer"  # the updater -> the sign-in screen: a newer version, not for this device to install
LIVE_OLD = RUN / "openthinrdp-live-old"  # the updater -> the sign-in screen: this stick has to be written again
SELFTEST = RUN / "openthinrdp-selftest.md"  # the hardware test -> the kiosk
UPDATE_ASKED = KIOSK_RUN / "openthinrdp-update-now"  # the kiosk -> the updater: "Update now" pressed
UPDATE_ANSWER = RUN / "openthinrdp-update-answer"  # the updater -> the kiosk: "started", or why not
POWER_ASKED = KIOSK_RUN / "openthinrdp-poweroff-pending"  # the kiosk -> the install: poweroff or reboot at its end

SCRIPT_SESSION_MARK = RUN / "openthinrdp-script-session"  # otrd: the scripts of this session have started

# the files of a session, in the folder of the kiosk (KIOSK_RUN)
SESSION_LOG = "kiosk.log"  # of FreeRDP
SESSION_USER = "kiosk.user"  # who it is for: the report, the power off hours, the jobs
SESSION_SERVER = "kiosk.vm"  # the computer the broker chose, "address:port": the report
SESSION_QUALITY = "kiosk.quality"  # the report
CLOSED_BY_MANAGER = "kiosk.disconnect"  # an administrator -> the session
UDP_STALLED = "kiosk.udpstall"  # UDP broke down since the device started
SIGNIN_KRB5 = "krb5-signin.conf"  # the Kerberos of a sign-in with a certificate
GUARD_KRB5 = "krb5-guard.conf"  # the protected sign-in with a password
SIGNIN_CA = "signin-ca.pem"  # the authority its domain controllers are checked with
KEYBOARD = "kiosk.kbd"  # the layout X really has: the report

KIOSK_USER = "kiosk"
DISPLAY = ":0"  # of its X server
ZONES = Path("/usr/share/zoneinfo")  # the time zones there are
