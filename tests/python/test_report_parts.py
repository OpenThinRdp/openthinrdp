"""What is taken from the folder and what goes to it: every step of a report, the trust of the files, the mount."""

import contextlib
import os
import stat
import tempfile
import unittest
from pathlib import Path
from typing import Any
from unittest import mock

import fakes
from otr import conf
from otr.report import parts, pictures, run, share, site_scripts, trust
from recorder import Commands, settings
from test_report import Folder

REAL_SIGNED = trust.Trust.signed_by_site

Mode = trust.Mode


class Sent(Folder):
    def setUp(self) -> None:
        super().setUp()
        self.log = self.dir / "log/report.log"
        self.events_file = self.dir / "ev"
        self.events_file.write_text("one\n")
        self.status = self.dir / "status.txt"
        self.status.write_text("HOSTNAME=pc\n")
        fakes.patch_all(self, [(run.paths, "STATUS", self.status)])

    def there(self, name: str) -> str | None:
        file = self.share.root / name
        return file.read_text() if file.is_file() else None

    def log_text(self) -> str:
        return self.log.read_text() if self.log.exists() else ""

    def test_the_status_and_the_log_of_events(self) -> None:
        run.send(self.share, "//fs/folder", "pc", self.log)
        self.assertEqual((self.there("status/pc.txt"), self.there("status/pc-events.log")), ("HOSTNAME=pc\n", "one\n"))
        self.assertIn("sent to //fs/folder", self.log_text())
        self.assertEqual(self.state("share-name"), "pc\n")
        copy = self.share.root / "status/pc-events.log"
        os.utime(copy, (1, 1))
        run.send(self.share, "//fs/folder", "pc", self.log)
        self.assertEqual(copy.stat().st_mtime, 1)  # not changed: not written again
        for change in (lambda: self.events_file.write_text("two\n"), copy.unlink, lambda: copy.write_text("short")):
            change()
            run.send(self.share, "//fs/folder", "pc", self.log)
            self.assertEqual(copy.read_text(), self.events_file.read_text())

    def test_renamed_the_old_files_go(self) -> None:
        run.send(self.share, "f", "old", self.log)
        run.send(self.share, "f", "new", self.log)
        self.assertEqual((self.there("status/old.txt"), self.there("status/old-events.log")), (None, None))
        self.assertIsNotNone(self.there("status/new.txt"))

    def test_a_status_not_written_is_said(self) -> None:
        (self.share.root / "status/pc.txt").mkdir(parents=True)
        run.send(self.share, "//fs/folder", "pc", self.log)
        self.assertIn("ERROR: the status not written in //fs/folder", self.log_text())
        self.assertIsNone(self.there("status/pc-events.log"))
        self.events_file.unlink()
        run.send_events(self.share, "f", "pc")
        self.assertIsNone(self.state("events-sent"))

    def test_the_diagnostics_asked(self) -> None:
        made: list[str] = []
        kept: list[Path] = []
        fakes.patch_all(self, [(run.bundle, "collect", made.append), (run.bundle, "keep_newest", kept.append)])
        run.diagnostics(self.share, "pc")
        self.assertEqual(made, [])
        self.put("diag/pc.request", "")
        for n in (1, 2):
            run.diagnostics(self.share, "pc")
        self.assertEqual(made, ["requested"])
        os.utime(self.share.root / "diag/pc.request", (5, 5))
        fakes.patch_all(self, [(run.bundle, "collect", mock.Mock(side_effect=OSError))])
        for n in (1, 2):
            run.diagnostics(self.share, "pc")
        self.assertEqual(self.events().count("the bundle could not be made"), 1)
        fakes.patch_all(self, [(run.bundle, "collect", made.append)])
        run.diagnostics(self.share, "pc")
        self.assertEqual((made[-1], (self.dir / "state/diag-request-failed").exists()), ("requested", False))
        self.assertEqual((self.dir / "state/diag-request-done").stat().st_mtime, 5)

    def test_the_bundles_that_wait(self) -> None:
        (self.dir / "state/diag").mkdir()
        (self.dir / "state/diag/a.tar.gz").write_text("z")
        kept: list[Path] = []
        fakes.patch_all(self, [(run.bundle, "keep_newest", kept.append)])
        (self.share.root / "diag").mkdir()
        run.diagnostics(self.share, "pc")
        self.assertEqual((self.there("diag/a.tar.gz"), kept), ("z", [self.dir / "state/diag/sent"]))
        self.assertTrue((self.dir / "state/diag/sent/a.tar.gz").exists())


