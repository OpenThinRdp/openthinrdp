"""From the sign-in screen to the session, and what the person is asked when it is over."""

import asyncio
import enum
import time

from .. import client, elsewhere, events, files, kerberos, paths, tasks, x11
from ..freerdp import Who
from ..session import run
from ..session.person import Button, Message, ok
from ..session.run import Result
from ..session.waits import Cancelled, network_screen
from ..tasks import first
from . import browser, offer, power
from .offer import Memory
from .screens import login, monitors, text, wifi
from .screens import settings as settings_page
from .screens.corners import Choice
from .screens.login import SignIn, Way
from .state import Kiosk

READY = paths.KIOSK_RUN / "kiosk.bootready"
UNTOUCHED = 10  # seconds without input before a page is drawn again under the eyes of nobody
PAGE_LATER = 300  # seconds without input before the page of the kiosk, once somebody was there
PAGE_CLOSED = 10  # seconds: a page closed sooner has failed, the next one waits longer
PAGE_FAILED = (30, 600)  # seconds: the first wait after that, and the longest
NETWORK_MOST = 60  # seconds the page of the kiosk waits for the network; then it is opened anyway
# what otr/signin answers -> icon, text. One line each.
NOT_FOUND = {3: ("warn", "SIGNIN_WRONG"), 4: ("error", "SIGNIN_WAIT"), 5: ("error", "SIGNIN_BLOCKED")}


class After(enum.Enum):
    """What the person wants when the session is over."""

    AGAIN = enum.auto()
    SIGN_IN = enum.auto()


