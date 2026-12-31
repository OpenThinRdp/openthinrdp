"""The settings put on the system and the USB sticks: what is run, what is written, what is said."""

import contextlib
import io
import unittest
from pathlib import Path
from typing import Any
from unittest import mock

from otr import apply, authorities, kerberos
from recorder import never_free, settings, stand_in
from system_steps_room import Room


class Steps(Room):
    def setUp(self) -> None:
        super().setUp()
        self.patch(
            (apply, "ETC", self.room),
            (apply.shell, "done", self.note),
            (apply.shell, "apart", self.note_and_start),
            (apply, "want", lambda on, *units: self.note("want", on, *units)),
            (apply.mount, "unmount_passed", lambda _: self.note("unmount passed")),
        )
        self.started = True

    def note_and_start(self, *command: object) -> bool:
        self.note(*command)
        return self.started

    def test_the_steps_in_their_order(self) -> None:
        names = [step.__name__ for step in apply.STEPS]
        self.assertEqual(
            names,
            [
                "time_servers",
                "report_interval",
                "time_zone",
                "by_the_clock",
                "anonymous_data",
                "proxy_of_the_site",
                "security_updates",
                "usb",
                "ssh",
                "kiosk_account",
                "kept_logs",
                "certificates",
                "keyboard_layout",
                "network",
            ],
        )
        with self.assertRaises(AttributeError):
            apply.Run(settings({}), False).now = True  # type: ignore[misc]  # frozen: that it refuses is the test

    def test_the_report_timer(self) -> None:
        apply.report_interval(self.run_of())
        self.assertEqual(self.done, ["systemctl daemon-reload", "systemctl restart openthinrdp-report.timer"])
        self.done.clear()
        apply.report_interval(self.run_of())
        self.assertEqual(self.done, [])

    def test_the_id_goes_only_when_off(self) -> None:
        self.patch((apply.stats, "forget", lambda: self.note("forget")))
        apply.anonymous_data(self.run_of(ANON_STATS="errors"))
        self.assertEqual(self.done, [])
        apply.anonymous_data(self.run_of(ANON_STATS="off"))
        self.assertEqual(self.done, ["forget"])

    def test_no_updates_without_the_program_of_debian(self) -> None:
        self.patch((apply.shutil, "which", lambda _: None))
        apply.security_updates(self.run_of())
        self.assertEqual((self.done, list(self.room.iterdir())), ([], []))

    def test_the_usb_rules_word_for_word(self) -> None:
        keep = 'ENV{PCSCLITE_IGNORE}=""'
        ignore = 'ENV{PCSCLITE_IGNORE}="1"'
        readers = (
            f'SUBSYSTEM=="usb", ENV{{DEVTYPE}}=="usb_interface", ATTR{{bInterfaceClass}}=="0b", {keep}\n'
            f'SUBSYSTEM=="usb", ENV{{DEVTYPE}}=="usb_device", ENV{{ID_USB_INTERFACES}}=="*:0b*", {keep}\n'
        )
        head = "# written by OpenThinRDP (otr/apply.py) from USB_MODE and USB_REDIRECT: do not edit\n"
        everything = apply.usb_rules(settings({"USB_REDIRECT": "1a2b:3c4d"}))
        one = f'SUBSYSTEM=="usb", ATTRS{{idVendor}}=="1a2b", ATTRS{{idProduct}}=="3c4d", {ignore}\n'
        self.assertEqual(everything, f'{head}SUBSYSTEM=="usb", {ignore}\n{one}{readers}')
        self.assertEqual(apply.usb_rules(settings({"USB_MODE": "disks"})), head + readers)

    def test_new_rules_are_taken_up(self) -> None:
        self.patch((apply.paths, "PCSCD", self.room / "pcscd.comm"))
        (self.room / "pcscd.comm").touch()
        apply.usb(self.run_of())
        self.assertEqual(
            self.done,
            [
                "udevadm control --reload",
                "udevadm trigger --subsystem-match=usb --action=change",
                "systemctl try-restart pcscd.service",
                "unmount passed",
            ],
        )
        self.done.clear()
        apply.usb(self.run_of())
        self.assertEqual(self.done, [])

    def test_without_pc_sc_no_unit_of_it_is_restarted(self) -> None:
        self.patch((apply.paths, "PCSCD", self.room / "pcscd.comm"))
        apply.usb(self.run_of())
        self.assertNotIn("systemctl try-restart pcscd.service", self.done)

    def test_ssh_only_with_a_key(self) -> None:
        self.patch((apply.paths, "ETC", self.room), (apply.vault, "host_keys", lambda create: False))
        for text, on in ((None, False), ("", False), ("k", True)):
            if text is not None:
                (self.room / "authorized_keys").write_text(text)
            self.done.clear()
            apply.ssh(self.run_of(SSH="on"))
            self.assertEqual(self.done[0], f"want {on} ssh", text)
        self.done.clear()
        apply.ssh(self.run_of())
        self.assertEqual(self.done, ["want False ssh"])

    def test_the_layout_of_the_keyboard(self) -> None:
        self.patch((apply.keyboard, "wanted", lambda _: "it"))
        apply.keyboard_layout(self.run_of())
        self.assertEqual(self.done, ["setupcon -k --force"])
        self.assertIn('XKBLAYOUT="it"', (self.room / "default/keyboard").read_text())

    def test_the_network_then_the_vpn_apart(self) -> None:
        switched = [True]
        self.patch(
            (apply.network_apply, "apply", lambda _: self.note("network")),
            (apply.network_apply, "switched", lambda: switched[0]),
            (apply.os, "getpid", lambda: 7),
        )
        apply.network(self.run_of(NETMODE="static"))
        vpn = f"openthinrdp-vpn-apply-7 {apply.paths.HOME / 'run'} net.vpn apply"
        self.assertEqual(self.done, ["network", f"want True {apply.network_apply.CABLE}", vpn])
        self.assertEqual(self.events, [])
        for mode, on in (("dhcp", True), ("static", False)):
            switched[0], self.started = on, False
            self.done.clear()
            apply.network(self.run_of(NETMODE=mode))
            self.assertEqual(self.done[1], f"want False {apply.network_apply.CABLE}")
        self.assertEqual(self.events[-1], "apply: the VPN could not be started")

    def run_main(self, *arguments: str) -> tuple[int, list[Any]]:
        ran: list[Any] = []
        with (
            mock.patch.object(apply.device, "APPLY_LOCK", self.room / "lock"),
            mock.patch.object(apply.device, "APPLYING", self.room / "applying"),
            mock.patch.object(apply.pin, "migrate", lambda: ran.append("pin")),
            mock.patch.object(apply.conf, "for_a_program", lambda: self.read),
            mock.patch.object(apply.steps, "each", lambda what, steps, run: ran.append((what, run.now))),
            contextlib.redirect_stderr(io.StringIO()),
        ):
            return apply.main(list(arguments)), ran

    def test_at_the_start_or_after_a_change(self) -> None:
        self.read = settings({})
        for arguments, now in (([], False), (["boot"], False), (["now"], True)):
            self.assertEqual(self.run_main(*arguments), (0, ["pin", ("apply", now)]))
        self.assertEqual(self.run_main("x"), (2, []))
        self.read = stand_in(None)
        self.assertEqual(self.run_main(), (1, ["pin"]))

    def test_one_at_a_time_waited_five_minutes(self) -> None:
        asked: list[float] = []

        self.patch((apply.files, "locked", never_free(asked)))
        self.assertEqual(self.run_main(), (1, []))
        self.assertEqual(asked, [300])