class Order(unittest.TestCase):
    def setUp(self) -> None:
        room = tempfile.TemporaryDirectory()
        self.addCleanup(room.cleanup)
        self.room = Path(room.name)
        self.done: list[str] = []
        self.values: dict[str, str] = {}
        fakes.patch_all(
            self,
            (
                (run.paths, "STATE", self.room),
                (run.paths, "LOG", self.room),
                (run.paths, "STATUS", self.room / "status"),
                (run, "attempt", self.attempt),
            ),
        )

    def attempt(self, what: str, step: Any) -> None:
        self.done.append(what)
        step()

    def patch(self, owner: object, *names: str, said: str = "") -> None:
        for name in names:
            fakes.patch_all(self, [(owner, name, lambda *a, _n=name, **k: self.done.append(f"{said}{_n}"))])

    def configured(self, mode: Any) -> list[str]:
        self.done.clear()
        made = mock.Mock(mode=mode)
        fakes.patch_all(self, [(run, "Trust", lambda *_: made)])
        run.configuration(None, mock.Mock())
        return self.done

    def test_the_parts_of_the_configuration(self) -> None:
        self.patch(run.parts, "languages", "settings", "certificates", "ssh_keys")
        self.patch(run.site_scripts, "sync")
        self.patch(run.pictures, "sync", said="pictures ")
        expected = ["languages", "languages", "scripts", "sync", "central settings", "settings", "certificates"]
        expected += ["certificates", "SSH keys", "ssh_keys"]
        self.assertEqual(self.configured(Mode.FREE), expected + ["pictures", "pictures sync"])
        self.assertEqual(self.configured(Mode.HOLD), expected)

    def test_what_goes_to_the_mounted_folder(self) -> None:
        fakes.patch_all(self, [(run, "send", lambda *_: self.done.append("sent"))])
        fakes.patch_all(self, [(run, "diagnostics", lambda *_: self.done.append("diag"))])
        fakes.patch_all(self, [(run, "configuration", lambda *_: self.done.append("config"))])
        self.patch(run.summary, "write", said="summary ")
        self.patch(run.check, "check", said="update ")
        self.patch(run.notice, "check", said="notice ")
        base = ["status", "sent", "diagnostics", "diag", "central configuration", "config", "summary", "summary write"]
        update = ["software update", "update check"]
        notice = ["security notice", "notice check"]
        for source, more in (("share", update + notice), ("github", notice), ("off", [])):
            self.done.clear()
            facts = mock.Mock(settings=settings({"UPDATE_FROM": source}))
            facts.name = "pc"
            run.exchange(mock.Mock(), "f", facts, self.room / "log")
            self.assertEqual(self.done, base + more, source)

    def test_the_updates_without_a_folder(self) -> None:
        band = self.room / "newer"
        fakes.patch_all(self, [(run.paths, "NEWER", band), (run.paths, "NOTICE", self.room / "notice")])
        self.patch(run.check, "check", said="update ")
        self.patch(run.notice, "check", said="notice ")
        self.patch(run.work, "say", said="work ")
        run.updates("github")
        self.assertEqual(self.done, ["software update", "update check", "security notice", "notice check"])
        self.done.clear()
        band.write_text("")
        for _ in range(2):
            run.updates("off")
        self.assertEqual((self.done, band.exists()), (["work say"] * 2, False))
        self.done.clear()
        run.updates("share")
        self.assertEqual(self.done, ["security notice", "notice check"])

    def facts(self, unc: str, credentials: bool = True) -> Any:
        file = self.room / "cred"
        file.unlink(missing_ok=True)
        if credentials:
            file.write_text("x")
        made = mock.Mock(settings=settings({"MGMT_SHARE": unc}), credentials=file)
        made.name = "pc"
        return made

    def test_the_folder_or_why_not(self) -> None:
        self.patch(run.site_scripts, "forget")
        shortened: list[tuple[object, ...]] = []
        mounted = [True]

        @contextlib.contextmanager
        def folder(*given: object):
            yield mock.Mock(mounted=lambda: mounted[0], unc="//u")

        fakes.patch_all(
            self,
            (
                (run.events, "shorten", lambda *a: shortened.append(a)),
                (run, "Share", folder),
                (run, "exchange", lambda *_: self.done.append("exchange")),
            ),
        )
        log = self.room / "report.log"
        run.folder(self.facts(""))
        self.assertEqual((self.done, shortened), (["scripts", "forget"], [(log, 500, 300)]))
        self.assertIn("no management folder", log.read_text())
        self.done.clear()
        run.folder(self.facts("//s/f", credentials=False))
        self.assertIn("no credentials in", log.read_text())
        self.assertEqual(self.done, [])
        run.folder(self.facts("//s/f"))
        self.assertEqual(self.done, ["exchange"])
        mounted[0] = False
        run.folder(self.facts("//s/f"))
        self.assertEqual(self.done, ["exchange"])
        self.assertIn("ERROR: management folder //u not reachable", log.read_text())

    def reported(self, **values: str) -> list[str]:
        self.done.clear()
        facts = mock.Mock(settings=settings(values))
        fakes.patch_all(
            self,
            (
                (run.conf, "for_a_program", lambda: settings(values)),
                (run.status, "Facts", lambda: facts),
                (run.status, "collect", lambda _: "ST"),
                (run, "folder", lambda _: self.done.append("folder()")),
                (run, "updates", lambda source: self.done.append(f"updates {source}")),
                (run, "statistics", lambda level: self.done.append(f"stats {level}")),
                (run.shell, "code", lambda *a: self.done.append(" ".join(map(str, a[1:])))),
                (run.device, "updating", lambda: self.updating),
            ),
        )
        self.patch(run.events, "shorten")
        self.patch(run.scripts, "start")
        self.patch(run.splash, "check", said="splash ")
        run.report()
        return self.done

    def test_every_step_of_a_report(self) -> None:
        self.updating = None
        steps = ["VPN", "net.vpn check", "events", "shorten", "status of the device", "management folder", "folder()"]
        steps += ["updates", "updates share", "anonymous data", "stats errors", "settings of the folder"]
        steps += ["settings.folder", "script of the start", "start", "boot splash", "splash check"]
        steps += ["anonymous data", "stats "]
        self.assertEqual(self.reported(VPN="wireguard", UPDATE_FROM="share", ANON_STATS="errors"), steps)
        self.assertEqual((self.room / "status").read_text(), "ST")
        self.updating = 5
        for stamp in ("stats-sent", "central-common.conf"):
            (self.room / stamp).write_text("")
            done = self.reported(VPN="off")
            self.assertNotIn("VPN", done)
            self.assertEqual(done.count("anonymous data"), 1, stamp)
            self.assertNotIn("settings of the folder", done)
            (self.room / stamp).unlink()
        with mock.patch.object(run.conf, "for_a_program", return_value=None):
            self.done.clear()
            run.report()
        self.assertEqual(self.done, [])

    def test_the_statistics_in_a_unit_of_their_own(self) -> None:
        asked: list[Any] = []
        fakes.patch_all(self, [(run.shell, "apart", lambda *a, **k: asked.append((a, k)))])
        run.statistics("off")
        (unit, _program, what), options = asked[0]
        self.assertTrue(unit.startswith(f"openthinrdp-stats-{os.getpid()}-"))
        self.assertEqual((what, options), ("stats", {"options": ["--setenv=OTR_STATS_ANON=off"]}))

    def test_one_report_at_a_time(self) -> None:
        fakes.patch_all(
            self,
            (
                (run.paths, "LOG", self.room / "a/log"),
                (run.paths, "STATE", self.room / "b/state"),
                (run.work, "DIR", self.room / "c/work"),
                (run, "report", lambda: self.done.append("report")),
            ),
        )
        for _ in range(2):
            self.assertEqual(run.main(), 0)
        with run.files.locked(self.room / "b/state/report.lock", 0):
            self.assertEqual(run.main(), 0)
        self.assertEqual(self.done, ["report"] * 2)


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


