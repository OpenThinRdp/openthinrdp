"""What is taken from the folder and what goes to it: every step of a report, the trust of the files, the mount."""

import stat
import tempfile
import unittest
from pathlib import Path
from typing import Any
from unittest import mock

import fakes
from otr import conf
from otr.report import parts, share, trust
from recorder import Commands
from report_parts_room import REAL_SIGNED, Mode
from report_room import Folder


class Mounted(unittest.TestCase):
    def setUp(self) -> None:
        room = tempfile.TemporaryDirectory()
        self.addCleanup(room.cleanup)
        self.room = Path(room.name)
        self.mount = self.room / "m"
        self.ran = Commands()
        self.clock, self.uptime = 0.0, "1000 1"
        self.knocks: list[tuple[object, ...]] = []
        self.answers = "open"
        self.is_mounted = False
        real = tempfile.TemporaryDirectory
        fakes.patch_all(
            self,
            (
                (share, "MOUNT", self.mount),
                (share.shell, "succeeds", lambda *a: self.is_mounted),
                (share.shell, "done", self.ran),
                (share.subprocess, "run", lambda command, **_: self.ran(*command)),
                (share.hardware, "read", lambda _: self.uptime),
                (share.ports, "knock", self.knock),
                (share.time, "monotonic", lambda: self.clock),
                (share.time, "sleep", self.sleep),
                (share.tempfile, "TemporaryDirectory", lambda **k: real(dir=self.room)),
            ),
        )

    def sleep(self, seconds: float) -> None:
        self.clock += seconds

    def knock(self, *asked: object) -> str:
        self.knocks.append(asked)
        return self.answers

    def test_mounted_for_root_alone_and_left(self) -> None:
        log = self.room / "log"
        self.ran.answers["timeout"] = (0, "warn\n")
        with share.Share(r"\\fs\f", "/cred", log) as folder:
            private = Path(folder.private.name)
            self.assertEqual(stat.S_IMODE(self.mount.stat().st_mode), 0o700)
        options = "credentials=/cred,vers=3.0,sec=ntlmssp,uid=0,gid=0,file_mode=0600,dir_mode=0700,iocharset=utf8"
        self.assertEqual(
            self.ran.lines, [f"timeout 20 mount -t cifs //fs/f {self.mount} -o {options}", f"umount {self.mount}"]
        )
        self.assertEqual((log.read_text(), private.exists(), self.knocks), ("warn\n", False, []))
        self.is_mounted = True
        self.ran.lines.clear()
        with share.Share("//fs/f", "/cred", log):
            pass
        self.assertEqual(self.ran.lines[0], f"umount -l {self.mount}")

    def test_right_after_the_boot_the_server_is_waited_for(self) -> None:
        for uptime, waits in (("179 1", 1), ("180 1", 0)):
            self.uptime, self.knocks = uptime, []
            with share.Share("//fs/f", "/cred", self.room / "log"):
                pass
            self.assertEqual(self.knocks, [("fs", 445, 3)] * waits, uptime)
        self.uptime, self.answers, self.clock = "1 1", "silent", 0.0
        with share.Share("//fs/f", "/cred", self.room / "log"):
            pass
        self.assertEqual(self.clock, 30)

    def test_a_copy_of_each_and_whole_files_only(self) -> None:
        folder = share.Share("//fs/f", "/cred", self.room / "log")
        folder.root = self.room / "root"
        (folder.root / "config").mkdir(parents=True)
        folder.private = mock.Mock(name="p")
        folder.private.name = str(self.room)
        stale = self.room / "config_a.sig"
        stale.write_text("old")
        (folder.root / "config/a").write_text("x")
        self.assertEqual(folder.take("config/a").read_text(), "x")
        self.assertFalse(stale.exists())
        mark = self.room / "state"
        mark.mkdir()
        with mock.patch.object(share.paths, "STATE", mark), mock.patch.object(share.events, "once") as once:
            (folder.root / "d").mkdir()
            self.assertFalse(folder.put(self.room / "none", "d/x"))
            self.assertEqual(list((folder.root / "d").iterdir()), [])
            self.assertTrue(folder.put(folder.root / "config/a", "d/x"))
            self.assertEqual(once.call_args[0], (mark / "not-written-d-x", ""))


