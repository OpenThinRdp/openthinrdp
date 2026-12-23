"""The Wi-Fi page of the kiosk (wifi.sh, as root through otrd).
wifi scan       "signal_dBm<TAB>security<TAB>ssid" per line, strongest first, one line per name (psk, eap, open, wep).
                Exit 2 = no Wi-Fi adapter, 3 = the adapter did not answer the search.
wifi connect    name, password and PIN of the settings (empty without one) on stdin. Tried FIRST with a wpa_supplicant
                of its own, the settings untouched; only a right password is saved and the Wi-Fi started with it.
                Prints "step NAME" lines and ends with "result CODE [detail]": ok <address> | added <address> | noip |
                wrongkey | notfound | timeout | invalid | nowifi | busy | pin | saveerror <message>; "central" after
                it when the folder sets another network, which will come back at its next check
wifi known      "main|extra|personal<TAB>ssid" per line
wifi forget     one of the device's own networks (name, then the PIN, on stdin)
"""

import contextlib
import fcntl
import hashlib
import re
import sys
import time
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path

from .. import conf, events, files, paths
from ..settings import pin, save
from ..settings.device import Device, started_by_kiosk
from . import run, wireless
from .wifi import KNOWN_MAX, OTHERS, add, forget_known, known, known_names, update
from .wifi_adapter import prefer, radio, routable, scan, try_key

HEX_KEY = re.compile(r"[0-9a-fA-F]{64}")

LOCK = Path("/run/openthinrdp-wifi.lock")


class Ended(Exception):
    """The result line of a connect or a forget that stops here."""


def _save(given: dict[str, str], device: Device, *, only_check: bool = False) -> str:
    """ "" or why the settings were not saved (or would not be)."""
    done, lines = save.save(given, device, heal=True, only_check=only_check)
    return "" if done else (lines or [""])[0]


def _central_other(ssid: str) -> bool:
    sets = [
        v["WIFI_SSID"]
        for f in paths.STATE.glob("central-*.conf")
        if "WIFI_SSID" in (v := conf.parse((files.read(f) or "").removeprefix("\ufeff")))
    ]
    return bool(sets) and ssid not in sets


def _network(ssid: str, psk: str) -> str:
    """The key of the network in hex, refused when name or password cannot be (the rules of the settings)."""
    if not 1 <= len(files.to_bytes(ssid)) <= 32 or not (HEX_KEY.fullmatch(psk) or 8 <= len(files.to_bytes(psk)) <= 63):
        raise Ended("invalid")
    if HEX_KEY.fullmatch(psk):
        return psk.lower()
    return hashlib.pbkdf2_hmac("sha1", files.to_bytes(psk), files.to_bytes(ssid), 4096, 32).hex()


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
    slot = next((n for n in OTHERS if get(f"WIFI_SSID_{n}") == ssid), "")
    given = (
        {f"WIFI_PSK_{slot}": psk}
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


def _keep(asked: _Join, device: Device) -> None:
    if asked.own:
        add(asked.ssid, asked.key)
        update({}, force=True)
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
    central = " central" if asked.main and _central_other(asked.ssid) else ""
    if not found:
        events.event(f"Wi-Fi from the page: joined {asked.ssid}, no address from the network")
        return f"noip{central}"
    events.event(f"Wi-Fi from the page: connected to {asked.ssid}, {found}")
    return f"{'added' if asked.own else 'ok'} {found.split('/')[0]}{central}"


@contextlib.contextmanager
def _one_at_a_time(typed_pin: str, device: Device) -> Iterator[None]:
    """the kiosk can ask otrd for this without its screen: the PIN checked here too. One change of the Wi-Fi at a
    time."""
    if device.from_kiosk and pin.check(typed_pin):
        raise Ended("pin")
    with open(LOCK, "w", encoding="ascii") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            raise Ended("busy") from None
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
        forget_known(ssid)
        update({}, force=True)
        time.sleep(2)  # a search right after found nothing: the adapter is busy with the new list
        events.event(f"Wi-Fi from the page: {ssid} forgotten")
        return "forgotten"


def listed() -> list[tuple[str, str]]:
    get = conf.Layers().get
    main = [("main", get("WIFI_SSID"))] if get("WIFI") == "on" else []
    others = [("extra", get(f"WIFI_SSID_{n}")) for n in OTHERS]
    return [(kind, name) for kind, name in [*main, *others, *(("personal", n) for n in known_names())] if name]


def _typed(count: int) -> list[str]:
    lines = sys.stdin.read().split("\n")
    return (lines + [""] * count)[:count]


def main(arguments: list[str]) -> int:
    sys.stdin.reconfigure(errors=files.ERRORS)  # type: ignore[union-attr]
    sys.stdout.reconfigure(errors=files.ERRORS)  # type: ignore[union-attr]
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
            print("usage: wifi.sh scan | connect (name and password on stdin) | known | forget (name on stdin)")
            return 2
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