class Mounting(Folder):
    def test_a_mount_that_fails_is_said_in_the_log_not_raised(self) -> None:
        with mock.patch.object(share.subprocess, "run") as ran:
            share.mount("//fs/f", self.dir / "m", "/cred")
        self.assertIs(ran.call_args.kwargs["check"], False)

    def test_a_copy_not_renamed_leaves_nothing(self) -> None:
        source = self.dir / "s"
        source.write_text("x")
        (self.share.root / "d/x").mkdir(parents=True)
        (self.share.root / "d/x/inside").write_text("")
        self.assertFalse(self.share.put(source, "d/x"))
        self.assertEqual([f.name for f in (self.share.root / "d").iterdir()], ["x"])


class Taken(Folder):
    def test_the_file_of_the_device_in_a_group(self) -> None:
        self.put("config/groups/a/pc.conf", "")
        made = mock.Mock(mode=Mode.MANIFEST, share=self.share)
        made.manifest.files = ["config/pc.conf", "config/groups/a/x.conf", "config/groups/a/pc.conf"]
        self.assertEqual(parts.host_file(made, "pc"), "config/groups/a/pc.conf")
        made.manifest.files = ["config/groups/b/pc.conf"]
        self.assertEqual(parts.host_file(made, "pc"), "")
        made.mode = Mode.FREE
        self.assertEqual(parts.host_file(made, "pc"), "config/groups/a/pc.conf")

    def test_the_settings_of_the_scopes(self) -> None:
        state = self.dir / "state"
        lost = state / "central-host.missing"
        target = state / "central-host.conf"
        made = mock.Mock(share=self.share, fetch=lambda n: self.share.root / n, gone_keep=lambda _: False)
        self.put("config/pc.conf", "a=1\n")
        lost.write_text("")
        parts.setting_file(made, "host", "config/pc.conf")
        self.assertEqual((target.read_text(), lost.exists()), ("a=1\n", False))
        self.assertEqual(stat.S_IMODE(target.stat().st_mode), 0o600)
        (self.share.root / "config/pc.conf").unlink()
        for _ in range(2):
            parts.setting_file(made, "host", "config/pc.conf")
        self.assertEqual(self.events().count("no file of this device"), 1)
        parts.setting_file(made, "group", "")
        (state / "central-group.conf").write_text("x")
        parts.setting_file(made, "group", "")
        self.assertFalse((state / "central-group.conf").exists())
        made.gone_keep = lambda _: True
        (state / "central-common.conf").write_text("k")
        parts.setting_file(made, "common", "config/common.conf")
        self.assertTrue((state / "central-common.conf").exists())

    def test_the_jobs_and_the_timer(self) -> None:
        file, ran = self.dir / "state/jobs.conf", []
        made = mock.Mock(share=self.share, gone_keep=lambda _: False)
        made.fetch = lambda n: (self.share.root / n) if self.share.has(n) else None
        fakes.patch_all(self, [(parts, "FILE", file), (parts, "by_the_clock", ran.append)])
        parts.jobs(made)
        self.assertEqual(ran, [])
        self.put("config/jobs.conf", "j")
        for _ in range(2):
            parts.jobs(made)
        self.assertEqual((len(ran), ran[0].now, stat.S_IMODE(file.stat().st_mode)), (1, True, 0o644))
        (self.share.root / "config/jobs.conf").unlink()
        made.gone_keep = lambda _: True
        parts.jobs(made)
        self.assertTrue(file.exists())
        made.gone_keep = lambda _: False
        parts.jobs(made)
        self.assertEqual((file.exists(), len(ran)), (False, 2))

    def test_a_language(self) -> None:
        image = self.dir / "home/lang"
        image.mkdir(parents=True)
        fakes.patch_all(self, [(parts.paths, "HOME", self.dir / "home")])
        said: list[tuple[str, str]] = []
        signed = [False]
        made = mock.Mock(site_signed=lambda *_: signed[0])
        checked = mock.Mock(return_value=["n1", "n2"])
        fakes.patch_all(self, [(parts, "say_once", lambda *a: said.append(a)), (parts.texts, "check", checked)])
        copy, target = self.dir / "copy", self.dir / "it.txt"
        copy.write_bytes(b"\xef\xbb\xbfA=1\r\n")
        parts.language(made, "it", copy, target)
        self.assertEqual(target.read_bytes(), b"A=1\n")
        self.assertIn("(not signed)", self.events())
        self.assertIn("language it: n1; n2", self.events())
        (image / "it.txt").write_bytes(b"other")
        parts.language(made, "it", copy, target)
        self.assertFalse(target.exists())
        parts.language(made, "it", copy, target)
        self.assertIn("replaced only by a signed file", said[-1][1])
        signed[0] = True
        parts.language(made, "it", copy, target)
        self.assertTrue(target.exists())
        self.assertNotIn("(not signed)\n2", self.events().split("language it from")[-1])
        checked.side_effect = parts.texts.Unfit("bad")
        for _ in range(2):
            parts.language(made, "it", copy, target)
        self.assertEqual((target.exists(), said[-1][1]), (False, "language it from the management folder refused: bad"))

    def test_the_old_form_of_a_language_is_cleared(self) -> None:
        own = self.dir / "state/lang"
        own.mkdir()
        (own / "it.sh").write_text("")
        parts.languages(mock.Mock(share=self.share))
        self.assertEqual(list(own.iterdir()), [])

    def test_a_certificate_gone_that_must_stay(self) -> None:
        made = mock.Mock(mode=Mode.FREE, share=self.share, manifest=None, gone_keep=lambda _: True)
        (self.dir / "etc/ca").mkdir()
        self.assertEqual(parts._authorities(made), ([], False))
        (self.dir / "etc/ca/mgmt-a.crt").write_text("x")
        self.assertEqual(parts._authorities(made), ([], True))


