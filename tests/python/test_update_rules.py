"""What a device does when it looks for an update: a whole check, from a management folder or a stand-in for GitHub."""

import os
import time

from otr import files, paths
from otr.updates import check, work
from world import PACKAGE, World, package

class Versions(World):
    def test_a_newer_release_is_installed_and_the_next_check_does_not_wait_for_github(self) -> None:
        self.release_of("9")
        (self.work / "github-checked").write_text("latest stable\n")
        os.utime(self.work / "github-checked", (0, 0))
        work.NOW.touch()
        self.assertEqual(self.check(), "found 9 (github): install started")
        self.assertEqual(self.installed(), [("install", "9")])
        self.assertEqual(self.verified, [("github", ["the project"])])
        self.assertFalse(work.GITHUB_ANSWERED.exists())
        self.assertFalse(work.NOW.exists())
        self.assertEqual(self.retried, 1)
        self.assertEqual(self.events(), "")

    def test_never_an_older_version_and_the_same_one_is_up_to_date(self) -> None:
        older = "up to date: 8 (github has 7, older: ignored)"
        for published, said in (("8", "up to date: 8 (github, "), ("7", older)):
            with self.subTest(published):
                self.release_of(published)
                work.GITHUB_ANSWERED.unlink(missing_ok=True)
                self.assertIn(said, self.check())
        self.assertEqual(self.installed(), [])

    def test_missing_packages_are_said_with_up_to_date(self) -> None:
        work.MISSING.write_text("tpm\n")
        self.release_of("8")
        self.assertIn("DEGRADED: missing packages tpm", self.check())

    def test_update_to_goes_back(self) -> None:
        self.values["UPDATE_TO"] = "7"
        self.release_of("7", "v7")
        self.assertEqual(self.check(), "found 7 (github, UPDATE_TO=7): going back from 8, install started")
        self.assertEqual(self.installed(), [("install", "7", "downgrade")])
        self.assertIn("software update: going back from 8 to 7 (UPDATE_TO)", self.events())

    def test_an_update_to_that_cannot_be_is_ignored_and_nothing_asked(self) -> None:
        for wanted, said in (
            ("7 8", "IGNORED: UPDATE_TO=7 8 is not a version"),
            ("0.1.0", "IGNORED: UPDATE_TO=0.1.0, going back is possible to 0.2.0 or later"),
        ):
            with self.subTest(wanted):
                self.values["UPDATE_TO"] = wanted
                self.assertEqual(self.check(), said)
        self.assertEqual(self.asked_hub, [])

    def test_an_index_of_another_version_than_update_to_is_ignored(self) -> None:
        self.values["UPDATE_TO"] = "7"
        self.release_of("9", "v7")
        self.assertEqual(self.check(), "IGNORED: UPDATE_TO=7 but the index found is for 9 (github)")
        self.assertEqual(self.installed(), [])


class Signature(World):
    def test_an_index_that_does_not_verify_installs_nothing_and_is_an_event_once(self) -> None:
        for sign, said, event in (
            ("bad", "IGNORED: invalid signature on LATEST.txt (share)", "update from share with an INVALID signature"),
            ("refused", "IGNORED: LATEST.txt (share): too weak", "update from share refused: too weak"),
        ):
            with self.subTest(sign):
                self.in_folder("9", signed=sign)
                self.assertEqual((self.shared(), self.shared()), (said, said))
                self.assertEqual(self.events().count(event), 1)
        self.assertEqual(self.installed(), [])

    def test_a_signed_file_that_is_no_index_is_ignored(self) -> None:
        self.in_folder("9")
        (self.share / "updates/LATEST.txt").write_text("version=9\n")
        self.assertEqual(self.shared(), "IGNORED: LATEST.txt not valid")
        self.assertEqual(self.installed(), [])

    def test_whose_signature_is_taken(self) -> None:
        self.in_folder("8")
        self.release_of("8")
        for folder, key, site, owners in (
            (self.share, "", False, ["the project", "the site"]),
            (self.share, "site", True, ["the site"]),
            (self.share, "site", False, ["the project", "the site"]),
            (self.share, "", True, ["the project", "the site"]),
            (None, "site", True, ["the project"]),
        ):
            with self.subTest(folder=folder, key=key, site=site):
                self.values["UPDATE_KEY"], self.keys["site"].there = key, site
                work.GITHUB_ANSWERED.unlink(missing_ok=True)
                self.check(folder)
                self.assertEqual(self.verified[-1][1], owners)

    def test_without_a_key_there_are_no_updates(self) -> None:
        self.keys["project"].there = False
        self.in_folder("9")
        self.assertEqual(self.shared(), "updates disabled: no signing key")
        self.assertEqual(self.check(), "updates disabled: no signing key")
        self.assertEqual((self.installed(), self.asked_hub), ([], []))


