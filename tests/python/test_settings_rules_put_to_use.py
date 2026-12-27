"""Every kind of value and every rule between settings: what is taken, in which form, and what is said otherwise."""

import socket
import unittest
from pathlib import Path
from unittest import mock

import fakes
from otr import secret
from otr.settings import apply, kiosk, pin
from recorder import keywords, noted
from settings_room import check


class PutToUse(fakes.Device):
    def setUp(self) -> None:
        super().setUp()
        self.kept: dict[str, str] = {}
        self.refused: set[str] = set()
        for name, label in (("EAP_PASSWORD", "eap-password"), ("SMB", "smb.cred")):
            self.patch(secret, name, mock.Mock(keep=self.keeper(label)))
        self.patch(apply.wifi, "update", lambda keys: "wifi" not in self.refused)

    def keeper(self, label: str) -> object:
        def keep(text: str) -> bool:
            self.kept[label] = text
            return label not in self.refused

        return keep

    def secrets(self, given: dict[str, str], saved: dict[str, str] | None = None, **facts: object) -> list[str]:
        return apply.secrets(check(given, saved, **keywords(facts)))

    def test_only_what_is_new_is_written(self) -> None:
        self.assertEqual(self.secrets({"EAP_PASSWORD": "p"}), [])
        self.assertEqual(self.kept, {"eap-password": "p\n"})
        self.kept.clear()
        self.secrets({"EAP_PASSWORD": "p"}, eap_password="p")
        self.secrets({})
        self.assertEqual(self.kept, {})
        self.secrets({"MGMT_USER": "D\\u", "MGMT_PASSWORD": "q"}, folder_password="old")
        self.assertEqual(self.kept, {"smb.cred": "username=u\npassword=q\ndomain=D\n"})
        self.kept.clear()
        self.secrets({"MGMT_USER": "u"}, folder_password="old", folder_login="username=u\npassword=old\n")
        self.assertEqual(self.kept, {})

    def test_what_could_not_be_written_is_named(self) -> None:
        self.refused = {"eap-password", "wifi", "smb.cred"}
        given = {"EAP_PASSWORD": "p", "MGMT_USER": "u", "MGMT_PASSWORD": "q"}
        self.assertEqual(self.secrets(given), ["eap-password", "wifi", "smb.cred"])

    def test_the_programs_run_and_those_that_fail_are_named(self) -> None:
        run: list[tuple[str, ...]] = []

        def code(program: Path, *module: str) -> int:
            run.append(module)
            return 1 if module[0] != "browser" else 0

        self.patch(apply.shell, "code", code)
        self.patch(apply, "host_name", lambda *_: None)
        self.assertEqual(apply.put_to_use(check({})), ["schedule", "apply"])
        self.assertEqual(run, [("browser",), ("schedule", "alarm"), ("apply", "now")])
        self.patch(apply, "host_name", mock.Mock(side_effect=OSError(30, "read-only")))
        self.assertEqual(apply.put_to_use(check({}))[0], "hosts")
        self.assertIn("could not be written: read-only", self.events())


class HostName(fakes.Device):
    def setUp(self) -> None:
        super().setUp()
        self.hosts = self.folder / "hosts"
        self.asked_name: list[str] = []
        self.hostnamectl = True
        self.patch(apply, "HOSTS", self.hosts)
        self.patch(socket, "gethostname", lambda: "old")
        self.patch(apply.shell, "succeeds", lambda *command: noted(self.asked_name, command[-1], self.hostnamectl))
        self.patch(socket, "sethostname", self.asked_name.append)

    def test_its_line_in_hosts(self) -> None:
        for before, after in (
            ("127.0.0.1\tlocalhost", "127.0.0.1\tlocalhost\n127.0.1.1\tpc.ad.test\tpc\n"),
            ("127.0.0.1\tlocalhost\n", "127.0.0.1\tlocalhost\n127.0.1.1\tpc.ad.test\tpc\n"),
            ("127.0.1.1\tx\nrest\n", "127.0.1.1\tpc.ad.test\tpc\nrest\n"),
            ("", "127.0.1.1\tpc.ad.test\tpc\n"),
        ):
            with self.subTest(before):
                self.hosts.write_text(before)
                apply.host_name("pc", "AD.test")
                self.assertEqual(self.hosts.read_text(), after)

    def test_without_a_domain_the_name_alone_and_hostnamectl_or_the_kernel(self) -> None:
        apply.host_name("pc", "workgroup")
        self.assertEqual(self.hosts.read_text(), "127.0.1.1\tpc\n")
        self.assertEqual(self.asked_name, ["pc"])
        self.asked_name.clear()
        self.hostnamectl = False
        apply.host_name("pc", "")
        self.assertEqual(self.asked_name, ["pc", "pc"])
        self.asked_name.clear()
        apply.host_name("old", "")
        self.assertEqual(self.asked_name, [])


class Kiosk(fakes.Device):
    """Which questions of the kiosk need no PIN."""

    def needs_pin(self, keys: str, **saved: str) -> bool:
        with mock.patch.object(pin, "check", lambda *_: pin.Verdict.WRONG):
            try:
                made = fakes.layers(**saved)
                made.layers.append({})  # the defaults, which decide nothing
                return kiosk.pin_given(dict.fromkeys(keys.split(), "x"), made)
            except kiosk.Refused:
                return True

    def test_the_questions_of_the_first_start_and_the_screens_button(self) -> None:
        for keys, saved, needed in (
            ("LANGUAGE KEYBOARD", {}, False),
            ("SETUP", {}, False),
            ("ANON_STATS", {}, False),
            ("ANON_STATS", {"SETUP": "domain"}, False),
            ("SETUP", {"SETUP": "domain"}, True),
            ("LANGUAGE", {"SETUP": "domain"}, True),
            ("LANGUAGE", {"LANGUAGE": "it"}, True),
            ("ANON_STATS", {"ANON_STATS": "off"}, True),
            ("ANON_STATS", {"BROKER": "pc"}, True),
            ("SETUP", {"BROKER": "pc"}, True),
            ("DISPLAY_PRIMARY DISPLAY_ORDER", {"SCREENS_BUTTON": "on"}, False),
            ("DISPLAY_PRIMARY", {"SCREENS_BUTTON": "off"}, True),
            ("DISPLAY_ORDER", {}, True),
            ("SETTINGS_PIN", {}, True),
        ):
            with self.subTest(keys=keys, saved=saved):
                self.assertEqual(self.needs_pin(keys, **saved), needed)


if __name__ == "__main__":
    unittest.main()
