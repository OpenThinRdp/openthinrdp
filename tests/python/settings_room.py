"""What the tests of test_settings*.py share."""

from unittest import mock

from otr import conf
from otr.settings import pin, schema
from otr.settings.check import Check
from otr.settings.device import Device

SCHEMA = schema.load()


KEY = "0" * 64


class SettingsDevice(Device):
    """A device without anything of its own."""

    hostname, from_kiosk, has_wpa = "thin-1", False, True
    browsers, eap_password, folder_login, folder_password = ["chromium"], "", "", ""

    def __init__(self, **facts: object) -> None:
        super().__init__()
        self.wifi: dict[str, str] = {}
        self.__dict__.update(facts)

    def wifi_key(self, network: str) -> str:
        return self.wifi.get(network, "")


def layers(saved: dict[str, str] | None = None) -> conf.Layers:
    made = conf.Layers()
    made.layers[:2] = [saved or {}, {}]
    return made


def check(
    given: dict[str, str], saved: dict[str, str] | None = None, *, lenient: bool = False, **facts: object
) -> Check:
    with mock.patch.object(pin, "saved", return_value=""):
        return Check(given, layers(saved), SCHEMA, SettingsDevice(**facts), lenient=lenient)


def said(c: Check) -> list[str]:
    return [text for text, _ in c.errors]