class Trust(Room):
    def test_a_half_copy_of_before_is_cleared(self) -> None:
        ours, store = self.room / "ca", self.room / "store/openthinrdp"
        ours.mkdir()
        (ours / "a.crt").write_text("a")
        stale = store.with_name("openthinrdp.new")
        stale.mkdir(parents=True)
        (stale / "old.crt").write_text("x")
        self.patch(
            (authorities, "OURS", ours),
            (authorities, "STORE", store),
            (authorities.paths, "STATE", self.room),
            (authorities.shell, "succeeds", self.note),
        )
        authorities.install()
        self.assertEqual([f.name for f in store.iterdir()], ["a.crt"])

    def test_the_configuration_of_the_certificate_sign_in(self) -> None:
        self.assertEqual(
            kerberos._krb_conf("EX.TEST", "EX", ["dc1", "dc2"], Path("/a")),
            "[libdefaults]\n default_realm = EX.TEST\n dns_lookup_kdc = true\n canonicalize = true\n"
            " forwardable = true\n pkinit_anchors = FILE:/a\n"
            " pkinit_kdc_hostname = dc1\n pkinit_kdc_hostname = dc2\n[realms]\n"
            " EX = {\n  kdc = dc1\n  kdc = dc2\n }\n",
        )


if __name__ == "__main__":
    unittest.main()
