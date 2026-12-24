"""The arguments of one connection, and the process."""

import asyncio
import unittest
from pathlib import Path

from fakes import Device
from otr import conf, device, freerdp, paths
from otr.freerdp import Client, Who, arguments, card_environment
from otr.redirect import Devices


class Arguments(Device):
    def of(
        self, desk: dict[str, object] | None = None, kind: str = "", devices: Devices = Devices(), **settings: str
    ) -> list[str]:
        self.settings(**settings)
        return arguments(
            conf.Layers(),
            Who("frank", "pw", kind=kind, person="7"),
            "b.example.test",
            self.desk(**(desk or {})),
            devices,
        )

    def test_network(self) -> None:
        udp, lan = ["/network:auto", "/multitransport:udp"], ["/network:lan", "-multitransport"]
        cases = (
            ({}, False, udp),
            ({}, True, lan),
            ({"TRANSPORT": "tcp"}, False, lan),
            ({"TRANSPORT": "udp"}, True, udp),
            ({"RDP_GATEWAY": "g", "TRANSPORT": "udp"}, False, ["/network:auto", "-multitransport"]),
            ({"RDP_GATEWAY": "g", "RDP_GATEWAY_USE": "detect"}, False, udp),
        )
        for settings, tcp_only, expected in cases:
            with self.subTest(settings, tcp_only=tcp_only):
                got = self.of({"tcp_only": tcp_only}, **settings)
                self.assertEqual([o for o in got if "network" in o or "multitransport" in o], expected)

    def test_udp_is_asked_only_of_a_freerdp_that_knows_the_option(self) -> None:
        # an older one prints its help and ends: no session at all
        cases = (
            ("3.34.2~udp.20261201.914868315+otr1", True),
            ("3.34.1+dfsg-1~bpo13+1", True),
            ("4.0.0", True),
            ("3.100.0", True),
            ("3.15.0+dfsg-2.1+deb13u3", False),
            ("3.33~udp", False),
            ("", False),
        )
        for version, udp in cases:
            with self.subTest(version):
                self.patch(device, "freerdp", lambda version=version: version)
                got = self.of()
                self.assertIn("/network:auto", got)
                self.assertEqual("/multitransport:udp" in got, udp)

    def test_a_pin_or_a_badge_uses_the_kerberos_of_the_image(self) -> None:
        # Debian trixie's (1.21) cannot sign in to a domain controller of Windows Server 2025
        self.patch(freerdp, "Path", lambda path: self.folder / path.lstrip("/"))
        run = Path("/run/kiosk")
        without = card_environment(run)
        self.assertEqual(without["KRB5_CONFIG"], "/run/kiosk/krb5-signin.conf")
        self.assertNotIn("LD_LIBRARY_PATH", without)
        library = self.folder / "usr/lib/openthinrdp/krb5/lib"
        library.mkdir(parents=True)
        self.assertEqual(card_environment(run)["LD_LIBRARY_PATH"], str(library))

    def test_each_setting_and_its_option(self) -> None:
        cases = (
            ({"DOMAIN": "EX"}, "/d:EX"),
            ({"LOAD_BALANCE_INFO": "tsv://x"}, "/load-balance-info:tsv://x"),
            ({"RDP_CERT": "ignore"}, "/cert:ignore"),
            ({"RDP_CERT": "verify"}, "/cert:deny"),
            ({"RDP_CERT": "tofu"}, "/cert:tofu"),
            ({"RDP_AUTH": "ntlm"}, "/auth-pkg-list:none,ntlm"),
            ({"RDP_AUTH": "kerberos"}, "/auth-pkg-list:none,kerberos"),
            ({"RDP_GFX": "AVC444"}, "/gfx:AVC444"),
            ({"RDP_KEYBOARD": "0x410"}, "/kbd:layout:0x410"),
            ({"SESSION_CLOSE_KEY": "F12"}, f"/action-script:{paths.HOME}/rdp-action.sh"),
            ({"SESSION_BAR": "on"}, "/floatbar:sticky:off,default:visible,show:fullscreen"),
            ({"RDP_GATEWAY": "g"}, "/gateway:g:g,type:auto,usage-method:direct"),
            ({"USB_MODE": "list", "USB_LOCAL": "1:2"}, "/drive:hotplug,*"),
        )
        for settings, option in cases:
            with self.subTest(settings):
                self.assertIn(option, self.of(**settings))
        plain = self.of(
            DOMAIN="",
            LOAD_BALANCE_INFO="",
            RDP_AUTH="",
            RDP_GFX="",
            RDP_KEYBOARD="",
            SESSION_BAR="off",
            SESSION_CLOSE_KEY="",
        )
        for start in (
            "/d:",
            "/load-balance-info",
            "/auth-pkg-list",
            "/gfx",
            "/kbd",
            "/floatbar",
            "/action-script",
            "/gateway",
            "/scale",
        ):
            self.assertFalse([o for o in plain if o.startswith(start)], start)
        self.assertFalse([o for o in self.of({"scale": 150}, RDP_EXTRA="/scale:140") if o.startswith("/scale-")])

    def test_the_size_of_the_camera(self) -> None:
        cases = (
            ("auto", "on", True, "1920x1080"),
            ("auto", "on", False, "1280x720"),
            ("auto", "off", True, "1280x720"),
            ("720p", "on", True, "1280x720"),
            ("1080p", "off", False, "1920x1080"),
            ("max", "off", False, "0"),
        )
        for most, engine, h264, size in cases:
            with self.subTest(most, engine=engine, h264=h264):
                got = self.of({"h264": h264}, CAMERA_MAX=most, CAMERA_HWACCEL=engine)
                self.assertEqual([o.rpartition(":")[2] for o in got if "rdpecam" in o], [size])

    def test_a_certificate_is_kerberos_only(self) -> None:
        got = self.of(kind="cert", RDP_AUTH="ntlm")
        self.assertIn("/auth-pkg-list:none,kerberos", got)
        self.assertIn("/sec:nla", got)
        self.assertIn(
            f"/smartcard-logon:cert:{self.folder}/etc/signin/p/7/cert.pem,key:{self.folder}/etc/signin/p/7/key.tss", got
        )

    def test_the_screens_and_the_devices(self) -> None:
        got = self.of(
            {"monitors": 2, "scale": 150, "h264": True},
            devices=Devices("/usb:auto", (), ("/dev/ttyS0",), True),
            CAMERA_HWACCEL="on",
            RDP_EXTRA="/a /b",
        )
        for option in (
            "/multimon",
            "/scale-desktop:150",
            "/scale-device:140",
            "/serial:COM1,/dev/ttyS0",
            "/usb:auto",
            "+multitouch",
        ):
            self.assertIn(option, got)
        self.assertTrue(any(o.endswith("maxres:1920x1080") for o in got))
        self.assertEqual(got[-2:], ["/a", "/b"])
        self.assertNotIn("/multimon", self.of({"monitors": 2, "apart": False}))
        self.assertNotIn("/drive:hotplug,*", self.of(USB_MODE="list"))


class Process(Device):
    def test_the_arguments_go_by_a_descriptor_and_the_end_comes_back(self) -> None:
        self.turns('e \'{"event": "connecting", "server": "a", "port": 1}\'\nexit 12\n')

        async def run() -> tuple[object, ...]:
            client = Client(self.run_folder / "kiosk.log")
            await client.start(["/p:secret"], {})
            said = [p.server async for p in client.events()]
            return said, (await client.wait()).code

        self.assertEqual(asyncio.run(run()), ([("a", 1)], 12))
        self.assertEqual(self.arguments_of(1), ["/p:secret"])


if __name__ == "__main__":
    unittest.main()
