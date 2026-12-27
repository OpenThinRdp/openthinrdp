"""What a device does when it looks for an update: a whole check, from a management folder or a stand-in for GitHub."""

import os
import time

from otr import files, paths
from otr.updates import work
from world import PACKAGE, World, package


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
