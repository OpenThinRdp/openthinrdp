"""What is said of a session: to the events when it ends, to the person when no desktop comes (the user refused, the
last attempt failed, the help for one PC)."""

import socket
import time
from dataclasses import dataclass

from .. import client, conf, connect, elsewhere, events, paths, texts
from ..freerdp import Desk, Who
from ..settings import central, values
from ..texts import Texts
from . import after, watch
from .after import Attempt, Hand, How, Next, Outcome
from .person import Button, Message, Person, ok
from .progress import Progress, Stage, Traffic

# why there is no desktop -> heading, text. One line each.
FAILED = {
    "net": ("E_NET", "T_NET"),
    "noaddr": ("E_NET", "T_NOADDR"),
    "dns": ("E_DNS", "T_DNS"),
    "broker": ("E_BROKER", "T_BROKER"),
    "vm": ("E_VM", "T_VM"),
    "udp": ("E_UDP", "T_UDP"),
    "gateway": ("E_GATEWAY", "T_GATEWAY"),
    "other": ("E_OTHER", "T_OTHER"),
}
# the phase a way to a desktop stopped in (phases.py) -> its name on the screen
PHASE_NAMES = {
    "network": "PH_NETWORK",
    "name": "PH_NAME",
    "reachable": "PH_REACHABLE",
    "security": "PH_SECURITY",
    "login": "PH_LOGIN",
    "broker": "PH_BROKER",
    "vm": "PH_VM",
    "desktop": "PH_DESKTOP",
}
# the reasons that have words of their own, instead of those of the problem
WHY = {
    "BROKER_STUCK": "WHY_BROKER_STUCK",
    "BROKER_NOT_READY": "WHY_BROKER_SLOW",
    "VPN_DOWN": "WHY_VPN",
    "CONNECT_FAILED": "WHY_NO_ANSWER",
    "SECURITY_NEGO_CONNECT_FAILED": "WHY_SECURITY",
    "TLS_CONNECT_FAILED": "WHY_SECURITY",
    "ACTIVATION_TIMEOUT": "WHY_ACTIVATION",
    "CB_DESTINATION_NOT_FOUND": "WHY_CB_NOT_FOUND",
    "CB_LOADING_DESTINATION": "WHY_CB_NOT_READY",
    "CB_REDIRECTING_TO_DESTINATION": "WHY_CB_REDIRECT",
    "CB_SESSION_ONLINE_VM_WAKE": "WHY_CB_NOT_READY",
    "CB_SESSION_ONLINE_VM_BOOT": "WHY_CB_NOT_READY",
    "CB_SESSION_ONLINE_VM_BOOT_TIMEOUT": "WHY_CB_NOT_READY",
    "CB_SESSION_ONLINE_VM_NO_DNS": "WHY_CB_NO_DNS",
    "CB_DESTINATION_POOL_NOT_FREE": "WHY_CB_FULL",
    "CB_CONNECTION_CANCELLED": "WHY_CB_CANCELLED",
    "CB_CONNECTION_ERROR_INVALID_SETTINGS": "WHY_CB_SETTINGS",
    "CB_SESSION_ONLINE_VM_SESSMON_FAILED": "WHY_CB_SESSMON",
    "PROXY_TS_CONNECTFAILED": "WHY_GW_TARGET",
    "PROXY_NAP_ACCESSDENIED": "WHY_GW_USER",
    "PROXY_RAP_ACCESSDENIED": "WHY_GW_RESOURCE",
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


def duration(seconds: float) -> str:
    return f"{int(seconds)} s" if seconds < 120 else f"{int(seconds) // 60} min"


def tag(phase: str, reason: str) -> str:
    """Where an attempt stopped and why, at the end of its event."""
    return f" [phase: {phase}, reason: {reason}]" if reason else ""


def _where(t: Texts, phase: str, reason: str) -> str:
    """The line of a screen that says the phase and the reason; "" when there is none."""
    return t.show("LINE_PHASE", t.show(PHASE_NAMES[phase]), reason) if reason else ""


def stopped(t: Texts, phase: str, reason: str) -> str:
    """The attempt given up after its time."""
    said = t.show(WHY[reason]) if reason in WHY else t.show("E_TIMEOUT", str(watch.NO_DESKTOP))
    return f"{said}\n{_where(t, phase, reason)}"


def signed_in(user: str, progress: Progress, *, again: bool) -> None:
    """The times of a sign-in: the broker, the machine made ready, Windows until the window. One PC alone has no
    machine to wait for."""
    reached = progress.reached
    start, broker, window = reached[Stage.STARTED], reached[Stage.ANSWERED], reached[Stage.WINDOW]
    moved = reached[Stage.MOVED] if reached[Stage.MOVED] != window else broker
    events.event(
        f"sign-in of {user}: {window - start:.1f} s (broker {broker - start:.1f} s, VM {moved - broker:.1f} s, "
        f"Windows {window - moved:.1f} s){', reconnection' if again else ''}"
    )


def session_quality(user: str, traffic: Traffic, now: float) -> None:
    """The quality of a session, for the manager (Experience): from 30 s of it on."""
    if traffic.samples < 6 or not traffic.first:
        return
    seconds = now - traffic.first[0]
    received, measured = traffic.measured()
    average = int(received * 8 / 1000 / max(measured, 1))
    events.event(
        f"session quality of {user}: latency {traffic.delay_total / traffic.samples:.1f} ms "
        f"(max {traffic.delay_most:.1f} ms), "
        f"{average} kbit/s average (peak {traffic.peak} kbit/s), {duration(seconds)}, over "
        f"{'UDP' if traffic.udp else 'TCP'}"
    )


def _left(run: Attempt, user: str, lasted: str, lock: str) -> str:
    """Back to the sign-in screen from this device."""
    match run.hand:
        case Hand.CANCEL:
            return f"connection of {user} cancelled with the button after {int(run.seconds)}s"
        case Hand.MANAGER:
            return f"session of {user} disconnected from the manager after {lasted}"
        case Hand.BADGE:
            return f"session of {user} left the device after {lasted}: a badge was shown"
        case Hand.AWAY:
            return f"session of {user} left the device after {lasted}: {lock} minutes without keyboard and mouse"
    return ""


def _over(user: str, lasted: str, judged: Next, run: Attempt) -> str:
    """Ended on purpose."""
    if judged.how is How.SHUT_DOWN:
        return f"session of {user} ended: Windows was shut down"
    if judged.how is How.HERE:
        return f"session of {user} ended after {lasted} ({judged.why})"
    return f"session of {user} ended after {lasted} ({after.reason(run.end)}, code {run.end.code})"


def ended(who: Who, judged: Next, run: Attempt, lock: str) -> str:
    """The event of a session that ended or dropped; "" = said elsewhere. LOCK = SIGNIN_LOCK."""
    user, lasted, code = who.user, duration(run.seconds), run.end.code
    why, error = after.reason(run.end), run.end.words
    match judged.do:
        case Outcome.SIGN_IN | Outcome.BADGE:
            return _left(run, user, lasted, lock)
        case Outcome.OVER:
            return _over(user, lasted, judged, run)
        case Outcome.DROPPED if judged.how is How.REBOOT:
            return f"session of {user}: Windows is restarting: connecting again when it is back"
        case Outcome.ELSEWHERE if code == after.OTHER_CONNECTION:
            return f"session of {user} taken over by another device after {lasted} (code {code}): no reconnection"
        case Outcome.ELSEWHERE:
            return (
                f"session of {user} disconnected after {lasted} while its VM still runs (code {code}): "
                "taken over by another device or disconnected on the server, no reconnection"
            )
        case Outcome.DROPPED if judged.how is How.REOPENED:
            return f"session of {user} opened again after {lasted}"
        case Outcome.DROPPED if judged.how is How.ONCE_MORE:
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


def closed(who: Who, judged: Next, run: Attempt) -> str:
    """The event of a window that closed before the desktop; "" = said already."""
    code, lasted = run.end.code, duration(run.seconds)
    if judged.how is How.NOT_READY:
        suffix = f" - {run.end.words}" if run.end.words else ""
        return (
            f"session of {who.user} dropped after {lasted} before the desktop was ready (code {code}): "
            f"trying again{suffix}"
        )
    if judged.how is How.RESTARTING:
        return (
            f"session of {who.user} closed by the server (code {code}) {lasted} after it started, "
            "before the desktop was ready: the VM is restarting, signing in again"
        )
    return ""


@dataclass(frozen=True)
class Cause:
    """Why there is no desktop after the last attempt."""

    problem: str  # net, noaddr, dns, broker, vm, udp, other
    found: str = ""  # what the connection check found
    code: int | None = None  # the exit code of FreeRDP
    before: str = ""  # a key for what the heading says first
    phase: str = "network"  # where it stopped (phases.py)
    reason: str = ""  # the name of the code, or ours


def _support(t: Texts, settings: conf.Layers) -> str:
    kind = "CALL_SUPPORT" if central.setup_kind(settings) == "domain" else "HX_SITE"
    return settings.get("SUPPORT_TEXT") or t.show(kind)


def _said(t: Texts, settings: conf.Layers, who: Who, cause: Cause, problem: str) -> str:
    """What happened: the words of the reason when it has some, else those of the problem."""
    computer = who.computer(settings)
    if cause.found in FOUND:
        said = t.show(FOUND[cause.found], computer, str(values.host_port(computer)[1]))
        return f"{said}\n{_support(t, settings)}"
    brokers = who.host or f"{computer} {settings.get('BROKER_FALLBACK')}".strip()
    code = "" if cause.code is None else str(cause.code)
    value = {"dns": computer, "broker": brokers, "vm": who.user}.get(problem, code)
    said = t.show(WHY[cause.reason]) if cause.reason in WHY else t.show(FAILED.get(problem, FAILED["other"])[1], value)
    return said if problem == "net" else f"{said}\n{_support(t, settings)}"


def _explained(t: Texts, settings: conf.Layers, who: Who, cause: Cause) -> tuple[str, str]:
    """(heading, text) of the screen of a failure."""
    problem = "dns" if cause.found == "name" else cause.problem
    text = _said(t, settings, who, cause, problem)
    if where := _where(t, cause.phase, cause.reason):
        text = f"{text}\n{where}"
    title = t.show(FAILED.get(problem, FAILED["other"])[0])
    return f"{t.show(cause.before)} - {title}" if cause.before else title, text


async def failed(person: Person, desk: Desk, who: Who, cause: Cause, retry: bool = False) -> bool:
    """After the last attempt: what happened and what to do. RETRY: with a button to try again, true when pressed."""
    settings, t = conf.Layers.now(), desk.texts
    heading, text = _explained(t, settings, who, cause)
    footer = t.show(
        "HOST_FOOTER", socket.gethostname(), await connect.own_ip(), f"{time.strftime('%d/%m')} {texts.hour(settings)}"
    )
    buttons, seconds, left = ok(t), 60, None
    if retry:
        buttons = [Button("back", t.show("BACK_LOGIN")), Button("retry", t.show("HX_RETRY"), main=True)]
        seconds, left = 300, "back"
    answer = await person.ask(Message("error", heading, text, small=footer, left=left), buttons, seconds=seconds)
    return answer == "retry"


def _code_of(cause: "Cause | None") -> str:
    return "?" if not cause or cause.code is None else str(cause.code)


def _below(t: Texts, cause: "Cause | None") -> str:
    """The phase and the reason under the steps of the help."""
    where = _where(t, cause.phase, cause.reason) if cause else ""
    return f"\n\n{where}" if where else ""


async def help_screen(person: Person, desk: Desk, computer: str, found: str, cause: Cause | None = None) -> str:
    """The help to connect with one PC (no domain): the steps for what was found, and the same on the site as a QR code.
    "retry", "address" (change it), "back" or "ok"."""
    t = desk.texts
    host, port = values.host_port(computer)
    heading, steps = HELP[found]
    value = str(port) if found in ("rdp-off", "far") else _code_of(cause)
    if found == "password":
        buttons, mode = ok(desk.texts), "password"
    else:
        buttons = [
            Button("back", t.show("BACK_LOGIN")),
            Button("address", t.show("HX_CHANGE")),
            Button("retry", t.show("HX_RETRY"), main=True),
        ]
        mode = "connect"
    events.event(f"connection help shown ({mode}): {found}")
    message = Message(
        "error",
        t.show(heading, computer if found != "far" else host),
        f"{t.show('HX_TOOL')}\n\n{t.show(steps, value)}{_below(t, cause)}",
        small=t.show("HOST_IP", socket.gethostname(), await connect.own_ip()),
        picture=paths.HOME / "help" / f"qr-{found}.png",
        beside=t.show("HX_QR"),
        left="back",
    )
    return await person.ask(message, buttons)


async def _forget_remembered(who: Who) -> None:
    """A refusal is about the password remembered only when it was that one, for that user: anyone at the keyboard can
    have another refused."""
    user, tab, password = (await client.request("password.get")).text.partition("\t")
    if tab and password == who.secret and elsewhere.account(user) == elsewhere.account(who.user):
        await client.request("password.forget")


async def refused(person: Person, desk: Desk, who: Who, word: str, why: str) -> str:
    """The user or the password refused: never tried again, the attempts would lock the account. The connection help
    shown, or ""."""
    if who.kind:  # the person was right (the TPM opened it): Windows refused what the device keeps, the administrator's
        events.event(f"sign-in refused for {who.user} ({why}): the {who.kind} kept for {who.person} on this device")
        key = "SIGNIN_REFUSED"
    else:
        events.event(f"sign-in refused for {who.user} ({why})")
        await _forget_remembered(who)
        key = f"C_{word}"
    # without a domain the Microsoft account and the PIN of Windows Hello are the usual cause: its steps
    if key == "C_INVALID" and central.setup_kind(conf.Layers.now()) != "domain":
        await help_screen(person, desk, who.computer(conf.Layers.now()), "password")
        return "password"
    await person.ask(Message("error", "", desk.texts.show(key)), ok(desk.texts), seconds=20)
    return ""
