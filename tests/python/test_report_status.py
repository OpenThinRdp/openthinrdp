"""The report of the device: what it takes from the management folder and what it puts there."""

import contextlib
import hashlib
import os
import shutil
import tempfile
import unittest
from collections.abc import Callable
from pathlib import Path
from unittest import mock

import fakes
from otr import conf, elsewhere, files, paths
from otr.report import about, machine, parts, pictures, session, status, summary
from otr.report.trust import Manifest, Trust
from report_room import KEY, Folder, png


class Status(unittest.TestCase):
    def kiosk(self, name: str, text: str) -> about.Facts:
        """In a session whose kiosk left TEXT in the file NAME."""
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        (Path(folder.name) / name).write_text(text)
        fakes.patch_all(
            self,
            (
                (paths, "KIOSK_RUN", Path(folder.name)),
                (about.device, "session", lambda: "mario"),
                (session.shell, "output", lambda *_, **__: ""),
            ),
        )
        return about.Facts()

    def test_the_quality_from_numbers_only(self) -> None:
        for text, said in (
            ("10 5000 0 25000 0 5\nmore\n", "50.0 ms 40 kbit/s"),
            ("5 x[$(touch /tmp/q)] 1 1 1 1 1", None),
            ("0 0 0 0 0 0", None),
            ("1 2", None),
        ):
            with self.subTest(text):
                self.assertEqual(session.quality(self.kiosk(paths.SESSION_QUALITY, text)), said)

    def test_the_computer_the_broker_chose_and_the_layout_of_x(self) -> None:
        for name, read, text, said in (
            (paths.SESSION_SERVER, session.session_server, "192.0.2.7:3389\n", "192.0.2.7"),
            (paths.SESSION_SERVER, session.session_server, "$(reboot):3389\n", None),
            (paths.KEYBOARD, status.keyboard_of_x, "it\n", "it"),
            (paths.KEYBOARD, status.keyboard_of_x, "It; reboot\n", None),
        ):
            with self.subTest(text):
                self.assertEqual(read(self.kiosk(name, text)), said)

    def test_the_transport_in_use_is_the_one_freerdp_says(self) -> None:
        for line, said in (("0 0 0 9 0 5 1\n", "udp"), ("7 700 100 9 0 30 0\n", "tcp"), ("", "tcp")):
            facts = mock.Mock(in_session=True, settings={"TRANSPORT": "auto"}, kiosk=lambda *_, line=line: line)
            with self.subTest(line):
                self.assertEqual(session.transport(facts), f"auto (in use: {said})")

    def test_through_a_gateway_the_computer_is_told_by_its_name(self) -> None:
        for line, said in (("pc1.example.test:3389\n", "pc1.example.test"), ("$(id):3389\n", None)):
            facts = mock.Mock(in_session=True, kiosk=lambda *_, line=line: line)
            with self.subTest(line):
                self.assertEqual(session.session_server(facts), said)

    def test_the_sign_in_with_a_pin(self) -> None:
        """Who is enrolled: the id, the kind and the user."""
        said = "tpm=yes\nfails=3\nperson=p1 cert PESA-1 2026-12-01T10:00\nperson=p2 password ROSSI 2026-12-02T10:00\n"
        given = mock.Mock(signin=said)
        self.assertEqual((status.signin_field("tpm")(given), status.signin_field("fails")(given)), ("yes", "3"))
        self.assertEqual(status.signin_people(given), "p1:cert:PESA-1 p2:password:ROSSI")

    def test_the_last_runs_of_the_scripts(self) -> None:
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        (Path(folder.name) / "scripts-last").write_text("end=b|124|2027-03-01T10:00\nstart=a|0|2027-03-01T09:00\n")
        fakes.patch_all(self, ((paths, "STATE", Path(folder.name)),))
        found = {key: read(mock.Mock()) for key, read in status.VALUES if key.startswith("SCRIPT_")}
        self.assertEqual(
            found,
            {
                "SCRIPT_START": "a|0|2027-03-01T09:00",
                "SCRIPT_SESSION": None,
                "SCRIPT_END": "b|124|2027-03-01T10:00",
                "SCRIPT_JOB": None,
            },
        )

    def test_a_name_from_outside_adds_no_line(self) -> None:
        self.assertEqual(status.line("USB", "a\nSOFTWARE=fake\x7f"), "USB=aSOFTWARE=fake")

    def test_the_updates_of_the_system(self) -> None:
        log = (
            "2026-01-02 03:00:00,1 INFO Starting unattended upgrades script\n"
            "2026-01-02 03:00:01,1 INFO Packages that will be upgraded: a b\n"
            "2026-01-03 03:00:00,1 INFO Starting unattended upgrades script\n"
            "2026-01-04 03:00:00,1 INFO Starting unattended upgrades script\ndry-run\n"
        )
        self.assertEqual(about.unattended(log), ("2026-01-03 03:00:00", "2026-01-02 03:00:00 (2 packages)"))

    def test_the_address_of_the_default_route_when_the_main_adapter_has_none(self) -> None:
        with (
            mock.patch.object(about.hardware, "network", return_value=mock.Mock(main="eth0")),
            mock.patch.object(about.hardware, "route", return_value=("10.0.0.1", "eth1")),
            mock.patch.object(about.net, "address", {"eth1": "10.0.0.5/24"}.get),
        ):
            device = about.Facts()
        self.assertEqual((device.nic, device.address), ("eth1", "10.0.0.5/24"))

    def test_the_power_recovery_of_a_dell(self) -> None:
        with (
            tempfile.TemporaryDirectory() as folder,
            mock.patch.object(machine, "DELL", Path(folder) / "attributes"),
            mock.patch("otr.shell.succeeds") as modprobe,
        ):
            dell, other = (mock.Mock(model=mock.Mock(vendor=v)) for v in ("Dell Inc.", "Other"))
            self.assertIsNone(machine.ac_recovery(other))
            modprobe.assert_not_called()
            self.assertIsNone(machine.ac_recovery(dell))
            modprobe.assert_called_once_with("modprobe", "-q", "dell-wmi-sysman")
            (machine.DELL / "AcPwrRcvry").mkdir(parents=True)
            (machine.DELL / "AcPwrRcvry/current_value").write_text("Off\n")
            self.assertEqual(machine.ac_recovery(dell), "Off\n")
            (machine.DELL / "DeepSleepCtrl").mkdir()
            (machine.DELL / "DeepSleepCtrl/current_value").write_text("S4AndS5\n")
            sent = dict(status.VALUES)
            for key, expected in (("FW_AC_RECOVERY", "Off"), ("FW_DEEP_SLEEP", "S4AndS5")):
                self.assertEqual(status.line(key, sent[key](dell)), f"{key}={expected}")


