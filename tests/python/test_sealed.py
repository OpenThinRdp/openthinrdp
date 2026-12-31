"""The secrets of the management folder encrypted for the devices: the key of the device, what it opens and what it does
not, and nothing of a secret in what goes out."""

import base64
import stat
import unittest
from unittest import mock

import fakes
import sealed_room
import vault_room
from otr import conf, sealed, secret
from otr.report import status
from otr.settings import folder, save
from room import Room
from settings_room import SettingsDevice

PASSWORD = "Pa$$ w0rd 'x' \\ \u00e8 = #"


class Key(vault_room.Device):
    """The key of the device."""

    def test_made_once_kept_for_root_alone_and_only_its_modulus_goes_out(self) -> None:
        self.has_tpm = False
        public = sealed.public_key()
        assert public
        self.assertEqual(sealed.public_key(), public)
        self.assertEqual(len(base64.b64decode(public)), sealed.BITS // 8)
        file = secret.SETTINGS_KEY.plain
        self.assertEqual(stat.S_IMODE(file.stat().st_mode), 0o600)
        self.assertNotIn("PRIVATE", public)

    def test_in_the_tpm_when_there_is_one(self) -> None:
        public = sealed.public_key()
        self.assertTrue(public)
        self.assertTrue(secret.SETTINGS_KEY.sealed())
        self.assertFalse(secret.SETTINGS_KEY.plain.exists())
        value = sealed_room.value(self.dir, "MGMT_PASSWORD", PASSWORD, public or "")
        self.assertEqual(sealed.opened("MGMT_PASSWORD", value), PASSWORD)

    def test_a_tpm_that_does_not_answer_never_makes_another_key_over_it(self) -> None:
        public = sealed.public_key()
        before = (secret.SEALED / "settings.key.cred").read_bytes()
        (secret.MEMORY / "settings.key").unlink()
        self.answers = False
        self.assertIsNone(sealed.public_key())
        self.assertEqual((secret.SEALED / "settings.key.cred").read_bytes(), before)
        self.answers = True
        self.assertEqual(sealed.public_key(), public)


class Opened(vault_room.Device):
    def setUp(self) -> None:
        super().setUp()
        self.has_tpm = False
        self.public = sealed.public_key() or ""
        _, self.other = sealed_room.made(self.dir, "other")

    def test_the_envelope_of_this_device_among_others(self) -> None:
        for plain in (PASSWORD, "a" * 256, "two\nlines"):
            value = sealed_room.value(self.dir, "EAP_PASSWORD", plain, self.other, self.public)
            self.assertEqual(sealed.opened("EAP_PASSWORD", value), plain)

    def test_not_for_this_device_or_of_another_setting_or_damaged(self) -> None:
        good = sealed_room.value(self.dir, "MGMT_PASSWORD", PASSWORD, self.public)
        others = sealed_room.value(self.dir, "MGMT_PASSWORD", PASSWORD, self.other)
        self.assertIsNone(sealed.opened("MGMT_PASSWORD", others))
        # an envelope moved to another setting (a password sent to another server) does not open
        self.assertIsNone(sealed.opened("PROXY_PASSWORD", good))
        at = len(sealed.PREFIX) + 40
        flipped = good[:at] + ("A" if good[at] != "A" else "B") + good[at + 1 :]
        for bad in (flipped, good[:-8], good + "!", sealed.PREFIX, sealed.PREFIX + "x.y", good.replace(".", ":")):
            self.assertIsNone(sealed.opened("MGMT_PASSWORD", bad), bad[:30])

    def test_a_key_of_another_device_on_the_same_name_of_envelope_does_not_open(self) -> None:
        value = sealed_room.value(self.dir, "MGMT_PASSWORD", PASSWORD, self.public)
        other, _ = sealed_room.made(self.dir, "wrong")
        secret.SETTINGS_KEY.keep(other.read_text())
        self.assertIsNone(sealed.opened("MGMT_PASSWORD", value))


class FromTheFolder(Room):
    """common.conf with encrypted and with clear secrets, as a report puts it to use."""

    def put_to_use(self, check: object) -> list[str]:
        self.given = dict(check.given)  # type: ignore[attr-defined]
        return []

    def setUp(self) -> None:
        super().setUp()
        self.failed = []
        self.given: dict[str, str] = {}
        plain = {name: self.dir / "plain" / name for name in secret.PLAIN}
        fakes.patch_all(
            self,
            (
                (secret, "PLAIN", plain),
                (secret, "SEALED", self.dir / "sealed"),
                (secret, "MEMORY", self.dir / "memory"),
                (secret, "tpm", lambda: False),
                (folder, "Device", SettingsDevice),
            ),
        )
        self.public = sealed.public_key() or ""
        _, self.other = sealed_room.made(self.dir, "other")

    def said(self) -> str:
        files = [self.dir / name for name in ("events", "central-status", "central-rejected", "conf")]
        return "".join(f.read_text() for f in files if f.exists())

    def test_encrypted_it_is_the_password_clear_too_as_before(self) -> None:
        eap = sealed_room.value(self.dir, "EAP_PASSWORD", PASSWORD, self.public)
        status_said = self.common(f"EAP_PASSWORD={eap}\nMGMT_USER=admin\nMGMT_PASSWORD=clear-still-taken\n")
        self.assertRegex(status_said, "^applied")
        self.assertNotIn("waiting", status_said)
        self.assertEqual(self.given["EAP_PASSWORD"], PASSWORD)
        self.assertEqual(self.given["MGMT_PASSWORD"], "clear-still-taken")

    def test_not_yet_for_this_device_the_rest_is_applied_and_said_once(self) -> None:
        eap = sealed_room.value(self.dir, "EAP_PASSWORD", PASSWORD, self.other)
        for _ in range(3):
            status_said = self.common(f"EAP_PASSWORD={eap}\nTITLE=Room\n")
        self.assertIn("(waiting for EAP_PASSWORD)", status_said)
        self.assertNotRegex(status_said, "^(REJECTED|NOT)")
        self.assertEqual(conf.Layers().get("TITLE"), "Room")
        self.assertEqual(self.events().count("EAP_PASSWORD not encrypted for this device yet"), 1)
        self.assertNotIn("EAP_PASSWORD", self.given)
        # the manager adds the envelope: taken at the next report
        both = sealed_room.value(self.dir, "EAP_PASSWORD", PASSWORD, self.other, self.public)
        status_said = self.common(f"EAP_PASSWORD={both}\nTITLE=Room\n")
        self.assertNotIn("waiting", status_said)
        self.assertEqual(self.given["EAP_PASSWORD"], PASSWORD)

    def test_no_secret_in_the_events_nor_the_status_even_refused(self) -> None:
        eap = sealed_room.value(self.dir, "EAP_PASSWORD", "hidden-secret-77", self.public)
        self.assertRegex(self.common(f"EAP_PASSWORD={eap}\nDNS1=hidden-secret-77\n"), "^REJECTED")
        self.assertRegex(self.common(f"EAP_PASSWORD={eap}\n"), "^applied|^in line")
        with mock.patch.object(save, "commit", return_value=["x"]):
            self.common(f"EAP_PASSWORD={eap}\nTITLE=Other\n")
        self.assertNotIn("hidden-secret-77", self.said())


class Status(vault_room.Device):
    def test_the_key_is_said_only_on_a_device_that_follows_a_folder(self) -> None:
        self.has_tpm = False
        read = dict(status.VALUES)["SECRETS_KEY"]
        facts = mock.Mock()
        facts.settings.get = lambda key: self.settings.get(key, "")
        self.assertIsNone(read(facts))
        self.assertFalse(secret.SETTINGS_KEY.plain.exists())
        self.settings["MGMT_SHARE"] = "\\\\server.example.test\\share"
        self.assertEqual(read(facts), sealed.public_key())


if __name__ == "__main__":
    unittest.main()