class Pictures(Folder):
    def test_a_width_that_only_looks_small(self) -> None:
        self.assertFalse(pictures.fits(self.png(2**24 + 1, 1), 400, 240))
        self.assertFalse(pictures.fits(self.png(1, 2**24 + 1), 400, 240))

    def png(self, width: int, height: int, size: int = 33) -> Path:
        head = b"\x89PNG\r\n\x1a\n\0\0\0\rIHDR" + width.to_bytes(4, "big") + height.to_bytes(4, "big")
        file = self.dir / "p.png"
        file.write_bytes(head.ljust(size, b"\0")[:size])
        return file

    def test_what_fits(self) -> None:
        self.assertEqual(pictures.LARGEST, 2 * 1024 * 1024)
        self.assertEqual({k: v[1:] for k, v in pictures.PICTURES.items()}, {"logo": (400, 240), "splash": (1024, 640)})
        self.assertTrue(pictures.fits(self.png(400, 240, pictures.LARGEST), 400, 240))
        self.assertFalse(pictures.fits(self.png(400, 240, pictures.LARGEST + 1), 400, 240))
        for width, height in ((401, 1), (1, 241), (0, 1), (1, 0)):
            self.assertFalse(pictures.fits(self.png(width, height), 400, 240), (width, height))
        self.assertTrue(pictures.fits(self.png(1, 1, 24), 1, 1))
        self.assertFalse(pictures.fits(self.png(1, 1, 23), 1, 1))

    def test_one_not_copied_stays_as_it_was(self) -> None:
        self.put("config/branding/logo.png", "x")
        made = mock.Mock(share=self.share, judged=lambda _: (None, ""))
        (self.dir / "state/branding").mkdir()
        self.assertIsNone(pictures._take(made, self.dir / "state/branding", "logo", "pc"))


