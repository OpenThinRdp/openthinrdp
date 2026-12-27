"""The browsers: their rules from the settings, the one chosen installed from its maker, the others gone."""

import http.client
import itertools
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import debs
import fakes
from otr import apt, browser, device, paths, repository
from otr.browser import install, policy
from otr.repository import Repository
from otr.settings import schema

FIXTURES = Path(__file__).parents[1] / "fixtures"
KEY1, KEY2 = "5C2CB92015758D6A9AA5FFC2623D2D4B367E743C", "A33E76C42F50770EBA266522C339CCB29394D399"


class Rules(unittest.TestCase):
    def test_only_the_sites_allowed(self) -> None:
        for home, others, chromium, firefox in (
            (
                "https://portal.example.test/home",
                "https://docs.example.test/",
                ["https://portal.example.test", "https://docs.example.test/", "chrome://print"],
                ["https://portal.example.test/*", "https://docs.example.test/*"],
            ),
            # once: no path and a port, which Firefox does not take as a pattern: the site allowed was blocked
            (
                "http://intranet:8080/",
                "https://login.example.test https://a.test:444/b",
                ["http://intranet:8080", "https://login.example.test", "https://a.test:444/b", "chrome://print"],
                ["http://intranet/*", "https://login.example.test/*", "https://a.test/b*"],
            ),
        ):
            with self.subTest(home):
                settings = fakes.layers(WEB_BUTTON="app", WEB_URL=home, WEB_ALLOW=others)
                rules = policy.chromium(settings)
                self.assertEqual((rules["URLBlocklist"], rules["URLAllowlist"]), (["*"], chromium))
                self.assertEqual(rules["HomepageLocation"], home)
                sites = policy.firefox(settings)["WebsiteFilter"]
                self.assertEqual(sites, {"Block": ["<all_urls>"], "Exceptions": firefox})

    def test_free_but_for_the_device(self) -> None:
        for settings in (
            fakes.layers(WEB_BUTTON="browser", WEB_URL="https://a.test"),
            fakes.layers(WEB_BUTTON="app"),
            fakes.layers(),
        ):
            rules = policy.chromium(settings)
            for inside in ("file://*", "view-source:*", "chrome://*", "edge://*", "brave://*"):
                self.assertIn(inside, rules["URLBlocklist"])
            self.assertIn("chrome://print", rules["URLAllowlist"])
            self.assertIs(rules["AllowFileSelectionDialogs"], False)
            of_firefox = policy.firefox(settings)
            self.assertEqual(of_firefox["WebsiteFilter"], {"Block": ["file:///*"]})
            self.assertTrue(of_firefox["BlockAboutConfig"] and of_firefox["BlockAboutProfiles"])

    def test_firefox_has_the_rules_the_others_always_have(self) -> None:
        chromium, firefox = policy.chromium(fakes.layers()), policy.firefox(fakes.layers())
        for theirs, ours, value in (
            ("AllowFileSelectionDialogs", "AllowFileSelectionDialogs", False),
            ("DownloadRestrictions", "DownloadDirectory", "/tmp/downloads"),
            ("DownloadRestrictions", "PromptForDownloadLocation", False),
            ("AutoplayAllowed", "Permissions", {"Autoplay": {"Default": "block-audio-video", "Locked": True}}),
            ("TranslateEnabled", "TranslateEnabled", False),
            ("PromotionalTabsEnabled", "UserMessaging", policy.FIREFOX_ALWAYS["UserMessaging"]),
            ("URLBlocklist", "BlockAboutSupport", True),
            ("ExtensionInstallBlocklist", "BlockAboutAddons", True),
        ):
            with self.subTest(ours):
                self.assertIn(theirs, chromium)
                self.assertEqual(firefox.get(ours), value)

    def test_written_for_every_browser_with_the_authorities(self) -> None:
        with tempfile.TemporaryDirectory() as name:
            folder = Path(name)
            (folder / "ca").mkdir()
            (folder / "ca/org.crt").write_text("x")
            with (
                mock.patch.object(policy, "CHROMIUM_FOLDERS", (folder / "chromium", folder / "edge")),
                mock.patch.object(policy, "FIREFOX", folder / "firefox/policies.json"),
                mock.patch.object(policy.paths, "ETC", folder),
            ):
                policy.write(fakes.layers())
            self.assertTrue(json.loads((folder / "edge/openthinrdp.json").read_text())["SyncDisabled"])
            said = json.loads((folder / "firefox/policies.json").read_text())["policies"]
            self.assertEqual(said["Certificates"], {"Install": [str(folder / "ca/org.crt")]})


