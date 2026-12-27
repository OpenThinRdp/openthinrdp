"""The Wi-Fi page of the kiosk (wifi.sh, as root through otrd).
wifi scan       "signal_dBm<TAB>security<TAB>ssid" per line, strongest first, one line per name (psk, eap, open, wep).
                Exit 2 = no Wi-Fi adapter, 3 = the adapter did not answer the search.
wifi connect    name, password and PIN of the settings (empty without one) on stdin. Tried FIRST with a wpa_supplicant
                of its own, the settings untouched; only a right password is saved and the Wi-Fi started with it.
                Prints "step NAME" lines and ends with "result CODE [detail]": ok <address> | added <address> | noip |
                wrongkey | notfound | timeout | invalid | nowifi | busy | pin | saveerror <message>; "central" after
                it when the folder sets another network, which will come back at its next check
wifi known      "main|extra|personal<TAB>ssid" per line
wifi forget     one of the device's own networks (name, then the PIN, on stdin): "result" forgotten, notpersonal,
                busy, pin or saveerror <message>
"""

import contextlib
import signal
import sys
import time
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path

from .. import conf, events, files, sent, texts
from ..settings import central, pin, save, values
from ..settings.device import Device, started_by_kiosk
from ..shell import run
from . import wireless
from .wifi import KNOWN_MAX, OWN, add, forget_known, known, known_names, update
from .wifi_adapter import prefer, radio, routable, scan, try_key

LOCK = Path("/run/openthinrdp-wifi.lock")
SAVE_WAIT = 15  # seconds for another save: the page is ended after two minutes, with the Wi-Fi of now stopped


class Ended(Exception):
    """The result line of a connect or a forget that stops here."""


def _save(given: dict[str, str], device: Device, *, only_check: bool = False) -> str:
    """ "" or why the settings were not saved (or would not be)."""
    done, lines = save.save(given, device, heal=True, only_check=only_check, wait=SAVE_WAIT)
    return "" if done else (lines or [""])[0]


def _central_other(ssid: str) -> bool:
    sets = [v["WIFI_SSID"] for c in central.copies().values() if "WIFI_SSID" in (v := central.parse(c))]
    return bool(sets) and ssid not in sets


def _network(ssid: str, psk: str) -> str:
    """The key of the network in hex, refused when name or password cannot be (the rules of the settings)."""
    key = values.wifi_key(ssid, psk)
    if not key or not 1 <= len(files.to_bytes(ssid)) <= 32:
        raise Ended("invalid")
    return key


def _step(name: str) -> None:
    print(f"step {name}", flush=True)


@dataclass(frozen=True)
class _Join:
    """A network asked from the page, and what of the settings it changes."""

    ssid: str
    key: str  # in hex
    given: dict[str, str]  # the settings that change, and the PIN typed for them
    own: bool  # one more network of the device: the settings stay
    main: bool  # it is the main network of the settings
    was_on: bool


def _asked(ssid: str, psk: str, typed_pin: str) -> _Join:
    key, get = _network(ssid, psk), conf.Layers().get
    main = get("WIFI") != "on" or get("WIFI_SSID") in ("", ssid)
    slot = next((n for n in values.WIFI_OTHERS if get(f"WIFI_SSID{n}") == ssid), "")
    given = (
        {f"WIFI_PSK{slot}": psk}
        if slot and not main
        else {"WIFI": "on", "WIFI_SSID": ssid, "WIFI_SECURITY": "psk", "WIFI_PSK": psk}
    )
    if typed_pin:
        given["SETTINGS_PIN"] = typed_pin
    return _Join(ssid, key, given, not main and not slot, main, get("WIFI") == "on")


def join(nic: str, ssid: str, psk: str, typed_pin: str, device: Device) -> str:
    """The network tried, saved and started: its result line."""
    asked = _asked(ssid, psk, typed_pin)
    # one more network of the device changes no setting. Else checked BEFORE the Wi-Fi of now is stopped, as the save
    # will be: one refused stops nothing
    if not asked.own and (refused := _save(asked.given, device, only_check=True)):
        events.event(f"Wi-Fi from the page: {ssid} not tried, the settings would be refused: {refused}")
        raise Ended(f"saveerror {refused}")
    with _stopped(nic, asked.was_on):
        _tried(nic, asked)
        _step("save")
        _keep(asked, device)
    _step("dhcp")
    return _started(nic, asked)


@contextlib.contextmanager
def _stopped(nic: str, was_on: bool) -> Iterator[None]:
    """The Wi-Fi of now stopped while a network is tried and kept: whatever ends that, it comes back."""
    _step("stop")
    radio(nic, False)
    try:
        yield
    except BaseException:
        if was_on:
            radio(nic, True)
        raise