class Listed(Folder):
    def manifest(self, names: dict[str, str], signed: str = "required") -> Any:
        return trust.Manifest(1, signed, names)

    def test_the_manifest_and_its_lines(self) -> None:
        with self.assertRaises(AttributeError):
            self.manifest({}).serial = 2  # type: ignore[misc]
        head = "FORMAT=1\nSERIAL=3\nCONFIG_SIGNED=off\n"
        self.assertEqual(trust.parse_manifest(head + "# c\n\n").serial, 3)
        for bad in ("other=1", "FILE", "required"):
            self.assertRaisesRegex(trust.Refused, "line 4", trust.parse_manifest, head + bad)
        self.assertEqual(trust.LARGEST, 1048576)

    def test_why_a_manifest_is_not_taken(self) -> None:
        head = "FORMAT=1\nSERIAL=3\nCONFIG_SIGNED=required\n"
        self.put(trust.MANIFEST, head, signed=True)
        self.assertEqual(self.trust().mode, Mode.MANIFEST)
        self.assertEqual(self.state("manifest.serial"), "3\n")
        self.assertIsNotNone(self.state("signed.required"))
        self.assertIsNotNone(self.state("manifest.seen"))
        for text, why in (
            (head.replace("3", "2"), "older than the one already taken (SERIAL 2 < 3)"),
            (head + "#" * (1 << 20), "larger than 1 MB"),
            ("x", "line 1"),
        ):
            self.put(trust.MANIFEST, text, signed=True)
            self.assertEqual(self.trust().mode, Mode.HOLD, why)
            self.assertIn(why, self.events())
        self.put(trust.MANIFEST, head)
        self.trust()
        self.assertIn("not signed with the key of the site", self.events())
        with mock.patch.object(share.Share, "take", return_value=None):
            self.trust()
        self.assertIn("it cannot be copied", self.events())
        self.put(trust.MANIFEST, head.replace("required", "off"), signed=True)
        self.assertEqual(self.trust().mode, Mode.FREE)
        self.assertIsNone(self.state("signed.required"))

    def test_what_is_said_of_the_manifest(self) -> None:
        names = "".join(f"FILE {'0' * 64} config/{n}\n" for n in "abcdefg")
        self.put(trust.MANIFEST, "FORMAT=1\nSERIAL=3\nCONFIG_SIGNED=required\n" + names, signed=True)
        self.trust()
        self.assertIn("kept: config/a config/b config/c config/d config/e\n", self.events())

    def test_judged_file_by_file(self) -> None:
        self.put("config/a", "x", signed=True)
        made = self.trust()
        self.assertEqual(made.refusal("config/a", self.share.root / "config/a"), "")
        self.assertIsNone(made.judged("config/none")[0])
        made.signed = True
        self.put("config/b", "y")
        self.assertEqual(made.refusal("config/b", self.share.root / "config/b"), "is not signed with the site key")
        made.pq_why = "old"
        with mock.patch.object(trust.Trust, "signed_by_site", return_value=False):
            self.assertEqual(made.refusal("config/b", self.share.root / "config/b"), "is signed, but old")
        self.assertIsNone(made.fetch("config/b"))
        self.assertIn("config/b is signed, but old: not taken", self.events())
        for signed, manifest, kept in (
            (False, None, False),
            (True, None, True),
            (True, self.manifest({"n": "0"}), True),
            (True, self.manifest({}), False),
        ):
            made.signed, made.manifest = signed, manifest
            self.assertIs(made.gone_keep("n"), kept)

    def test_settings_signing_off(self) -> None:
        common = self.dir / "common"
        common.write_text("CONFIG_SIGNED=off\n")
        required = self.dir / "state/signed.required"
        made = mock.Mock(manifest=None, signed_by_site=lambda _: True)
        required.write_text("")
        parts.signing(made, common)
        self.assertFalse(required.exists())
        self.assertIn("signing turned off", self.events())
        common.write_text("CONFIG_SIGNED=required\n")
        made.manifest = self.manifest({}, "off")
        parts.signing(made, common)
        self.assertFalse(required.exists())
        made.manifest = self.manifest({})
        parts.signing(made, common)
        self.assertTrue(required.exists())
        common.write_text("CONFIG_SIGNED=off\n")
        (self.dir / "state/manifest.seen").write_text("")
        parts.signing(made, common)
        self.assertTrue(required.exists())


