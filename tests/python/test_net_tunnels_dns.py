"""The tunnels: what is started, stopped, written and said by OpenVPN, Tailscale and the DNS of a tunnel."""

import contextlib
import io
import os
import stat
import unittest
from collections.abc import Iterator
from pathlib import Path
from typing import Any
from unittest import mock

from net_tunnels_room import Room
from otr.net import tunnel, vpn, wg
from recorder import settings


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
    def lock(self, wait: float) -> Iterator[bool]:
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
