"""The licence of a site and the list of those in force: made by the scripts of management/publish with keys made here,
read by the device. What they open, how long, and what the sign-in screen says."""

import hashlib
import json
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
from license_room import PUBLISH, Site, licence_keys, run, written
from otr import conf, events, licensing, paths, signed
from otr.kiosk import offer
from otr.report.share import Share
from otr.signin import people
from otr.texts import Texts
from otr.updates.source import Silent

SHIPPED = Path(__file__).parents[2] / "rootfs/opt/openthinrdp/keys"
# the vectors the manager is tested with too: serial, site, module and their line; and a list sign-active.sh made
ACTIVE = Path(__file__).parents[1] / "fixtures/license-active.json"
# the licence key of the project, as add-license.sh signs with it
FINGERPRINTS = (
    "87F37095EC951C2E5B2C38FCA0E6C962F2A13055",
    "F1DC76910328C811B6C199E37627CC63CB1FFD36C965F1EB2AB0610112F69493",
)


class Licences(unittest.TestCase):
    keys: Path
    ours: signed.Key
    stranger: signed.Key
    sites: list[signed.Key]
    asking: dict[str, Site]

    @classmethod
    def setUpClass(cls) -> None:
        cls.keys = Path(tempfile.mkdtemp())
        cls.addClassCleanup(shutil.rmtree, cls.keys)
        cls.ours, cls.stranger = licence_keys(cls.keys / "ours"), licence_keys(cls.keys / "stranger")
        # two keys of sites: theirs is what names them
        cls.sites = [licence_keys(cls.keys / name) for name in ("here", "there")]
        cls.asking = {site.id: site for site in map(Site, cls.sites)}
        # keys of modules made here, never the ones of whoever runs the tests
        for signer in ("ours", "stranger"):
            (cls.keys / signer / "modules").mkdir()
            (cls.keys / signer / "modules/signin.key").write_text("07" * 32)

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
        home = self.keys / signer
        return run(PUBLISH / f"{name}.sh", *arguments, LICENSE_HOME=str(home), OTR_MODULE_KEYS=str(home / "modules"))

    def request(self, site: str = "") -> str:
        """The file of the request of a site."""
        return str(written(self.dir / "request.txt", self.asking[site or self.site].request()))

    def register(self) -> list[list[str]]:
        return [line.split("\t") for line in (self.keys / "ours/registro.tsv").read_text().splitlines()]

    def issue(self, *options: str, site: str = "", signer: str = "ours") -> Path:
        out = self.script("add-license", self.request(site), *options, signer=signer)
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

    def line(self, licence: Path, module: str = "signin", site: str = "") -> str:
        """The line of the licence in a list, as the format says it (licensing.entry and sign-active.sh)."""
        said = json.loads(licence.read_text())
        text = f"OTR-ACTIVE 2\0{said['serial']}\0{site or said['site']}\0{module}"
        return hashlib.sha256(text.encode()).hexdigest()

    def list_of(self, days: int, *licences: Path, lines: tuple[str, ...] = ()) -> Path:
        """A list signed DAYS ago with these licences in it, or these lines."""
        stamp = f"{date.today() - timedelta(days)}T12:00:00Z"
        found = sorted([*map(self.line, licences), *lines])
        return self.signed_by_hand("\n".join(["OTR-ACTIVE 2", f"signed={stamp}", *found, ""]), "active.txt")

    def keep(self, file: Path, name: str = "one.json") -> None:
        licensing.kept().mkdir(exist_ok=True)
        for suffix in signed.SUFFIXES:
            shutil.copy(f"{file}{suffix}", licensing.kept() / f"{name}{suffix}")

    def why(self, file: Path, read: Callable[[Path], object] = licensing.read) -> str:
        with self.assertRaises(licensing.Refused) as refused:
            read(file)
        return str(refused.exception)

    def test_it_takes_a_licence_and_its_line_in_the_list(self) -> None:
        self.assertEqual(licensing.state(), "no")
        licence = self.issue("--nome", 'Bäckerei "Süd"')
        said = json.loads(licence.read_text())
        self.assertEqual((said["site"], said["name"], "until" in said), (self.site, 'Bäckerei "Süd"', False))
        self.keep(licence)
        self.assertEqual((licensing.state(), licensing.allowed()), ("expired", False))  # no list yet
        listed = self.listed()
        self.assertEqual(listed.read_text().splitlines()[0], "OTR-ACTIVE 2")
        self.assertIn(self.line(licence), listed.read_text().splitlines()[2:])
        self.assertNotIn(self.site, listed.read_text())
        self.assertNotIn(said["serial"], listed.read_text())
        self.keep(listed, "active.txt")
        self.assertEqual((licensing.state(), licensing.allowed()), ("yes", True))
        self.keep(self.list_of(0), "active.txt")
        self.assertEqual((licensing.state(), licensing.allowed()), ("removed", False))

    def test_a_line_counts_for_its_serial_site_and_module_alone(self) -> None:
        licence = self.issue()
        self.keep(licence)
        serial = json.loads(licence.read_text())["serial"]
        for wrong in (
            self.line(licence, site=self.sites[1].fingerprints[0]),
            self.line(licence, module="android"),
            licensing.entry("0" * 32, self.site, "signin"),
        ):
            with self.subTest(wrong):
                self.keep(self.list_of(0, lines=(wrong,)), "active.txt")
                self.assertEqual(licensing.state(), "removed")
        self.keep(self.list_of(0, lines=(licensing.entry(serial, self.site, "signin"),)), "active.txt")
        self.assertEqual(licensing.state(), "yes")

    def test_a_list_of_the_first_version_is_refused(self) -> None:
        licence = self.issue()
        self.keep(licence)
        serial = json.loads(licence.read_text())["serial"]
        old = self.signed_by_hand(f"OTR-ACTIVE 1\nsigned={date.today()}T12:00:00Z\n{serial}\n", "active.txt")
        self.assertIn("not a list", self.why(old, licensing.read_active))
        self.keep(old, "active.txt")
        self.assertEqual(licensing.state(), "expired")

    def test_the_vectors_shared_with_the_manager(self) -> None:
        fixture = json.loads(ACTIVE.read_text())
        for vector in fixture["vectors"]:
            said = vector["serial"], vector["site"], vector["module"]
            self.assertEqual(licensing.entry(*said), vector["entry"])
        # the list sign-active.sh made of them, with keys thrown away: the public halves are in the fixture
        there = self.dir / "fixture"
        there.mkdir()
        for name in ("active.txt", "active.txt.sig", "active.txt.mldsa", "licence.asc", "licence.pem"):
            (there / name).write_bytes(fixture["files"][name].encode())
        self.ours = signed.Key("the licences", there / "licence.asc", there / "licence.pem")
        listed = licensing.read_active(there / "active.txt")
        self.assertLessEqual({vector["entry"] for vector in fixture["vectors"]}, listed.entries)
        self.assertGreaterEqual(len(listed.entries), 150 + len(fixture["vectors"]))  # among made-up lines

    def test_the_script_writes_the_lines_of_the_vectors(self) -> None:
        vectors = json.loads(ACTIVE.read_text())["vectors"]
        rows: dict[tuple[str, str], list[str]] = {}
        for vector in vectors:
            rows.setdefault((vector["serial"], vector["site"]), []).append(vector["module"])
        home = self.home()
        register = home / "registro.tsv"
        register.write_text(
            "".join(f"{serial}\t2027-01-01\t{site}\t{' '.join(m)}\t-\t-\t-\n" for (serial, site), m in rows.items())
        )
        run(PUBLISH / "sign-active.sh", LICENSE_HOME=str(home))
        listed = (home / "active/active.txt").read_text().splitlines()[2:]
        self.assertEqual(listed, sorted([*self.decoys(home), *(vector["entry"] for vector in vectors)]))
        # a register that does not say the site or the modules signs nothing
        for wrong in ("0" * 32 + "\t2027-01-01\t-\t-\t-\n", "0" * 32 + "\t2027-01-01\t-\tsignin\t-\t-\t-\n"):
            register.write_text(wrong)
            with self.subTest(wrong), self.assertRaises(subprocess.CalledProcessError) as refused:
                run(PUBLISH / "sign-active.sh", LICENSE_HOME=str(home))
            self.assertIn("line 1", refused.exception.stderr)

    def home(self) -> Path:
        """A folder of the licences of its own: the licence key, an empty register, no made-up lines yet."""
        home = self.dir / "home"
        skip = shutil.ignore_patterns("S.*", "registro.tsv", "decoys.txt", "true-lines.txt", "active", "emesse")
        shutil.copytree(self.keys / "ours", home, ignore=skip)
        return home

    def decoys(self, home: Path, kind: str = "") -> set[str]:
        """The made-up lines, all of them or those of one kind."""
        rows = [row.split(" ") for row in (home / "decoys.txt").read_text().splitlines()]
        return {line for line, its in rows if its == kind or not kind}

    def signed_in(self, home: Path) -> list[str]:
        """The lines of a list signed now, in a folder of its own."""
        run(PUBLISH / "sign-active.sh", LICENSE_HOME=str(home))
        return (home / "active/active.txt").read_text().splitlines()[2:]

    def done_in(self, home: Path, name: str, *arguments: str) -> str:
        env = {"LICENSE_HOME": str(home), "OTR_MODULE_KEYS": str(home / "modules")}
        return run(PUBLISH / f"{name}.sh", *arguments, **env)

    def issued_in(self, home: Path, *options: str) -> Path:
        out = self.done_in(home, "add-license", self.request(), *options)
        return Path(next(line.strip() for line in out.splitlines() if line.endswith("license.json")))

    def turned(self, home: Path, before: set[str], most: int = 3) -> set[str]:
        """Some made-up lines gone and some new since BEFORE, none of those that stay."""
        now = self.decoys(home)
        self.assertIn(len(now - before), range(1, most + 1))
        self.assertIn(len(before - now), range(1, most + 1))
        self.assertLessEqual(before - now, before - self.decoys(home, "fixed"))
        return now

    def test_the_made_up_lines_stay_and_turn_with_the_licences(self) -> None:
        home = self.home()
        (home / "registro.tsv").touch()
        first = self.signed_in(home)  # made at the first list: never a list without them
        made, fixed = self.decoys(home), self.decoys(home, "fixed")
        self.assertEqual((len(made), len(fixed), len(self.decoys(home, "turn"))), (200, 100, 100))
        self.assertEqual(first, sorted(made))
        for name in ("decoys.txt", "true-lines.txt"):
            self.assertEqual((home / name).stat().st_mode & 0o777, 0o600, name)
        self.assertEqual(self.signed_in(home), first)  # nothing changed: the same lines
        licence = self.issued_in(home)
        made = self.turned(home, made)  # at the licence issued
        listed = self.signed_in(home)
        made = self.turned(home, made)  # and the true lines are others than in the last list
        self.assertEqual(listed, sorted([*made, self.line(licence)]))  # sorted together, none taken for another
        self.assertNotIn(self.line(licence), made)
        self.assertEqual(self.signed_in(home), listed)
        self.keep(licence)
        self.keep(home / "active/active.txt", "active.txt")
        self.assertEqual(licensing.state(), "yes")
        self.done_in(home, "revoke-license", json.loads(licence.read_text())["serial"])
        made = self.turned(home, made)
        listed = self.signed_in(home)
        made = self.turned(home, made)
        self.assertEqual(listed, sorted(made))
        self.assertEqual(self.decoys(home, "fixed"), fixed)

    def test_a_licence_that_ends_turns_the_made_up_lines(self) -> None:
        home = self.home()
        (home / "registro.tsv").touch()
        licence = self.issued_in(home, "--until", str(date.today()))
        self.assertIn(self.line(licence), self.signed_in(home))
        made, fixed = self.decoys(home), self.decoys(home, "fixed")
        register = home / "registro.tsv"  # its last day is now yesterday: nothing is issued nor revoked
        register.write_text(register.read_text().replace(f"\t{date.today()}\t-", f"\t{date.today() - timedelta(1)}\t-"))
        listed = self.signed_in(home)
        self.assertNotIn(self.line(licence), listed)
        made = self.turned(home, made)
        self.assertEqual((listed, self.decoys(home, "fixed")), (sorted(made), fixed))
        self.assertEqual(self.signed_in(home), listed)  # once

    def test_some_made_up_lines_never_go(self) -> None:
        home = self.home()
        (home / "registro.tsv").touch()
        self.signed_in(home)
        fixed, turning = self.decoys(home, "fixed"), self.decoys(home, "turn")
        for _ in range(20):
            self.issued_in(home)
        self.assertLessEqual(fixed, set(self.signed_in(home)))
        self.assertEqual(self.decoys(home, "fixed"), fixed)
        self.assertNotEqual(self.decoys(home, "turn"), turning)

    def test_a_file_of_before_the_two_kinds_is_converted_and_never_under_150(self) -> None:
        home = self.home()
        (home / "registro.tsv").touch()
        old = [hashlib.sha256(str(n).encode()).hexdigest() for n in range(200)]
        file = home / "decoys.txt"
        file.write_text("".join(f"{line}\n" for line in sorted(old)))
        self.assertEqual(self.signed_in(home), sorted(old))  # the same lines, only marked
        fixed = self.decoys(home, "fixed")
        self.assertEqual((len(fixed), len(self.decoys(home, "turn"))), (100, 100))
        self.assertNotEqual(fixed, set(sorted(old)[:100]))  # drawn by lot, not the lowest
        self.signed_in(home)
        self.assertEqual(self.decoys(home, "fixed"), fixed)  # once
        rows = sorted(file.read_text().splitlines(), key=lambda row: row.endswith("turn"))
        file.write_text("".join(f"{row}\n" for row in rows[:150]))
        for _ in range(8):
            self.issued_in(home)
            self.assertGreaterEqual(len(self.decoys(home)), 150)
        self.assertEqual(self.decoys(home, "fixed"), fixed)
        for wrong in ("all\n", f"{old[0]} fixed\n{old[1]}\n"):
            file.write_text(wrong)
            with self.subTest(wrong), self.assertRaises(subprocess.CalledProcessError):
                self.signed_in(home)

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
        forever, yearly = self.issue(), self.issue("--fino", str(date.today()))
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
        line = {n: licensing.entry(s, self.site, "signin") for n, s in serial.items()}
        self.assertEqual({line[n] in listed for n in (0, 1)}, {True})
        self.assertEqual({line[n] in listed for n in (2, 3)}, {False})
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
        self.assertEqual(licensing.read(licence), licensing.Licence("0" * 32, self.site, []))
        self.keep(licence)
        self.assertEqual(licensing.state(), "no")  # not of the sign-in
        for wrong in ({"serial": "1"}, {"serial": 5}, {"v": 2}, {"modules": "signin"}):
            with self.subTest(wrong):
                self.why(self.signed_by_hand(json.dumps(said | wrong)))
        for text in (
            "\n",
            "OTR-ACTIVE 2\n",
            "OTR-ACTIVE 1\nsigned=2027-01-01T00:00:00Z\n",
            "OTR-ACTIVE 3\nsigned=2027-01-01T00:00:00Z\n",
            "OTR-ACTIVE 2\nsigned=soon\n",
            "OTR-ACTIVE 2\nsigned=2027-01-01T00:00:00Z\nall\n",
            "OTR-ACTIVE 2\nsigned=2027-01-01T00:00:00Z\n" + "0" * 32 + "\n",
        ):
            with self.subTest(text):
                listed = self.signed_by_hand(text, "active.txt")
                self.assertIn("not a list", self.why(listed, licensing.read_active))

    def test_the_scripts_refuse_what_is_wrong(self) -> None:
        yesterday = str(date.today() - timedelta(1))
        asked = self.request()
        wrong: list[tuple[str, ...]] = [("add-license",), ("add-license", self.site), ("add-license", asked, asked)]
        wrong += [("add-license", asked, "--modules", "other"), ("revoke-license", "0" * 32), ("revoke-license", "x")]
        wrong += [("add-license", asked, "--until", end) for end in (yesterday, "2999-02-30", "")]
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