class FromTheFolder(World):
    def test_what_the_site_published(self) -> None:
        self.assertEqual(self.shared(), "no update published in the management folder")
        self.in_folder("9")
        self.assertEqual(self.shared(), "found 9 (share): install started")
        self.assertEqual(self.asked_hub, [])

    def test_a_version_of_its_own_is_taken_from_versions(self) -> None:
        self.values["UPDATE_TO"] = "7"
        self.assertEqual(
            self.shared(), "UPDATE_TO=7: this version is not in the management folder (updates\\versions)"
        )
        self.in_folder("7", "versions/7.txt")
        self.assertEqual(self.shared(), "found 7 (share, UPDATE_TO=7): going back from 8, install started")

    def test_a_folder_or_a_github_that_does_not_answer(self) -> None:
        (self.share / "updates/LATEST.txt").mkdir(parents=True)  # not a file that can be read
        self.assertRegex(self.shared(), r"^no update found \(share\), \d\d/")
        self.hub_silent = True
        self.assertRegex(self.check(), r"^no update found \(github o/r, not reachable\), \d\d/")


class Github(World):
    def test_once_it_answered_it_is_not_asked_again_for_three_hours(self) -> None:
        self.release_of("8")
        self.release_of("8", "v8")
        self.check()
        asked = len(self.asked_hub)
        work.say("as before")
        self.assertEqual(self.check(), "as before")
        self.assertEqual(len(self.asked_hub), asked)
        for case, change in (
            ("asked by the person", paths.UPDATE_ASKED.touch),
            ("asked by a job", work.NOW.touch),
            ("the channel changed", lambda: self.values.update(UPDATE_CHANNEL="beta")),
            ("another version asked", lambda: self.values.update(UPDATE_TO="8")),
            ("three hours later", lambda: os.utime(work.GITHUB_ANSWERED, (time.time() - 3 * 3600 - 60,) * 2)),
        ):
            with self.subTest(case):
                change()
                asked = len(self.asked_hub)
                self.check()
                self.assertGreater(len(self.asked_hub), asked)
                work.NOW.unlink(missing_ok=True)

    def test_only_an_answer_makes_the_next_check_wait(self) -> None:
        self.release_of("8")
        self.check()
        os.utime(work.GITHUB_ANSWERED, (0, 0))
        self.hub_silent = True
        self.check()
        self.assertFalse(work.GITHUB_ANSWERED.exists())

    def test_no_release_at_all_is_an_answer(self) -> None:
        self.assertRegex(self.check(), r"^no update found \(github o/r\), \d\d/")
        self.assertEqual(files.value(work.GITHUB_ANSWERED), "latest stable")

    def test_the_beta_when_it_is_newer_than_the_release(self) -> None:
        self.values["UPDATE_CHANNEL"] = "beta"
        for release, beta, said in (
            ("9", "10", "found 10 (github, beta): install started"),
            ("9", "8.5", "found 9 (github): install started"),
            ("", "10", "found 10 (github, beta): install started"),
            ("9", "", "found 9 (github): install started"),
        ):
            with self.subTest(release=release, beta=beta):
                for tag, version in (("latest", release), ("beta", beta)):
                    index = self.hub / tag / "LATEST.txt"
                    index.unlink(missing_ok=True)
                    if version:
                        self.release_of(version, tag)
                work.GITHUB_ANSWERED.unlink(missing_ok=True)
                work.Attempts(release or beta).count = 0
                work.Attempts(beta or release).count = 0
                self.assertEqual(self.check(), said)

    def test_the_beta_brings_its_own_signature(self) -> None:
        self.values["UPDATE_CHANNEL"] = "beta"
        self.release_of("9")
        self.release_of("10", "beta", signed="bad")
        self.assertIn("invalid signature", self.check())

    def test_no_signature_of_the_release_stays_beside_the_beta(self) -> None:
        self.values["UPDATE_CHANNEL"] = "beta"
        self.keys["project"].post_quantum = True
        self.release_of("9")
        self.release_of("10", "beta")
        (self.hub / "latest/LATEST.txt.mldsa").write_text("of the release")
        self.check()
        self.assertFalse((self.work / "LATEST.txt.mldsa").exists())

    def test_update_to_asks_no_beta(self) -> None:
        self.values.update(UPDATE_CHANNEL="beta", UPDATE_TO="9")
        self.release_of("9", "v9")
        self.check()
        self.assertEqual({asked.split()[1] for asked in self.asked_hub}, {"v9"})