def _tried(nic: str, asked: _Join) -> None:
    run("ip", "link", "set", nic, "up")
    _step("test")
    if (tried := try_key(nic, asked.ssid, asked.key, conf.Layers().get("WIFI_COUNTRY"))) != "ok":
        events.event(f"Wi-Fi from the page: {asked.ssid} not joined ({tried}), the settings of before kept")
        raise Ended(tried)


def _not_written() -> Ended:
    say = texts.Texts(conf.for_words().get("LANGUAGE"))
    return Ended(f"saveerror {say.say('BAD_WRITE', str(OWN.plain))}")


def _keep(asked: _Join, device: Device) -> None:
    if asked.own:
        if not (add(asked.ssid, asked.key) and update({}, force=True)):
            raise _not_written()
        count = f"{len(known())} of {KNOWN_MAX}"
        events.event(f"Wi-Fi from the page: {asked.ssid} added to the networks of this device ({count})")
        return
    if refused := _save(asked.given, device):
        raise Ended(f"saveerror {refused}")


def _started(nic: str, asked: _Join) -> str:
    """The network started, its address waited for: the result line."""
    # turned on now, the save started it; already on, it was stopped for the try
    if asked.was_on:
        radio(nic, True)
    if not (found := routable(nic, 20)):
        radio(nic, False)
        radio(nic, True)
        found = routable(nic, 20)
    found = prefer(nic, asked.ssid) or found
    other = " central" if asked.main and _central_other(asked.ssid) else ""
    if not found:
        events.event(f"Wi-Fi from the page: joined {asked.ssid}, no address from the network")
        return f"noip{other}"
    events.event(f"Wi-Fi from the page: connected to {asked.ssid}, {found}")
    return f"{'added' if asked.own else 'ok'} {found.split('/')[0]}{other}"


@contextlib.contextmanager
def _one_at_a_time(typed_pin: str, device: Device) -> Iterator[None]:
    """One change of the Wi-Fi at a time. The PIN is checked here too: the kiosk can ask otrd for it without its
    screen."""
    if device.from_kiosk and pin.check(typed_pin, "Wi-Fi page").value:
        raise Ended("pin")
    with files.locked(LOCK, 0) as mine:
        if not mine:
            raise Ended("busy")
        yield


def connect(typed: list[str]) -> str:
    ssid, psk, typed_pin = typed
    device = Device(for_kiosk=started_by_kiosk())
    with _one_at_a_time(typed_pin, device):
        if not wireless():
            raise Ended("nowifi")
        return join(wireless()[0], ssid, psk, typed_pin, device)


def forget(typed: list[str]) -> str:
    ssid, typed_pin = typed
    with _one_at_a_time(typed_pin, Device(for_kiosk=started_by_kiosk())):
        if ssid not in known_names():
            raise Ended("notpersonal")
        if not (forget_known(ssid) and update({}, force=True)):
            raise _not_written()
        time.sleep(2)  # the adapter is busy for a moment with the new list
        events.event(f"Wi-Fi from the page: {ssid} forgotten")
        return "forgotten"


def listed() -> list[tuple[str, str]]:
    get = conf.Layers().get
    main = [("main", get("WIFI_SSID"))] if get("WIFI") == "on" else []
    others = [("extra", get(f"WIFI_SSID{n}")) for n in values.WIFI_OTHERS]
    return [(kind, name) for kind, name in [*main, *others, *(("personal", n) for n in known_names())] if name]


def _typed(count: int) -> list[str]:
    lines = sent.typed().split("\n")
    return (lines + [""] * count)[:count]


def main(arguments: list[str]) -> int:
    sys.stdin.reconfigure(errors=files.ERRORS)  # type: ignore[union-attr]  # the standard streams are text wrappers
    sys.stdout.reconfigure(errors=files.ERRORS)  # type: ignore[union-attr]  # the standard streams are text wrappers
    # otrd ends a page that takes too long: it leaves as by an error, the Wi-Fi of before started again
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(1))
    match arguments:
        case ["scan"]:
            return scan(wireless()[0]) if wireless() else 2
        case ["connect" | "forget" as what]:
            try:
                print("result", connect(_typed(3)) if what == "connect" else forget(_typed(2)))
            except Ended as result:
                print("result", result)
        case ["known"]:
            for kind, name in listed():
                print(f"{kind}\t{name}")
        case _:
            print(
                "usage: wifi.sh scan | connect (name and password on stdin) | known | forget (name on stdin)",
                file=sys.stderr,
            )
            return 2
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
