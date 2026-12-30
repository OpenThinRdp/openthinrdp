"""New settings, checked against what the device has: nothing on the disk changes here."""

from dataclasses import dataclass

from .. import conf, proxy, texts
from . import central, pin, rules
from .checked import Problem
from .device import Device
from .kinds import KINDS, pattern
from .schema import Schema


@dataclass(frozen=True)
class Wrong:
    keys: tuple[str, ...]  # the settings it is about; none = no default can mend it
    problem: Problem


class Check:
    """The settings as they would be with GIVEN. LENIENT: what was saved earlier, is not valid any more and is not
    changed now does not refuse the rest (the settings page of the kiosk, where the person has no other way out)."""

    def __init__(
        self, given: dict[str, str], settings: conf.Layers, schema: Schema, device: Device, *, lenient: bool
    ) -> None:
        self.given, self.settings, self.schema, self.device, self.lenient = given, settings, schema, device, lenient
        self.values: dict[str, str] = {}
        self.wifi_keys: dict[str, str] = {}
        self.lost_wifi_key = False
        self.lost_language = ""
        self.setup_kind = central.setup_kind(settings)
        self._wrong: list[Wrong] = []
        for key, setting in schema.settings.items():
            self.values[key], problems = KINDS.get(setting.kind, pattern)(schema, setting, self.new(key))
            self._wrong += [Wrong((key,), p) for p in problems]
        language = self.new("LANGUAGE").lower()
        if self.values["LANGUAGE"] == "en" and language != "en" and not texts.file_of(language):
            self.lost_language = language
        for rule in rules.RULES:
            rule(self)

    def saved(self, key: str) -> str:
        if key == "HOSTNAME":  # not in a settings file
            return self.device.hostname
        return pin.saved(self.settings) if key == pin.KEY else self.settings.get(key)

    def new(self, key: str) -> str:
        """The value given, else the one in use. An empty name of the device is no change either."""
        value = self.given[key].strip(" ") if key in self.given else self.saved(key)
        if key == "PROXY" and value == proxy.hidden(self.saved(key)):  # as the screen shows it: the same one
            return self.saved(key)
        return value or (self.device.hostname if key == "HOSTNAME" else "")

    def changed(self, key: str) -> bool:
        return key in self.given and self.new(key) != self.saved(key)

    def need(self, good: bool, keys: str, text: str, detail: str = "") -> bool:
        if not good:
            self._wrong.append(Wrong(tuple(keys.split()), (text, detail)))
        return good

    def refuse(self, text: str, detail: str = "") -> None:
        self._wrong.append(Wrong((), (text, detail)))

    def reword(self, key: str, text: str) -> None:
        self._wrong = [Wrong(w.keys, (text, w.problem[1])) if w.keys == (key,) else w for w in self._wrong]

    def accept(self, key: str) -> None:
        self._wrong = [w for w in self._wrong if w.keys != (key,)]

    def _mendable(self, wrong: Wrong) -> bool:
        return self.lenient and bool(wrong.keys) and not any(self.changed(k) for k in wrong.keys)

    @property
    def errors(self) -> list[Problem]:
        """What refuses the save."""
        return [w.problem for w in self._wrong if not self._mendable(w)]

    @property
    def outdated(self) -> list[str]:
        """The settings to put back to their default. Never one the management folder sets: it is the folder's to mend,
        stays as it is, and otr/settings/folder.py tells the manager."""
        folder = central.keys() or set()
        return sorted({k for w in self._wrong if self._mendable(w) and not set(w.keys) <= folder for k in w.keys})

    def mended(self) -> "Check":
        """The same settings with the outdated ones at their default."""
        defaults = {k: self.settings.default(k) for k in self.outdated}
        return Check(self.given | defaults, self.settings, self.schema, self.device, lenient=self.lenient)
