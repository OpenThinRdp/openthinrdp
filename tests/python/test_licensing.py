"""The licence of a site: made by management/publish/add-license.sh with keys made here, read by the device. What it
opens, during the trial and after it, and what the sign-in screen says."""

import json
import os
import shutil
import subprocess
import tempfile
import unittest
from datetime import date, timedelta
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from unittest import mock

import fakes
from credentials_room import Room
from otr import events, licensing, paths, signed
from otr.kiosk import offer
from otr.report.share import Share
from otr.signin import people
from otr.texts import Texts

SCRIPT = Path(__file__).parents[2] / "management/publish/add-license.sh"
SHIPPED = Path(__file__).parents[2] / "rootfs/opt/openthinrdp/keys"
# the licence key of the project, as add-license.sh signs with it
FINGERPRINTS = (
    "87F37095EC951C2E5B2C38FCA0E6C962F2A13055",
    "F1DC76910328C811B6C199E37627CC63CB1FFD36C965F1EB2AB0610112F69493",
)


def run(*command: object, **env: str) -> str:
    done = subprocess.run([str(c) for c in command], check=True, capture_output=True, text=True, env=os.environ | env)
    return done.stdout


def licence_keys(folder: Path) -> signed.Key:
    """A licence key of both kinds, laid out as the script wants them."""
    home = folder / "gnupg"
    home.mkdir(mode=0o700, parents=True)
    gpg = ("gpg", "--homedir", home, "-q", "--batch", "--passphrase", "")
    run(*gpg, "--quick-gen-key", "<licences@example.invalid>", "ed25519", "sign", "never")
    key = signed.Key("the licences", folder / "openthinrdp-license.asc", folder / "openthinrdp-license-mldsa.pem")
    run(*gpg, "--armor", "--export", "-o", key.openpgp)
    run("openssl", "genpkey", "-algorithm", "ML-DSA-65", "-out", folder / "license-mldsa.key")
    run("openssl", "pkey", "-in", folder / "license-mldsa.key", "-pubout", "-out", key.mldsa)
    return key


