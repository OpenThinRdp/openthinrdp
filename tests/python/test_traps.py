"""What can leave a device without network, without its secrets or out of reach: the small print of the settings, the
secrets and the network, a case each; and the guards that keep the same mistakes from coming back."""

import ast
import io
import os
import signal
import subprocess
import sys
import tempfile
import time
import unittest
from collections.abc import Callable
from pathlib import Path
from unittest import mock

import fakes
from fakes import layers
from otr import apply, events, files, paths, secret, sent, shell, signed, site_key, ssh_keys, vault
from otr.net import dot1x_port, openvpn, tailscale, vpn, wg, wifi, wifi_adapter, wifi_page
from otr.settings import apply as settings_apply
from otr.settings import save

OTR = Path(os.path.dirname(files.__file__))
# what a rule below forbids, and where it is allowed all the same, with the reason
OTHER = "the folder of another family task"
ALLOWED = {
    "splitlines": {
        "events.py": "every separator of an event becomes a space: one event, one line",
        **dict.fromkeys(("session/hang.py", "session/shell_seen.py"), OTHER),
        **dict.fromkeys(("firmware/catalog.py", "firmware/drivers.py"), OTHER),
        **dict.fromkeys(("broadcom/card.py", "install/system.py", "install/disks.py", "install/__main__.py"), OTHER),
        **dict.fromkeys(("freerdp.py", "initramfs.py", "usb/__init__.py"), OTHER),
    },
    "isdigit": {
        "files.py": "the rule itself",
        **dict.fromkeys(("firmware/drivers.py", "install/disks.py", "install/layout.py"), OTHER),
        **dict.fromkeys(("install/ui.py", "usb/stick.py"), OTHER),
    },
    "time.time": {
        "files.py": "the age of a file; one of the future is not young",
        "health/bundle.py": "the date of the entries of an archive",
        "net/dot1x_port.py": "an hour of the clock, said to a person",
        "net/openvpn.py": "an hour of the clock, said to a person",
        "net/wg.py": "the time of the handshake is of the clock",
        "report/summary.py": "compared with the times other devices wrote",
        "settings/pin.py": "a wait kept over a restart; a time of the future is now",
        "signin/attempts.py": "a wait kept over a restart; a time of the future is now",
        "stats.py": "a time kept over a restart, read by Stamps.time",
        "stats_data.py": "times kept over a restart; one of the future is old",
    },
    "write": {
        "files.py": "write() itself, and a file something is mounted on",
        "authorities.py": "a folder aside, done again until it is whole",
        "kiosk/browser.py": "a file of the profile, made at every start",
        "kiosk/keyboard.py": "in memory (/run)",
        "kiosk/main.py": "in memory (/run)",
        "kiosk/notice.py": "in memory (/run)",
        "kiosk/xserver.py": "in memory (/run)",
        "net/dot1x.py": "a folder of its own while the certificate is looked at",
        "report/share.py": "a copy under another name on the folder, then one rename",
        "report/summary.py": "a copy sent to the folder, then removed",
        "schedule.py": "the clock chip",
        "updates/install.py": "written in place: its lock is on this very file",
        **dict.fromkeys(("freerdp.py", "install/stick.py", "install/system.py"), OTHER),
        **dict.fromkeys(("session/run.py", "session/watch.py", "usb/eject.py", "usb/hold.py"), OTHER),
    },
    "no limit": {
        "apt.py": "apt is never stopped half way; it waits for its own lock and downloads",
        "daemon/script.py": "its output is read under a deadline, then it is stopped",
        "kiosk/browser.py": "the browser, as long as the person has it open",
        "kiosk/main.py": "the X server, as long as the kiosk",
        "kiosk/pointer.py": "runs while no session; ended by the kiosk",
        "kiosk/screens/settings.py": "the terminal, closed when left alone",
        "kiosk/work.py": "a session",
        "kiosk/xserver.py": "the X server, as long as the kiosk; its start has a deadline",
        "net/dot1x_port.py": "the supplicant, as long as the adapter",
        "net/openvpn.py": "the tunnel, as long as its service",
        "remote_screen/serve.py": "the unit ends after RuntimeMaxSec",
        "report/share.py": "coreutils timeout, 20 s",
        "scripts.py": "read under a deadline, then stopped",
        "session/keep_log.py": OTHER,
        "freerdp.py": "a session",
        "rdp_action.py": OTHER,
        "install/stick.py": "a copy of the whole system on a stick",
        "install/system.py": OTHER,
    },
}
WRITES = ("write_text", "write_bytes", "copyfile")
LAUNCHES = ("subprocess.run", "subprocess.Popen", "asyncio.create_subprocess_exec", "subprocess.check_output")