class Scoped(Folder):
    def taken(self, name: str, login: str = "") -> list[tuple[str, str]]:
        asked: list[tuple[str, str]] = []
        done: list[str] = []
        fakes.patch_all(self, [(parts, "setting_file", lambda _t, scope, source: asked.append((scope, source)))])
        fakes.patch_all(self, [(parts, "jobs", lambda _: done.append("jobs"))])
        parts.settings(self.trust(), name, login, conf.Layers(()))
        self.assertEqual(done, ["jobs"])
        return asked

    def test_where_each_scope_comes_from(self) -> None:
        mark = self.dir / "state/central-group-name"
        common = ("common", "config/common.conf")
        self.assertEqual(self.taken("pc"), [common, ("group", ""), ("host", "config/pc.conf")])
        self.put("config/groups/sales/_group.conf", "")
        self.assertEqual(
            self.taken("pc", "username=Sales\n"),
            [common, ("group", "config/groups/sales/_group.conf"), ("host", "config/pc.conf")],
        )
        self.assertEqual(mark.read_text(), "sales\n")
        self.assertEqual(self.taken("pc", "username=other\n")[1], ("group", ""))
        self.assertFalse(mark.exists())
        self.put("config/groups/bad name/_group.conf", "")
        self.assertEqual(self.taken("pc", "username=bad name\n")[1], ("group", ""))

    def test_the_common_settings_say_signing(self) -> None:
        said: list[Path] = []
        fakes.patch_all(self, [(parts, "signing", lambda _t, copy: said.append(copy))])
        made = mock.Mock(share=self.share, fetch=lambda n: self.share.root / n)
        self.put("config/common.conf", "a=1\n")
        self.put("config/pc.conf", "a=1\n")
        parts.setting_file(made, "host", "config/pc.conf")
        self.assertEqual(said, [])
        parts.setting_file(made, "common", "config/common.conf")
        self.assertEqual(said, [self.share.root / "config/common.conf"])

    def test_a_language_the_device_has_not(self) -> None:
        target = self.dir / "state/central-common.conf"
        said: list[str] = []
        fakes.patch_all(self, [(parts, "say_once", lambda _k, text: said.append(text))])
        fakes.patch_all(self, [(parts.texts, "file_of", lambda code: code == "it")])
        for language, told in (("xx", True), ("it", False), ("", False), ("abc", False)):
            target.write_text(f"LANGUAGE={language}\n")
            parts.missing_language()
            self.assertEqual(bool(said[-1]), told, language)


class Authorities(Folder):
    def test_the_authorities_are_installed_once(self) -> None:
        installed: list[str] = []
        answer = [(["a.crt"], False)]
        self.put("config/ca/a.crt", "one")
        fakes.patch_all(self, [(parts.authorities, "install", installed.append)])
        copy = self.share.root / "config/ca/a.crt"
        fakes.patch_all(self, [(parts, "_authorities", lambda _: ([("a.crt", copy)], answer[0][1]))])
        (self.dir / "etc/ca").mkdir()
        (self.dir / "etc/ca/mgmt-old.crt").write_text("x")
        made = mock.Mock()
        for _ in range(2):
            parts.certificates(made)
        self.assertEqual(installed, ["1 from the manager"])
        self.assertEqual(sorted(f.name for f in (self.dir / "etc/ca").iterdir()), ["mgmt-a.crt"])
        self.assertTrue((self.dir / "state/central-ca.hash").exists())
        copy.write_text("two")
        answer[0] = (["a.crt"], True)
        parts.certificates(made)
        self.assertEqual(len(installed), 1)


