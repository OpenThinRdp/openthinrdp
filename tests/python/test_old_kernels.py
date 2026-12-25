"""What the kernels Debian removed leave behind, gone; the kernel in use and the installed ones untouched. Real
packages, removed by the real dpkg; their postrm cleans up at a purge, as Debian's kernels do."""

import os
import shutil
import tempfile
from pathlib import Path
from unittest import mock

import debs
from otr import apt, device, events, old_kernels

GONE, RUNNING, SPARE = "9.1-otrtest", "9.2-otrtest", "9.0-otrtest"


class Kernels(debs.Mirror):
    def setUp(self) -> None:
        super().setUp()
        self.said: list[str] = []
        made = tempfile.TemporaryDirectory(prefix="otrtest-", dir="/var/lib")
        self.addCleanup(made.cleanup)
        self.modules, self.boot = Path(made.name) / "modules", Path(made.name) / "boot"
        self.modules.mkdir()
        self.boot.mkdir()
        for target, name, value in (
            (old_kernels, "MODULES", self.modules),
            (old_kernels, "BOOT", self.boot),
            (events, "event", self.said.append),
            (device, "installed", lambda: True),
            (os, "uname", lambda: mock.Mock(release=RUNNING)),
        ):
            self.replace(mock.patch.object(target, name, value))

    def kernel(self, version: str, *, removed: bool = False) -> Path:
        """linux-image-VERSION installed, depmod's index beside its modules; REMOVED as apt does, without purge."""
        folder = self.modules / version
        files = [str(folder / "kernel/x.ko").lstrip("/"), str(self.boot / f"vmlinuz-{version}").lstrip("/")]
        purge = f'[ "$1" != purge ] || {{ rm -f {folder}/modules.dep; rmdir {folder} || true; }}'
        package = self.deb(f"linux-image-{version}", files=files, postrm=purge)
        debs.dpkg("-i", package)
        (folder / "modules.dep").write_text("")
        if removed:
            debs.dpkg("-r", f"linux-image-{version}")
        return folder

    def test_what_a_removed_one_left_goes(self) -> None:
        gone = self.kernel(GONE, removed=True)
        (gone / "extra").mkdir()
        (gone / "extra/wl.ko.xz").touch()
        kept = [self.kernel(SPARE), self.kernel(RUNNING)]
        self.assertEqual(old_kernels.main(), 0)
        self.assertFalse(gone.exists())
        self.assertEqual(apt.removed("linux-image-*"), [])
        self.assertEqual(set(apt.installed("linux-image-*")), {f"linux-image-{SPARE}", f"linux-image-{RUNNING}"})
        self.assertEqual([(f / "modules.dep").exists() for f in kept], [True, True])
        self.assertEqual(self.said, [])

    def test_the_one_in_use_stays_even_removed(self) -> None:
        running = self.kernel(RUNNING, removed=True)
        self.kernel(SPARE)
        old_kernels.main()
        self.assertTrue((running / "modules.dep").exists())
        self.assertEqual(apt.removed("linux-image-*"), [f"linux-image-{RUNNING}"])

    def test_a_folder_that_may_be_a_kernel_or_holds_something_else_stays(self) -> None:
        self.kernel(SPARE)
        for name in ("by-hand-boot", "by-hand-modules/kernel", "foreign/updates", "only-depmod"):
            (self.modules / name).mkdir(parents=True)
        for name in ("by-hand-boot", "by-hand-modules", "foreign", "only-depmod"):
            (self.modules / name / "modules.dep").touch()
        (self.boot / "vmlinuz-by-hand-boot").touch()
        old_kernels.main()
        stay = {SPARE, "by-hand-boot", "by-hand-modules", "foreign"}
        self.assertEqual({p.name for p in self.modules.iterdir()}, stay)
        self.assertTrue((self.modules / "by-hand-boot/modules.dep").exists())
        self.assertTrue((self.modules / "foreign/updates").exists())

    def test_apt_that_refuses_removes_nothing_and_never_fails_an_update(self) -> None:
        gone = self.kernel(GONE, removed=True)
        self.kernel(SPARE)
        (self.modules / "only-depmod").mkdir()
        answer = mock.Mock(returncode=100, stdout="E: broken")
        with mock.patch.object(apt, "_apt", return_value=answer):
            self.assertEqual(old_kernels.main(), 0)
        self.assertTrue(gone.exists())
        self.assertTrue((self.modules / "only-depmod").exists())
        self.assertIn("old kernels kept: apt refuses to purge it", self.said[0])

    def test_no_installed_kernel_known_nothing_is_judged(self) -> None:
        (self.modules / "only-depmod").mkdir()
        old_kernels.main()
        self.assertTrue((self.modules / "only-depmod").exists())

    def test_a_live_stick_is_left_alone(self) -> None:
        shutil.rmtree(self.modules)
        with mock.patch.object(device, "installed", return_value=False):
            self.assertEqual(old_kernels.main(), 0)
        self.assertEqual(self.said, [])
