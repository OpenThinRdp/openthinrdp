"""A key, a count or a signature that cannot be read now is not "none": the device says no, and keeps what it has."""

import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import fakes
from otr import conf, events, files, secret, signed, site_key
from otr.net import wifi
from otr.refused import Refused
from otr.report.share import Share
from otr.report.trust import Trust
from otr.settings import pin
from otr.signin import attempts, find, fingerprint, people
from otr.updates import source
from recorder import positional, stand_in
from unread_room import Unread


class Signatures(Unread):
    def setUp(self) -> None:
        super().setUp()
        settings = fakes.layers()
        self.key = signed.Key("the site", self.file("key.asc", "key"), self.file("key.pem", "key"))
        fakes.patch_all(self, [(signed.Key, "signed", lambda *_: True), (conf, "Layers", lambda: settings)])

    def test_the_second_key_not_read_is_not_a_signer_without_one(self) -> None:
        self.unreadable(self.key.mldsa)
        with self.assertRaises(signed.Refused):
            signed.verify("config", self.file("manifest", "text"), [self.key])

    def test_the_second_signature_is_fetched_for_a_key_not_read(self) -> None:
        self.file("name", "data")
        self.file("name.mldsa", "signature")
        self.unreadable(self.key.mldsa)
        self.assertTrue(source.get_signed(source.Folder(self.dir), "name", self.dir / "copy", [self.key]))
        self.assertTrue((self.dir / "copy.mldsa").exists())

    def test_a_channel_that_had_good_ones_and_cannot_be_looked_at(self) -> None:
        stat = Path.stat

        def looking(path: Path, **more: bool) -> object:
            if path.name.startswith("pq-required"):
                raise PermissionError(13, "denied")
            return stat(path, **more)

        fakes.patch_all(self, [(signed.Key, "post_quantum", True), (Path, "stat", looking)])
        with self.assertRaises(signed.Refused):
            signed.verify("config", self.file("manifest", "text"), [self.key])

    def test_the_manager_is_not_told_there_is_no_key(self) -> None:
        fakes.patch_all(self, [(signed, "site", lambda: self.key)])
        self.unreadable(self.key.openpgp)
        with mock.patch("builtins.print") as said:
            self.assertEqual(site_key.main(["show"]), 1)
        self.assertNotIn(mock.call("none"), said.call_args_list)


class Shared(Unread):
    def setUp(self) -> None:
        super().setUp()
        fakes.patch_all(self, [(Trust, "signed_by_site", lambda *_: True)])
        self.share = Share("//fs/folder", "", self.dir / "report.log")
        self.share.root, self.share.private = self.dir / "share", tempfile.TemporaryDirectory()
        self.addCleanup(self.share.private.cleanup)
        self.share.root.mkdir()

    def test_a_signature_not_copied_is_not_a_file_without_one(self) -> None:
        for name in ("common.conf", "common.conf.sig"):
            (self.share.root / name).write_text("x")
        copy = files.copy

        def copying(origin: Path, *more: object) -> None:
            if origin.suffix == ".sig":
                raise OSError(5, "I/O error")
            copy(origin, *positional(more))

        fakes.patch_all(self, [(files, "copy", copying)])
        self.assertIsNone(self.share.take("common.conf"))
        self.assertIn("common.conf.sig not taken: I/O error", self.share.log.read_text())
        self.assertEqual(list(Path(self.share.private.name).iterdir()), [])

    def test_an_older_manifest_is_not_taken_when_the_last_number_is_not_read(self) -> None:
        serial = self.file("manifest.serial", "9\n")
        (self.share.root / "config").mkdir()
        (self.share.root / "config/MANIFEST").write_text("SERIAL=3\n")
        self.kept(serial, "9\n", lambda: Trust(self.share, fakes.layers()))


class SignIn(Unread):
    def setUp(self) -> None:
        super().setUp()
        fakes.patch_all(
            self,
            [
                (attempts, "FILE", self.dir / "fails"),
                (fingerprint, "KEY", self.dir / "fp"),
                (people, "PEOPLE", self.dir / "p"),
            ],
        )

    def person(self, name: str, tag: str) -> Path:
        folder = self.dir / "p" / name
        folder.mkdir(parents=True)
        for file, text in (("user", name), ("tag", tag), ("opens.priv", "key")):
            (folder / file).write_text(text)
        return folder

    def test_wrong_ones_not_read_are_not_none(self) -> None:
        self.unreadable(self.file("fails", "9 0 9\n"))
        with self.assertRaises(Refused) as no:
            find._tries()
        self.assertEqual(no.exception.code, 6)

    def test_the_key_of_the_fingerprints_is_not_made_again(self) -> None:
        self.unreadable(self.file("fp.priv", "key"))
        with self.assertRaises(OSError):
            fingerprint.there()

    def test_one_person_not_read_leaves_the_others_and_is_said_once(self) -> None:
        self.unreadable(self.person("anna", "1") / "user")
        self.person("bruno", "2")
        for _ in range(2):
            self.assertEqual([person.id for person in people.enrolled()], ["bruno"])
        self.assertEqual(sum("anna" in line for line in events.read()), 1)

    def test_a_badge_that_may_be_of_another_is_not_enrolled(self) -> None:
        self.unreadable(self.person("anna", "1") / "tag")
        with self.assertRaises(OSError):
            people.taken("1", "bruno")


class Secrets(Unread):
    def test_wrong_pins_not_counted_take_none(self) -> None:
        settings = fakes.layers()
        fakes.patch_all(self, [(pin, name, self.dir / name) for name in ("OWN", "SITE", "FAILS", "LOCK", "HANDBACK")])
        fakes.patch_all(self, [(pin, "migrate", lambda: None), (conf, "Layers", lambda: settings)])
        self.file("OWN", "hash")
        self.unreadable(self.file("FAILS", "5 0 0\n"))
        self.assertIs(pin.check("1234", "a test"), pin.Verdict.LOCKED)

    def test_the_networks_of_the_device_are_not_dropped(self) -> None:
        answers = {"wifi-known": True, "wifi.conf": False}
        settings = fakes.layers(WIFI_SSID="Office", WIFI_SECURITY="psk")
        fakes.patch_all(
            self,
            [
                (secret.Secret, "unreadable", lambda kept: answers[kept.name]),
                (secret.Secret, "read", lambda _: None),
                (secret.Secret, "keep", mock.Mock()),
                (conf, "Layers", lambda: settings),
                (wifi, "Device", lambda: SimpleNamespace(wifi_key=lambda _: "")),
            ],
        )
        self.assertFalse(wifi.update({"": "0" * 64}))
        answers |= {"wifi-known": False, "wifi.conf": True}
        self.assertFalse(wifi.update({"_2": "0" * 64}, force=True))
        stand_in(secret.Secret.keep).assert_not_called()


if __name__ == "__main__":
    unittest.main()