class NewerBand(World):
    """A managed device says that the project has a newer version: updates\\available, put there by the manager."""

    def setUp(self) -> None:
        super().setUp()
        self.in_folder("8")

    def available(self, version: str, **more: str) -> str:
        self.publish(self.share / "updates/available", version, **more)
        self.shared()
        return files.read(paths.NEWER) or ""

    def test_what_is_said(self) -> None:
        self.assertEqual(self.available("9"), "version=9\nsecurity_missing=no\n")
        self.assertIn(("available", ["the project"]), self.verified)
        self.assertEqual(self.available("9", security_since="8.5"), "version=9\nsecurity_missing=yes\n")
        self.assertEqual(self.available("9", security_since="8"), "version=9\nsecurity_missing=no\n")

    def test_ignored_by_the_site_but_never_a_security_fix(self) -> None:
        self.values["UPDATE_IGNORE"] = "9"
        self.assertEqual(self.available("9"), "")
        self.assertEqual(self.available("10"), "version=10\nsecurity_missing=no\n")
        self.assertIn("security_missing=yes", self.available("9", security_since="9"))

    def test_the_band_goes_when_there_is_nothing_to_say(self) -> None:
        self.available("9")
        self.assertEqual(self.available("8"), "")
        self.available("9")
        (self.share / "updates/available/LATEST.txt").unlink()
        self.shared()
        self.assertEqual(files.value(paths.NEWER), "")

    def test_what_does_not_verify_leaves_what_was_said(self) -> None:
        """Copied in part (a new file, the signature of before) is not "no newer version"."""
        said = self.available("9")
        for signed in ("bad", "refused"):
            with self.subTest(signed):
                self.assertEqual(self.available("10", signed=signed), said)

    def test_a_device_without_a_folder_has_no_band(self) -> None:
        paths.NEWER.write_text("version=9\n")
        self.release_of("8")
        self.check()
        self.assertFalse(paths.NEWER.exists())

    def test_a_folder_that_does_not_answer_leaves_what_was_said(self) -> None:
        said = self.available("9")
        (self.share / "updates/available/LATEST.txt").unlink()
        (self.share / "updates/available/LATEST.txt").mkdir()  # not a file that can be read
        self.shared()
        self.assertEqual(files.read(paths.NEWER), said)