def calls() -> list[tuple[str, ast.Call, str]]:
    """Every call in otr/: its file, itself, what is called as written."""
    found = []
    for file in sorted(OTR.rglob("*.py")):
        name = file.relative_to(OTR).as_posix()
        for node in ast.walk(ast.parse(file.read_text(encoding="utf-8"))):
            if isinstance(node, ast.Call):
                found.append((name, node, ast.unparse(node.func)))
    return found


class Guards(unittest.TestCase):
    """The same mistake does not come back: each rule, over the whole program."""

    def forbidden(self, rule: str, found: Callable[[ast.Call, str], bool]) -> None:
        where = [
            f"{name}:{call.lineno}" for name, call, what in calls() if found(call, what) and name not in ALLOWED[rule]
        ]
        self.assertEqual(where, [], rule)

    def test_no_line_of_ours_is_split_at_other_separators(self) -> None:
        self.forbidden("splitlines", lambda _, what: what.endswith(".splitlines"))

    def test_a_number_is_read_by_one_rule(self) -> None:
        methods = (".isdigit", ".isdecimal")
        self.forbidden("isdigit", lambda _, what: what.endswith(methods) and what != "value.isdecimal")

    def test_no_duration_from_the_clock_of_the_wall(self) -> None:
        self.forbidden("time.time", lambda _, what: what == "time.time")

    def test_no_file_written_half(self) -> None:
        self.forbidden("write", lambda _, what: what.rpartition(".")[2] in WRITES)

    def test_no_program_waited_for_without_a_limit(self) -> None:
        def unbounded(call: ast.Call, what: str) -> bool:
            given = {k.arg: ast.unparse(k.value) for k in call.keywords}
            return given.get("timeout") == "None" or (what in LAUNCHES and "timeout" not in given)

        self.forbidden("no limit", unbounded)
        for function in (shell.output, shell.code, shell.run, shell.succeeds):
            with self.subTest(function.__name__):
                self.assertGreater((function.__kwdefaults__ or {})["timeout"], 0)


class Room(unittest.TestCase):
    """A folder of its own for the secrets and the events."""

    def setUp(self) -> None:
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.dir = Path(temporary.name)
        self.said: list[str] = []
        fakes.patch_all(
            self,
            (
                (secret, "PLAIN", {name: self.dir / "plain" / name for name in secret.PLAIN}),
                (secret, "SEALED", self.dir / "sealed"),
                (secret, "MEMORY", self.dir / "memory"),
                (paths, "STATE", self.dir),
                (events, "event", self.said.append),
            ),
        )


