"""From the sign-in screen to the session, and what the person is asked when it is over."""

import asyncio
import enum
import time
from pathlib import Path

from .. import client, connect, device, elsewhere, events, files, kerberos, paths, tasks, x11
from ..conf import Layers
from ..freerdp import Who
from ..session import run
from ..session.person import Button, Message, ok
from ..session.run import Result
from ..settings import central
from ..tasks import first
from . import browser, network, notice, power
from .screens import login, monitors, text, wifi
from .screens import settings as settings_page
from .screens.corners import Around, Choice
from .screens.login import Offer, SignIn, Way
from .state import Kiosk

PEOPLE = paths.ETC / "signin/p"  # enrolled on this device by the manager, one folder each
TPM = Path("/dev/tpmrm0")  # their keys are in it
READY = paths.KIOSK_RUN / "kiosk.bootready"
UNTOUCHED = 10  # seconds without input before a page is drawn again under the eyes of nobody
# seconds without input before the page of the kiosk: at the start, once somebody was there
PAGE_SOON, PAGE_LATER = 5, 300
PAGE_CLOSED = 10  # seconds: a page closed sooner has failed, the next one waits longer
PAGE_FAILED = (30, 600)  # seconds: the first wait after that, and the longest
# what signin-key.sh answers -> icon, text. One line each.
NOT_FOUND = {3: ("warn", "SIGNIN_WRONG"), 4: ("error", "SIGNIN_WAIT"), 5: ("error", "SIGNIN_BLOCKED")}


class After(enum.Enum):
    """What the person wants when the session is over."""

    AGAIN = enum.auto()
    SIGN_IN = enum.auto()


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


