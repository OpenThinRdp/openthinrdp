"""What a device does when it looks for an update: a whole check, from a management folder or a stand-in for GitHub."""

import os
import time
from collections.abc import Callable

from otr import files, paths
from otr.updates import work
from world import World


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
        self.assertEqual(self.shared(), "UPDATE_TO=7: this version is not in the management folder (updates\\versions)")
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
        changes: tuple[tuple[str, Callable[[], object]], ...] = (
            ("asked by the person", paths.UPDATE_ASKED.touch),
            ("asked by a job", work.NOW.touch),
            ("the channel changed", lambda: self.values.update(UPDATE_CHANNEL="beta")),
            ("another version asked", lambda: self.values.update(UPDATE_TO="8")),
            ("three hours later", lambda: os.utime(work.GITHUB_ANSWERED, (time.time() - 3 * 3600 - 60,) * 2)),
        )
        for case, change in changes:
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

    def _publishes(self, release: str, beta: str) -> None:
        """What GitHub has on the two channels; empty: nothing."""
        for tag, version in (("latest", release), ("beta", beta)):
            index = self.hub / tag / "LATEST.txt"
            index.unlink(missing_ok=True)
            if version:
                self.release_of(version, tag)

    def test_the_beta_when_it_is_newer_than_the_release(self) -> None:
        self.values["UPDATE_CHANNEL"] = "beta"
        for release, beta, said in (
            ("9", "10", "found 10 (github, beta): install started"),
            ("9", "8.5", "found 9 (github): install started"),
            ("", "10", "found 10 (github, beta): install started"),
            ("9", "", "found 9 (github): install started"),
        ):
            with self.subTest(release=release, beta=beta):
                self._publishes(release, beta)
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
