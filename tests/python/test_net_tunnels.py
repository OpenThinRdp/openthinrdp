"""The tunnels: what is started, stopped, written and said by OpenVPN, Tailscale and the DNS of a tunnel."""

import contextlib
import io
import os
import stat
import tempfile
import unittest
from pathlib import Path
from typing import Any
from unittest import mock

import fakes
from otr.net import openvpn, tailscale, tunnel, vpn, wg
from recorder import Commands, settings


class Room(unittest.TestCase):
    def setUp(self) -> None:
        room = tempfile.TemporaryDirectory()
        self.addCleanup(room.cleanup)
        self.room = Path(room.name)
        self.ran = Commands()
        self.said: list[str] = []
        self.states: list[str] = []
        self.events: list[str] = []
        self.checked: list[str] = []
        self.patch(
            (openvpn.events, "event", self.events.append),
            (openvpn.shell, "checked", self.check),
        )

    def patch(self, *replaced: tuple[object, str, object]) -> None:
        fakes.patch_all(self, replaced)

    def check(self, done: Any) -> bool:
        self.checked.append(done.args)
        return not done.returncode


class OpenVpn(Room):
    def setUp(self) -> None:
        super().setUp()
        self.up, self.refused = self.room / "openvpn.up", self.room / "refused"
        self.profile = mock.Mock(**{"read.return_value": "client", "unreadable.return_value": False})
        self.account = mock.Mock(**{"read.return_value": "u\np\n", "unreadable.return_value": False})
        self.profile.path.return_value, self.account.path.return_value = "/p", "/a"
        self.active, self.installed, self.switched, self.code = False, True, False, 0
        self.dns: list[object] = []
        self.patch(
            (openvpn, "ROOM", self.room),
            (openvpn, "UP", self.up),
            (openvpn, "AUTH_REFUSED", self.refused),
            (openvpn, "STATE", self.room / "state"),
            (openvpn, "PROFILE", self.profile),
            (openvpn, "ACCOUNT", self.account),
            (openvpn, "run", self.ran),
            (openvpn, "say", self.states.append),
            (openvpn, "switched", lambda: self.switched),
            (openvpn, "dns_on", lambda *a: self.dns.append(a)),
            (openvpn, "dns_off", lambda: self.dns.append("off")),
            (openvpn.need, "install", lambda _: self.installed),
            (openvpn.shell, "active", lambda _: self.active),
            (openvpn.shell, "code", lambda *_: self.code),
        )

    def test_stopped_and_said_only_when_it_ran(self) -> None:
        stop = "systemctl stop openthinrdp-vpn.service"
        for code, up, failed, ran, dns, told in (
            (0, True, 0, [stop], ["off"], ["VPN: OpenVPN stopped"]),
            (0, False, 1, [stop], ["off"], []),
            (3, False, 0, [], [], []),
            (4, True, 0, [], ["off"], []),
            (1, False, 0, [stop], ["off"], ["VPN: OpenVPN stopped"]),
        ):
            with self.subTest(code=code, up=up, failed=failed):
                self.code = code
                self.ran.lines.clear()
                self.ran.answers["systemctl stop"] = (failed, "")
                del self.dns[:], self.events[:]
                if up:
                    self.up.write_text("tun0")
                openvpn.stop()
                self.assertEqual((self.ran.lines, self.dns, self.events), (ran, dns, told))
                self.assertFalse(self.up.exists())

    def start(self, **values: str) -> list[str]:
        self.ran.lines.clear()
        self.states.clear()
        openvpn.start(settings(values))
        return self.ran.lines

    def test_why_it_cannot_start(self) -> None:
        self.installed = False
        self.assertEqual((self.start(), self.states), ([], ["openvpn: openvpn could not be installed (no Internet?)"]))
        self.installed = True
        for secret in (self.profile, self.account):
            secret.unreadable.return_value = True
            self.assertEqual(
                (self.start(), self.states), ([], ["openvpn: profile or password not readable from the TPM"])
            )
            secret.unreadable.return_value = False
        self.profile.read.return_value = None
        said = ["openvpn: no profile (send it from the manager: VPN profile...)"]
        self.assertEqual((self.start(), self.states), ([], said))

    def test_made_again_only_when_routes_or_dns_change(self) -> None:
        start = "systemctl start --no-block openthinrdp-vpn.service"
        self.assertEqual(self.start(VPN_ROUTES="10.0.0.0/8", VPN_DNS="d"), [start])
        self.assertEqual(
            ((self.room / "openvpn.sig").read_text(), self.states), ("10.0.0.0/8|d", ["openvpn: connecting"])
        )
        self.active = True
        self.assertEqual((self.start(VPN_ROUTES="10.0.0.0/8", VPN_DNS="d"), self.states), ([], []))
        self.assertEqual(self.start(VPN_DNS="d"), [start.replace("start", "restart")])
        self.assertEqual(self.states, [])
        self.active = False
        self.assertEqual(self.start(VPN_DNS="d"), [start])  # not running: the same settings start it
        self.refused.write_text("")
        self.start()
        self.assertEqual(self.states, [])

    def test_not_taken_by_systemd_not_kept(self) -> None:
        self.ran.answers["systemctl start"] = (1, "")
        self.start()
        self.assertFalse((self.room / "openvpn.sig").exists())

    def test_the_dns_written_again_on_the_old_network(self) -> None:
        openvpn.check(settings({"DOMAIN": "ex.test"}))
        self.up.write_text("tun0 10.0.0.1 10.0.0.2\n")
        openvpn.check(settings({"DOMAIN": "ex.test"}))
        self.switched = True
        openvpn.check(settings({}))
        self.assertEqual(self.dns, [("tun0", ["10.0.0.1", "10.0.0.2"], "ex.test")])

    def test_the_status(self) -> None:
        self.assertEqual(openvpn.status(settings({})), "openvpn: down")
        (self.room / "state").write_text("openvpn: connecting\n")
        self.assertEqual(openvpn.status(settings({})), "openvpn: connecting")
        self.up.write_text("x")
        self.assertEqual(openvpn.status(settings({})), "openvpn: up")

    def test_the_command(self) -> None:
        command = openvpn.command(settings({}))
        self.assertEqual(command[:5], ["openvpn", "--config", "/p", "--auth-user-pass", "/a"])
        script = f"{openvpn.paths.HOME}/run net.vpn openvpn-"
        self.assertEqual(
            command[5:],
            ["--auth-nocache", "--auth-retry", "none", "--script-security", "2", "--up", script + "up", "--down"]
            + [script + "down", "--down-pre", "--status", str(self.room / "openvpn.status"), "30"],
        )
        self.account.read.return_value = None
        self.assertNotIn("--auth-user-pass", openvpn.command(settings({})))

    def serve(self, *lines: str) -> tuple[int, list[float]]:
        slept: list[float] = []
        tunnel_run = mock.MagicMock(returncode=7, stdout=iter([f"{line}\n" for line in lines]))
        tunnel_run.__enter__.return_value = tunnel_run
        with (
            mock.patch.object(openvpn.time, "sleep", slept.append),
            mock.patch.object(openvpn.time, "time", return_value=1_800_000_000),
            mock.patch.object(openvpn.subprocess, "Popen", return_value=tunnel_run) as started,
            contextlib.redirect_stdout(io.StringIO()) as shown,
        ):
            code = openvpn.serve(settings({}))
        self.shown, self.started = shown.getvalue(), started
        return code, slept

    def test_a_password_refused_is_tried_again_in_an_hour(self) -> None:
        self.assertEqual(self.serve("hello"), (7, []))
        how = self.started.call_args.kwargs  # lines of text, the errors among them
        self.assertEqual((how["text"], how["errors"], how["stderr"]), (True, "replace", openvpn.subprocess.STDOUT))
        self.assertEqual((self.shown, self.refused.exists(), self.events), ("hello\n", False, []))
        self.assertEqual(self.serve("x AUTH_FAILED y"), (7, []))
        self.assertTrue(self.refused.exists())
        self.assertEqual(self.events, ["VPN: OpenVPN user or password refused by the server: next try in an hour"])
        self.states.clear()
        self.assertEqual(self.serve(), (7, [3600]))
        self.assertFalse(self.refused.exists())
        when = openvpn.time.strftime("%H:%M", openvpn.time.localtime(1_800_003_600))
        self.assertTrue(self.states[0].startswith(f"openvpn: user or password refused by the server, next try {when}"))
        self.profile.read.return_value = ""
        self.assertEqual(self.serve(), (1, []))
        self.started.assert_not_called()

    def test_up_with_the_dns_the_server_pushes(self) -> None:
        pushed = {
            f"foreign_option_{n}": v for n, v in enumerate(("dhcp-option DNS 10.1.1.1", "dhcp-option DOMAIN x"), 1)
        }
        pushed.update(foreign_option_30="dhcp-option DNS 10.3.3.3", foreign_option_31="dhcp-option DNS 10.4.4.4")
        pushed.update(foreign_option_3="dhcp-option DNS", dev="tun3", ifconfig_local="10.8.0.2")
        openvpn.turned(settings({"DOMAIN": "ex.test"}), True, pushed)
        servers = ["10.1.1.1", "10.3.3.3"]
        self.assertEqual(self.dns, [("tun3", servers, "ex.test")])
        self.assertEqual((self.up.read_text(), self.states), ("tun3 10.1.1.1 10.3.3.3", ["openvpn: up"]))
        self.assertEqual(self.events, ["VPN: OpenVPN connected (tun3, 10.8.0.2)"])
        openvpn.turned(settings({"VPN_DNS": "9.9.9.9"}), True, {})
        self.assertEqual(self.dns[-1], ("tun0", ["9.9.9.9"], ""))
        openvpn.turned(settings({}), False, {})
        openvpn.turned(settings({}), False, {})  # down again, with nothing left
        self.assertEqual((self.dns[-1], self.up.exists()), ("off", False))
        self.assertEqual(
            (self.states[-1], self.events[-1]), ("openvpn: down, reconnecting", "VPN: OpenVPN disconnected")
        )

    def test_what_the_manager_sends(self) -> None:
        kept: list[tuple[object, str]] = []
        started: list[object] = []
        self.patch((openvpn, "keep", lambda *a: kept.append(a)), (openvpn, "start", started.append))
        self.refused.write_text("")
        restart = "systemctl restart --no-block openthinrdp-vpn.service"
        self.assertEqual(openvpn.account(settings({"VPN": "openvpn"}), "me\nsecret\nmore\n"), "auth")
        self.assertEqual(kept, [(self.account, "me\nsecret\n")])
        self.assertEqual((self.refused.exists(), self.ran.lines, self.checked), (False, [restart], [restart]))
        for wrong in ("me", "me\n", "\nsecret\n"):
            self.assertRaisesRegex(openvpn.Refused, "two lines", openvpn.account, settings({}), wrong)
        self.ran.lines.clear()
        on = settings({"VPN": "openvpn"})
        self.assertEqual(openvpn.profile(on, "\ufeffclient\nremote h 1 udp\n"), "profile")
        self.assertEqual((self.ran.lines, started), ([restart], [on]))
        self.assertIn("(h:1)", self.events[-1])
        self.assertEqual(openvpn.profile(settings({}), "client\n"), "profile")
        self.assertEqual(openvpn.profile(settings({}), "remote h\n"), "profile")
        self.assertEqual((len(self.ran.lines), len(started)), (1, 1))


