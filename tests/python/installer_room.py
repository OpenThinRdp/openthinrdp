"""What the tests of test_installer*.py share."""

import json
import re
import shutil
import subprocess
from pathlib import Path
from typing import Any
from unittest import mock

from otr import texts
from otr.install import layout, ui

GIB = 1024**3


NOT_OF_IT = ("stty", "systemctl", "umount")  # the console, the restart, and what a restart undoes by itself


class Machine:
    """One disk, its partition table in memory, and every command an installation runs."""

    def __init__(self, folder: Path) -> None:
        self.disk, self.target, self.medium = folder / "sda", folder / "target", folder / "medium"
        self.disk.write_bytes(b"\xeb" * 512)
        (self.medium / "live").mkdir(parents=True)
        (self.medium / "live/firmware.squashfs").touch()
        (self.medium / "pool").mkdir()
        for name in ("grub-pc_2_amd64.deb", "grub-efi-amd64_2_amd64.deb"):
            (self.medium / "pool" / name).touch()
        self.table: dict[str, Any] | None = None
        self.labels: dict[str, str] = {}  # of the partitions with a file system
        self.in_esp: dict[str, str] = {}  # the files of the EFI partition that was there
        self.ran: list[str] = []
        self.typed: dict[str, str] = {}  # the answers given to chroot's programs
        self.missing = ""  # what install.finish says it could not do
        self.fail_at, self.count, self.deaf = -1, 0, False

    def windows(self, label: str = "gpt") -> None:
        """An EFI partition and a system, 4 GiB each, on a 40 GiB disk."""
        kinds = [layout.ESP, "EBD0A0A2"] if label == "gpt" else ["7"]
        self.table, self.labels = self.empty(label), {}
        for number, kind in enumerate(kinds, 1):
            node, size = f"{self.disk}{number}", 4 * GIB // 512
            self.table["partitions"].append(
                {"node": node, "start": 2048 + (number - 1) * size, "size": size, "type": kind}
            )
            self.labels[node] = "Windows"

    @staticmethod
    def empty(label: str) -> dict[str, Any]:
        usable = {"firstlba": 2048, "lastlba": 40 * GIB // 512 - 34} if label == "gpt" else {}
        return {"label": label, "sectorsize": 512, **usable, "partitions": []}

    def uuid(self, node: str) -> str:
        return f"uuid-{node.removeprefix(str(self.disk))}"

    def __call__(self, command: Any, **more: Any) -> "subprocess.CompletedProcess[Any]":
        words = [str(word) for word in command]
        self.ran.append(" ".join(words))
        code, out, err = 0, "", ""
        if words[0] not in NOT_OF_IT:
            self.count += 1
        if words[0] not in NOT_OF_IT and self.count - 1 == self.fail_at:
            code, err = 1, f"{words[0]}: broken\n"
        else:
            done = getattr(self, words[0].replace(".", "_"), lambda *_: None)(words, more.get("input") or "")
            code, out, err = done if isinstance(done, tuple) else (0, done or "", "")
        if not more.get("text"):
            return subprocess.CompletedProcess(words, code, out.encode(), err.encode())
        return subprocess.CompletedProcess(words, code, out, err)

    def sfdisk(self, words: list[str], script: str) -> object:
        if "--json" in words:
            if self.table is None:
                return 1, "", f"sfdisk: {self.disk}: does not contain a recognized partition table\n"
            return json.dumps({"partitiontable": self.table})
        if "--delete" in words:
            assert self.table
            gone = f"{self.disk}{words[-1]}"
            self.table["partitions"] = [p for p in self.table["partitions"] if p["node"] != gone]
            self.labels.pop(gone, None)
        elif "--activate" not in words and not self.deaf:
            self.write(script.splitlines())
        return ""

    def write(self, lines: list[str]) -> None:
        if lines[0] == "label: gpt":
            self.table, self.labels, lines = self.empty("gpt"), {}, lines[1:]
        assert self.table
        for line in lines:
            said = dict(re.findall(r'(\w+)="?([^,"]+)', line))
            parts = self.table["partitions"]
            number = next(n for n in range(1, 9) if f"{self.disk}{n}" not in [p["node"] for p in parts])
            start = int(said.get("start", max((p["start"] + p["size"] for p in parts), default=2048)))
            parts.append({**said, "node": f"{self.disk}{number}", "start": start, "size": 2048})

    def blkid(self, words: list[str], _: str) -> object:
        part = words[-1]
        if words[1] == "-t":
            found = [node for node in self.labels if words[2] == f"UUID={self.uuid(node)}"]
            return found[0] if found else (2, "", "")
        if part not in self.labels:
            return 2, "", ""
        if "UUID" in words:
            return self.uuid(part)
        return self.labels[part] if "LABEL" in words else "some\n"

    def mkfs_vfat(self, words: list[str], _: str) -> None:
        self.labels[words[-1]] = "OTR-EFI"

    def mkfs_ext4(self, words: list[str], _: str) -> None:
        self.labels[words[-1]] = words[words.index("-L") + 1]

    def e2label(self, words: list[str], _: str) -> None:
        self.labels[words[1]] = words[2]

    def mount(self, words: list[str], _: str) -> None:
        if words[1:3] == ["-o", "ro"]:
            for name, text in self.in_esp.items():
                file = Path(words[-1]) / name
                file.parent.mkdir(parents=True, exist_ok=True)
                file.write_text(text)

    def umount(self, words: list[str], _: str) -> None:
        if (there := Path(words[-1]) / "EFI").is_dir() and words[1] != "-R":
            shutil.rmtree(there)

    def unsquashfs(self, *_: object) -> None:
        shutil.rmtree(self.target, ignore_errors=True)
        for folder in ("etc/default", "var/lib/openthinrdp", "var/lib/dpkg/info", "tmp", "boot"):
            (self.target / folder).mkdir(parents=True)
        (self.target / "etc/default/keyboard").write_text('XKBMODEL="pc105"\nXKBLAYOUT="us"\n')

    def cp(self, words: list[str], _: str) -> None:
        Path(words[2]).touch()

    def findmnt(self, *_: object) -> str:
        return "/dev/sdz1\n"

    def chroot(self, words: list[str], stdin: str) -> str:
        if stdin:
            self.typed[words[-1]] = stdin
        return self.missing if "install.finish" in words else ""


def console_in_english() -> ui.Console:
    """The console of the installer, in English."""
    english = Path(__file__).parents[2] / "translations/en.txt"
    with mock.patch.object(texts.files, "read", lambda f: english.read_text(encoding="utf-8")):
        return ui.Console(texts.Texts("en"))