class Keys(Folder):
    def setUp(self) -> None:
        super().setUp()
        self.ran = Commands()
        fakes.patch_all(self, [(parts.shell, "done", self.ran)])
        self.keys = self.dir / "etc/authorized_keys"
        self.keys.write_text("ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIImage image\n")

    def test_applied_and_revoked(self) -> None:
        line = "ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIKeyA a\n"
        self.put("config/authorized_keys", "nothing\n")
        parts.ssh_keys(self.trust())
        self.assertEqual(self.ran.lines, [])
        self.assertIn("no valid key line", self.events())
        self.put("config/authorized_keys", line)
        parts.ssh_keys(self.trust())
        self.assertEqual(self.keys.read_text(), line)
        self.assertEqual(self.ran.lines, [f"{parts.paths.HOME / 'run'} apply now"])
        (self.share.root / "config/authorized_keys").unlink()
        gone = self.dir / "state/authorized_keys.gone"
        parts.ssh_keys(self.trust())
        self.assertTrue(gone.exists())
        parts.ssh_keys(self.trust())
        self.assertEqual((gone.exists(), self.keys.read_text().split()[-1]), (False, "image"))
        used = self.dir / "state/authorized_keys.central"
        self.assertEqual((used.exists(), Path(f"{used}.old").exists(), len(self.ran.lines)), (False, True, 2))
        self.put("config/authorized_keys", line)
        parts.ssh_keys(self.trust())
        (self.share.root / "config/authorized_keys").unlink()
        parts.ssh_keys(self.trust())
        self.put("config/authorized_keys", line)
        parts.ssh_keys(self.trust())
        self.assertFalse(gone.exists())


class RealSignature(Folder):
    def test_signed_by_the_site_or_not_and_why(self) -> None:
        made = self.trust()
        real = REAL_SIGNED
        for raised, answer, why in (
            (None, True, ""),
            (trust.signed.NotSigned("no"), False, ""),
            (trust.signed.Refused("the second signature is missing"), False, "the second signature is missing"),
        ):
            with mock.patch.object(trust.signed, "verify", side_effect=raised) as verify:
                made.pq_why = "of before"
                self.assertIs(real(made, self.dir / "f"), answer)
            self.assertEqual((made.pq_why, verify.call_count), (why, 1))


class Refusals(Listed):
    def test_what_the_state_says_and_keeps(self) -> None:
        head = "FORMAT=1\nSERIAL=3\nCONFIG_SIGNED=off\n"
        required = self.dir / "state/signed.required"
        self.put(trust.MANIFEST, head, signed=True)
        self.assertEqual(self.trust(required=True).mode, Mode.MANIFEST)
        self.assertFalse(required.exists())
        self.put(trust.MANIFEST, "x", signed=True)
        for _ in range(2):
            self.trust()
        self.put(trust.MANIFEST, head, signed=True)
        self.trust()
        self.put(trust.MANIFEST, "x", signed=True)
        self.trust()
        self.assertEqual(self.events().count("line 1 not understood"), 2)
        self.assertEqual(self.trust(required=True).mode, Mode.HOLD)
        self.assertEqual(self.events().count("no valid manifest in the folder"), 1)
        (self.share.root / trust.MANIFEST).unlink()
        before = self.events()
        self.assertEqual(self.trust().mode, Mode.HOLD)
        self.assertEqual(self.events(), before)

    def test_missing_files_are_said_only_with_the_manifest_in_force(self) -> None:
        names = f"FILE {'0' * 64} config/a\n"
        self.put(trust.MANIFEST, "FORMAT=1\nSERIAL=3\nCONFIG_SIGNED=off\n" + names, signed=True)
        self.trust()
        self.assertNotIn("not in the folder", self.events())

    def test_a_serial_that_cannot_be_read(self) -> None:
        self.put(trust.MANIFEST, "FORMAT=1\nSERIAL=3\nCONFIG_SIGNED=off\n", signed=True)
        real = trust.files.old

        def old(file: Path) -> str:
            if file.name == "manifest.serial":
                raise PermissionError(13, "denied")
            return real(file)

        with mock.patch.object(trust.files, "old", old):
            self.assertIsNone(self.trust().manifest)
        self.assertIn("cannot be read now (denied)", self.events())


if __name__ == "__main__":
    unittest.main()
