"""What can leave a device without network or out of reach, a case each: the tunnels, the Wi-Fi and its page, the hosts
file."""

import os
import signal
import subprocess
import sys
import time
import unittest
from unittest import mock

from fakes import layers
from otr import files, secret
from otr.net import dot1x_port, openvpn, tailscale, vpn, wg, wifi, wifi_adapter, wifi_page
from otr.settings import apply as settings_apply
from test_traps import Room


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


if __name__ == "__main__":
    unittest.main()
