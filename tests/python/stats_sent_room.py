"""What the tests of test_stats_sent*.py share."""

import os
import unittest
from pathlib import Path
from typing import Any
from unittest import mock

import fakes
import places
from otr import conf, device, disk, hardware, paths, stats_data, stats_log
from otr.net import wifi
from otr.settings import central

NOW = 1_800_000_000


SITE = "01234567-89ab-cdef-0123-456789abcdef"


WEEK = 7 * 86400


LAYERS = conf.Layers


def at(seconds: float) -> str:
    return stats_log.when(seconds)


class Machine(unittest.TestCase):
    """A device in a folder of its own: its files, its hardware, its settings."""

    def setUp(self) -> None:
        self.room = places.folder_of(self)
        self.values: dict[str, str] = {"LANGUAGE": "it", "ANON_STATS": "full"}
        self.said = {"journalctl": ""}
        self.wifi_known: list[str] = []
        self.facts: dict[str, Any] = {
            "vendor": "Dell Inc.",
            "product": "OptiPlex  3000",
            "cpu": "Intel(R) N100",
            "live": False,
            "tpm": True,
            "screens": [hardware.Screen("DP-1", "1920x1080")],
            "usb": [],
            "pci": [],
            "nic": "enp1s0",
            "wifi": [],
            "version": "0.5.0",
            "freerdp": "3.34.1-dev0",
            "setup": "",
            "full": False,
        }
        for name in ("state", "log"):
            (self.room / name).mkdir()
        self.files()
        self.hardware()

    def files(self) -> None:
        fakes.patch_all(
            self,
            (
                *places.under(
                    self.room,
                    paths,
                    STATE="state",
                    LOG="log",
                    EVENTS="log/events.log",
                    PERSIST="persist",
                    HOME="home",
                ),
                (stats_data.Stamps, "memory", self.room / "memory"),
                (stats_data, "Path", lambda name: self.room / str(name).lstrip("/")),
                (conf, "Layers", self.layers),
            ),
        )

    def hardware(self) -> None:
        facts = self.facts
        model = lambda: hardware.Model(facts["vendor"], facts["product"], "", "", "", "")
        fakes.patch_all(
            self,
            (
                (hardware, "model", model),
                (hardware, "processor", lambda: facts["cpu"]),
                (hardware, "memory", lambda: {"MemTotal": 8 * 1048576}),
                (hardware, "live", lambda: facts["live"]),
                (hardware, "tpm", lambda: facts["tpm"]),
                (hardware, "screens", lambda: facts["screens"]),
                (hardware, "usb", lambda: facts["usb"]),
                (hardware, "pci", lambda: facts["pci"]),
                (hardware, "route", lambda: ("192.0.2.1", facts["nic"])),
                (hardware, "network", lambda: mock.Mock(wifi=facts["wifi"])),
                (device, "version", lambda: facts["version"]),
                (device, "freerdp", lambda: facts["freerdp"]),
                (device, "architecture", lambda: "amd64"),
                (central, "setup_kind", lambda _settings: facts["setup"]),
                (wifi, "known_names", lambda: self.wifi_known),
                (disk, "lacks", lambda _kb: "full" if facts["full"] else ""),
                (stats_log.shell, "output", lambda program, *_: self.said.get(program, "")),
                (os, "uname", lambda: mock.Mock(machine="x86_64", release="6.12.9-amd64")),
            ),
        )

    def layers(self, *_: object) -> Any:
        made = LAYERS(())
        made.layers = [self.values]
        return made

    def put(self, name: str, text: str = "") -> Path:
        file = self.room / name
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_text(text)
        return file

    def events(self, *lines: tuple[int, str]) -> None:
        self.put("log/events.log", "".join(f"{at(when)} {line}\n" for when, line in lines))

    def data(self, printing: bool = False) -> stats_data.Data:
        with mock.patch("time.time", return_value=NOW):
            return stats_data.Data(printing)

    def found(self, items: list[tuple[str, str, object]], event: str) -> dict[str, object]:
        return {key: value for of, key, value in items if of == event and key not in ("usb", "detail")}
