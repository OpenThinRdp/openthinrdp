"""The closed list: all that the kiosk may have done as root. Nothing else is, whatever it asks."""

from collections.abc import Callable, Iterator, Mapping
from dataclasses import dataclass
from typing import cast

from ..settings import save, values
from ..settings.device import Device
from .fields import ACCOUNT, HOST, LINE, MAC, USB_ID, YES_NO, Check, settings, several, text
from .script import Script

SYSTEMCTL = "/usr/bin/systemctl"
WORD = text(rf"([^-{values.CONTROL}][^{values.CONTROL}]*)?")  # empty, or a word that is no option
FOLDER = {"share": LINE, "user": LINE, "password": LINE, "domain": LINE, "pin": LINE}
FOLDER_FORM = "MGMT_SHARE={share}\nMGMT_USER={user}\nMGMT_PASSWORD={password}\nDOMAIN={domain}\nSETTINGS_PIN={pin}\n"


@dataclass(frozen=True)
class Function:
    """An operation done here, in Python: yields its lines and returns its code, as a Script."""

    work: Callable[[Mapping[str, object], Mapping[str, str]], Iterator[str]]
    fields: Mapping[str, Check]

    def run(self, given: Mapping[str, object], caller: Mapping[str, str]) -> Iterator[str]:
        return self.work(given, caller)


def save_settings(given: Mapping[str, object], caller: Mapping[str, str]) -> Iterator[str]:
    saved, said = save.save(
        cast(dict[str, str], given["settings"]), Device(for_kiosk=bool(caller)), heal=given["heal"] == "yes"
    )
    yield from said
    return 0 if saved else 1


OPERATIONS: dict[str, Script | Function] = {
    "settings.save": Function(save_settings, {"settings": settings, "heal": YES_NO}),
    "pin.check": Script(("run", "settings.pin", "check"), {"pin": LINE}, "{pin}\n"),
    "folder.test": Script(("run", "report.probe"), FOLDER, FOLDER_FORM, seconds=90),
    "signin.find": Script(
        ("run", "signin", "find", "{user}"), {"user": ACCOUNT, "secret": LINE}, "{secret}\n", seconds=90
    ),
    "password.get": Script(("run", "remember", "get")),
    "password.keep": Script(("run", "remember", "store", "{user}"), {"user": LINE, "password": LINE}, "{password}"),
    "password.forget": Script(("run", "remember", "forget")),
    "wake.learn": Script(("run", "remember", "mac", "{host}", "{mac}"), {"host": HOST, "mac": MAC}),
    "wifi.scan": Script(("run", "net.wifi_page", "scan")),
    "wifi.known": Script(("run", "net.wifi_page", "known")),
    "wifi.connect": Script(
        ("run", "net.wifi_page", "connect"),
        {"name": LINE, "key": LINE, "pin": LINE},
        "{name}\n{key}\n{pin}\n",
        seconds=120,
    ),
    "wifi.forget": Script(("run", "net.wifi_page", "forget"), {"name": LINE, "pin": LINE}, "{name}\n{pin}\n"),
    # the first time it installs the package
    "bluetooth.scan": Script(("run", "bluetooth", "scan"), seconds=600),
    "bluetooth.pair": Script(("run", "bluetooth", "pair", "{mac}"), {"mac": MAC, "pin": LINE}, "{pin}\n", seconds=600),
    "bluetooth.remove": Script(
        ("run", "bluetooth", "remove", "{mac}"), {"mac": MAC, "pin": LINE}, "{pin}\n", seconds=600
    ),
    "usb.eject": Script(("run", "usb.eject"), seconds=300),  # a slow stick writes what is left
    "usb.hold": Script(("run", "usb.hold", "hold", "{ids}"), {"ids": several(USB_ID, 64)}),
    "usb.release": Script(("run", "usb.hold", "release")),
    "browser.install": Script(("run", "need", "chromium"), seconds=1800),
    "hardware.test": Script(("run", "health.selftest", "--save"), seconds=600),
    "diagnostics.collect": Script(("run", "health.bundle", "{why}"), {"why": text("device|watchdog")}, seconds=300),
    # the scripts of the site: the event alone, the name of the script is root's to read
    "script.session": Script(("run", "scripts", "session", "{user}", "{computer}"), {"user": WORD, "computer": WORD}),
    "script.end": Script(("run", "scripts", "end", "{code}"), {"code": text("[0-9]{0,3}")}),
    "screen.release": Script(("run", "screen_handover", "release")),
    "screen.quit": Script(("run", "screen_handover", "quit")),
    "power.off": Script((SYSTEMCTL, "poweroff"), with_errors=True),
    "power.restart": Script((SYSTEMCTL, "reboot"), with_errors=True),
}