class SignInScreen:
    """The sign-in screen and what follows it, over and over. What it remembers from one time to the next is here."""

    def __init__(self, kiosk: Kiosk) -> None:
        self.kiosk = kiosk
        self.first = True  # the password remembered signs in by itself, once
        self.user = ""  # the same person again, after a session
        self.server = ""  # chosen last, when there are several
        self.windows_password = False  # asked for instead of the PIN or the badge
        self.used = False  # somebody used the screen: the page of the kiosk comes later
        self.page_wait = PAGE_SOON
        self.badge_next = False  # the badge that ended a session signs in now

    async def turn(self) -> None:
        kiosk = self.kiosk
        await kiosk.reload()
        while not self.badge_next and not kiosk.badges.empty():
            kiosk.badges.get_nowait()  # shown while another screen was open
        self.badge_next = False
        answer = await self._remembered() if self.first else None
        self.first = False
        if answer is None:
            answer = await first(self._ask(), self._outdated(), self._page_due())
        match answer:
            case SignIn():
                await self._sign_in(answer)
            case Choice():
                await self._chosen(answer)

    async def _remembered(self) -> SignIn | None:
        if self.kiosk.settings.get("REMEMBER_PASSWORD") != "on" or way(self.kiosk) is not Way.PASSWORD:
            return None
        user, tab, password = (await client.request("password.get")).text.partition("\t")
        if tab:
            events.event(f"automatic sign-in of {user} (password remembered)")
        return SignIn(user, password, "") if tab else None

    # the screen

    async def _ask(self) -> SignIn | Choice:
        offer = self._offer()
        if not READY.exists():
            READY.touch()
            if (since := time.clock_gettime(time.CLOCK_BOOTTIME)) < 600:
                events.event(f"sign-in screen ready {since:.0f} s after power on")
        answer = await login.sign_in(self.kiosk.display, self.kiosk.say, offer, self.kiosk.badges)
        self.used = True
        return answer

    def _offer(self) -> Offer:
        kiosk, settings, say = self.kiosk, self.kiosk.settings, self.kiosk.say
        usual, web = way(kiosk), settings.get("WEB_BUTTON")
        chosen = Way.PASSWORD if self.windows_password else usual
        other = self._other_way(usual)
        fixed = chosen is not Way.PASSWORD and not _personal(settings)
        around = Around(
            kiosk.device,
            network.link,
            settings,
            monitors=settings.get("SCREENS_BUTTON") == "on"
            and len([m for m in kiosk.connected if m.place]) > 1
            and not central.names() & {"DISPLAY_PRIMARY", "DISPLAY_ORDER"},
            web={
                "app": settings.get("WEB_LABEL"),
                "browser": settings.get("WEB_LABEL"),
                "kiosk": say.show("KIOSK"),
            }.get(web, ""),
            band=notice.band(kiosk),
        )
        return Offer(
            around,
            chosen,
            settings.get("DEFAULT_USER") if fixed else self.user or settings.get("DEFAULT_USER"),
            user_fixed=fixed,
            servers=connect.hosts(settings),
            server=self.server,
            other_way=say.show(other) if other else "",
            note="\n".join(self._notes()),
        )

    def _other_way(self, usual: Way) -> str:
        """The key of the button to the other way of signing in; "" = there is none."""
        if usual is Way.PASSWORD or self.kiosk.settings.get("SIGNIN_PASSWORD") != "on":
            return ""
        return "SPIN_INSTEAD" if self.windows_password else "SPASSWORD_INSTEAD"

    def _page_note(self) -> str:
        """The key of what is said of the page of the kiosk."""
        if not self.kiosk.settings.get("KIOSK_URL"):
            return "K_NOPAGE"
        return "K_COUNTDOWN" if not self.used and self.page_wait == PAGE_SOON else "K_IDLE"

    def _notes(self) -> list[str]:
        settings, say = self.kiosk.settings, self.kiosk.say
        notes = []
        if settings.get("WEB_BUTTON") == "kiosk":
            notes.append(say.show(self._page_note()))
        elif not settings.get("BROKER"):
            notes.append(say.show("NO_BROKER"))
        if device.cannot_keep():
            notes.append(say.show("LIVE_UNSAVED"))
        if newer := files.value(paths.LIVE_OLD).split():
            notes.append(say.show("LIVE_OLD", *newer))
        return notes

    async def _outdated(self) -> None:
        """The settings, a picture, a notice or the monitors changed: drawn again, but never under the fingers of who is
        typing."""
        await self.kiosk.changed.wait()
        while x11.idle() < UNTOUCHED:
            await asyncio.sleep(1)

    async def _page_due(self) -> Choice:
        """The page of the kiosk opens by itself: soon at the start, later once somebody has touched the screen."""
        if self.kiosk.settings.get("WEB_BUTTON") != "kiosk" or not self.kiosk.settings.get("KIOSK_URL"):
            await tasks.never()
        start, wait = time.monotonic(), PAGE_LATER if self.used else self.page_wait
        while True:
            await asyncio.sleep(0.5)
            here, idle = time.monotonic() - start, x11.idle()
            touched = idle < here - 1
            if min(idle, here) >= (PAGE_LATER if touched else wait):
                return Choice.WEB

    # what was pressed instead

    async def _chosen(self, choice: Choice) -> None:
        kiosk = self.kiosk
        match choice:
            case Choice.POWER_OFF | Choice.RESTART:
                restart = choice is Choice.RESTART
                await power.off(kiosk, "Restart button" if restart else "Shut down button", restart=restart)
            case Choice.SETTINGS:
                await settings_page.open(kiosk)
            case Choice.NETWORK:
                await wifi.open(kiosk)
            case Choice.DIAGNOSTICS:
                await text.diagnostics(kiosk)
            case Choice.MONITORS:
                await monitors.open(kiosk)
            case Choice.OTHER_WAY:
                self.windows_password = not self.windows_password
                if self.windows_password:
                    events.event(
                        "sign-in with a PIN or a badge: the Windows password asked instead on the screen "
                        "(SIGNIN_PASSWORD)"
                    )
            case Choice.WEB if kiosk.settings.get("WEB_BUTTON") == "kiosk":
                await self._page()
            case Choice.WEB:
                await browser.show(kiosk, kiosk.settings.get("WEB_URL"), kiosk.settings.get("WEB_BUTTON"))

    async def _page(self) -> None:
        """The page of the kiosk. One that closes at once is opened again later and later."""
        kiosk = self.kiosk
        address = kiosk.settings.get("KIOSK_URL")
        if not address:
            return
        for _ in range(60):
            if not await connect.lacking(kiosk.settings):
                break
            await asyncio.sleep(1)
        start = time.monotonic()
        await browser.show(kiosk, address, "kiosk")
        seconds, least, most = time.monotonic() - start, *PAGE_FAILED
        self.used = False
        if seconds >= PAGE_CLOSED:
            self.page_wait = PAGE_SOON
            events.event("kiosk page: closed")
        else:
            self.page_wait = min(max(self.page_wait * 2, least), most)
            events.event(
                f"kiosk page: closed after {seconds:.0f} s, opened again after {self.page_wait} s without input"
            )

    # signing in

    async def _tell(self, icon: str, words: str, seconds: float) -> None:
        await self.kiosk.screens.ask(Message(icon, "", words), ok(self.kiosk.say), seconds)

    async def _who(self, given: SignIn) -> Who | None:
        """None = nobody, and it was said."""
        kiosk, say = self.kiosk, self.kiosk.say
        usual = Way.PASSWORD if self.windows_password else way(kiosk)
        self.windows_password = False
        self.server = given.server if given.server != kiosk.settings.get("BROKER") else ""
        if usual is Way.PASSWORD:
            if user := given.user or kiosk.settings.get("DEFAULT_USER"):
                return Who(user, given.secret, self.server)
            await self._tell("warn", say.show("E_NOUSER"), 8)
            return None
        found = await client.request(
            "signin.find", user="" if usual.badge and not given.user else given.user, secret=given.secret
        )
        if found.code:
            self.user = given.user
            icon, key = NOT_FOUND.get(found.code, ("error", "SIGNIN_UNAVAILABLE"))
            await self._tell(icon, say.show(key, _wait(found.text)), 10)
            return None
        kind, person, user = found.lines[0].split(" ", 2)
        if kind == "cert" and not await kerberos.card_kerberos(kiosk.settings, paths.KIOSK_RUN):
            await self._tell("error", say.show("SIGNIN_UNAVAILABLE"), 20)
            return None
        return Who(user, "\n".join(found.lines[1:]), self.server, kind, person)

    async def _sign_in(self, given: SignIn) -> None:
        self.user = ""
        who = await self._who(given)
        if not who or not await self._here(who):
            return
        kiosk = self.kiosk
        while True:
            kiosk.busy = True
            try:
                result = await run.session(who, kiosk.desk(), kiosk.screens, kiosk.kept)
            finally:
                kiosk.busy = False
            self.badge_next = not kiosk.badges.empty()
            match result:
                case Result.ELSEWHERE:
                    then = await self._elsewhere(who)
                case Result.OVER:
                    then = await self._over(who)
                case Result.ADDRESS:
                    await settings_page.open(kiosk)
                    return
                case _:
                    return
            if then is After.SIGN_IN:
                return

    async def _here(self, who: Who) -> bool:
        """The user has a session on another device: connecting takes it from there."""
        say, other = self.kiosk.say, elsewhere.of(who.user)
        if not other:
            return True
        buttons = [Button("cancel", say.show("CANCEL"), main=True), Button("here", say.show("CONNECT_ANYWAY"))]
        question = Message("warn", "", say.show("ELSEWHERE", who.user, other))
        here = await self.kiosk.screens.ask(question, buttons) == "here"
        events.event(
            f"session of {who.user} already active on {other}: connecting here confirmed"
            if here
            else f"sign-in of {who.user} cancelled: session already active on {other}"
        )
        return here

    async def _elsewhere(self, who: Who) -> After:
        say = self.kiosk.say
        buttons = [
            Button("back", say.show("BACK_LOGIN"), main=True),
            Button("here", say.show("RESUME_HERE")),
            Button("off", say.show("SHUTDOWN")),
        ]
        match await self.kiosk.screens.ask(Message("warn", "", say.show("TAKEN", who.user)), buttons, seconds=30):
            case "here":
                events.event(f"session of {who.user} resumed on this device (user choice)")
                return After.AGAIN
            case "off" | "":
                await power.off(self.kiosk, "session taken over by another device")
        return After.SIGN_IN

    async def _over(self, who: Who) -> After:
        """The device switches off by itself if nobody answers (SHUTDOWN_SECS, 0 = never)."""
        settings, say = self.kiosk.settings, self.kiosk.say
        seconds = settings.number("SHUTDOWN_SECS", 10)
        words = say.show("END_COUNTDOWN", str(seconds)) if seconds else say.show("END_ASK")
        buttons = [Button("off", say.show("SHUTDOWN")), Button("connect", say.show("CONNECT"), main=True)]
        message = Message("power", say.show("END_TITLE"), words)
        if await self.kiosk.screens.ask(message, buttons, seconds) != "connect":
            await power.off(self.kiosk, "after the session ended")
            return After.SIGN_IN
        if (
            settings.get("REMEMBER_PASSWORD") == "on"
            and (await client.request("password.get")).text == f"{who.user}\t{who.secret}"
        ):
            return After.AGAIN
        events.event(f"session of {who.user} ended: Connect asks the password again")
        self.user = who.user
        return After.SIGN_IN


def _wait(said: str) -> str:
    """The seconds signin-key.sh answers, as a person reads them."""
    seconds = int(said) if said.strip().isdigit() else 60
    return f"{-(-seconds // 60)} min" if seconds >= 120 else f"{seconds} s"