class Gone(Folder):
    """A file that is gone from the folder, and a folder that does not answer: each thing, each way of signing."""

    THINGS = (
        ("settings", "config/common.conf", "central-common.conf", "BROKER=b\n"),
        ("jobs", "config/jobs.conf", "jobs.conf", "a|09:00|daily||update|*|0|\n"),
        ("language", "config/lang/eo.txt", "lang/eo.txt", "LANG_NAME = E\n"),
        ("certificate", "config/ca/x.crt", "../etc/ca/mgmt-x.crt", "certificate"),
        ("picture", "config/branding/logo.png", "branding/logo.png", png(1, 1)),
        ("SSH keys", "config/authorized_keys", "../etc/authorized_keys", KEY.format("A", "a") + "\n"),
    )

    def setUp(self) -> None:
        super().setUp()
        (self.dir / "image/lang").mkdir(parents=True)
        fakes.patch_all(
            self,
            (
                (paths, "HOME", self.dir / "image"),
                (parts, "FILE", paths.STATE / "jobs.conf"),
                (parts, "by_the_clock", lambda _: None),
                (parts.shell, "succeeds", lambda *_: True),
                (parts.shell, "done", lambda *_: True),
                (parts.authorities, "install", lambda _: None),
            ),
        )

    def judging(self, mode: str, manifest: Manifest) -> Trust:
        with mock.patch.object(Trust, "_manifest", return_value=manifest if mode in ("listed", "unlisted") else None):
            return self.trust(required=mode != "free")

    def take(self, thing: str, trust: Trust) -> None:
        match thing:
            case "settings":
                parts.settings(trust, "thin1", "", conf.Layers(()))
            case "jobs":
                parts.jobs(trust)
            case "language":
                parts.languages(trust)
            case "certificate":
                parts.certificates(trust)
            case "picture":
                pictures.sync(trust, "thin1")
            case "SSH keys":
                parts.ssh_keys(trust)

    def clean(self) -> None:
        for folder in ("state", "etc", "share/config"):
            shutil.rmtree(self.dir / folder, ignore_errors=True)
            (self.dir / folder).mkdir(parents=True)
        (paths.ETC / "authorized_keys").write_text(KEY.format("Old", "old") + "\n")

    def held(self, thing: str, name: str, device: str, content: str) -> None:
        """The thing on the device, taken from the folder."""
        self.clean()
        self.put(name, content)
        self.take(thing, self.judging("free", Manifest(1, "required", {})))
        self.assertEqual((paths.STATE / device).read_bytes(), files.to_bytes(content))

    def test_gone_from_the_folder(self) -> None:
        for thing, name, device, content in self.THINGS:
            listed = hashlib.sha256(files.to_bytes(content)).hexdigest()
            for mode, kept in (("free", False), ("sig", True), ("listed", True), ("unlisted", False)):
                with self.subTest(thing, mode=mode):
                    self.held(thing, name, device, content)
                    (self.share.root / name).unlink()
                    manifest = Manifest(1, "required", {name: listed} if mode == "listed" else {})
                    self.take(thing, self.judging(mode, manifest))
                    self.take(thing, self.judging(mode, manifest))  # SSH keys with signing off go at the second report
                    now = paths.STATE / device
                    self.assertEqual(now.exists() and now.read_bytes() == files.to_bytes(content), kept)

    def _silent(self, real: Callable[..., object]) -> Callable[..., object]:
        """REAL, but the folder of the settings does not answer."""

        def of(path: str | Path, *args: object, **kwargs: object) -> object:
            if str(path).startswith(str(self.share.root / "config")):
                raise OSError(5, "Input/output error")
            return real(path, *args, **kwargs)

        return of

    def _taken(self, thing: str, trust: Trust, stats: Callable[..., object], listings: Callable[..., object]) -> None:
        with (
            mock.patch("os.stat", stats),
            mock.patch("os.scandir", listings),
            mock.patch("glob._StringGlobber.scandir", staticmethod(listings)),  # Path.glob has its own
            contextlib.suppress(OSError),  # the report says it and goes on
        ):
            self.take(thing, trust)

    def test_a_folder_that_does_not_answer(self) -> None:
        for row in self.THINGS:
            for mode in ("free", "sig", "listed", "unlisted"):
                with self.subTest(row[0], mode=mode):
                    self._kept_through_silence(mode, row)

    def _kept_through_silence(self, mode: str, row: tuple[str, str, str, str]) -> None:
        thing, name, device, content = row
        listed = hashlib.sha256(files.to_bytes(content)).hexdigest()
        stat, scandir = os.stat, os.scandir
        self.held(thing, name, device, content)
        manifest = Manifest(1, "required", {name: listed} if mode == "listed" else {})
        # the folder stops answering after the manifest: not at all, or only its listings
        for stats in (self._silent(stat), stat, stat):
            self._taken(thing, self.judging(mode, manifest), stats, self._silent(scandir))
        self.assertEqual((paths.STATE / device).read_bytes(), files.to_bytes(content))

    def test_a_group_and_the_other_devices_that_cannot_be_listed(self) -> None:
        """Not listed is not empty: the settings of the group stay, and the sessions elsewhere."""
        self.clean()
        self.put("config/groups/sales/thin1.conf", "TITLE=t\n")
        self.put("config/groups/sales/_group.conf", "BROKER=b\n")
        self.put("status/pc2.txt", "HOSTNAME=pc2\n")
        parts.settings(self.trust(), "thin1", "", conf.Layers(()))
        elsewhere.LISTED.write_text("mario|pc2|10.0.0.2\n")
        with mock.patch("os.scandir", side_effect=OSError(5, "Input/output error")):
            steps: tuple[Callable[[], object], ...] = (
                lambda: parts.settings(self.trust(), "thin1", "", conf.Layers(())),
                lambda: summary.write(self.share, "HOSTNAME=me\n"),
            )
            for step in steps:
                with self.assertRaises(OSError):
                    step()
        self.assertEqual(self.state("central-group.conf"), "BROKER=b\n")
        self.assertEqual(elsewhere.LISTED.read_text(), "mario|pc2|10.0.0.2\n")


class Listings(unittest.TestCase):
    def test_the_folder_is_listed_by_share_names_alone(self) -> None:
        """Path.glob calls a folder it cannot read empty, and "empty" removes things."""
        for file in Path(parts.__file__).parent.glob("*.py"):
            with self.subTest(file.name):
                self.assertNotRegex(file.read_text(), r"share\.root[^\n]*\.(r?glob|iterdir)\(")
