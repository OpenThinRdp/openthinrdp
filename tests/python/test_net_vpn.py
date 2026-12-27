"""The VPN: the command of OpenVPN, the DNS of a tunnel on the old network, what the manager may send, Tailscale."""

import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import fakes
from fakes import layers
from otr import secret
from otr.net import openvpn, render, tailscale, tunnel, vpn, wg

CLIENT = "client\nremote vpn.example.test 1194\n"
# what openvpn(8) has to run a program, load code, write a file or send the output elsewhere
DANGEROUS = [
    "script-security",
    "up",
    "down",
    "up-restart",
    "route-up",
    "route-pre-down",
    "ipchange",
    "iproute",
    "dns-updown",
    "tls-verify",
    "tls-export-cert",
    "tls-crypt-v2-verify",
    "auth-user-pass-verify",
    "client-connect",
    "client-disconnect",
    "client-crresponse",
    "learn-address",
    "plugin",
    "engine",
    "providers",
    "pkcs11-providers",
    "management",
    "management-client",
    "management-external-key",
    "config",
    "cd",
    "chroot",
    "tmp-dir",
    "daemon",
    "inetd",
    "syslog",
    "log",
    "log-append",
    "status",
    "writepid",
    "genkey",
    "ifconfig-pool-persist",
    "replay-persist",
    "port-share",
]


class Room(unittest.TestCase):
    def setUp(self) -> None:
        room = tempfile.TemporaryDirectory()
        self.addCleanup(room.cleanup)
        self.room = Path(room.name)
        self.said: list[str] = []
        fakes.patch_all(self, [(openvpn.events, "event", self.said.append)])
        fakes.patch_all(self, [(secret, "PLAIN", {name: self.room / name for name in secret.PLAIN})])
        fakes.patch_all(self, [(secret, "SEALED", self.room / "sealed")])
        fakes.patch_all(self, [(secret, "enabled", lambda: False)])
        fakes.patch_all(self, [(openvpn, "AUTH_REFUSED", self.room / "refused")])

    def kept(self, name: str) -> str | None:
        return secret.Secret(name).read()


class OpenVpn(Room):
    def test_routes_of_the_settings_as_openvpn_takes_them(self) -> None:
        command = openvpn.command(layers(VPN_ROUTES="10.1.0.0/16, 10.2.3.4"))
        self.assertEqual(command[3:9], ["--route", "10.1.0.0", "255.255.0.0", "--route", "10.2.3.4", "255.255.255.255"])
        self.assertNotIn("--auth-user-pass", command)

    def test_a_profile_of_a_client(self) -> None:
        for more in (
            "",
            "setenv opt block-outside-dns\nsetenv FORWARD_COMPATIBLE 1\nsetenv CLIENT_CERT 0\n",
            "# up /tmp/x\n; down /tmp/x\nverb 3 # up /tmp/x\nroute 10.0.0.0 255.0.0.0\n",
        ):
            with self.subTest(more):
                self.assertEqual(openvpn.profile(layers(), CLIENT + more), "profile")
                self.assertEqual(self.kept("vpn-openvpn.conf"), CLIENT + more)
                self.assertIn("(vpn.example.test:1194)", self.said[-1])
        self.assertRaisesRegex(openvpn.Refused, "not an OpenVPN", openvpn.profile, layers(), "dev tun\n")

    def test_a_profile_that_runs_or_writes_something_however_it_is_written(self) -> None:
        for option in DANGEROUS:
            for line in (
                f"{option} /tmp/x",
                f"\t--{option} /tmp/x",
                f"'{option}' /tmp/x",
                f'"{option}"/tmp/x',
                f"\\{option} /tmp/x",
                f"\f{option}\v/tmp/x",
                f"setenv opt {option} /tmp/x",
                f"\"setenv\" 'opt' {option} /tmp/x",
                option.capitalize(),
            ):
                self.refused(line)

    def test_a_variable_that_bash_would_run(self) -> None:
        for line in ("setenv BASH_ENV $(reboot)", "setenv PATH /tmp", "setenv LD_PRELOAD /tmp/x.so", "setenv"):
            self.refused(line)

    def refused(self, line: str) -> None:
        with self.subTest(line):
            self.assertRaisesRegex(openvpn.Refused, "runs commands", openvpn.profile, layers(), f"{CLIENT}{line}\n")
            self.assertIsNone(self.kept("vpn-openvpn.conf"))

    def test_routes_saved_with_zeros_in_front(self) -> None:
        command = openvpn.command(layers(VPN_ROUTES="198.051.100.000/24"))
        self.assertEqual(command[3:6], ["--route", "198.51.100.0", "255.255.255.0"])

    def test_account_and_shared_key(self) -> None:
        (self.room / "refused").touch()
        openvpn.account(layers(), "user\nsecret\n")
        self.assertEqual(self.kept("vpn-openvpn.auth"), "user\nsecret\n")
        self.assertFalse((self.room / "refused").exists())
        self.assertRaises(openvpn.Refused, openvpn.account, layers(), "user\n")
        key = "A" * 43 + "="
        wg.psk(layers(), f" {key}\n")
        self.assertEqual(self.kept("vpn-wg.psk"), key + "\n")
        self.assertRaises(wg.Refused, wg.psk, layers(), "short")
        wg.psk(layers(), "")
        self.assertIsNone(self.kept("vpn-wg.psk"))


