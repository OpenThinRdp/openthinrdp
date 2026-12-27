"""An install of an update, and the step through an older release: the install.sh of a package made for the test."""

import io
import os
import unittest
from collections.abc import Callable
from pathlib import Path
from unittest import mock

from otr import files
from otr.updates import bridge, source, work
from recorder import noted
from update_bridge_room import RESUME, release
from world import World


class Step(World):
    """The device goes through version 7 first: its release, its own install.sh."""

    def setUp(self) -> None:
        super().setUp()
        self.programs = self.folder / "programs"
        (self.programs / "lib").mkdir(parents=True)
        (self.programs / "lib/resume.sh").write_text(RESUME.replace("$FAKE", str(self.folder)))
        self.script(f"echo $OTR_BRIDGE_DEPTH $HOME >{self.folder}/ran")
        for owner, name, value in (
            (bridge, "PROGRAMS", self.programs),
            (bridge, "ROOTFS", self.folder / "rootfs"),
            (bridge, "DIR", self.work / "bridge"),
            (bridge, "Release", self.release),
            (bridge.signed, "project", self.project),
        ):
            self.patch(owner, name, value)

    def project(self, programs: Path | None = None) -> object:
        return bridge.signed.Key(
            "the package" if programs else "the project",
            Path("/nothing"),
            Path("/package.pem" if programs else "/ours.pem"),
        )

    def script(self, text: str, **more: str) -> None:
        data = release(text + "\n")
        self.release_of("7", "v7", data=data, **more)

    def step(self) -> int:
        return bridge.main("7")

    def failed(self, said: str, *, kept: bool = False) -> None:
        with mock.patch("sys.stdout", new_callable=io.StringIO) as printed:
            self.assertEqual(self.step(), 1)
        self.assertIn(said, printed.getvalue())
        self.assertEqual(bridge.DIR.exists(), kept)
        self.assertFalse((self.folder / "update-version").exists())

    def resumed(self) -> list[str]:
        return (files.read(self.folder / "resume") or "").splitlines()

    def test_made_it_leaves_nothing_behind_but_the_version(self) -> None:
        work.GITHUB_ANSWERED.write_text("latest stable\n")
        self.assertEqual(self.step(), 0)
        self.assertEqual((self.folder / "ran").read_text().split(), ["1", str(self.folder)])
        self.assertEqual(files.value(self.folder / "update-version"), "7")
        self.assertFalse(bridge.DIR.exists() or work.GITHUB_ANSWERED.exists())
        self.assertEqual(self.resumed(), [f"arm {self.work}/bridge/pkg {self.folder}/rootfs", "disarm"])
        self.assertIn("software update 7 (the step before a newer release) installed", self.events())
        self.assertEqual(self.asked_hub[0], "o/r v7 LATEST.txt")
        self.assertEqual(self.verified, [("github", ["the project", "the package"])])

    def test_the_post_quantum_key_of_the_package_only_when_the_device_has_none(self) -> None:
        with mock.patch.object(bridge.signed, "mldsa_key", lambda data: b""):
            self.assertEqual(bridge._keys()[0].mldsa, Path("/package.pem"))
        with mock.patch.object(bridge.signed, "mldsa_key", lambda data: b"key"):
            self.assertEqual(bridge._keys()[0].mldsa, Path("/ours.pem"))

    def test_without_a_setting_the_releases_of_the_project(self) -> None:
        del self.values["UPDATE_GITHUB"]
        release: Callable[[str, str], source.Folder] = lambda repository, tag: noted(
            self.asked_hub, repository, source.Folder(self.hub / tag)
        )
        with mock.patch.object(bridge, "Release", release):
            self.step()
        self.assertEqual(self.asked_hub, ["OpenThinRdp/openthinrdp"])

    def test_what_does_not_come_leaves_the_device_as_it_was(self) -> None:
        index = self.hub / "v7/LATEST.txt"
        package = self.hub / "v7/openthinrdp-9.tar.gz"
        good = index.read_text()
        for case, change, said in (
            ("no release", index.unlink, "no release 7 on GitHub"),
            ("another version", lambda: index.write_text(good.replace("=7", "=8")), "LATEST.txt of 7 is not valid"),
            ("no index", lambda: index.write_text("x\n"), "LATEST.txt of 7 is not valid"),
            ("signature", lambda: Path(f"{index}.sig").write_text("bad"), "LATEST.txt of 7: not signed"),
            ("cut package", lambda: package.write_bytes(b"cut"), "openthinrdp-9.tar.gz did not come whole"),
            ("no package", package.unlink, "openthinrdp-9.tar.gz did not come whole"),
            ("no room", lambda: setattr(self, "short", "disk full"), "disk full"),
            ("silent", lambda: setattr(self, "hub_silent", True), "GitHub does not answer"),
        ):
            with self.subTest(case):
                self.short, self.hub_silent = "", False
                self.script("true")
                change()
                self.failed(said)
        self.assertEqual(self.resumed(), [])
        self.assertIn("software update 7 (the step before a newer release) FAILED: disk full", self.events())

    def test_the_room_asked_is_that_of_a_package_not_known_yet(self) -> None:
        self.step()
        self.assertEqual(self.sizes, [work.GUESS * 3])

    def test_a_package_that_cannot_be_unpacked_or_prepared(self) -> None:
        self.release_of("7", "v7", data=b"no archive")
        self.failed("openthinrdp-9.tar.gz cannot be unpacked")
        self.script("true")
        (self.folder / "arm-fails").touch()
        self.failed("the install cannot be prepared (disk full?)")
        self.assertFalse((self.folder / "ran").exists())

    def test_an_install_that_did_not_end_keeps_its_package(self) -> None:
        self.script("exit 4")
        self.failed("its install.sh failed (code 4)", kept=True)
        self.assertEqual(len(self.resumed()), 1)  # armed still: the next start runs it
        self.script("sleep 30")
        with mock.patch.multiple(bridge, WHOLE=2, LEAST=0):
            self.failed("timed out", kept=True)

    def test_a_try_that_fails_early_keeps_the_package_of_the_one_still_armed(self) -> None:
        self.script("exit 4")
        self.failed("its install.sh failed (code 4)", kept=True)
        (self.work / "unfinished").write_text(f"{bridge.DIR}/pkg\n")  # as lib/resume.sh armed it
        self.hub_silent = True
        self.failed("GitHub does not answer", kept=True)
        self.assertTrue((bridge.DIR / "pkg/install.sh").is_file())

    def test_without_time_left_to_install_the_package_waits_for_the_next_try(self) -> None:
        with mock.patch.object(bridge, "LEAST", bridge.WHOLE + 1):
            self.failed("the download took too long", kept=True)
        self.assertFalse((self.folder / "ran").exists())
        self.assertEqual(self.resumed(), [])
        (self.hub / "v7/openthinrdp-9.tar.gz").unlink()  # not downloaded again
        self.assertEqual(self.step(), 0)

    def test_one_step_only(self) -> None:
        with mock.patch.dict(os.environ, OTR_BRIDGE_DEPTH="1"), mock.patch("sys.stdout", new_callable=io.StringIO):
            self.assertEqual(self.step(), 1)
        self.assertEqual(self.asked_hub, [])


if __name__ == "__main__":
    unittest.main()