class Scripted(Folder):
    def test_what_the_copies_are(self) -> None:
        kept = self.dir / "state/scripts"
        kept.mkdir(mode=0o700)
        self.put("config/scripts/a.sh", "#!x\n")
        manifest = trust.Manifest(1, "required", {"config/scripts/a.sh": "h"})
        made = mock.Mock(mode=Mode.MANIFEST, manifest=manifest, share=self.share)
        made.judged = lambda name: (self.share.root / name, "")
        said: list[tuple[str, str]] = []
        fakes.patch_all(self, [(site_scripts.scripts, "kept", lambda: kept)])
        fakes.patch_all(self, [(site_scripts, "say_once", lambda *a: said.append(a))])
        for _ in range(2):
            site_scripts.sync(made)
        self.assertEqual(stat.S_IMODE(kept.stat().st_mode), 0o755)
        self.assertEqual(self.events().count("script a from the management folder"), 1)
        self.assertEqual(said[-1], ("scripts", ""))
        big = self.share.root / "config/scripts/a.sh"
        big.write_text("#" * site_scripts.scripts.LARGEST)
        self.assertEqual(site_scripts._why_not(big), "")
        made.judged = lambda name: (None, "")
        site_scripts.sync(made)
        self.assertEqual((kept / "a.sh").read_text(), "#!x\n")
        made.mode = Mode.SIG
        site_scripts.sync(made)
        self.assertIn("they need signed configuration", said[-1][1])
        self.assertFalse((kept / "a.sh").exists())


if __name__ == "__main__":
    unittest.main()
