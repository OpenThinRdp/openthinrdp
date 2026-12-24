"""What the sign-in screen offers: who signs in and how, to which computer, the buttons around and the notes."""

from dataclasses import dataclass
from pathlib import Path

from .. import connect, device, files, paths
from ..conf import Layers
from ..settings import central
from . import network, notice
from .screens.corners import Around
from .screens.login import Offer, Way
from .state import Kiosk

PEOPLE = paths.ETC / "signin/p"  # enrolled on this device by the manager, one folder each
TPM = Path("/dev/tpmrm0")  # their keys are in it
PAGE_SOON = 5  # seconds without input before the page of the kiosk, at the start


@dataclass
class Memory:
    """What the sign-in screen remembers from one time to the next."""

    user: str = ""  # the same person again, after a session
    server: str = ""  # chosen last, when there are several
    windows_password: bool = False  # asked for instead of the PIN or the badge
    used: bool = False  # somebody used the screen: the page of the kiosk comes later
    page_wait: int = PAGE_SOON


def way(kiosk: Kiosk) -> Way:
    """PIN or badge, once somebody is enrolled here and their keys can be used. The desktop of a station needs its user
    too: without it no PIN opens anything (signin-key.sh), and the Windows password is asked."""
    settings = kiosk.settings
    asked = settings.get("SIGNIN")
    if asked not in ("pin", "badge", "badge-pin") or not (_personal(settings) or settings.get("DEFAULT_USER")):
        return Way.PASSWORD
    enrolled = any(not user.parent.name.endswith(".new") for user in PEOPLE.glob("*/user"))
    return Way(asked) if TPM.is_char_device() and enrolled else Way.PASSWORD


def _personal(settings: Layers) -> bool:
    """The desktop of who signs in, not of the station."""
    return settings.get("SIGNIN_DESKTOP") == "personal"


def of(kiosk: Kiosk, memory: Memory) -> Offer:
    settings, usual = kiosk.settings, way(kiosk)
    chosen = Way.PASSWORD if memory.windows_password else usual
    other = _other_way(settings, memory, usual)
    fixed = chosen is not Way.PASSWORD and not _personal(settings)
    return Offer(
        _around(kiosk),
        chosen,
        settings.get("DEFAULT_USER") if fixed else memory.user or settings.get("DEFAULT_USER"),
        user_fixed=fixed,
        servers=connect.hosts(settings),
        server=memory.server,
        other_way=kiosk.say.show(other) if other else "",
        note="\n".join(_notes(kiosk, memory)),
    )


def _around(kiosk: Kiosk) -> Around:
    settings, web = kiosk.settings, kiosk.settings.get("WEB_BUTTON")
    several = len([m for m in kiosk.connected if m.place]) > 1
    # not where the folder decides them: they would come back at its next check
    here = settings.get("SCREENS_BUTTON") == "on" and not central.names() & {"DISPLAY_PRIMARY", "DISPLAY_ORDER"}
    label = settings.get("WEB_LABEL")
    return Around(
        kiosk.device,
        network.link,
        settings,
        monitors=several and here,
        web={"app": label, "browser": label, "kiosk": kiosk.say.show("KIOSK")}.get(web, ""),
        band=notice.band(kiosk),
    )


def _other_way(settings: Layers, memory: Memory, usual: Way) -> str:
    """The key of the button to the other way of signing in; "" = there is none."""
    if usual is Way.PASSWORD or settings.get("SIGNIN_PASSWORD") != "on":
        return ""
    return "SPIN_INSTEAD" if memory.windows_password else "SPASSWORD_INSTEAD"


def _page_note(settings: Layers, memory: Memory) -> str:
    """The key of what is said of the page of the kiosk."""
    if not settings.get("KIOSK_URL"):
        return "K_NOPAGE"
    return "K_COUNTDOWN" if not memory.used and memory.page_wait == PAGE_SOON else "K_IDLE"


def _notes(kiosk: Kiosk, memory: Memory) -> list[str]:
    settings, say = kiosk.settings, kiosk.say
    notes = []
    if settings.get("WEB_BUTTON") == "kiosk":
        notes.append(say.show(_page_note(settings, memory)))
    elif not settings.get("BROKER"):
        notes.append(say.show("NO_BROKER"))
    if device.cannot_keep():
        notes.append(say.show("LIVE_UNSAVED"))
    if newer := files.value(paths.LIVE_OLD).split():
        notes.append(say.show("LIVE_OLD", *newer))
    return notes
