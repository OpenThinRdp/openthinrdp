"""The first start of a device: what must be known before anybody can sign in. Nothing here comes back once there is an
answer."""

import asyncio
import time

from .. import client, connect, device, events, hardware, net, paths, shell, tasks
from ..broadcom import card as card_of_broadcom
from ..session.person import Button, Message, ok
from ..settings import central
from . import keyboard
from .screens import region, wifi
from .screens import settings as settings_page
from .state import Kiosk

TESTED = paths.LOG / paths.SELFTEST_LOG
NETWORK_SOON = 10  # seconds: a cable that is in has its address by then
FOLDER_MOST = 60  # seconds for the settings of the management folder
NAME_MOST = 20


async def run(kiosk: Kiosk) -> None:
    if not TESTED.is_file():
        tasks.alone(_test_hardware(kiosk))
    if kiosk.settings.get("BROKER"):
        return
    with kiosk.display.held_open():  # a new device waits for its person as long as it takes
        await _configure(kiosk)


async def _configure(kiosk: Kiosk) -> None:
    if not central.setup_kind(kiosk.settings) and not central.managed() and not kiosk.settings.decided("LANGUAGE"):
        await _region(kiosk)
    if not central.managed():
        await _network(kiosk)
    if not kiosk.settings.get("BROKER"):
        await _new(kiosk)


async def _online(kiosk: Kiosk, seconds: float) -> bool:
    end = time.monotonic() + seconds
    while await connect.lacking(kiosk.settings):
        if time.monotonic() >= end:
            return False
        await asyncio.sleep(0.5)
    return True


async def _test_hardware(kiosk: Kiosk) -> None:
    """Once, with the network up if it comes."""
    await _online(kiosk, 180)
    if not (await client.request("hardware.test")).code:
        events.event("hardware test of the first start done")


async def _region(kiosk: Kiosk) -> None:
    language, layout = await region.choose(kiosk)
    saved = await kiosk.save(LANGUAGE=language, KEYBOARD="" if layout == keyboard.of_language(language) else layout)
    events.event(
        "language and keyboard "
        f"{'of the first start not saved' if saved.code else 'chosen at the first start'}: {language} {layout}"
    )


async def _unbound_card() -> str:
    """The first Wi-Fi card no driver took, as lspci names it; "" = none."""
    card = next((card for card in hardware.wifi_cards() if not card.has_network()), None)
    if not card:
        return ""
    said = await shell.answer("lspci", "-s", card.path.name)  # "00:14.3 Network controller: Intel Corporation ..."
    return said.partition("\n")[0].partition(": ")[2] or card.ident


async def _network(kiosk: Kiosk) -> None:
    """A device without a network gets the Wi-Fi page; one whose stick names a management folder waits for its
    settings."""
    say = kiosk.say
    if not await _online(kiosk, NETWORK_SOON):
        if net.wireless():
            events.event("first start without a network: Wi-Fi page")
            await wifi.show(kiosk)
        elif card := await _unbound_card():
            events.event(f"first start without a network: Wi-Fi card without a driver ({card})")
            blocked = f"\n\n{say.show('WP_NODRIVER_SB')}" if card_of_broadcom.REFUSED.exists() else ""
            message = Message("warn", say.show("WP_NODRIVER_T"), say.show("WP_NODRIVER", card + blocked))
            await kiosk.screens.ask(message, ok(say))
    if not kiosk.settings.get("MGMT_SHARE") or await connect.lacking(kiosk.settings):
        return
    events.event("first start: reading the settings of the site")
    with kiosk.screens.busy(say.show("FIRST_SITE_T"), say.show("FIRST_SITE")) as busy:
        for second in range(FOLDER_MOST):
            if central.managed():
                break
            busy.say(say.show("FIRST_SITE"), second * 100 // FOLDER_MOST)
            await asyncio.sleep(1)
    events.event(
        "first start: the settings of the site taken"
        if central.managed()
        else f"first start: the settings of the site not read within {FOLDER_MOST} s"
    )
    await kiosk.reload()


async def _new(kiosk: Kiosk) -> None:
    """Nobody has said where to connect: the kind of place, then the settings."""
    say, end = kiosk.say, time.monotonic() + NAME_MOST
    while kiosk.device == device.UNNAMED and time.monotonic() < end:
        if (
            await shell.answer("systemctl", "show", "-p", "ActiveState", "--value", "openthinrdp-boot.service")
        ).strip() in ("active", "failed"):
            break
        await asyncio.sleep(0.5)
    if not central.setup_kind(kiosk.settings):
        buttons = [
            Button("domain", say.show("SETUP_DOMAIN")),
            Button("workgroup", say.show("SETUP_WORKGROUP"), main=True),
        ]
        kind = await kiosk.screens.ask(Message("info", say.show("SETUP_ASK_T"), say.show("SETUP_ASK")), buttons)
        saved = await kiosk.save(SETUP=kind)
        outcome = "of the first start not saved" if saved.code else "chosen at the first start"
        events.event(f"kind of setup {outcome}: {kind}")
    if not kiosk.settings.decided("ANON_STATS"):
        kiosk.screens.toast(f"{say.show('ANON_NOTICE_T')}\n{say.show('ANON_NOTICE')}", 12)
    events.event("no broker configured: settings dialog opened")
    await settings_page.show(kiosk)