class Tail(Room):
    def setUp(self) -> None:
        super().setUp()
        self.file = self.room / "tailscale"
        self.here, self.active, self.state = True, True, '{"BackendState": "Running"}'
        self.done: list[str] = []
        self.owned: list[object] = []
        self.repository = mock.Mock()
        self.patch(
            (tailscale, "run", self.run_it),
            (tailscale.paths, "TAILSCALE", self.file),
            (tailscale.paths, "KIOSK_USER", "root"),
            (tailscale.shutil, "which", lambda _: "/usr/bin/tailscale" if self.here else None),
            (tailscale.shutil, "chown", lambda path, group: self.owned.append((path, group))),
            (tailscale.shell, "active", lambda _: self.active),
            (tailscale.apt, "add", self.add),
            (tailscale.apt, "remove", lambda name: self.done.append(f"apt remove {name}")),
            (tailscale.events, "event", self.events.append),
            (tailscale, "_repository", lambda: self.repository),
            (tailscale.socket, "gethostname", lambda: "pc1"),
        )

    def add(self, name: str) -> None:
        self.done.append(f"apt add {name}: {self.file.read_text().strip()}")
        self.here = True

    def run_it(self, *command: object) -> Any:
        self.ran.answers["tailscale status --json"] = (0, self.state)
        return self.ran(*command)

    def acts(self) -> list[str]:
        return [line for line in self.ran.lines if not line.startswith(("tailscale status", "tailscale ip"))]

    def test_the_line_for_the_kiosk_only(self) -> None:
        tailscale._write("up x")
        self.assertEqual((self.file.read_text(), stat.S_IMODE(self.file.stat().st_mode)), ("up x\n", 0o640))
        self.assertEqual(self.owned, [(self.file, "root")])

    def test_what_the_state_says(self) -> None:
        self.ran.answers["tailscale ip -4"] = (0, "100.1.2.3\n100.9\n")
        for state, line, said in (
            ('{"BackendState": "Running"}', "up 100.1.2.3", "up 100.1.2.3"),
            (
                '{"BackendState": "NeedsLogin", "AuthURL": "https://l/a b<>"}',
                "signin https://l/ab",
                "sign in at https://l/ab",
            ),
            ('{"BackendState": "NeedsLogin"}', "signin ", "sign in at (link not ready yet)"),
            ('{"BackendState": "Stop<ped>"}', "other Stopped", "Stopped"),
            ("not json", "down", "down"),
        ):
            with self.subTest(state):
                self.state = state
                self.assertEqual(tailscale.line(), line)
                self.assertEqual(tailscale.status(settings({})), f"tailscale: {said}")
        self.here = False
        self.assertEqual(tailscale.line(), "notinstalled")
        self.assertIn("not installed (no Internet", tailscale.status(settings({})))

    def test_installed_when_turned_on(self) -> None:
        tailscale.install()
        self.assertEqual(self.done, [])
        self.here = False
        tailscale.install()
        self.assertEqual(self.done, ["apt add tailscale: installing"])
        self.repository.add.assert_called_once_with()
        self.assertEqual(self.events, ["Tailscale installed"])
        self.here = False
        self.patch((tailscale.apt, "add", mock.Mock(side_effect=tailscale.apt.Refused("no net"))))
        tailscale.install()
        self.assertEqual(self.events[-1], "Tailscale could not be installed: no net")

    def test_started_and_signed_in(self) -> None:
        opened = "nft add element inet openthinrdp tailscale_port { 41641 }"
        enable = "systemctl enable --now tailscaled.service"
        tailscale.start(settings({}))
        self.assertEqual((self.acts(), self.checked), ([opened, enable], [enable]))
        self.assertEqual(self.file.read_text(), "up \n")
        self.ran.lines.clear()
        self.state = '{"BackendState": "NeedsLogin"}'
        tailscale.start(settings({}))
        self.assertEqual(self.acts(), [opened, enable, "timeout 15 tailscale up --hostname=pc1 --timeout=10s"])
        self.here = False
        tailscale.start(settings({}))
        self.assertEqual(self.done[-1], "apt add tailscale: installing")
        self.patch((tailscale, "install", lambda: None))
        self.here = False
        self.ran.lines.clear()
        tailscale.start(settings({}))
        self.assertEqual((self.ran.lines, self.file.read_text()), ([], "notinstalled\n"))

    def test_the_check_opens_the_port_again(self) -> None:
        opened = "nft add element inet openthinrdp tailscale_port { 41641 }"
        tailscale.check(settings({}))
        self.assertEqual((self.acts(), self.file.read_text()), ([opened], "up \n"))
        started: list[object] = []
        self.patch((tailscale, "start", started.append))
        for active, state in ((False, self.state), (True, '{"BackendState": "Stopped"}')):
            self.active, self.state = active, state
            tailscale.check(settings({}))
        self.assertEqual(len(started), 2)

    def test_removed_when_turned_off(self) -> None:
        flush = "nft flush set inet openthinrdp tailscale_port"
        disable = "systemctl disable --now tailscaled.service"
        self.file.write_text("x")
        tailscale.stop()
        self.assertEqual((self.ran.lines, self.checked), ([flush, "tailscale down", disable], [disable]))
        self.assertEqual((self.done, self.file.exists()), (["apt remove tailscale"], False))
        self.repository.remove.assert_called_once_with()
        self.assertEqual(self.events, ["Tailscale removed (turned off)"])
        self.active = False
        self.ran.lines.clear()
        self.patch((tailscale.apt, "remove", mock.Mock(side_effect=tailscale.apt.Refused("busy"))))
        tailscale.stop()
        self.assertEqual((self.ran.lines, self.events[-1]), ([flush], "Tailscale could not be removed: busy"))
        self.repository.remove.assert_called_once_with()
        self.here = False
        self.ran.lines.clear()
        tailscale.stop()
        self.assertEqual(self.ran.lines, [flush])