class Written(Room):
    """What the manager sends is answered OK only when it is on the disk."""

    def test_nothing_is_said_received_that_was_not_written(self) -> None:
        (self.room / "file").write_text("")  # no folder can be made under a file
        fakes.patch_all(self, [(secret, "PLAIN", {name: self.room / "file" / name for name in secret.PLAIN})])
        sent = (
            (wg.psk, "A" * 43 + "=", wg.Refused),
            (openvpn.account, "user\nsecret\n", openvpn.Refused),
            (openvpn.profile, CLIENT, openvpn.Refused),
        )
        for take, text, refused in sent:
            with self.subTest(take.__name__):
                self.assertRaisesRegex(refused, "could not be written", take, layers(), text)
        self.assertEqual(self.said, [])

    def test_a_password_keeps_every_character(self) -> None:
        openvpn.account(layers(), "user\npa\u2028ss\x0cword\n")
        self.assertEqual(self.kept("vpn-openvpn.auth"), "user\npa\u2028ss\x0cword\n")


class Sealed(Room):
    def test_a_tpm_that_does_not_answer_makes_no_new_key(self) -> None:
        cred = self.room / "sealed/vpn-wg.key.cred"
        cred.parent.mkdir()
        cred.write_bytes(b"OLD")

        def tpm(action: str, *arguments: str, data: bytes = b"") -> bytes | None:
            if action == "encrypt":
                Path(arguments[-1]).write_bytes(data)
                return b""
            file = Path(arguments[-2])
            return file.read_bytes() if file.suffix == ".new" else None

        def run(*command: str, stdin: str | None = None) -> mock.Mock:
            return mock.Mock(stdout="NEWKEY\n", returncode=0)

        said: list[str] = []
        fakes.patch_all(
            self,
            (
                (secret, "enabled", lambda: True),
                (secret, "creds", tpm),
                (secret, "MEMORY", self.room / "memory"),
                (wg, "run", run),
                (wg.need, "install", lambda _name: True),
                (wg, "switched", lambda: True),
                (wg, "say", said.append),
                (wg.events, "event", self.said.append),
            ),
        )
        wg.start(layers(VPN_SERVER="vpn.example.test", VPN_SERVER_KEY="k", VPN_ADDRESS="10.0.0.2/32"))
        self.assertEqual(cred.read_bytes(), b"OLD")
        self.assertEqual(said, ["wireguard: key not readable from the TPM"])


class Kinds(Room):
    def test_the_others_stop_before_the_one_of_the_settings_starts(self) -> None:
        fakes.patch_all(self, [(tunnel, "ROOM", self.room)])
        fakes.patch_all(self, [(vpn, "STATE", self.room / "state")])
        done: list[str] = []
        for name, kind in vpn.KINDS.items():
            fakes.patch_all(self, [(kind, "stop", lambda name=name: done.append(f"{name} off"))])
            fakes.patch_all(self, [(kind, "start", lambda _, name=name: done.append(name))])
        for wanted, expected in (
            ("openvpn", ["tailscale off", "wireguard off", "openvpn"]),
            ("off", ["tailscale off", "openvpn off", "wireguard off"]),
        ):
            with self.subTest(wanted):
                done.clear()
                self.assertEqual(vpn.apply(layers(VPN=wanted)), 0)
                self.assertEqual(done, expected)
        self.assertEqual(vpn.status(layers(VPN="off")), "off")