class Secrets(Room):
    def test_the_folder_says_about_the_tpm_as_the_settings_do(self) -> None:
        """Host, group, common in this order, "on" as the schema says it."""
        for copies, want in (
            ({"common": "TPM_SECRETS=disabled\n"}, "off"),
            ({"common": "TPM_SECRETS=on\n", "group": "TPM_SECRETS=off\n"}, "off"),
            ({"group": "TPM_SECRETS=off\n", "host": "TPM_SECRETS=yes\n"}, "on"),
        ):
            with self.subTest(copies):
                for scope in ("common", "group", "host"):
                    (self.dir / f"central-{scope}.conf").write_text(copies.get(scope, ""))
                self.assertEqual(secret.setting(), want)

    def test_the_plain_copy_goes_only_after_the_sealed_one_is_on_the_disk(self) -> None:
        def tpm(action: str, *arguments: str, data: bytes = b"") -> bytes:
            if action == "encrypt":
                Path(arguments[-1]).write_bytes(data)
                return b""
            return Path(arguments[-2]).read_bytes()

        key = secret.Secret("vpn-wg.key")
        key.plain.parent.mkdir()
        key.plain.write_text("OLD")
        synced: list[str] = []
        real_sync, real_unlink = os.fsync, Path.unlink

        def sync(fd: int) -> None:
            synced.append(os.readlink(f"/proc/self/fd/{fd}"))
            real_sync(fd)

        def unlink(path: Path, missing_ok: bool = False) -> None:
            if path == key.plain:
                self.assertIn(str(self.dir / "sealed/vpn-wg.key.cred.new"), synced)
                self.assertIn(str(self.dir / "sealed"), synced)
            real_unlink(path, missing_ok)

        with (
            mock.patch.object(secret, "enabled", return_value=True),
            mock.patch.object(secret, "creds", tpm),
            mock.patch.object(os, "fsync", sync),
            mock.patch.object(Path, "unlink", unlink),
        ):
            self.assertTrue(key.keep("NEW"))
        self.assertFalse(key.plain.exists())

    def test_a_tpm_that_never_answers_is_waited_for_once(self) -> None:
        fake = self.dir / "bin/systemd-creds"
        fake.parent.mkdir()
        fake.write_text("#!/bin/sh\necho x >> $0.ran\nexec sleep 30\n")
        fake.chmod(0o755)
        with (
            mock.patch.dict(os.environ, {"PATH": f"{fake.parent}:{os.environ['PATH']}"}),
            mock.patch.object(secret, "TPM_LONGEST", 1, create=True),
            mock.patch.object(secret, "_silent_until", 0.0, create=True),
        ):
            began = time.monotonic()
            for _ in range(3):
                self.assertIsNone(secret.creds("decrypt", "x", "-"))
            self.assertLess(time.monotonic() - began, 5)
        self.assertEqual(Path(f"{fake}.ran").read_text(), "x\n")

    def test_one_secret_that_fails_at_a_start_leaves_the_others(self) -> None:
        started: list[str] = []

        def start(one: secret.Secret, _move: bool, _back: bool) -> str:
            started.append(one.name)
            if one.name == "smb.cred":
                raise OSError("disk full")
            return ""

        with (
            mock.patch.object(secret.Secret, "start", start),
            mock.patch.object(secret, "enabled", return_value=False),
            mock.patch.object(paths, "LOG", self.dir),
            mock.patch.object(vault, "sshd_told") as told,
        ):
            vault.at_boot()
        self.assertEqual((started, told.call_count), (list(secret.PLAIN), 1))
        self.assertIn("disk full", " ".join(self.said))


class Families(Room):
    def test_what_cannot_be_read_now_is_not_written_over(self) -> None:
        kept = self.dir / "kept"
        self.assertEqual(files.old(kept), "")
        kept.mkdir()  # there, and no read gets it
        self.assertRaises(OSError, files.old, kept)

    def test_a_number_int_does_not_take_is_none(self) -> None:
        self.assertEqual([files.digits(t) for t in ("12", "\u00b2", "", "-1")], [True, False, False, False])

    def test_a_program_that_has_to_work_and_does_not_is_said(self) -> None:
        self.assertFalse(shell.done("false"))
        self.assertFalse(shell.checked(shell.run("sh", "-c", "echo why >&2; exit 3")))
        self.assertEqual(self.said, ["failed: false", "failed: sh -c echo why >&2; exit 3 (why)"])

    def test_a_form_too_long_is_not_cut(self) -> None:
        with mock.patch.object(sys, "stdin", mock.Mock(buffer=io.BytesIO(b"x" * (sent.TYPED + 1)))):
            self.assertEqual(sent.typed(), "")


class Programs(unittest.TestCase):
    def test_one_that_hangs_is_given_up(self) -> None:
        done = shell.run("sleep", "10", timeout=0.2)
        self.assertEqual((done.returncode, done.stdout), (shell.NOT_RUN, ""))

    def test_apply_takes_boot_now_or_nothing(self) -> None:
        with mock.patch.object(apply.files, "locked") as locked:
            self.assertEqual(apply.main(["nwo"]), 2)
        self.assertEqual(locked.call_count, 0)