class Allowed(World):
    def setUp(self) -> None:
        super().setUp()
        self.managed = True

    def test_a_managed_device_crosses_a_major_only_once_it_is_released(self) -> None:
        self.in_folder("10", major="9")
        for released in ("", "8.9"):
            self.values["UPDATE_MAJOR"] = released
            self.assertEqual(
                self.shared(), "found 10 (share): major update (9), installed once it is released from the manager"
            )
        self.values["UPDATE_MAJOR"] = "9"
        self.assertIn("install started", self.shared())

    def test_no_major_to_cross(self) -> None:
        for case, running, index, more, managed in (
            ("already over it", "9", "10", {"major": "9"}, True),
            ("not reached by it", "8", "9", {"major": "10"}, True),
            ("not managed", "8", "10", {"major": "9"}, False),
        ):
            with self.subTest(case):
                self.running, self.managed = running, managed
                self.in_folder(index, **more)
                work.Attempts(index).count = 0
                self.assertIn("install started", self.shared())

    def test_going_back_over_a_major_waits_for_nothing(self) -> None:
        self.running, self.values["UPDATE_TO"] = "10", "8"
        self.in_folder("8", "versions/8.txt", major="9")
        self.assertIn("install started", self.shared())

    def test_it_installs_in_its_hours_unless_asked_now(self) -> None:
        hour = time.localtime().tm_hour
        start, end = (hour + 2) % 24, (hour + 4) % 24
        self.values["UPDATE_HOURS"] = f"{start}-{end}"
        self.in_folder("9")
        said = f"found 9 (share): installs between {start}:00 and {end}:00 (UPDATE_HOURS)"
        self.assertEqual(self.shared(), said)
        work.NOW.touch()
        os.utime(work.NOW, (time.time() - 3601,) * 2)  # an order an hour old is over
        self.assertEqual(self.shared(), said)
        work.NOW.touch()
        self.assertIn("install started", self.shared())


class ThisDevice(World):
    def test_a_live_system_that_keeps_nothing_is_not_updated_and_says_so_from_github(self) -> None:
        self.kept = False
        self.release_of("9")
        self.assertRegex(self.check(), "^SKIPPED: a live system that keeps nothing")
        self.assertEqual((files.value(paths.LIVE_OLD), self.installed()), ("8 9", []))
        paths.LIVE_OLD.unlink()
        self.in_folder("9")
        self.assertRegex(self.shared(), "^SKIPPED: a live system")
        self.values["UPDATE_TO"] = "7"
        self.release_of("7", "v7")
        self.check()
        self.assertFalse(paths.LIVE_OLD.exists())

    def test_three_failed_attempts_stop_until_the_person_asks(self) -> None:
        self.release_of("9")
        work.Attempts("9").count = 3
        self.assertIn("ERROR 9: 3 failed attempts", self.check())
        self.assertEqual(self.installed(), [])
        paths.UPDATE_ASKED.touch()
        self.assertEqual(self.check(), "found 9 (github): install started")
        self.assertEqual(work.Attempts("9").count, 1)

    def test_a_pause_between_attempts_does_not_wait_for_github_too(self) -> None:
        self.release_of("9")
        work.Attempts("9").count = 1
        work.say("as before")
        self.assertEqual(self.check(), "as before")
        self.assertFalse(work.GITHUB_ANSWERED.exists())


