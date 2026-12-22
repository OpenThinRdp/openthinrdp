"""The arguments of one connection, and the process."""
import asyncio
import unittest

from fakes import Device
from otr import conf
from otr.freerdp import Client, Desk, Who, arguments
from otr.redirect import Devices


class Arguments(Device):
    def of(self, desk: dict[str, object] | None = None, kind: str = "", devices: Devices = Devices(), **settings: str) -> list[str]:
        self.settings(**settings)
        return arguments(conf.Layers(), Who("frank", "pw", kind=kind, person="7"), "b.example.test", self.desk(**(desk or {})), devices)

    def test_network(self) -> None:
        udp, lan = ["/network:auto", "/multitransport:udp"], ["/network:lan", "-multitransport"]
        cases = (({}, False, udp), ({}, True, lan), ({"TRANSPORT": "tcp"}, False, lan), ({"TRANSPORT": "udp"}, True, udp),
                 ({"RDP_GATEWAY": "g", "TRANSPORT": "udp"}, False, ["/network:auto", "-multitransport"]),
                 ({"RDP_GATEWAY": "g", "RDP_GATEWAY_USE": "detect"}, False, udp))
        for settings, tcp_only, expected in cases:
            with self.subTest(settings, tcp_only=tcp_only):
                got = self.of({"tcp_only": tcp_only}, **settings)
                self.assertEqual([o for o in got if "network" in o or "multitransport" in o], expected)

    def test_a_certificate_is_kerberos_only(self) -> None:
        got = self.of(kind="cert", RDP_AUTH="ntlm")
        self.assertIn("/auth-pkg-list:none,kerberos", got)
        self.assertIn("/sec:nla", got)
        self.assertIn(f"/smartcard-logon:cert:{self.folder}/etc/signin/p/7/cert.pem,key:{self.folder}/etc/signin/p/7/key.tss", got)

    def test_the_screens_and_the_devices(self) -> None:
        got = self.of({"monitors": 2, "scale": 150, "h264": True}, devices=Devices("/usb:auto", (), ("/dev/ttyS0",), True),
                      CAMERA_HWACCEL="on", RDP_EXTRA="/a /b")
        for option in ("/multimon", "/scale-desktop:150", "/scale-device:140", "/serial:COM1,/dev/ttyS0", "/usb:auto", "+multitouch"):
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