class Network(Room):
    def test_a_wireguard_server_with_an_ipv6_address(self) -> None:
        self.assertEqual(wg._endpoint("[2001:db8::1]:51821"), "[2001:db8::1]:51821")
        self.assertEqual(wg._endpoint("192.0.2.1"), "192.0.2.1:51820")

    def test_a_network_whose_name_is_not_ascii_is_preferred(self) -> None:
        links = iter(["SSID: other", "SSID: Caf\\xc3\\xa8 \\x22x\\x22"])
        asked: list[tuple[str, ...]] = []

        def run(*command: str, stdin: str | None = None) -> subprocess.CompletedProcess[str]:
            asked.append(command)
            out = ""
            if command[-1] == "list_networks":
                out = 'network id / ssid\n0\tCaf\\xc3\\xa8 \\"x\\"\tany\t\n'
            elif command[-1] == "link":
                out = next(links, "SSID: Caf\\xc3\\xa8 \\x22x\\x22")
            return subprocess.CompletedProcess(command, 0, out, "")

        with (
            mock.patch.object(wifi_adapter, "run", run),
            mock.patch.object(wifi_adapter, "renew"),
            mock.patch.object(wifi_adapter, "routable", return_value="192.0.2.7/24"),
        ):
            self.assertEqual(wifi_adapter.prefer("wlan0", 'Caf\u00e8 "x"'), "192.0.2.7/24")
        self.assertIn("select_network", [c[-2] for c in asked])

    def test_a_supplicant_that_does_not_start_is_not_waited_for(self) -> None:
        def run(*command: str, stdin: str | None = None) -> subprocess.CompletedProcess[str]:
            return subprocess.CompletedProcess(command, 1, "", "no such device")

        with (
            mock.patch.object(wifi_adapter, "run", run),
            mock.patch.object(wifi_adapter, "_watch") as watch,
            mock.patch.object(wifi_adapter.events, "event") as said,
        ):
            self.assertEqual(wifi_adapter.try_key("wlan0", "Office", "0" * 64, ""), "timeout")
        self.assertEqual(watch.call_count, 0)
        self.assertIn("no such device", said.call_args[0][0])

    def test_the_other_networks_while_the_enterprise_one_is_not_complete(self) -> None:
        settings = layers(WIFI_SSID="Corp", WIFI_SECURITY="tls")
        with (
            mock.patch.object(secret, "enabled", return_value=False),
            mock.patch.object(wifi.conf, "Layers", return_value=settings),
            mock.patch.object(wifi, "wireless", return_value=[]),
            mock.patch.object(wifi.eap, "missing", return_value="certificate"),
            mock.patch.object(wifi, "known", return_value=[("53706172", "0" * 64)]),
        ):
            self.assertTrue(wifi.update({}))
            path = secret.PLAIN["wifi.conf"]
            self.assertIn("ssid=53706172", path.read_text())
            # there is one: left as it is until the main network can be used
            path.write_text("before")
            self.assertTrue(wifi.update({}))
            self.assertEqual(path.read_text(), "before")

    def test_a_refused_password_waits_its_hour_whatever_the_clock_does(self) -> None:
        slept: list[float] = []
        now = [1000.0]

        def sleep(seconds: float) -> None:
            slept.append(seconds)
            now[0] += 3600
            if len(slept) > 3:  # a wait the clock of the wall decides would not end
                raise AssertionError("still waiting")

        with (
            mock.patch.object(dot1x_port, "PUB", self.dir),
            mock.patch.object(dot1x_port, "PRIVATE", self.dir),
            mock.patch.object(dot1x_port.time, "monotonic", lambda: now[0]),
            mock.patch.object(dot1x_port.time, "sleep", sleep),
        ):
            port = dot1x_port.Port("en0", "peap")
            port.said("CTRL-EVENT-EAP-FAILURE")
            # the clock of the wall set back a year: the wait is still the hour
            with mock.patch.object(dot1x_port.time, "time", return_value=time.time() - 3e7):
                dot1x_port._held("en0")
        self.assertEqual(len(slept), 1)

    def test_a_tunnel_of_another_kind_that_cannot_stop_leaves_the_one_wanted_start(self) -> None:
        def stop() -> None:
            raise OSError("busy")

        with (
            mock.patch.object(vpn, "lock"),
            mock.patch.object(openvpn, "stop", stop),
            mock.patch.object(tailscale, "stop", stop),
            mock.patch.object(wg, "start") as start,
        ):
            self.assertEqual(vpn.apply(layers(VPN="wireguard")), 0)
        self.assertEqual(start.call_count, 1)

    def test_the_port_of_tailscale_is_open_only_while_it_is_used(self) -> None:
        ran: list[str] = []

        def run(*command: str, stdin: str | None = None) -> subprocess.CompletedProcess[str]:
            ran.append(" ".join(command))
            return subprocess.CompletedProcess(command, 0, '{"BackendState": "Running"}', "")

        with (
            mock.patch.object(tailscale, "run", run),
            mock.patch.object(tailscale, "_write"),
            mock.patch.object(tailscale.shutil, "which", return_value="/usr/bin/tailscale"),
            mock.patch.object(tailscale.shell, "active", return_value=True),
            mock.patch.object(tailscale.apt, "remove"),
            mock.patch.object(tailscale, "_repository"),
            mock.patch.object(tailscale.paths, "TAILSCALE", self.dir / "tailscale"),
        ):
            for act, want in ((tailscale.start, "add element"), (tailscale.check, "add element")):
                ran.clear()
                act(layers())
                self.assertIn(f"nft {want} inet openthinrdp tailscale_port {{ 41641 }}", ran)
            ran.clear()
            tailscale.stop()
            self.assertIn("nft flush set inet openthinrdp tailscale_port", ran)

    def test_a_name_and_a_full_disk_leave_the_hosts_file(self) -> None:
        hosts = self.dir / "hosts"
        hosts.write_text("127.0.0.1\tlocalhost\n")
        check = mock.Mock(values={"HOSTNAME": "thin-9", "DOMAIN": "example.test"})

        def full(*_: object) -> None:
            raise OSError(28, "No space left on device")

        with (
            mock.patch.object(settings_apply, "HOSTS", hosts),
            mock.patch.object(settings_apply, "secrets", return_value=[]),
            mock.patch.object(settings_apply.shell, "succeeds", return_value=True),
            mock.patch.object(settings_apply.shell, "code", return_value=0),
            mock.patch.object(files.os, "replace", full),
        ):
            self.assertEqual(settings_apply.put_to_use(check), ["hosts"])
        self.assertEqual(hosts.read_text(), "127.0.0.1\tlocalhost\n")


