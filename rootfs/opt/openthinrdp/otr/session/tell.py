"""What is said to the person when no desktop comes: the user refused, the last attempt failed, the help for one PC."""
import socket
import time

from .. import conf, connect, paths
from ..events import event
from ..freerdp import Desk, Who
from ..settings import central
from . import watch
from .person import Button, Person

# why there is no desktop -> heading, text. One line each.
FAILED = {
    "net": ("E_NET", "T_NET"),
    "noaddr": ("E_NET", "T_NOADDR"),
    "dns": ("E_DNS", "T_DNS"),
    "broker": ("E_BROKER", "T_BROKER"),
    "vm": ("E_VM", "T_VM"),
    "udp": ("E_UDP", "T_UDP"),
    "other": ("E_OTHER", "T_OTHER"),
}
# what the connection check found -> with a domain the line for its support, with one PC the heading and the steps. One line each.
FOUND = {"off": "DX_OFF", "rdp-off": "DX_RDPOFF", "far": "DX_FAR"}
HELP = {
    "name": ("HX_NAME_T", "HX_NAME"),
    "off": ("HX_OFF_T", "HX_OFF"),
    "rdp-off": ("HX_RDPOFF_T", "HX_RDPOFF"),
    "far": ("HX_FAR_T", "HX_FAR"),
    "password": ("C_INVALID", "HX_PASSWORD"),
    "rdp-answers": ("HX_OTHER_T", "HX_OTHER"),
}


def _computer(settings: conf.Layers, who: Who) -> str:
    return who.host or settings.get("BROKER")


def _ok(desk: Desk) -> list[Button]:
    return [Button("ok", desk.texts.show("OK"), main=True)]


async def failed(person: Person, desk: Desk, who: Who, problem: str, found: str, code: int | None, before: str = "") -> None:
    """After the last attempt: what happened and what to do. FOUND = what the connection check found; BEFORE = a key for the heading."""
    settings, t = conf.Layers(), desk.texts
    computer = _computer(settings, who)
    support = settings.get("SUPPORT_TEXT") or t.show("CALL_SUPPORT" if central.setup_kind(settings) == "domain" else "HX_SITE")
    problem = "dns" if found == "name" else problem
    heading, key = FAILED.get(problem, FAILED["other"])
    if found in FOUND:
        text = f"{t.show(FOUND[found], computer, str(connect.address(computer)[1]))}\n{support}"
    else:
        brokers = who.host or f"{computer} {settings.get('BROKER_FALLBACK')}".strip()
        value = {"dns": computer, "broker": brokers, "vm": who.user}.get(problem, "" if code is None else str(code))
        text = t.show(key, value) + ("" if problem == "net" else f"\n{support}")
    title = t.show(heading)
    footer = t.show("HOST_FOOTER", socket.gethostname(), await connect.own_ip(), time.strftime("%d/%m %H:%M"))
    await person.ask("error", f"{t.show(before)} - {title}" if before else title, text, _ok(desk), seconds=60, small=footer)


async def help_screen(person: Person, desk: Desk, who: Who, found: str, code: int | None = None) -> str:
    """The help to connect with one PC (no domain): the steps for what was found, and the same on the site as a QR code.
    "retry", "address" (change it), "back" or "ok"."""
    t = desk.texts
    computer = _computer(conf.Layers(), who)
    host, port = connect.address(computer)
    heading, steps = HELP[found]
    value = str(port) if found in ("rdp-off", "far") else "?" if code is None else str(code)
    if found == "password":
        buttons, mode = _ok(desk), "password"
    else:
        buttons = [Button("back", t.show("BACK_LOGIN")), Button("address", t.show("HX_CHANGE")), Button("retry", t.show("HX_RETRY"), main=True)]
        mode = "connect"
    event(f"connection help shown ({mode}): {found}")
    return await person.ask(
        "error", t.show(heading, computer if found != "far" else host), f"{t.show('HX_TOOL')}\n\n{t.show(steps, value)}", buttons,
        small=t.show("HOST_IP", socket.gethostname(), await connect.own_ip()), picture=paths.HOME / "help" / f"qr-{found}.png",
        beside=t.show("HX_QR"))


async def refused(person: Person, desk: Desk, who: Who, word: str, why: str) -> str:
    """The user or the password refused: never tried again, the attempts would lock the account. The connection help shown, or ""."""
    if who.kind:            # the person was right (the TPM opened it): Windows refused what the device keeps, the administrator's
        event(f"sign-in refused for {who.user} ({why}): the {who.kind} kept for {who.person} on this device")
        key = "SIGNIN_REFUSED"
    else:
        event(f"sign-in refused for {who.user} ({why})")
        await watch.as_root("password.forget")
        key = f"C_{word}"
    setup = central.setup_kind(conf.Layers())
    # without a domain the Microsoft account and the PIN of Windows Hello are the usual cause: its steps
    if setup != "domain" and key == "C_INVALID":
        await help_screen(person, desk, who, "password")
        return "password"
    hint = f"\n\n{desk.texts.show('C_MSACCOUNT')}" if setup == "workgroup" else ""
    await person.ask("error", "", desk.texts.show(key) + hint, _ok(desk), seconds=20)
    return ""