class OldDns(Room):
    """Until the switch the servers of the tunnel go in front of resolv.conf, and come out again."""

    def test_in_front_and_back(self) -> None:
        resolv = self.room / "resolv.conf"
        resolv.write_text("search lan\nnameserver 192.0.2.1\nnameserver 192.0.2.2\n", encoding="utf-8")
        fakes.patch_all(self, [(tunnel, "RESOLV", resolv)])
        fakes.patch_all(self, [(tunnel, "RESOLV_BEFORE", self.room / "before")])
        fakes.patch_all(self, [(tunnel, "switched", lambda: False)])
        before = resolv.read_text(encoding="utf-8")
        for _ in range(2):
            tunnel.dns_on("tun0", ["10.8.0.1", "10.8.0.2"], "example.test")
        self.assertEqual(
            resolv.read_text(encoding="utf-8"),
            f"{tunnel.OURS}\nsearch example.test lan\nnameserver 10.8.0.1\nnameserver 10.8.0.2\nnameserver 192.0.2.1\n",
        )
        tunnel.dns_off()
        self.assertEqual(resolv.read_text(encoding="utf-8"), before)


class Tailscale(Room):
    def test_state(self) -> None:
        fakes.patch_all(self, [(tailscale.shutil, "which", lambda name: name)])
        for found, line, said in (
            (
                {"BackendState": "NeedsLogin", "AuthURL": "https://login.example.test/a b"},
                "signin https://login.example.test/ab",
                "tailscale: sign in at https://login.example.test/ab",
            ),
            ({}, "down", "tailscale: down"),
            ({"BackendState": "Starting"}, "other Starting", "tailscale: Starting"),
        ):
            with self.subTest(line), mock.patch.object(tailscale, "_state", return_value=found):
                self.assertEqual((tailscale.line(), tailscale.status(layers())), (line, said))

    def test_the_periodic_check_leaves_a_tailnet_that_is_up_alone(self) -> None:
        fakes.patch_all(self, [(tailscale.shutil, "which", lambda name: name)])
        fakes.patch_all(self, [(tailscale, "line", lambda: "up")])
        fakes.patch_all(self, [(tailscale, "_write", lambda text: None)])
        for state, again in (("Running", False), ("NeedsLogin", True)):
            ups: list[int] = []
            with (
                self.subTest(state),
                mock.patch.object(tailscale, "_state", return_value={"BackendState": state}),
                mock.patch.object(tailscale, "start", lambda _, ups=ups: ups.append(1)),
                mock.patch.object(tailscale.shell, "active", return_value=True),
            ):
                vpn.check(layers(VPN="tailscale"))
                self.assertEqual(bool(ups), again)


class AfterASwitchOff(Room):
    """The tunnel was up when the device was switched off: /run is empty, resolv.conf still has its servers."""

    def test_vpn_off_puts_back_what_is_kept_on_the_disk(self) -> None:
        self.assertEqual(tunnel.RESOLV_BEFORE.parent, tunnel.paths.STATE)
        resolv = self.room / "resolv.conf"
        resolv.write_text(f"{tunnel.OURS}\nnameserver 10.8.0.1\n")
        (self.room / "before").write_text("nameserver 192.0.2.1\n")
        fakes.patch_all(
            self,
            (
                (tunnel, "RESOLV", resolv),
                (tunnel, "RESOLV_BEFORE", self.room / "before"),
                (tunnel, "ROOM", self.room),
                (vpn, "STATE", self.room / "state"),
                *((kind, "stop", lambda: None) for kind in vpn.KINDS.values()),
            ),
        )
        vpn.apply(layers(VPN="off"))
        self.assertEqual(resolv.read_text(), "nameserver 192.0.2.1\n")


class Routes(unittest.TestCase):
    def test_the_bits_of_the_host_do_not_count_for_either_kind(self) -> None:
        settings = layers(VPN_ROUTES="010.1.2.3/24", VPN_ADDRESS="10.0.0.2/32")
        netdev, network = render.wireguard(settings, "k", "", "192.0.2.1:1")
        self.assertIn("AllowedIPs=10.1.2.0/24\n", netdev)
        self.assertIn("Destination=10.1.2.0/24\n", network)
        with mock.patch.object(openvpn.ACCOUNT.__class__, "read", lambda _: None):
            words = openvpn.command(settings)
        self.assertIn("--route 10.1.2.0 255.255.255.0", " ".join(words))


class Restarted(Room):
    def test_a_restart_systemd_refused_is_asked_again(self) -> None:
        def refused(*command: str, **_: object) -> subprocess.CompletedProcess[str]:
            return subprocess.CompletedProcess(command, 1, "", "no")

        fakes.patch_all(
            self,
            (
                (openvpn, "ROOM", self.room),
                (openvpn, "say", self.said.append),
                (openvpn, "run", refused),
                (openvpn.need, "install", lambda _: True),
                (openvpn.shell, "active", lambda _: True),
            ),
        )
        secret.Secret("vpn-openvpn.conf").keep(CLIENT)
        openvpn.start(layers())
        self.assertFalse((self.room / "openvpn.sig").exists())


if __name__ == "__main__":
    unittest.main()
