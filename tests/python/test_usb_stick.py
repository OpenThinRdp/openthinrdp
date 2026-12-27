"""USB storage used here or by Windows, on a /sys made by hand and files in place of disks."""

import contextlib
import io
import json
import os
import unittest
from pathlib import Path
from typing import Any
from unittest import mock

from otr import files
from otr.usb import stick
from usb_room import MIB, Plugged


class Stick(Plugged):
    def setUp(self) -> None:
        super().setUp()
        self.mounted = {"sdb1": ["/media/DATA"], "sdc1": ["/run/live/medium"], "vg-root": ["/"], "sda1": ["/"]}
        for name, size in (("sda", 8), ("sdb", 8), ("sdc", 8), ("sdd", 1), ("sde", 8)):
            os.truncate(os.open(self.folder / name, os.O_CREAT | os.O_WRONLY), size * MIB)
        self.plug("1-1", "aaaa:bbbb", "08", disk="sdb")
        self.plug("1-2", "1234:5678", "08", disk="sdd")
        self.patch(stick, "LOCK", self.folder / "stick.lock")

    def part(self, name: str, *children: dict[str, Any]) -> dict[str, Any]:
        found = {"name": f"{self.folder}/{name}", "mountpoints": self.mounted.get(name, [None])}
        return found | ({"children": list(children)} if children else {})

    def lsblk(self, *_: str) -> str:
        def disk(
            name: str, tran: str, size: int, model: str, *children: dict[str, Any], kind: str = "disk"
        ) -> dict[str, Any]:
            return self.part(name, *children) | {"tran": tran, "type": kind, "size": size, "model": model}

        found = [
            disk("sdb", "usb", 8 * MIB, "Ultra Fit  ", self.part("sdb1")),
            disk("sda", "sata", 8 * MIB, "SSD", self.part("sda1")),
            disk("sdc", "usb", 8 * MIB, "Live", self.part("sdc1")),
            disk("sdd", "usb", MIB, "Tiny"),
            disk("sde", "usb", 8 * MIB, "Lvm", self.part("sde3", self.part("vg-root"))),
            disk("sr0", "usb", MIB, "DVD", kind="rom"),
            disk("sdf", "usb", 0, "Empty reader"),
        ]
        return json.dumps({"blockdevices": found})

    def succeeds(self, *command: object, timeout: float | None = None) -> bool:
        if command[0] == "umount" and "umount" not in self.refused:
            self.mounted.pop(Path(str(command[1])).name, None)
        return super().succeeds(*command)

    def ask(self, *words: str, sent: bytes = b"") -> tuple[int, str]:
        arguments = [w if w.isdigit() or i != 1 else f"{self.folder}/{w}" for i, w in enumerate(words)]
        with (
            contextlib.redirect_stdout(io.StringIO()) as out,
            mock.patch.object(stick.sys, "stdin", mock.Mock(buffer=io.BytesIO(sent))),
        ):
            return stick.main(arguments), out.getvalue().replace(f"{self.folder}/", "")

    def test_the_disks_offered(self) -> None:
        both = "sdb\t8388608\tUltra Fit\nsdd\t1048576\tTiny\n"
        self.assertEqual(self.ask("list"), (0, both))
        self.settings(USB_REDIRECT="1234:5678")
        self.assertEqual(self.ask("list"), (0, "sdb\t8388608\tUltra Fit\n"))
        self.assertEqual(self.ask("write", "sdd", "512")[0], 3)
        self.settings(USB_REDIRECT="1234:5678", USB_LOCAL="1234:5678")
        self.assertEqual(self.ask("list"), (0, both))

    def test_a_list_with_commas_is_read_as_one_with_spaces(self) -> None:
        self.settings(USB_REDIRECT="1234:5678,9999:0000")
        self.assertEqual(self.ask("list"), (0, "sdb\t8388608\tUltra Fit\n"))

    def test_one_write_at_a_time(self) -> None:
        with files.locked(stick.LOCK, 0):
            self.assertEqual(self.ask("write", "sdb", "512"), (6, "ERROR=another stick is being written\n"))

    def test_a_block_written_short_is_not_said_written(self) -> None:
        real = os.pwrite

        def short(disk: int, data: memoryview, where: int) -> int:
            return real(disk, data[:512], where)

        with mock.patch.object(stick.os, "pwrite", short):
            answer = self.ask("write", "sdb", str(MIB), sent=os.urandom(MIB + 512))
        self.assertEqual(answer, (5, "ERROR=writing sdb failed\n"))
        self.assertEqual((self.folder / "sdb").read_bytes()[:512], bytes(512))

    def test_written_and_read_back(self) -> None:
        for size in (MIB, 5 * MIB + 512):
            with self.subTest(size):
                body, table = os.urandom(size), os.urandom(512)
                self.assertEqual(self.ask("write", "sdb", str(size), sent=body + table), (0, "OK\n"))
                self.assertEqual((self.folder / "sdb").read_bytes()[: size + 512], table + body)
                digest = stick.hashlib.sha256(table + body).hexdigest()
                self.assertEqual(self.ask("sum", "sdb", str(size + 512)), (0, f"{digest}\n"))
        self.assertIn(f"{self.folder}/sdb (8388608 bytes) written by the manager", self.said[0])

    def test_refused(self) -> None:
        before = (self.folder / "sdb").read_bytes()
        for words, answer in (
            (("write", "sda", "512"), (3, "ERROR=sda is not a USB disk this device may write\n")),
            (("sum", "sdc", "512"), (3, "ERROR=sdc is not a USB disk this device may write\n")),
            (("write", "sdd", "1048576"), (4, "ERROR=the stick is too small\n")),
            (("write", "sdb", "1000"), (2, "ERROR=a size in sectors\n")),
            (("write", "sdb", "0"), (2, "ERROR=a size in sectors\n")),
            (("format",), (2, f"{stick.USAGE}\n")),
        ):
            with self.subTest(words):
                self.assertEqual(self.ask(*words), answer)
        self.refused = {"umount"}  # it says yes, and the partition is still mounted
        busy = (6, "ERROR=sdb is in use and cannot be unmounted\n")
        self.assertEqual(self.ask("write", "sdb", "512", sent=bytes(1024)), busy)
        self.assertEqual((self.folder / "sdb").read_bytes(), before)

    def test_an_input_that_stops_early_leaves_no_table(self) -> None:
        (self.folder / "sdb").write_bytes(b"\xff" * 8 * MIB)
        short = (5, f"ERROR=only 1000 of {MIB} bytes arrived for sdb\n")
        self.assertEqual(self.ask("write", "sdb", str(MIB), sent=os.urandom(1000)), short)
        self.assertEqual(self.ask("write", "sdb", str(MIB), sent=os.urandom(MIB + 100))[0], 5)
        self.assertEqual((self.folder / "sdb").read_bytes()[:512], bytes(512))


if __name__ == "__main__":
    unittest.main()