class Choice(unittest.TestCase):
    def test_only_with_a_page(self) -> None:
        for settings, name in (
            ({}, None),
            ({"WEB_BUTTON": "none"}, None),
            ({"WEB_BUTTON": "app"}, "chromium"),
            ({"KIOSK_URL": "https://a.test"}, None),  # a page no button shows
            ({"WEB_BUTTON": "kiosk", "KIOSK_URL": "https://a.test", "BROWSER": "edge"}, "edge"),
            ({"WEB_BUTTON": "browser", "BROWSER": "nonsense"}, "chromium"),
        ):
            with self.subTest(settings):
                found = browser.wanted(fakes.layers(**settings))
                self.assertEqual(found and found.name, name)

    def test_the_program_takes_policy_or_nothing(self) -> None:
        said = subprocess.run([sys.executable, "-B", "-m", "otr.browser", "polcy"], capture_output=True, check=False)
        self.assertEqual(said.returncode, 2)
        self.assertIn(b"usage", said.stderr)

    def test_the_names_of_the_settings_and_of_the_processor(self) -> None:
        choices = schema.parse(paths.SCHEMA.read_text(encoding="utf-8")).settings["BROWSER"].args
        self.assertEqual([word.partition("=")[0] for word in choices], list(browser.TABLE))
        with mock.patch.object(device, "architecture", return_value="arm64"):
            self.assertEqual(list(browser.available()), ["chromium", "firefox", "brave"])


class Installs(debs.Mirror):
    """Two makers and Debian's Chromium, with names nobody has."""

    def setUp(self) -> None:
        super().setUp()
        self.said: list[str] = []
        self.maker = Repository(
            source="https://maker.example.test/ stable main",
            key=(FIXTURES / "pgp-test-key1.txt").as_uri(),
            pins=(KEY1,),
            keyring="otr-one.asc",
            list="maker-one",
            origin="53test",
        )
        self.chromium = browser.Browser("chromium", "Chromium", "otrtest-chromium", "otrtest-chromium*")
        self.one = browser.Browser("one", "One", "otrtest-one", "otrtest-one*", repository=self.maker)
        self.table = {"chromium": self.chromium, "one": self.one}
        (self.folder / "apt.conf.d").mkdir()
        for target, name, value in (
            (apt, "UPDATED", self.folder / "updated"),
            (repository, "APT", self.folder),
            (repository, "KEYRINGS", self.folder),
            (install, "STATE", self.folder / "state"),
            (install, "LOCK", self.folder / "lock"),
            (install, "LOCK_WAIT", 0),
            (install, "TABLE", self.table),
            (install, "CHROMIUM", self.chromium),
            (install, "available", lambda: self.table),
            (install.need, "LOCK", self.folder / "need.lock"),
            (install.events, "event", self.said.append),
            (install.need.paths, "LOG", self.folder),
            (install.policy, "write", lambda _: None),
        ):
            self.replace(mock.patch.object(target, name, value))
        self.replace(mock.patch.dict(install.need.PARTS, chromium=("otrtest-chromium",)))
        self.deb("otrtest-chromium", Depends="otrtest-chromium-common")
        self.deb("otrtest-chromium-common")
        self.deb("otrtest-one")
        apt.refresh(now=True)

    def run_for(self, wanted: browser.Browser | None) -> int:
        self.said.clear()
        with mock.patch.object(install, "wanted", return_value=wanted):
            return install.main()

    def settled(self, wanted: browser.Browser | None) -> bool:
        with mock.patch.object(install, "wanted", return_value=wanted):
            return install.settled(fakes.layers())

    def test_one_browser_at_a_time(self) -> None:
        self.assertTrue(self.settled(None))
        self.assertFalse(self.settled(self.chromium))
        self.assertEqual(self.run_for(self.chromium), 0)
        self.assertTrue(self.settled(self.chromium))
        self.assertEqual(self.run_for(self.one), 0)
        self.assertEqual(apt.installed("otrtest-*"), {"otrtest-one": "1"})
        sources = self.folder / "sources.list.d/maker-one.list"
        self.assertRegex(
            sources.read_text(), r"^deb \[arch=\w+ signed-by=.*/otr-one.asc\] https://maker\.example\.test/"
        )
        self.assertIn('"site=maker.example.test";', (self.folder / "apt.conf.d/53test").read_text())
        self.assertEqual((self.folder / "otr-one.asc").read_bytes(), (FIXTURES / "pgp-test-key1.txt").read_bytes())
        self.assertEqual(self.said[-1], "browser: Chromium removed (One chosen)")
        self.assertEqual(self.run_for(None), 0)
        self.assertEqual(apt.installed("otrtest-*"), {})
        for left in ("sources.list.d/maker-one.list", "otr-one.asc", "apt.conf.d/53test"):
            self.assertFalse((self.folder / left).exists(), left)
        self.assertTrue(self.settled(None))

    def test_a_repository_not_put_in_place_is_a_refusal(self) -> None:
        with (
            mock.patch.object(apt, "refresh", return_value=False),
            self.assertRaisesRegex(apt.Refused, "package lists could not be fetched"),
        ):
            self.maker.add()
        (self.folder / "sources.list.d/maker-one.list").unlink()
        (self.folder / "sources.list.d/maker-one.list").mkdir()  # nothing can be written there
        with (
            mock.patch.object(apt, "refresh", return_value=True),
            self.assertRaisesRegex(apt.Refused, "could not be put in place"),
        ):
            self.maker.add()

    def test_a_browser_apt_cannot_remove_keeps_its_repository(self) -> None:
        """A browser still there without its repository would never be updated."""
        self.run_for(self.one)
        with mock.patch.object(apt, "remove", side_effect=apt.Refused("the removal failed")):
            self.assertEqual(self.run_for(self.chromium), 1)
        self.assertTrue((self.folder / "sources.list.d/maker-one.list").exists())
        self.assertEqual(self.said[-1].count("the removal failed"), 1)
        self.assertNotIn("browser: One removed", self.said)
        self.assertFalse(self.settled(self.chromium))  # the next start tries again
        self.assertEqual(self.run_for(self.chromium), 0)
        self.assertEqual(sorted(apt.installed("otrtest-*")), ["otrtest-chromium", "otrtest-chromium-common"])

    def test_not_for_this_processor_and_already_running(self) -> None:
        with mock.patch.object(install, "available", dict):
            self.assertEqual(self.run_for(self.one), 1)
            self.assertTrue(self.settled(self.one))  # said once, not at every start
        self.assertRegex(self.said[-1], "^browser: one not available on ")
        with install.files.locked(install.LOCK, 0):
            self.assertEqual(self.run_for(self.one), 1)
        self.assertIn("gave up", self.said[-1])


