"""The licence of a site and the list of those in force: made by the scripts of management/publish with keys made here,
read by the device. What they open, how long, and what the sign-in screen says."""

import json
import os
import shutil
import subprocess
import tempfile
import unittest
from collections.abc import Callable
from datetime import date, timedelta
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from unittest import mock

import fakes
from credentials_room import Room
from otr import conf, events, licensing, paths, signed
from otr.kiosk import offer
from otr.report.share import Share
from otr.signin import people
from otr.texts import Texts
from otr.updates.source import Silent

PUBLISH = Path(__file__).parents[2] / "management/publish"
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

    def script(self, name: str, *arguments: str, signer: str = "ours") -> str:
        return run(PUBLISH / f"{name}.sh", *arguments, LICENSE_HOME=str(self.keys / signer))

    def register(self) -> list[list[str]]:
        return [line.split("\t") for line in (self.keys / "ours/registro.tsv").read_text().splitlines()]

    def issue(self, *options: str, site: str = "", signer: str = "ours") -> Path:
        out = self.script("add-license", site or self.site, "signin", *options, signer=signer)
        return Path(next(line.strip() for line in out.splitlines() if line.endswith("license.json")))

    def listed(self, signer: str = "ours") -> Path:
        self.script("sign-active", signer=signer)
        return self.keys / signer / "active/active.txt"

    def signed_by_hand(self, text: str, name: str = "license.json") -> Path:
        file = self.dir / "made" / name
        file.parent.mkdir(exist_ok=True)
        file.write_text(text)
        home = self.keys / "ours"
        gpg = ("gpg", "--homedir", home / "gnupg", "--batch", "--yes", "--armor", "--detach-sign")
        run(*gpg, "-o", f"{file}.sig", file)
        run(PUBLISH / "sign-mldsa.sh", home / "license-mldsa.key", file)
        return file

    def list_of(self, days: int, *licences: Path) -> Path:
        """A list signed DAYS ago with these licences in it."""
        stamp = f"{date.today() - timedelta(days)}T12:00:00Z"
        found = [json.loads(licence.read_text())["serial"] for licence in licences]
        return self.signed_by_hand("\n".join(["OTR-ACTIVE 1", f"signed={stamp}", *found, ""]), "active.txt")

    def keep(self, file: Path, name: str = "one.json") -> None:
        licensing.kept().mkdir(exist_ok=True)
        for suffix in signed.SUFFIXES:
            shutil.copy(f"{file}{suffix}", licensing.kept() / f"{name}{suffix}")

    def why(self, file: Path, read: Callable[[Path], object] = licensing.read) -> str:
        with self.assertRaises(licensing.Refused) as refused:
            read(file)
        return str(refused.exception)

    def test_it_takes_a_licence_and_its_serial_in_the_list(self) -> None:
        self.assertEqual(licensing.state(), "no")
        licence = self.issue("--nome", 'Bäckerei "Süd"')
        said = json.loads(licence.read_text())
        self.assertEqual((said["site"], said["name"], "until" in said), (self.site, 'Bäckerei "Süd"', False))
        self.keep(licence)
        self.assertEqual((licensing.state(), licensing.allowed()), ("expired", False))  # no list yet
        listed = self.listed()
        self.assertEqual(listed.read_text().splitlines()[0], "OTR-ACTIVE 1")
        self.assertNotIn(self.site, listed.read_text())  # serials alone
        self.keep(listed, "active.txt")
        self.assertEqual((licensing.state(), licensing.allowed()), ("yes", True))
        self.keep(self.list_of(0), "active.txt")
        self.assertEqual((licensing.state(), licensing.allowed()), ("removed", False))

    def test_a_list_counts_for_45_days(self) -> None:
        licence = self.issue()
        self.keep(licence)
        for days, state, warned in (
            (0, "yes", 0),
            (30, "yes", 0),
            (31, "expiring", 15),
            (44, "expiring", 2),
            (45, "expiring", 1),
            (46, "expired", 0),
        ):
            with self.subTest(days):
                self.keep(self.list_of(days, licence), "active.txt")
                self.assertEqual((licensing.state(), licensing.days_to_warn()), (state, warned))

    def test_the_register_says_what_is_in_the_list(self) -> None:
        grouped = " ".join(self.site[i : i + 4] for i in range(0, 40, 4)).lower()
        forever, yearly = self.issue(site=grouped), self.issue("--fino", str(date.today()))
        revoked, ended = self.issue(), self.issue("--until", str(date.today()))
        serial = {n: json.loads(f.read_text())["serial"] for n, f in enumerate((forever, yearly, revoked, ended))}
        self.script("revoke-license", serial[2])
        register = self.keys / "ours/registro.tsv"
        lines = register.read_text().splitlines()
        past = str(date.today() - timedelta(1))
        register.write_text(
            "\n".join(
                x.replace(f"\t{date.today()}\t-\t", f"\t{past}\t-\t") if x.startswith(serial[3]) else x for x in lines
            )
            + "\n"
        )
        listed = self.listed().read_text().splitlines()[2:]
        self.assertEqual({serial[0] in listed, serial[1] in listed}, {True})
        self.assertEqual({serial[2] in listed, serial[3] in listed}, {False})
        self.assertEqual([x[6] for x in self.register() if x[0] == serial[0]], ["-"])

    def test_signed_by_somebody_else_or_changed_it_gives_nothing(self) -> None:
        self.assertIn("signatures", self.why(self.issue(signer="stranger")))
        licence = self.issue()
        listed = self.list_of(46, licence)
        listed.write_text(listed.read_text().replace(str(date.today() - timedelta(46)), str(date.today())))
        self.assertIn("signatures", self.why(listed, licensing.read_active))
        self.assertIn("signatures", self.why(self.listed("stranger"), licensing.read_active))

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

    def test_what_is_not_a_licence_nor_a_list(self) -> None:
        said = {"v": 1, "serial": "0" * 32, "site": self.site, "modules": []}
        licence = self.signed_by_hand(json.dumps(said | {"key": "kept for later"}))
        self.assertEqual(licensing.read(licence), licensing.Licence("0" * 32, []))
        self.keep(licence)
        self.assertEqual(licensing.state(), "no")  # not of the sign-in
        for wrong in ({"serial": "1"}, {"serial": 5}, {"v": 2}, {"modules": "signin"}):
            with self.subTest(wrong):
                self.why(self.signed_by_hand(json.dumps(said | wrong)))
        for text in (
            "\n",
            "OTR-ACTIVE 1\n",
            "OTR-ACTIVE 2\nsigned=2027-01-01T00:00:00Z\n",
            "OTR-ACTIVE 1\nsigned=soon\n",
            "OTR-ACTIVE 1\nsigned=2027-01-01T00:00:00Z\nall\n",
        ):
            with self.subTest(text):
                listed = self.signed_by_hand(text, "active.txt")
                self.assertIn("not a list", self.why(listed, licensing.read_active))

    def test_the_scripts_refuse_what_is_wrong(self) -> None:
        yesterday = str(date.today() - timedelta(1))
        wrong: list[tuple[str, ...]] = [("add-license", "1234", "signin"), ("add-license", self.site, "other")]
        wrong += [("add-license", self.site), ("revoke-license", "0" * 32), ("revoke-license", "x")]
        wrong += [("add-license", self.site, "signin", "--until", end) for end in (yesterday, "2999-02-30", "")]
        for arguments in wrong:
            with self.subTest(arguments), self.assertRaises(subprocess.CalledProcessError):
                self.script(*arguments)

    def test_without_synchronization_the_day_is_the_latest_known(self) -> None:
        licence = self.issue()
        self.keep(licence)
        self.keep(self.list_of(0, licence), "active.txt")
        self.synchronized(False)
        self.assertEqual(licensing.state(), "yes")
        self.built(46)  # the clock of the device is far behind the version
        self.assertEqual(licensing.state(), "expired")
        self.synchronized(True)  # a synchronized clock is believed alone
        self.assertEqual(licensing.state(), "yes")

    def test_a_clock_put_back_gives_a_list_no_more_days(self) -> None:
        licence = self.issue()
        self.keep(licence)
        self.keep(self.list_of(0, licence), "active.txt")
        licensing.note_date()  # synchronized: today is seen
        self.assertEqual((self.dir / "clock-seen").read_text(), f"{date.today()}\n")
        self.synchronized(False)
        (self.dir / "clock-seen").write_text(f"{date.today() + timedelta(46)}\n")  # seen later than the clock says
        self.assertEqual(licensing.state(), "expired")
        self.synchronized(True)  # a wrong time of a server, put right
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
        """PIN while the licence is in force, with a note when the list gets old; else the password, and why."""
        settings = fakes.layers(SIGNIN="pin", SIGNIN_DESKTOP="personal")
        kiosk: Any = SimpleNamespace(settings=settings, say=Texts("en"))
        tpm = mock.Mock(is_char_device=lambda: True)
        fakes.patch_all(self, [(offer, "TPM", tpm), (people, "anybody", lambda: True)])
        show = kiosk.say.show

        def shown() -> tuple[offer.Way, str]:
            return offer.way(kiosk), offer._licence_note(kiosk)

        self.assertEqual(shown(), (offer.Way.PASSWORD, show("SIGNIN_UNLICENSED")))
        licence = self.issue()
        self.keep(licence)
        self.assertEqual(shown(), (offer.Way.PASSWORD, show("SIGNIN_UNCONFIRMED")))
        for days, listed, way, note in (
            (0, (licence,), offer.Way.PIN, ""),
            (31, (licence,), offer.Way.PIN, show("SIGNIN_OFFLINE", "15")),
            (46, (licence,), offer.Way.PASSWORD, show("SIGNIN_UNCONFIRMED")),
            (0, (), offer.Way.PASSWORD, show("SIGNIN_INACTIVE")),
        ):
            with self.subTest(note):
                self.keep(self.list_of(days, *listed), "active.txt")
                self.assertEqual(shown(), (way, note))

    def folder(self, **files: Path) -> None:
        """A report with these files in the management folder, each under its name."""
        root = self.dir / "share"
        shutil.rmtree(root, ignore_errors=True)
        (root / "license").mkdir(parents=True)
        for name, file in files.items():
            for suffix in signed.SUFFIXES:
                shutil.copy(f"{file}{suffix}", root / f"license/{name.replace('_', '.')}{suffix}")
        share = Share("//server/folder", "unused", self.dir / "report.log")
        share.root, share.private = root, tempfile.TemporaryDirectory(dir=self.dir)
        licensing.take(share)

    def test_the_folder_brings_the_licences_and_the_list(self) -> None:
        self.folder(license_json=self.issue(signer="stranger"), active_txt=self.listed("stranger"))
        self.assertEqual((licensing.state(), list(licensing.kept().glob("*"))), ("no", []))
        self.assertIn("not taken: license.json", "".join(self.said))
        first, second = self.issue(), self.issue()
        older = self.list_of(3, first)
        older = Path(shutil.copytree(older.parent, self.dir / "older")) / "active.txt"
        newer = self.list_of(1, second)
        self.folder(license_json=first, active_txt=older)
        self.assertEqual(licensing.state(), "yes")
        self.assertIn("licence of this site in force", self.said[-1])
        self.folder(license_json=first, active_txt=newer)  # the first one revoked
        self.assertEqual(licensing.state(), "removed")
        self.assertIn("no longer in force", self.said[-1])
        self.folder(license_json=first, active_txt=older)  # an old copy put back
        self.folder()
        self.assertEqual(licensing.state(), "removed")
        self.folder(license_json=first, license2_json=second, active_txt=newer)  # the new one next to the old
        self.assertEqual(licensing.state(), "yes")

    def test_a_device_with_a_licence_gets_the_list_by_itself(self) -> None:
        asked: list[str] = []
        published: dict[str, Path] = {}

        def get(web: licensing.Web, name: str, target: Path) -> bool:
            asked.append(f"{web.url}/{name}")
            if not published:
                raise Silent
            shutil.copy(f"{published['list']}{name.removeprefix('active.txt')}", target)
            return True

        fakes.patch_all(self, [(licensing.Web, "get", get)])
        licensing.fetch()  # no licence: nobody is asked
        self.assertEqual(asked, [])
        licence = self.issue()
        self.keep(licence)
        licensing.fetch()  # no network
        self.assertEqual((licensing.state(), asked), ("expired", ["https://openthinrdp.com/licenses/active.txt"]))
        published["list"] = self.list_of(0, licence)
        licensing.fetch()
        self.assertEqual(licensing.state(), "yes")
        asked.clear()
        licensing.fetch()  # answered a moment ago
        self.assertEqual(asked, [])

    def test_with_updates_off_nothing_is_asked_outside(self) -> None:
        self.keep(self.issue())
        fakes.patch_all(self, [(conf.Layers, "get", lambda *_: "off")])
        fakes.patch_all(self, [(licensing.Web, "get", mock.Mock(side_effect=AssertionError))])
        licensing.fetch()


class Enforced(Room):
    """signin-key.sh, as root: without a licence in force nobody is found."""

    def test_a_pin_opens_nothing_without_a_licence(self) -> None:
        self.assertEqual(self.enrol("mario", "482691735204"), 0)
        for state, code in (("yes", 0), ("expiring", 0), ("expired", 7), ("removed", 7), ("no", 7)):
            with self.subTest(state):
                self.patch(licensing, "state", lambda state=state: state)
                self.assertEqual(self.find("482691735204")[0], code)
                self.assertIn(f"license={state}", self.status())


class Shipped(unittest.TestCase):
    def test_the_licence_key_of_the_project_is_in_the_programs(self) -> None:
        with mock.patch.object(paths, "HOME", SHIPPED.parent):
            key = licensing.key()
            self.assertEqual(key.fingerprints, FINGERPRINTS)


if __name__ == "__main__":
    unittest.main()