class SignInScreen:
    """The sign-in screen and what follows it, over and over."""

    def __init__(self, kiosk: Kiosk) -> None:
        self.kiosk = kiosk
        self.first = True  # the password remembered signs in by itself, once
        self.memory = Memory()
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
        if answer is not None:
            self.memory.typed.clear()  # kept only for the same page drawn again
        match answer:
            case SignIn():
                await self._sign_in(answer)
            case Choice():
                await self._chosen(answer)

    async def _remembered(self) -> SignIn | None:
        if self.kiosk.settings.get("REMEMBER_PASSWORD") != "on" or offer.way(self.kiosk) is not Way.PASSWORD:
            return None
        # no code: what could not be read is no password remembered
        user, tab, password = (await client.request("password.get")).text.partition("\t")
        if tab:
            events.event(f"automatic sign-in of {user} (password remembered)")
        return SignIn(user, password, "") if tab else None

    async def _ask(self) -> SignIn | Choice:
        shown = offer.of(self.kiosk, self.memory)
        if not READY.exists():
            READY.touch()
            if (since := time.clock_gettime(time.CLOCK_BOOTTIME)) < 600:
                events.event(f"sign-in screen ready {since:.0f} s after power on")
        answer = await login.sign_in(self.kiosk.display, self.kiosk.say, shown, self.kiosk.badges, self.memory.typed)
        self.memory.used = True
        return answer

    async def _outdated(self) -> None:
        """Over when the page would be drawn otherwise, or an update brought a new kiosk; never under the fingers of who
        is typing. A file written with what it held changes nothing."""
        drawn = self._drawn()
        while True:
            await self.kiosk.changed.wait()
            while x11.idle() < UNTOUCHED:
                await asyncio.sleep(1)
            await self.kiosk.reload()
            if self.kiosk.replaced or self._drawn() != drawn:
                return

    def _drawn(self) -> tuple[object, ...]:
        """All the sign-in page is made of: two that are equal look the same."""
        kiosk = self.kiosk
        language, clock = kiosk.settings.get("LANGUAGE"), kiosk.settings.get("CLOCK")
        return offer.of(kiosk, self.memory), language, clock, kiosk.display.look, kiosk.display.size

    async def _page_due(self) -> Choice:
        """The page of the kiosk opens by itself: soon at the start, later once somebody has touched the screen."""
        if self.kiosk.settings.get("WEB_BUTTON") != "kiosk" or not self.kiosk.settings.get("KIOSK_URL"):
            await tasks.never()
        start, wait = time.monotonic(), PAGE_LATER if self.memory.used else self.memory.page_wait
        while True:
            await asyncio.sleep(0.5)
            here, idle = time.monotonic() - start, x11.idle()
            touched = idle < here - 1
            if min(idle, here) >= (PAGE_LATER if touched else wait):
                return Choice.WEB

    async def _chosen(self, choice: Choice) -> None:
        kiosk = self.kiosk
        match choice:
            case Choice.POWER_OFF | Choice.RESTART:
                restart = choice is Choice.RESTART
                await power.off(kiosk, "Restart button" if restart else "Shut down button", restart=restart)
            case Choice.SETTINGS:
                await settings_page.show(kiosk)
            case Choice.NETWORK:
                await wifi.show(kiosk)
            case Choice.DIAGNOSTICS:
                await text.show_diagnostics(kiosk)
            case Choice.MONITORS:
                await monitors.show(kiosk)
            case Choice.OTHER_WAY:
                self.memory.windows_password = not self.memory.windows_password
                if self.memory.windows_password:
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
        try:
            since = asyncio.get_running_loop().time()
            await network_screen(kiosk.screens, kiosk.say, kiosk.settings, since, NETWORK_MOST)
        except Cancelled:
            self.memory.used = True  # somebody is here: the page comes back only after PAGE_LATER
            return
        start = time.monotonic()
        await browser.show(kiosk, address, "kiosk")
        seconds, least, most = time.monotonic() - start, *PAGE_FAILED
        self.memory.used = False
        if seconds >= PAGE_CLOSED:
            self.memory.page_wait = offer.PAGE_SOON
            events.event("kiosk page: closed")
        else:
            self.memory.page_wait = min(max(self.memory.page_wait * 2, least), most)
            events.event(
                f"kiosk page: closed after {seconds:.0f} s, opened again after {self.memory.page_wait} s without input"
            )

    async def _tell(self, icon: str, words: str, seconds: float) -> None:
        await self.kiosk.screens.ask(Message(icon, "", words), ok(self.kiosk.say), seconds)

    async def _who(self, given: SignIn) -> Who | None:
        """None = nobody, and it was said."""
        kiosk, say = self.kiosk, self.kiosk.say
        usual = Way.PASSWORD if self.memory.windows_password else offer.way(kiosk)
        self.memory.windows_password = False
        self.memory.server = given.server if given.server != kiosk.settings.get("BROKER") else ""
        if usual is Way.PASSWORD:
            if user := given.user or kiosk.settings.get("DEFAULT_USER"):
                return Who(user, given.secret, self.memory.server)
            await self._tell("warn", say.show("E_NOUSER"), 8)
            return None
        found = await client.request("signin.find", user=given.user, secret=given.secret)
        if found.code:
            self.memory.user = given.user
            icon, key = NOT_FOUND.get(found.code, ("error", "SIGNIN_UNAVAILABLE"))
            await self._tell(icon, say.show(key, _duration(found.text)), 10)
            return None
        kind, person, user = found.lines[0].split(" ", 2)
        if kind == "cert" and not await kerberos.card_kerberos(kiosk.settings, paths.KIOSK_RUN):
            await self._tell("error", say.show("SIGNIN_UNAVAILABLE"), 20)
            return None
        return Who(user, "\n".join(found.lines[1:]), self.memory.server, kind, person)

    async def _sign_in(self, given: SignIn) -> None:
        self.memory.user = ""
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
            self.badge_next = result is Result.BADGE
            match result:
                case Result.ELSEWHERE:
                    then = await self._elsewhere(who)
                case Result.OVER:
                    then = await self._over(who)
                case Result.ADDRESS:
                    await settings_page.show(kiosk)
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
            # no code: what could not be read is not the password of the session, and it is asked
            and (await client.request("password.get")).text == f"{who.user}\t{who.secret}"
        ):
            return After.AGAIN
        events.event(f"session of {who.user} ended: Connect asks the password again")
        self.memory.user = who.user
        return After.SIGN_IN


def _duration(said: str) -> str:
    """The seconds otr/signin answers, as a person reads them."""
    seconds = int(said) if files.digits(said.strip()) else 60
    return f"{-(-seconds // 60)} min" if seconds >= 120 else f"{seconds} s"
