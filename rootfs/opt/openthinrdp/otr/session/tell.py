"""What is said of a session: to the events when it ends, to the person when no desktop comes (the user refused, the
last attempt failed, the help for one PC)."""

import socket
import time
from dataclasses import dataclass

from .. import client, conf, connect, paths, texts
from ..events import event
from ..freerdp import Desk, Who
from ..settings import central
from ..texts import Texts
from . import after
from .after import Attempt, Hand, Next, Outcome
from .person import Button, Person, ok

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
# what the connection check found -> with a domain the line for its support, with one PC the heading and the steps. One
# line each.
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


def duration(seconds: float) -> str:
    return f"{int(seconds)} s" if seconds < 120 else f"{int(seconds) // 60} min"


def ended(who: Who, judged: Next, run: Attempt, lock: str) -> str:
    """The event of a session that ended or dropped; "" = said elsewhere. LOCK = SIGNIN_LOCK."""
    user, lasted, code = who.user, duration(run.seconds), run.end.code
    why, error = after.reason(run.end), run.end.words
    match judged.do:
        case Outcome.SIGN_IN:
            left = f"session of {user} left the device after {lasted}: "
            return (
                {
                    Hand.CANCEL: f"connection of {user} cancelled with the button after {int(run.seconds)}s",
                    Hand.MANAGER: f"session of {user} disconnected from the manager after {lasted}",
                    Hand.BADGE: f"{left}a badge was shown",
                    Hand.AWAY: f"{left}{lock} minutes without keyboard and mouse",
                }.get(run.hand, "")
                if run.hand
                else ""
            )
        case Outcome.OVER if run.hand is Hand.KEY or run.close_button and "CONNECT_CANCELLED" in run.end.error:
            return (
                f"session of {user} ended after {lasted} (closed on the device with "
                f"{'the key' if run.hand else 'the bar'})"
            )
        case Outcome.OVER:
            return f"session of {user} ended after {lasted} ({why}, code {code})"
        case Outcome.ELSEWHERE if code == after.OTHER_CONNECTION:
            return f"session of {user} taken over by another device after {lasted} (code {code}): no reconnection"
        case Outcome.ELSEWHERE:
            return (
                f"session of {user} disconnected after {lasted} while its VM still runs (code {code}): "
                "taken over by another device or disconnected on the server, no reconnection"
            )
        case Outcome.DROPPED if judged.why == after.ONCE_MORE:
            return (
                f"session of {user} closed by the server {lasted} after the automatic reconnection (code "
                f"{code}): reconnecting once more"
            )
        case Outcome.DROPPED:
            return (
                f"session of {user} DROPPED after {lasted} ({why}, code {code}): "
                f"reconnecting{f' - {error}' if error else ''}"
            )
    return ""


@dataclass(frozen=True)
class Cause:
    """Why there is no desktop after the last attempt."""

    problem: str  # net, noaddr, dns, broker, vm, udp, other
    found: str = ""  # what the connection check found
    code: int | None = None  # the exit code of FreeRDP
    before: str = ""  # a key for what the heading says first


def _explained(t: Texts, settings: conf.Layers, who: Who, cause: Cause) -> tuple[str, str]:
    """(heading, text) of the screen of a failure."""
    computer = _computer(settings, who)
    support = settings.get("SUPPORT_TEXT") or t.show(
        "CALL_SUPPORT" if central.setup_kind(settings) == "domain" else "HX_SITE"
    )
    problem = "dns" if cause.found == "name" else cause.problem
    heading, key = FAILED.get(problem, FAILED["other"])
    if cause.found in FOUND:
        text = f"{t.show(FOUND[cause.found], computer, str(connect.address(computer)[1]))}\n{support}"
    else:
        brokers = who.host or f"{computer} {settings.get('BROKER_FALLBACK')}".strip()
        code = "" if cause.code is None else str(cause.code)
        value = {"dns": computer, "broker": brokers, "vm": who.user}.get(problem, code)
        text = t.show(key, value) + ("" if problem == "net" else f"\n{support}")
    title = t.show(heading)
    return f"{t.show(cause.before)} - {title}" if cause.before else title, text


async def failed(person: Person, desk: Desk, who: Who, cause: Cause) -> None:
    """After the last attempt: what happened and what to do."""
    settings, t = conf.Layers(), desk.texts
    heading, text = _explained(t, settings, who, cause)
    footer = t.show(
        "HOST_FOOTER", socket.gethostname(), await connect.own_ip(), f"{time.strftime('%d/%m')} {texts.hour(settings)}"
    )
    await person.ask("error", heading, text, ok(desk.texts), seconds=60, small=footer)


async def help_screen(person: Person, desk: Desk, who: Who, found: str, code: int | None = None) -> str:
    """The help to connect with one PC (no domain): the steps for what was found, and the same on the site as a QR code.
    "retry", "address" (change it), "back" or "ok"."""
    t = desk.texts
    computer = _computer(conf.Layers(), who)
    host, port = connect.address(computer)
    heading, steps = HELP[found]
    value = str(port) if found in ("rdp-off", "far") else "?" if code is None else str(code)
    if found == "password":
        buttons, mode = ok(desk.texts), "password"
    else:
        buttons = [
            Button("back", t.show("BACK_LOGIN")),
            Button("address", t.show("HX_CHANGE")),
            Button("retry", t.show("HX_RETRY"), main=True),
        ]
        mode = "connect"
    event(f"connection help shown ({mode}): {found}")
    return await person.ask(
        "error",
        t.show(heading, computer if found != "far" else host),
        f"{t.show('HX_TOOL')}\n\n{t.show(steps, value)}",
        buttons,
        small=t.show("HOST_IP", socket.gethostname(), await connect.own_ip()),
        picture=paths.HOME / "help" / f"qr-{found}.png",
        beside=t.show("HX_QR"),
    )


async def refused(person: Person, desk: Desk, who: Who, word: str, why: str) -> str:
    """The user or the password refused: never tried again, the attempts would lock the account. The connection help
    shown, or ""."""
    if who.kind:  # the person was right (the TPM opened it): Windows refused what the device keeps, the administrator's
        event(f"sign-in refused for {who.user} ({why}): the {who.kind} kept for {who.person} on this device")
        key = "SIGNIN_REFUSED"
    else:
        event(f"sign-in refused for {who.user} ({why})")
        await client.request("password.forget")
        key = f"C_{word}"
    setup = central.setup_kind(conf.Layers())
    # without a domain the Microsoft account and the PIN of Windows Hello are the usual cause: its steps
    if setup != "domain" and key == "C_INVALID":
        await help_screen(person, desk, who, "password")
        return "password"
    hint = f"\n\n{desk.texts.show('C_MSACCOUNT')}" if setup == "workgroup" else ""
    await person.ask("error", "", desk.texts.show(key) + hint, ok(desk.texts), seconds=20)
    return ""