class Package(World):
    def test_a_package_that_is_not_the_one_of_the_index_is_thrown_away(self) -> None:
        for data, said in (
            (b"another", "ERROR 9: package hash differs from LATEST.txt (incomplete copy?)"),
            (None, "ERROR 9: download of openthinrdp-9.tar.gz failed (share)"),
        ):
            with self.subTest(said):
                self.in_folder("9")
                file = self.share / "updates" / PACKAGE
                file.write_bytes(data) if data else file.unlink()
                self.assertEqual(self.shared(), said)
                self.assertEqual(list(self.work.glob("*.part")), [])
                self.assertEqual(self.installed(), [])

    def test_a_download_that_gets_no_answer_is_a_failed_one(self) -> None:
        self.in_folder("9")
        (self.share / "updates" / PACKAGE).unlink()
        (self.share / "updates" / PACKAGE).mkdir()  # not a file that can be read
        self.assertEqual(self.shared(), "ERROR 9: download of openthinrdp-9.tar.gz failed (share)")

    def test_what_is_left_of_other_versions_goes_and_a_cut_install_keeps_its_own(self) -> None:
        for name in ("pkg-5", "pkg-6"):
            (self.work / name).mkdir()
        for name in ("openthinrdp-5.tar.gz", "openthinrdp-9.tar.gz.part"):
            (self.work / name).write_bytes(b"old")
        (self.work / "unfinished").write_text(f"{self.work}/pkg-6\n")
        self.in_folder("9")
        self.shared()
        left = sorted(path.name for path in self.work.iterdir() if path.name.startswith(("pkg-", "openthinrdp-")))
        self.assertEqual(left, [PACKAGE, "pkg-6", "pkg-9"])

    def test_one_already_here_is_not_fetched_again(self) -> None:
        self.in_folder("9")
        (self.work / PACKAGE).write_bytes(package())
        (self.share / "updates" / PACKAGE).unlink()
        self.assertIn("install started", self.shared())

    def test_without_room_it_waits_and_says_it_once(self) -> None:
        self.short = "not enough room"
        self.in_folder("9")
        self.assertEqual((self.shared(), self.shared()), ("SKIPPED 9: not enough room (share)",) * 2)
        self.assertEqual(self.events().count("software update 9 waits: not enough room"), 1)
        self.short = ""
        self.assertIn("install started", self.shared())
        self.assertFalse((self.work / "room-9").exists())

    def test_the_room_for_the_download_and_then_for_the_unpacked(self) -> None:
        self.in_folder("9", data=package())
        self.shared()
        size = len(package()) >> 10
        self.assertEqual(self.sizes, [size * 3, size * 2])

    def test_a_package_that_cannot_be_extracted(self) -> None:
        self.in_folder("9", data=b"no archive")
        self.assertEqual(self.shared(), "ERROR 9: package cannot be extracted")
        self.assertEqual(self.installed(), [])


class Asked(World):
    """Check for updates, pressed on the device: what is answered."""

    def answer(self) -> str:
        paths.UPDATE_ASKED.touch()
        check.check()
        self.assertFalse(paths.UPDATE_ASKED.exists())
        return files.value(paths.UPDATE_ANSWER)

    def test_what_is_answered(self) -> None:
        self.release_of("9")
        self.assertEqual(self.answer(), "started")
        self.release_of("8")
        self.assertIn("up to date: 8", self.answer())

    def test_a_check_that_dies_answers_failed(self) -> None:
        self.patch(check.Updater, "run", lambda _: (_ for _ in ()).throw(OSError("disk")))
        with self.assertRaises(OSError):
            self.answer()
        self.assertEqual(files.value(paths.UPDATE_ANSWER), "failed")

    def test_the_last_status_when_the_check_has_nothing_to_say(self) -> None:
        work.say("as before")
        self.patch(check.Updater, "run", lambda _: (_ for _ in ()).throw(check.Ends))
        self.assertEqual(self.answer(), "as before")

    def test_a_folder_check_does_not_answer_the_person(self) -> None:
        paths.UPDATE_ASKED.touch()
        self.shared()
        self.assertTrue(paths.UPDATE_ASKED.exists())
        self.assertFalse(paths.UPDATE_ANSWER.exists())

    def test_nothing_while_an_update_is_installing_or_another_check_runs(self) -> None:
        self.release_of("9")
        self.updating = 40
        self.assertEqual(self.check(), "")
        self.updating = None
        with files.locked(self.work / "check.lock", 0):
            self.assertEqual(self.check(), "")
        self.assertEqual((self.asked_hub, self.installed()), ([], []))


class NotKnown(World):
    def test_what_is_missing_is_tried_again_also_with_nothing_published(self) -> None:
        self.assertEqual(self.shared(), "no update published in the management folder")
        self.assertEqual(self.retried, 1)