class Dns(Room):
    def setUp(self) -> None:
        super().setUp()
        self.resolv, self.before = self.room / "resolv.conf", self.room / "var/resolv.before"
        self.switched, self.attributes = False, "----i------ x"
        self.wrote: list[str] = []
        self.patch(
            (tunnel, "RESOLV", self.resolv),
            (tunnel, "RESOLV_BEFORE", self.before),
            (tunnel, "ROOM", self.room / "run/vpn"),
            (tunnel, "STATE", self.room / "state"),
            (tunnel, "run", self.run_it),
            (tunnel, "switched", lambda: self.switched),
            (tunnel.files, "write_mountable", self.write),
        )

    def run_it(self, *command: object) -> Any:
        self.ran.answers["lsattr"] = (0, self.attributes)
        return self.ran(*command)

    def write(self, path: Path, text: str) -> None:
        self.wrote.append(text)
        path.write_text(text)

    def test_one_at_a_time_in_a_room_of_root(self) -> None:
        old = os.umask(0)
        self.addCleanup(os.umask, old)
        for _ in range(2):
            with tunnel.lock(0) as mine:
                self.assertTrue(mine)
        self.assertEqual(stat.S_IMODE((self.room / "run/vpn").stat().st_mode), 0o700)
        tunnel.say("up")
        self.assertEqual((self.room / "state").read_text(), "up\n")

    def test_resolved_is_told(self) -> None:
        self.switched = True
        tunnel.dns_on("tun0", [], "x")
        self.assertEqual(self.ran.lines, [])
        tunnel.dns_on("tun0", ["a", "b"], "ex.test")
        tunnel.dns_on("tun0", ["a"], "")
        self.assertEqual(
            self.ran.lines,
            [
                "resolvectl dns tun0 a b",
                "resolvectl domain tun0 ex.test",
                "resolvectl dns tun0 a",
                "resolvectl domain tun0",
            ],
        )
        self.assertEqual(self.checked, self.ran.lines)

    def test_in_front_of_resolv_conf_on_the_old_network(self) -> None:
        before = "search old.test\nnameserver 1\nnameserver 2\nnameserver 3\n"
        self.resolv.write_text(before)
        tunnel.dns_on("tun0", ["9", "1"], "ex.test")
        wanted = "# OpenThinRDP VPN\nsearch ex.test old.test\nnameserver 9\nnameserver 1\nnameserver 2\n"
        self.assertEqual((self.resolv.read_text(), self.before.read_text()), (wanted, before))
        lines = [f"lsattr -d {self.resolv}", f"chattr -i {self.resolv}", f"chattr +i {self.resolv}"]
        self.assertEqual(self.ran.lines, lines)
        tunnel.dns_on("tun0", ["9", "1"], "ex.test")  # already so
        self.assertEqual((len(self.wrote), self.before.read_text()), (1, before))
        self.attributes = "-" * 20 + " /i"
        self.ran.lines.clear()
        tunnel.dns_off()
        self.assertEqual((self.resolv.read_text(), self.before.exists()), (before, False))
        self.assertEqual(self.ran.lines, lines[:1])
        tunnel.dns_off()
        self.assertEqual(len(self.wrote), 2)

    def test_a_resolv_conf_written_by_another_is_left(self) -> None:
        self.before.parent.mkdir()
        self.before.write_text("old")
        self.resolv.write_text("of dhcp")
        tunnel.dns_off()
        self.assertEqual((self.resolv.read_text(), self.before.exists(), self.wrote), ("of dhcp", False, []))