class Licences(unittest.TestCase):
    keys: Path
    ours: signed.Key
    stranger: signed.Key
    sites: list[signed.Key]

    @classmethod
    def setUpClass(cls) -> None:
        cls.keys = Path(tempfile.mkdtemp())
        cls.addClassCleanup(shutil.rmtree, cls.keys)
        cls.ours, cls.stranger = licence_keys(cls.keys / "ours"), licence_keys(cls.keys / "stranger")
        # two keys of sites: theirs is what names them
        cls.sites = [licence_keys(cls.keys / name) for name in ("here", "there")]

    def setUp(self) -> None:
        self.dir = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.dir)
        self.said: list[str] = []
        fakes.patch_all(
            self,
            (
                (paths, "ETC", self.dir),
                (paths, "STATE", self.dir),
                (licensing, "SYNCHRONIZED", self.dir / "synchronized"),
                (licensing, "BUILT", self.dir / "BUILT"),
                (licensing, "key", lambda: self.ours),
                (events, "event", self.said.append),
            ),
        )
        shutil.copy(self.sites[0].openpgp, self.dir / "update-key.asc")
        self.site = self.sites[0].fingerprints[0]
        self.synchronized(True)
        self.ends_in(100)

    def synchronized(self, yes: bool) -> None:
        if yes:
            licensing.SYNCHRONIZED.touch()
        else:
            licensing.SYNCHRONIZED.unlink(missing_ok=True)

    def ends_in(self, days: int) -> None:
        fakes.patch_all(self, [(licensing, "TRIAL_END", date.today() + timedelta(days))])

    def issue(self, site: str = "", signer: str = "ours", name: str = 'Bäckerei "Süd"') -> Path:
        home = self.keys / signer
        out = run(SCRIPT, site or self.site, "signin", "--name", name, LICENSE_HOME=str(home))
        return Path(next(line.strip() for line in out.splitlines() if line.endswith("license.json")))

    def keep(self, licence: Path) -> None:
        licensing.kept().parent.mkdir(exist_ok=True)
        for suffix in signed.SUFFIXES:
            shutil.copy(f"{licence}{suffix}", f"{licensing.kept()}{suffix}")

    def why(self, licence: Path) -> str:
        with self.assertRaises(licensing.Refused) as refused:
            licensing.modules(licence)
        return str(refused.exception)

    def test_the_licence_of_the_site_gives_its_modules_after_the_trial(self) -> None:
        self.ends_in(-30)
        self.assertEqual(licensing.state(), "no")
        grouped = " ".join(self.site[i : i + 4] for i in range(0, 40, 4)).lower()
        licence = self.issue(grouped)
        said = json.loads(licence.read_text())
        self.assertEqual((said["site"], said["name"]), (self.site, 'Bäckerei "Süd"'))
        self.assertEqual(licensing.modules(licence), ["signin"])
        self.keep(licence)
        self.assertEqual((licensing.state(), licensing.allowed()), ("yes", True))
        self.assertIn(self.site, (self.keys / "ours/registro.tsv").read_text())

    def test_signed_by_somebody_else_or_changed_it_gives_nothing(self) -> None:
        self.assertIn("signatures", self.why(self.issue(signer="stranger")))
        licence = self.issue()
        licence.write_text(licence.read_text().replace("signin", "signin2"))
        self.assertIn("signatures", self.why(licence))

    def test_one_of_the_two_signatures_is_not_enough(self) -> None:
        for suffix in (".sig", ".mldsa"):
            with self.subTest(suffix):
                licence, other = self.issue(), self.issue(signer="stranger")
                Path(f"{licence}{suffix}").unlink()
                self.assertIn("signatures", self.why(licence))
                shutil.copy(f"{other}{suffix}", f"{licence}{suffix}")
                self.assertIn("signatures", self.why(licence))

    def test_of_another_site_it_gives_nothing(self) -> None:
        self.assertIn("another site", self.why(self.issue(self.sites[1].fingerprints[0])))
        licence = self.issue()
        (self.dir / "update-key.asc").unlink()
        self.assertIn("no site key", self.why(licence))
        both = b"".join(site.openpgp.read_bytes() for site in self.sites)
        (self.dir / "update-key.asc").write_bytes(both)  # each would pass for its site
        self.assertIn("no site key", self.why(licence))

    def test_without_the_module_it_gives_nothing_of_it(self) -> None:
        self.ends_in(-1)
        licence = self.issue()
        licence.write_text(json.dumps({"v": 1, "site": self.site, "modules": []}))
        home = self.keys / "ours"
        run("gpg", "--homedir", home / "gnupg", "--batch", "--yes", "--armor", "--detach-sign", licence)
        os.replace(f"{licence}.asc", f"{licence}.sig")
        run(SCRIPT.parent / "sign-mldsa.sh", home / "license-mldsa.key", licence)
        self.assertEqual(licensing.modules(licence), [])
        self.keep(licence)
        self.assertEqual(licensing.state(), "no")

    def test_the_script_refuses_what_is_no_licence(self) -> None:
        for arguments in (("1234", "signin"), (self.site, "other"), (self.site,)):
            with self.subTest(arguments), self.assertRaises(subprocess.CalledProcessError):
                run(SCRIPT, *arguments, LICENSE_HOME=str(self.keys / "ours"))

    def test_the_trial_lasts_until_its_last_day(self) -> None:
        for days, state in ((1, "trial"), (0, "no"), (-400, "no")):
            with self.subTest(days):
                self.ends_in(days)
                self.assertEqual(licensing.state(), state)

    def built(self, days: int) -> None:
        """This version was built DAYS from today."""
        licensing.BUILT.write_text(f"{date.today() + timedelta(days)}\n")

    def test_without_synchronization_the_clock_of_the_device_counts(self) -> None:
        self.synchronized(False)
        self.built(-200)
        for days, state in ((1, "trial"), (0, "no")):
            with self.subTest(days):
                self.ends_in(days)
                self.assertEqual(licensing.state(), state)

    def test_a_version_built_after_the_trial_ends_it_whatever_the_clock_says(self) -> None:
        self.synchronized(False)
        self.ends_in(100)
        self.built(100)  # the clock of the device is far behind
        self.assertEqual(licensing.state(), "no")
        self.built(99)
        self.assertEqual(licensing.state(), "trial")
        self.synchronized(True)  # a synchronized clock is believed alone
        self.built(100)
        self.assertEqual(licensing.state(), "trial")

    def test_a_clock_put_back_gives_no_more_trial(self) -> None:
        self.ends_in(100)
        licensing.note_date()  # synchronized: today is seen
        self.synchronized(False)
        self.assertEqual(licensing.state(), "trial")
        (self.dir / "clock-seen").write_text(f"{date.today() + timedelta(100)}\n")  # seen later than the clock says
        self.assertEqual(licensing.state(), "no")
        self.synchronized(True)  # a wrong time of a server, put right: the trial is back
        licensing.note_date()
        self.synchronized(False)
        self.assertEqual(licensing.state(), "trial")

    def test_no_day_of_build_nor_one_seen_leaves_the_clock(self) -> None:
        self.synchronized(False)
        for said in (None, "", "tomorrow"):
            with self.subTest(said):
                if said is not None:
                    licensing.BUILT.write_text(said)
                    (self.dir / "clock-seen").write_text(said)
                self.assertEqual((licensing.today(), licensing.state()), (date.today(), "trial"))

    def test_the_last_thirty_days_are_said_to_a_site_without_a_licence(self) -> None:
        for days, said in ((31, 0), (30, 30), (7, 7), (1, 1), (0, 0)):
            with self.subTest(days):
                self.ends_in(days)
                self.assertEqual(licensing.days_to_warn(), said)
        self.ends_in(5)
        self.synchronized(False)  # warned all the same: it will end all the same
        self.assertEqual(licensing.days_to_warn(), 5)
        self.keep(self.issue())
        self.assertEqual(licensing.days_to_warn(), 0)

    def test_the_sign_in_screen(self) -> None:
        """PIN with its notes during the trial; after it the Windows password, and why."""
        settings = fakes.layers(SIGNIN="pin", SIGNIN_DESKTOP="personal")
        kiosk: Any = SimpleNamespace(settings=settings, say=Texts("en"))
        tpm = mock.Mock(is_char_device=lambda: True)
        fakes.patch_all(self, [(offer, "TPM", tpm), (people, "anybody", lambda: True)])
        for days, way, note in (
            (100, offer.Way.PIN, ""),
            (30, offer.Way.PIN, kiosk.say.show("SIGNIN_TRIAL", "30")),
            (7, offer.Way.PIN, kiosk.say.show("SIGNIN_TRIAL_LAST", "7")),
            (0, offer.Way.PASSWORD, kiosk.say.show("SIGNIN_UNLICENSED")),
        ):
            with self.subTest(days):
                self.ends_in(days)
                self.assertEqual((offer.way(kiosk), offer._licence_note(kiosk)), (way, note))
        self.keep(self.issue())
        self.assertEqual((offer.way(kiosk), offer._licence_note(kiosk)), (offer.Way.PIN, ""))

    def folder(self, licence: Path | None) -> None:
        """A report with LICENCE in the management folder."""
        root = self.dir / "share"
        shutil.rmtree(root, ignore_errors=True)
        (root / "license").mkdir(parents=True)
        for suffix in signed.SUFFIXES if licence else ():
            shutil.copy(f"{licence}{suffix}", root / f"license/license.json{suffix}")
        share = Share("//server/folder", "unused", self.dir / "report.log")
        share.root, share.private = root, tempfile.TemporaryDirectory(dir=self.dir)
        licensing.take(share)

    def test_the_licence_of_the_folder_is_taken_and_the_good_one_stays(self) -> None:
        self.ends_in(-1)
        self.folder(self.issue(signer="stranger"))
        self.assertEqual((licensing.kept().exists(), licensing.state()), (False, "no"))
        self.assertIn("not taken", self.said[-1])
        self.folder(self.issue())
        self.assertEqual(licensing.state(), "yes")
        self.assertIn("taken from the management folder: signin", self.said[-1])
        said = len(self.said)
        self.folder(licensing.kept())  # the same again: nothing to say
        for gone_or_bad in (None, self.issue(self.sites[1].fingerprints[0])):
            self.folder(gone_or_bad)
            self.assertEqual(licensing.state(), "yes")
        self.assertEqual(len(self.said), said + 1)


class Enforced(Room):
    """signin-key.sh, as root: after the trial and without a licence nobody is found."""

    def test_a_pin_opens_nothing_after_the_trial(self) -> None:
        self.assertEqual(self.enrol("mario", "482691735204"), 0)
        for days, code, said in ((1, 0, "license=trial"), (0, 7, "license=no")):
            with self.subTest(days):
                self.patch(licensing, "TRIAL_END", date.today() + timedelta(days))
                self.patch(licensing, "SYNCHRONIZED", self.folder / "lock")  # any file that is there
                (self.folder / "lock").touch()
                self.assertEqual(self.find("482691735204")[0], code)
                self.assertIn(said, self.status())


class Shipped(unittest.TestCase):
    def test_the_licence_key_of_the_project_is_in_the_programs(self) -> None:
        with mock.patch.object(paths, "HOME", SHIPPED.parent):
            key = licensing.key()
            self.assertEqual(key.fingerprints, FINGERPRINTS)


if __name__ == "__main__":
    unittest.main()