class Keys(unittest.TestCase):
    def test_only_the_keys_known_and_no_other(self) -> None:
        both = b"".join((FIXTURES / f"pgp-test-key{n}.txt").read_bytes() for n in (1, 2))
        armored, binary = ((FIXTURES / f"pgp-test-key1.{form}").read_bytes() for form in ("txt", "bin"))
        for key, pins, taken in (
            (armored, (KEY1,), True),
            (binary, (KEY1,), True),
            (armored, (KEY2,), False),
            (armored, (), False),
            (both, (KEY1,), False),  # apt would trust the other key of the file too
            (both, (KEY1, KEY2), True),
            (b"<html>", (KEY1,), False),
        ):
            with self.subTest(pins=len(pins), taken=taken), mock.patch("urllib.request.urlopen") as answer:
                answer.return_value.__enter__.return_value.read.return_value = key
                maker = Repository("https://a.test x", "https://a.test/key", pins, "k", "l", "o")
                if taken:
                    self.assertEqual(maker._fetched(), key)
                else:
                    self.assertRaisesRegex(apt.Refused, "fingerprint", maker._fetched)

    def test_an_answer_cut_short_is_a_refusal(self) -> None:
        maker = Repository("https://a.test x", "https://a.test/key", ("A",), "k", "l", "o")
        for error in (http.client.IncompleteRead(b""), http.client.BadStatusLine("x")):
            with (
                self.subTest(error=error),
                mock.patch("urllib.request.urlopen", side_effect=error),
                self.assertRaises(apt.Refused),
            ):
                maker.add()

    def test_the_table_has_a_key_for_every_maker(self) -> None:
        makers = [b.repository for b in browser.TABLE.values() if b.repository]
        self.assertTrue(all(maker.pins and maker.key.startswith("https://") for maker in makers))
        names = list(itertools.chain.from_iterable((maker.keyring, maker.list) for maker in makers))
        self.assertEqual(len(names), len(set(names)))


if __name__ == "__main__":
    unittest.main()