class Apply(Room):
    def setUp(self) -> None:
        super().setUp()
        self.kinds = {name: mock.Mock() for name in ("tailscale", "openvpn", "wireguard")}
        self.mine = True
        self.done: list[str] = []
        self.patch(
            (vpn, "KINDS", self.kinds),
            (vpn, "lock", self.lock),
            (vpn, "STATE", self.room / "state"),
            (vpn, "ROOM", self.room / "vpn"),
            (vpn, "dns_off", lambda: self.done.append("dns off")),
            (vpn.events, "event", self.events.append),
        )

    @contextlib.contextmanager
    def lock(self, wait: float):
        self.done.append(f"lock {wait}")
        yield self.mine

    def test_the_others_down_the_wanted_one_up(self) -> None:
        self.assertEqual(vpn.apply(settings({"VPN": "openvpn"})), 0)
        calls = {name: [c[0] for c in kind.method_calls] for name, kind in self.kinds.items()}
        self.assertEqual(calls, {"tailscale": ["stop"], "openvpn": ["start"], "wireguard": ["stop"]})
        self.assertEqual(self.done, ["lock 300"])
        (self.room / "state").write_text("x")
        self.assertEqual(vpn.apply(settings({"VPN": "off"})), 0)
        self.assertEqual((self.done[-1], (self.room / "state").exists()), ("dns off", False))
        self.mine = False
        self.assertEqual(vpn.apply(settings({})), 1)
        self.assertEqual(self.events, ["VPN: the lock of the tunnel was not released in time, gave up"])

    def test_the_status_of_the_chosen_kind(self) -> None:
        self.kinds["wireguard"].status.return_value = "wireguard: up"
        self.assertEqual(vpn.status(settings({"VPN": "wireguard"})), "wireguard: up")
        self.assertEqual(vpn.status(settings({"VPN": "off"})), "off")

    def test_the_check_of_the_report(self) -> None:
        vpn.check(settings({"VPN": "wireguard"}))
        vpn.check(settings({"VPN": "off"}))
        self.kinds["wireguard"].check.assert_called_once()
        self.mine = False
        vpn.check(settings({"VPN": "wireguard"}))
        self.kinds["wireguard"].check.assert_called_once()
        self.assertEqual(self.done, ["lock 0"] * 3)

    def main(self, *arguments: str, read: object = "s") -> tuple[int, str]:
        out = io.StringIO()
        given = None if read is None else settings({"VPN": "off"})
        with (
            mock.patch.object(vpn.conf, "for_a_program", return_value=given),
            contextlib.redirect_stdout(out),
            contextlib.redirect_stderr(io.StringIO()),
        ):
            return vpn.main(list(arguments)), out.getvalue()

    def test_the_commands(self) -> None:
        turned: list[tuple[object, ...]] = []
        self.patch(
            (vpn.os, "getuid", lambda: 0),
            (vpn.openvpn, "turned", lambda *a: turned.append(a[1:2])),
            (vpn.openvpn, "serve", lambda _: 5),
            (vpn.wg, "public", lambda: "KEY"),
            (vpn, "receive", lambda take, limit: limit),
            (vpn, "apply", lambda _: 6),
        )
        old = os.umask(0)
        self.addCleanup(os.umask, old)
        for _ in range(2):
            self.assertEqual(self.main("status"), (0, "off\n"))
        self.assertEqual(stat.S_IMODE((self.room / "vpn").stat().st_mode), 0o700)
        self.assertEqual([self.main("pubkey"), self.main("apply")[0]], [(0, "KEY\n"), 6])
        self.assertEqual([self.main(what)[0] for what in ("profile", "auth", "psk")], [262144, 4096, 200])
        self.assertEqual(self.main("openvpn-run")[0], 5)
        self.assertEqual([self.main("openvpn-up", "tun0")[0], self.main("openvpn-down")[0]], [0, 0])
        self.assertEqual(turned, [(True,), (False,)])
        self.assertEqual(self.main("check"), (0, ""))
        self.assertEqual(self.done[-1], "lock 0")
        self.assertEqual(self.main("x")[0], 2)
        self.assertEqual(self.main("apply", read=None)[0], 1)
        self.assertEqual(turned, [(True,), (False,)])
        self.assertEqual(self.main("openvpn-down", read=None)[0], 1)
        self.assertEqual(turned, [(True,), (False,), (False,)])

    def test_not_root_no_room(self) -> None:
        self.patch((vpn.os, "getuid", lambda: 1000), (vpn.wg, "public", lambda: ""))
        self.assertEqual(self.main("pubkey"), (0, ""))
        self.assertFalse((self.room / "vpn").exists())


class WireGuard(Room):
    def test_the_last_answer_of_the_server(self) -> None:
        self.patch((wg, "run", self.ran))
        for code, out, when in ((0, "key 5", 5), (0, "key", 0), (1, "", None)):
            self.ran.answers["wg show"] = (code, out)
            self.assertEqual(wg._handshake(), when)


if __name__ == "__main__":
    unittest.main()