class Page(unittest.TestCase):
    """The Wi-Fi page when otrd ends it."""

    def test_the_wifi_of_before_comes_back_when_the_page_is_stopped(self) -> None:
        def stopped(_arguments: object) -> str:
            os.kill(os.getpid(), signal.SIGTERM)
            time.sleep(1)
            return "ok"

        before = signal.getsignal(signal.SIGTERM)
        self.addCleanup(signal.signal, signal.SIGTERM, before)
        radio: list[bool] = []

        def connect(_typed: object) -> str:
            with wifi_page._stopped("wlan0", True):
                return stopped(_typed)

        # a SIGTERM nobody takes would end the tests too: it is taken here when the page does not
        signal.signal(signal.SIGTERM, lambda *_: None)
        with (
            mock.patch.object(wifi_page, "radio", lambda nic, on: radio.append(on)),
            mock.patch.object(wifi_page, "_step"),
            mock.patch.object(wifi_page, "connect", connect),
            mock.patch.object(wifi_page, "_typed", return_value=["a", "b", ""]),
            mock.patch.object(sys, "stdin", mock.Mock()),
            mock.patch.object(sys, "stdout", mock.Mock()),
        ):
            self.assertRaises(SystemExit, wifi_page.main, ["connect"])
        self.assertEqual(radio, [False, True])

    def test_a_network_that_could_not_be_written_is_not_said_saved(self) -> None:
        asked = wifi_page._Join("Home", "0" * 64, {}, own=True, main=False, was_on=True)
        with (
            mock.patch.object(wifi_page, "add", return_value=True),
            mock.patch.object(wifi_page, "update", return_value=False),
            mock.patch.object(wifi_page.events, "event"),
        ):
            self.assertRaisesRegex(wifi_page.Ended, "^saveerror", wifi_page._keep, asked, mock.Mock())


class Sent(Room):
    def test_more_than_the_limit_is_refused_not_cut(self) -> None:
        for body, want, taken in (("x" * 100, "OK=ok", 1), ("x" * 201, "ERROR=", 0)):
            took: list[str] = []
            out = io.StringIO()
            stdin = mock.Mock(buffer=io.BytesIO(body.encode()))
            with mock.patch.object(sys, "stdin", stdin), mock.patch.object(sys, "stdout", out):
                vpn.receive(lambda sent: took.append(sent) or "ok", 200)
            self.assertIn(want, out.getvalue())
            self.assertEqual(len(took), taken)

    def test_one_public_key_of_the_site_at_a_time(self) -> None:
        sent = b"-----BEGIN PGP PUBLIC KEY BLOCK-----\n"
        with mock.patch.object(signed, "openpgp_fingerprints", return_value=["AA", "BB"]):
            self.assertRaisesRegex(Exception, "more than one public key", site_key._openpgp, sent)

    def test_every_kind_of_key_ssh_takes(self) -> None:
        line = "sk-ecdsa-sha2-nistp256@openssh.com AAAA someone"
        self.assertEqual(ssh_keys.well_formed(f"{line}\n".encode()), [line])

    def test_the_site_key_takes_no_command_that_only_looks_like_show(self) -> None:
        with mock.patch.object(signed, "site"), mock.patch.object(sys, "stderr", io.StringIO()):
            self.assertEqual(site_key.main(["show-anything"]), 2)


if __name__ == "__main__":
    unittest.main()
