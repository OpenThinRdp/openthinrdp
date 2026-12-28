"""The licence of a site: made by management/publish/add-license.sh with keys made here, read by the device. What it
opens, until when, and what the sign-in screen says."""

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

    def synchronized(self, yes: bool) -> None:
        if yes:
            licensing.SYNCHRONIZED.touch()
        else:
            licensing.SYNCHRONIZED.unlink(missing_ok=True)

    def later(self, days: int) -> None:
        """The day is DAYS from today."""
        fakes.patch_all(self, [(licensing, "today", lambda: date.today() + timedelta(days))])

    def built(self, days: int) -> None:
        """This version was built DAYS from today."""
        licensing.BUILT.write_text(f"{date.today() + timedelta(days)}\n")

    def issue(
        self, days: int | None = None, site: str = "", signer: str = "ours", name: str = 'Bäckerei "Süd"'
    ) -> Path:
        """A licence that ends DAYS from today; None: for good."""
        home = self.keys / signer
        ends = () if days is None else ("--fino", str(date.today() + timedelta(days)))
        out = run(SCRIPT, site or self.site, "signin", *ends, "--name", name, LICENSE_HOME=str(home))
        return Path(next(line.strip() for line in out.splitlines() if line.endswith("license.json")))

    def signed_by_hand(self, said: dict[str, Any]) -> Path:
        licence = self.dir / "made/license.json"
        licence.parent.mkdir(exist_ok=True)
        licence.write_text(json.dumps(said))
        home = self.keys / "ours"
        run("gpg", "--homedir", home / "gnupg", "--batch", "--yes", "--armor", "--detach-sign", licence)
        os.replace(f"{licence}.asc", f"{licence}.sig")
        run(SCRIPT.parent / "sign-mldsa.sh", home / "license-mldsa.key", licence)
        return licence

    def keep(self, licence: Path, name: str = "one") -> None:
        licensing.kept().mkdir(exist_ok=True)
        for suffix in signed.SUFFIXES:
            shutil.copy(f"{licence}{suffix}", licensing.kept() / f"{name}.json{suffix}")

    def why(self, licence: Path) -> str:
        with self.assertRaises(licensing.Refused) as refused:
            licensing.read(licence)
        return str(refused.exception)

    def test_without_a_licence_there_is_no_pin(self) -> None:
        self.assertEqual((licensing.state(), licensing.allowed()), ("no", False))

    def test_a_licence_without_an_end_is_for_good(self) -> None:
        grouped = " ".join(self.site[i : i + 4] for i in range(0, 40, 4)).lower()
        licence = self.issue(site=grouped)
        said = json.loads(licence.read_text())
        self.assertEqual((said["site"], said["name"], "until" in said), (self.site, 'Bäckerei "Süd"', False))
        self.assertEqual(licensing.read(licence), licensing.Licence(["signin"], date.max))
        self.keep(licence)
        self.later(40000)
        self.assertEqual((licensing.state(), licensing.allowed()), ("yes", True))
        self.assertIn(f"{self.site}\tsignin\t-\t", (self.keys / "ours/registro.tsv").read_text())

    def test_a_licence_runs_to_its_last_day(self) -> None:
        for days, state, warned in (
            (40, "yes", 0),
            (30, "yes", 0),
            (29, "expiring", 30),
            (20, "expiring", 21),
            (5, "expiring", 6),
            (0, "expiring", 1),
            (-1, "expired", 0),
        ):
            with self.subTest(days):
                self.later(0)
                shutil.rmtree(licensing.kept(), ignore_errors=True)
                self.keep(self.issue(max(days, 0)))
                self.later(max(-days, 0))
                self.assertEqual((licensing.state(), licensing.days_to_warn()), (state, warned))
                self.assertEqual(licensing.allowed(), days >= 0)
        self.assertIn(f"\tsignin\t{date.today() + timedelta(40)}\t", (self.keys / "ours/registro.tsv").read_text())

    def test_of_several_licences_the_longest_counts(self) -> None:
        self.keep(self.issue(5), "first")
        self.later(10)
        self.assertEqual(licensing.state(), "expired")
        self.keep(self.issue(400), "renewal")
        self.assertEqual(licensing.state(), "yes")
        self.keep(self.issue(), "for-good")
        self.later(40000)
        self.assertEqual(licensing.state(), "yes")

    def test_signed_by_somebody_else_or_changed_it_gives_nothing(self) -> None:
        self.assertIn("signatures", self.why(self.issue(signer="stranger")))
        licence = self.issue(5)
        licence.write_text(licence.read_text().replace(str(date.today() + timedelta(5)), "2999-01-01"))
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
        self.assertIn("another site", self.why(self.issue(site=self.sites[1].fingerprints[0])))
        licence = self.issue()
        (self.dir / "update-key.asc").unlink()
        self.assertIn("no site key", self.why(licence))
        both = b"".join(site.openpgp.read_bytes() for site in self.sites)
        (self.dir / "update-key.asc").write_bytes(both)  # each would pass for its site
        self.assertIn("no site key", self.why(licence))

    def test_without_the_module_or_with_an_end_that_is_none(self) -> None:
        said = {"v": 1, "site": self.site, "modules": []}
        licence = self.signed_by_hand(said)
        self.assertEqual(licensing.read(licence).modules, [])
        self.keep(licence)
        self.assertEqual(licensing.state(), "no")
        for end in ("soon", "", 5, None):
            with self.subTest(end):
                self.assertIn("not a licence", self.why(self.signed_by_hand(said | {"until": end})))

    def test_the_script_refuses_what_is_no_licence(self) -> None:
        yesterday = str(date.today() - timedelta(1))
        wrong: list[tuple[str, ...]] = [("1234", "signin"), (self.site, "other"), (self.site,)]
        wrong += [(self.site, "signin", "--until", end) for end in (yesterday, "2999-02-30", "tomorrow", "")]
        for arguments in wrong:
            with self.subTest(arguments), self.assertRaises(subprocess.CalledProcessError):
                run(SCRIPT, *arguments, LICENSE_HOME=str(self.keys / "ours"))

    def test_without_synchronization_the_clock_of_the_device_counts(self) -> None:
        self.synchronized(False)
        self.built(-200)
        self.keep(self.issue(0))
        self.assertEqual(licensing.state(), "expiring")

    def test_a_version_built_after_the_end_ends_it_whatever_the_clock_says(self) -> None:
        self.keep(self.issue(100))
        self.synchronized(False)
        self.built(101)  # the clock of the device is far behind
        self.assertEqual(licensing.state(), "expired")
        self.built(100)
        self.assertEqual(licensing.state(), "expiring")
        self.built(101)
        self.synchronized(True)  # a synchronized clock is believed alone
        self.assertEqual(licensing.state(), "yes")

    def test_a_clock_put_back_gives_no_more_time(self) -> None:
        self.keep(self.issue(100))
        licensing.note_date()  # synchronized: today is seen
        self.assertEqual((self.dir / "clock-seen").read_text(), f"{date.today()}\n")
        self.synchronized(False)
        (self.dir / "clock-seen").write_text(f"{date.today() + timedelta(101)}\n")  # seen later than the clock says
        self.assertEqual(licensing.state(), "expired")
        self.synchronized(True)  # a wrong time of a server, put right: the licence is back
        licensing.note_date()
        self.synchronized(False)
        self.assertEqual(licensing.state(), "yes")

    def test_no_day_of_build_nor_one_seen_leaves_the_clock(self) -> None:
        self.synchronized(False)
        for said in (None, "", "tomorrow"):
            with self.subTest(said):
                if said is not None:
                    licensing.BUILT.write_text(said)
                    (self.dir / "clock-seen").write_text(said)
                self.assertEqual(licensing.today(), date.today())

    def test_the_sign_in_screen(self) -> None:
        """PIN with its notes while the licence runs; else the Windows password, and why."""
        settings = fakes.layers(SIGNIN="pin", SIGNIN_DESKTOP="personal")
        kiosk: Any = SimpleNamespace(settings=settings, say=Texts("en"))
        tpm = mock.Mock(is_char_device=lambda: True)
        fakes.patch_all(self, [(offer, "TPM", tpm), (people, "anybody", lambda: True)])
        show = kiosk.say.show
        self.assertEqual(
            (offer.way(kiosk), offer._licence_note(kiosk)), (offer.Way.PASSWORD, show("SIGNIN_UNLICENSED"))
        )
        self.keep(self.issue(40))
        for days, way, note in (
            (0, offer.Way.PIN, ""),
            (20, offer.Way.PIN, show("SIGNIN_EXPIRING", "21")),
            (35, offer.Way.PIN, show("SIGNIN_EXPIRING_LAST", "6")),
            (41, offer.Way.PASSWORD, show("SIGNIN_EXPIRED")),
        ):
            with self.subTest(days):
                self.later(days)
                self.assertEqual((offer.way(kiosk), offer._licence_note(kiosk)), (way, note))

    def folder(self, **licences: Path) -> None:
        """A report with these licences in the management folder, each under its name."""
        root = self.dir / "share"
        shutil.rmtree(root, ignore_errors=True)
        (root / "license").mkdir(parents=True)
        for name, licence in licences.items():
            for suffix in signed.SUFFIXES:
                shutil.copy(f"{licence}{suffix}", root / f"license/{name}.json{suffix}")
        share = Share("//server/folder", "unused", self.dir / "report.log")
        share.root, share.private = root, tempfile.TemporaryDirectory(dir=self.dir)
        licensing.take(share)

    def test_the_licences_of_the_folder_are_taken_and_the_good_ones_stay(self) -> None:
        self.folder(license=self.issue(signer="stranger"))
        self.assertEqual((licensing.state(), list(licensing.kept().glob("*"))), ("no", []))
        self.assertIn("not taken: license.json", self.said[-1])
        old = self.issue(5)
        self.folder(license=old)
        self.assertEqual(licensing.state(), "expiring")
        self.assertIn(f"signin, until {date.today() + timedelta(5)}", self.said[-1])
        renewal = self.issue()
        self.folder(license=old, renewal=renewal)  # next to the old one
        self.assertEqual(licensing.state(), "yes")
        self.assertIn("signin, for good", self.said[-1])
        said = len(self.said)
        self.folder(license=old, renewal=renewal)  # the same again: nothing to say
        self.folder()  # the files gone
        self.folder(license=old)  # or the old one alone again
        self.assertEqual((licensing.state(), len(self.said)), ("yes", said))
        self.folder(license=self.issue(site=self.sites[1].fingerprints[0]))
        self.assertEqual(licensing.state(), "yes")


class Enforced(Room):
    """signin-key.sh, as root: without a licence that runs nobody is found."""

    def test_a_pin_opens_nothing_without_a_licence(self) -> None:
        self.assertEqual(self.enrol("mario", "482691735204"), 0)
        for last, code, said in ((0, 0, "license=expiring"), (-1, 7, "license=expired"), (None, 7, "license=no")):
            with self.subTest(said):
                day = None if last is None else date.today() + timedelta(last)
                self.patch(licensing, "until", lambda day=day: day)
                self.assertEqual(self.find("482691735204")[0], code)
                self.assertIn(said, self.status())


class Shipped(unittest.TestCase):
    def test_the_licence_key_of_the_project_is_in_the_programs(self) -> None:
        with mock.patch.object(paths, "HOME", SHIPPED.parent):
            key = licensing.key()
            self.assertEqual(key.fingerprints, FINGERPRINTS)


if __name__ == "__main__":
    unittest.main()
