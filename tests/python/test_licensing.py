"""The licence of a site as the device reads it: the list of those in force, signed with a key made here (as
sign-active.sh does), how long it counts, what is remembered of the clock and what the sign-in screen says. The command
of the server: test_licenze.py."""

import base64
import hashlib
import json
import os
import shutil
import tempfile
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from unittest import mock

import fakes
from credentials_room import Room
from license_room import HEADER, licence_keys, seal, second_key, server, signed_list
from otr import conf, events, licensing, paths, signed
from otr.kiosk import offer
from otr.report.share import Share
from otr.signin import people
from otr.texts import Texts
from otr.updates.source import Silent

SHIPPED = Path(__file__).parents[2] / "rootfs/opt/openthinrdp/keys"
# the vectors the manager and the app are tested with too; and a list sign-active.sh made and seal.py completed
ACTIVE = Path(__file__).parents[1] / "fixtures/license-active.json"
FINGERPRINTS = (
    "87F37095EC951C2E5B2C38FCA0E6C962F2A13055",
    "F1DC76910328C811B6C199E37627CC63CB1FFD36C965F1EB2AB0610112F69493",
)
SECOND_FINGERPRINTS = (
    "F64F1C7EFFDCE9872B379427A0ECE3E84B30BD51262B9CE87AB531017C716484",
    "B371FB36DB1AB27824C055F34FC1DBC4A90EE5BAA8CF939272DCD8436322AB84",
)
DAY = 86400
# the tests of the licence run after the free sign-in of the promise has ended
AFTER = licensing.FREE_BEFORE + 100 * DAY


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
        self.shift = 0
        self.start: float = AFTER
        fakes.patch_all(
            self,
            (
                (paths, "ETC", self.dir),
                (paths, "STATE", self.dir),
                (licensing, "BUILT", self.dir / "BUILT"),
                (licensing, "key", lambda: self.ours),
                (licensing, "second_key", lambda: second_key(self.keys / "ours")),
                (licensing.time, "time", lambda: self.start + self.shift),
                (events, "event", self.said.append),
            ),
        )
        shutil.copy(self.sites[0].openpgp, self.dir / "update-key.asc")
        self.site = self.sites[0].fingerprints[0]

    def now(self, days: float) -> None:
        """The clock says DAYS from the start of the test."""
        self.shift = int(days * DAY)

    def signed_by_hand(self, lines: list[str], signer: str = "ours") -> Path:
        return signed_list(Path(tempfile.mkdtemp(dir=self.dir)), self.keys / signer, lines)

    def list_of(self, days: float = 0, *lines: str, signer: str = "ours", number: int = 0) -> Path:
        """A list with these lines whose second signatures are DAYS before the start of the test; its number is that
        moment unless another is said."""
        moment = int(self.start - days * DAY)
        file = self.signed_by_hand(sorted([*lines, server.number_line(number or moment)]), signer)
        seal.seal(self.keys / signer, file.parent, moment)
        return file

    def licensed(self, days: float = 0) -> Path:
        return self.list_of(days, licensing.entry(self.site, "signin"))

    def keep(self, file: Path) -> None:
        licensing.kept().mkdir(exist_ok=True)
        for suffix in signed.SUFFIXES:
            shutil.copy(f"{file}{suffix}", licensing.kept() / f"active.txt{suffix}")

    def refused(self, file: Path) -> bool:
        try:
            licensing.read_active(file)
        except licensing.Refused:
            return True
        return False

    def test_up_to_the_end_of_february_2027_the_sign_in_is_free(self) -> None:
        self.assertEqual(licensing.FREE_BEFORE, json.loads(ACTIVE.read_text())["signin_free_before"])
        self.assertEqual(time.strftime("%F %T", time.gmtime(licensing.FREE_BEFORE - 1)), "2027-02-28 23:59:59")
        # without a list and without the key of a site
        (self.dir / "update-key.asc").unlink()
        for seconds, state in ((-100 * DAY, "yes"), (-1, "yes"), (0, "no"), (100 * DAY, "no")):
            with self.subTest(seconds):
                self.start = licensing.FREE_BEFORE + seconds
                self.assertEqual(licensing.state(), state)

    def test_a_licence_counts_before_and_after_the_end_of_the_promise(self) -> None:
        for moment in (licensing.FREE_BEFORE - 10 * DAY, AFTER):
            with self.subTest(moment):
                self.start = moment
                (self.dir / "license-seen").unlink(missing_ok=True)
                self.keep(self.licensed())
                self.assertEqual(licensing.state(), "yes")

    def test_a_clock_put_back_gives_no_more_free_days_once_a_later_list_was_seen(self) -> None:
        self.keep(self.list_of(0))  # of a moment after the end, without this site
        licensing.note_date()
        self.start = licensing.FREE_BEFORE - 30 * DAY
        self.assertEqual(licensing.state(), "no")
        shutil.rmtree(licensing.kept())  # what was seen is remembered
        self.assertEqual(licensing.state(), "no")

    def test_a_version_built_after_the_end_is_not_free(self) -> None:
        self.start = licensing.FREE_BEFORE - 30 * DAY
        licensing.BUILT.write_text("2027-03-02")
        self.assertEqual(licensing.state(), "no")

    def test_the_line_of_this_site_and_module_alone_counts(self) -> None:
        self.assertEqual((licensing.allowed(), licensing.state()), (False, "no"))  # no list
        other = self.sites[1].fingerprints[0]
        for lines in (
            (),
            (licensing.entry(other, "signin"),),
            (licensing.entry(self.site, "android"),),
            (licensing.entry(self.site.lower(), "signin"),),
        ):
            with self.subTest(lines):
                self.keep(self.list_of(0, *lines))
                self.assertEqual(licensing.state(), "no")
        self.keep(self.licensed())
        self.assertEqual((licensing.allowed(), licensing.state()), (True, "yes"))

    def vectors(self) -> Any:
        """The fixture, its public keys and lists written out, taken in place of those of the test."""
        fixture = json.loads(ACTIVE.read_text())
        there = self.dir / "fixture"
        there.mkdir()
        for name, text in fixture["files"].items():
            (there / name).write_bytes(text.encode())
        self.ours = signed.Key("the licences", there / "licence.asc", there / "licence.pem")
        pair = there / "licence-2.pem", there / "licence-2-mldsa.pem"
        fakes.patch_all(self, [(licensing, "second_key", lambda: pair)])
        return fixture

    def variant(self, fixture: Any, files: dict[str, str]) -> Path:
        """The list of the fixture with these files in place of its own."""
        there = Path(tempfile.mkdtemp(dir=self.dir))
        for name in ("active.txt", "active.txt.sig", "active.txt.mldsa"):
            (there / name).write_bytes(files.get(name, fixture["files"][name]).encode())
        return there / "active.txt"

    def test_the_vectors_shared_with_the_manager(self) -> None:
        fixture = self.vectors()
        for vector in fixture["vectors"]:
            said = vector["site"], vector["module"]
            self.assertEqual(licensing.entry(*said), vector["entry"])
            self.assertEqual(server.line(*said), vector["entry"])
        for vector in fixture["codes"]:
            self.assertEqual(server.encode(vector["site"]), vector["code"])
        line = fixture["line"]
        self.assertEqual({licensing.KEY, server.KEY, seal.KEY, line["key"]}, {line["key"]})
        clear = seal.cipher("-d", bytes.fromhex(line["line"]))
        self.assertEqual((clear[:8], int.from_bytes(clear[8:16])), (licensing.NUMBER, line["number"]))
        listed = licensing.read_active(self.variant(fixture, {}))
        self.assertEqual((listed.moment, listed.number), (fixture["moment"], fixture["number"]))
        self.assertLessEqual({vector["entry"] for vector in fixture["vectors"]}, listed.entries)
        self.assertGreaterEqual(len(listed.entries), 150 + len(fixture["vectors"]) + 1)
        older = fixture["older"]
        before = licensing.read_active(self.variant(fixture, older))
        self.assertEqual((before.moment, before.number), (older["moment"], older["number"]))
        self.assertLess(before.number, listed.number)

    def test_the_lists_of_the_vectors_that_are_refused(self) -> None:
        fixture = self.vectors()
        for name, files in fixture["refused"].items():
            with self.subTest(name):
                self.assertTrue(self.refused(self.variant(fixture, files)))

    def test_what_counts_of_the_vectors(self) -> None:
        fixture = self.vectors()
        moment, number = fixture["moment"], fixture["number"]
        for case in fixture["judged"]:
            with self.subTest(case["name"]):
                (self.dir / "license-seen").unlink(missing_ok=True)
                if seen := case["seen"]:
                    said = f"{moment + seen[0]} {moment + seen[1]} {number + seen[2]}\n"
                    (self.dir / "license-seen").write_text(said)
                built = moment + case["built"] + DAY
                licensing.BUILT.write_text(time.strftime("%F", time.gmtime(built)) if case["built"] else "")
                self.start = moment + case["now"]
                listed = licensing.Active(moment, number, frozenset())
                self.assertEqual(licensing._counts(listed), case["counts"])

    def test_a_list_counts_for_30_days(self) -> None:
        for days, state in ((0, "yes"), (29.9, "yes"), (30.1, "no")):
            with self.subTest(days):
                self.keep(self.licensed(days))
                self.assertEqual(licensing.state(), state)

    def test_a_clock_behind_the_latest_moment_seen_gives_nothing(self) -> None:
        self.keep(self.licensed())
        self.now(20)
        licensing.note_date()
        for days, state in ((19.5, "yes"), (18.5, "no"), (0, "no"), (20, "yes")):
            with self.subTest(days):
                self.now(days)
                self.assertEqual(licensing.state(), state)

    def test_a_clock_before_the_signature_gives_nothing(self) -> None:
        self.keep(self.licensed())
        for days, state in ((-0.5, "yes"), (-1.1, "no")):
            with self.subTest(days):
                self.now(days)
                self.assertEqual(licensing.state(), state)

    def test_a_newer_list_puts_right_a_clock_that_was_ahead(self) -> None:
        self.keep(self.licensed(1))
        self.now(3000)
        licensing.note_date()
        self.assertEqual(licensing.state(), "no")
        self.now(0)
        self.assertEqual(licensing.state(), "no")  # behind what was seen, with the same list
        self.keep(self.licensed(0))
        self.assertEqual(licensing.state(), "yes")

    def test_an_older_list_than_the_newest_seen_counts_no_more(self) -> None:
        older = self.licensed(3)
        self.keep(older)
        self.assertEqual(licensing.state(), "yes")
        self.keep(self.list_of(1))  # revoked
        licensing.note_date()
        self.assertEqual(licensing.state(), "no")
        self.keep(older)  # an old copy put back by hand
        self.assertEqual(licensing.state(), "no")

    def test_no_moment_is_before_the_day_this_version_was_built(self) -> None:
        self.keep(self.licensed(10))
        day = time.strftime("%F", time.gmtime(self.start + 25 * DAY))
        licensing.BUILT.write_text(day)
        self.assertEqual(licensing.state(), "no")
        licensing.BUILT.write_text("tomorrow")
        self.assertEqual(licensing.state(), "yes")

    def test_signed_by_somebody_else_changed_or_with_one_signature_it_is_refused(self) -> None:
        line = licensing.entry(self.site, "signin")
        self.assertFalse(self.refused(self.list_of(0, line)))
        self.assertTrue(self.refused(self.list_of(0, line, signer="stranger")))
        changed = self.list_of(0, line)
        changed.write_text(changed.read_text().replace(line, "0" * 64))
        self.assertTrue(self.refused(changed))
        for suffix in (".sig", ".mldsa"):
            with self.subTest(suffix):
                listed, other = self.list_of(0, line), self.list_of(0, line, "0" * 64, signer="stranger")
                Path(f"{listed}{suffix}").unlink()
                self.assertTrue(self.refused(listed))
                shutil.copy(f"{other}{suffix}", f"{listed}{suffix}")
                self.assertTrue(self.refused(listed))

    def test_the_second_signatures_of_somebody_else_are_refused(self) -> None:
        listed = self.list_of(0, licensing.entry(self.site, "signin"))
        seal.seal(self.keys / "ours", listed.parent, int(self.start))
        self.assertFalse(self.refused(listed))
        # the second pair of another signer on a list of ours
        for name in ("openthinrdp-license.asc", "openthinrdp-license-mldsa.pem"):
            shutil.copy(self.keys / "ours" / name, self.dir / name)
        for name in ("license-2.key", "license-2-mldsa.key", *(p.name for p in second_key(self.keys / "stranger"))):
            shutil.copy(self.keys / "stranger" / name, self.dir / name)
        seal.seal(self.dir, listed.parent, int(self.start))
        self.assertTrue(self.refused(listed))

    def test_what_is_not_a_list(self) -> None:
        number = server.number_line(int(self.start))
        second = server.number_line(int(self.start) - 5)
        for lines in (
            [],
            [number],  # no second part
            ["signed=2027-01-01T00:00:00Z", number],
            ["0" * 64],  # no number
            [number, second],  # two
            [number, "0" * 32],
        ):
            with self.subTest(lines):
                self.assertTrue(self.refused(self.signed_by_hand(lines)))

    def test_a_list_with_a_lower_number_does_not_come_back_with_second_signatures_of_today(self) -> None:
        older = self.licensed(3)
        newer = self.list_of(1)  # revoked
        self.keep(newer)
        licensing.note_date()
        seal.seal(self.keys / "ours", older.parent, int(self.start))
        self.assertFalse(self.refused(older))
        self.keep(older)
        self.assertEqual(licensing.state(), "no")
        self.folder(newer)
        self.folder(older)
        self.assertEqual(licensing.state(), "no")
        # a device that never saw the newer one takes it
        (self.dir / "license-seen").unlink()
        self.keep(older)
        self.assertEqual(licensing.state(), "yes")

    def test_a_list_counts_again_with_second_signatures_of_a_later_day(self) -> None:
        listed = self.licensed()
        self.keep(listed)
        licensing.note_date()
        self.now(31)
        self.assertEqual(licensing.state(), "no")
        seal.seal(self.keys / "ours", listed.parent, int(self.start + self.shift))
        self.folder(listed)
        self.assertEqual(licensing.state(), "yes")

    def test_the_sign_in_screen(self) -> None:
        """PIN with an active licence; else the password, and only that it is not active."""
        settings = fakes.layers(SIGNIN="pin", SIGNIN_DESKTOP="personal")
        kiosk: Any = SimpleNamespace(settings=settings, say=Texts("en"))
        tpm = mock.Mock(is_char_device=lambda: True)
        fakes.patch_all(self, [(offer, "TPM", tpm), (people, "anybody", lambda: True)])

        def shown() -> tuple[offer.Way, str]:
            return offer.way(kiosk), offer._licence_note(kiosk)

        off = (offer.Way.PASSWORD, kiosk.say.show("SIGNIN_UNLICENSED"))
        self.assertEqual(shown(), off)
        for days, lines, expected in (
            (0, ("signin",), (offer.Way.PIN, "")),
            (31, ("signin",), off),
            (0, (), off),
        ):
            with self.subTest(days=days, lines=lines):
                (self.dir / "license-seen").unlink(missing_ok=True)
                self.keep(self.list_of(days, *(licensing.entry(self.site, m) for m in lines)))
                self.assertEqual(shown(), expected)

    def folder(self, listed: Path | None) -> None:
        """A report with this list in the management folder."""
        root = self.dir / "share"
        shutil.rmtree(root, ignore_errors=True)
        (root / "license").mkdir(parents=True)
        if listed:
            for suffix in signed.SUFFIXES:
                shutil.copy(f"{listed}{suffix}", root / f"license/active.txt{suffix}")
        share = Share("//server/folder", "unused", self.dir / "report.log")
        share.root, share.private = root, tempfile.TemporaryDirectory(dir=self.dir)
        licensing.take(share)

    def test_the_folder_brings_the_list(self) -> None:
        self.folder(self.list_of(0, licensing.entry(self.site, "signin"), signer="stranger"))
        self.assertEqual((licensing.state(), list(licensing.kept().glob("*"))), ("no", []))
        older, newer = self.licensed(3), self.list_of(1)
        self.folder(older)
        self.assertEqual(licensing.state(), "yes")
        self.assertIn("licence of this site active", self.said[-1])
        self.folder(newer)  # revoked
        self.assertEqual(licensing.state(), "no")
        self.assertIn("licence of this site not active", self.said[-1])
        self.folder(older)  # an old copy put back
        self.folder(None)
        self.assertEqual((licensing.state(), len(self.said)), ("no", 2))
        self.folder(self.licensed(0))
        self.assertEqual(licensing.state(), "yes")

    def test_a_device_of_a_site_set_up_for_the_sign_in_gets_the_list_by_itself(self) -> None:
        asked: list[str] = []
        published: list[Path] = []
        settings = {"SIGNIN": "password"}

        def get(web: licensing.Web, name: str, target: Path) -> bool:
            asked.append(f"{web.url}/{name}")
            if not published:
                raise Silent
            shutil.copy(f"{published[0]}{name.removeprefix('active.txt')}", target)
            return True

        fakes.patch_all(self, [(licensing.Web, "get", get), (conf.Layers, "get", lambda _, k: settings.get(k, ""))])
        licensing.fetch()  # no sign-in here: nobody is asked
        settings["SIGNIN"] = "pin"
        os.rename(self.dir / "update-key.asc", self.dir / "aside")
        licensing.fetch()  # no key of a site: nobody is asked
        self.assertEqual(asked, [])
        os.rename(self.dir / "aside", self.dir / "update-key.asc")
        licensing.fetch()  # no network
        self.assertEqual((licensing.state(), asked), ("no", ["https://openthinrdp.com/licenses/active.txt"]))
        published.append(self.licensed())
        licensing.fetch()
        self.assertEqual(licensing.state(), "yes")
        asked.clear()
        # written by the real clock, which is not the one of the test
        os.utime(self.dir / "license-asked", (licensing.time.time(), licensing.time.time()))
        self.now(0.01)
        licensing.fetch()  # answered a moment ago
        self.assertEqual(asked, [])

    def test_with_updates_off_nothing_is_asked_outside(self) -> None:
        settings = {"SIGNIN": "pin", "UPDATE_FROM": "off"}
        fakes.patch_all(self, [(conf.Layers, "get", lambda _, k: settings.get(k, ""))])
        fakes.patch_all(self, [(licensing.Web, "get", mock.Mock(side_effect=AssertionError))])
        licensing.fetch()


class Enforced(Room):
    """signin-key.sh, as root: without an active licence nobody is found."""

    def test_a_pin_opens_nothing_without_a_licence(self) -> None:
        self.assertEqual(self.enrol("mario", "482691735204"), 0)
        for active, code, said in ((True, 0, "yes"), (False, 7, "no")):
            with self.subTest(said):
                self.patch(licensing, "allowed", lambda active=active: active)
                self.assertEqual(self.find("482691735204")[0], code)
                self.assertIn(f"license={said}", self.status())


class Shipped(unittest.TestCase):
    def test_the_licence_key_of_the_project_is_in_the_programs(self) -> None:
        with mock.patch.object(paths, "HOME", SHIPPED.parent):
            key = licensing.key()
            self.assertEqual(key.fingerprints, FINGERPRINTS)
            said = tuple(signed.shell.output("openssl", "pkey", "-pubin", "-in", p) for p in licensing.second_key())
            der = [base64.b64decode("".join(pem.split("-----")[2].split())) for pem in said]
            self.assertEqual(tuple(hashlib.sha256(d).hexdigest().upper() for d in der), SECOND_FINGERPRINTS)


if __name__ == "__main__":
    unittest.main()
