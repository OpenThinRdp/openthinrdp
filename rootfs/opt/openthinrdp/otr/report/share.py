"""The management folder, mounted for the time of a report: for root only (it holds the keys and passwords of the site,
and the files of every other device). Nothing is used from the folder itself: a copy of root is taken, checked and
used."""

import os
import shutil
import socket
import subprocess
import tempfile
import time
from fnmatch import fnmatchcase
from pathlib import Path
from types import TracebackType
from typing import Self

from .. import events, files, hardware, paths, shell, signed
from ..net import ports

MOUNT = Path("/run/openthinrdp-share")
BOOT_SECONDS = 180  # right after it the network may still be coming up
WAIT_FOR_SERVER = 30
LARGEST = 16 << 20  # bytes of a file of config\\


def mount(unc: str, where: Path, credentials: str | Path, *options: str) -> subprocess.CompletedProcess[str]:
    """A folder of the site: SMB 3 with NTLMv2, its files root's alone, 20 s at most. Its errors are in stdout."""
    given = ",".join(
        [
            *options,
            f"credentials={credentials}",
            "vers=3.0,sec=ntlmssp,uid=0,gid=0",
            "file_mode=0600,dir_mode=0700,iocharset=utf8",
        ]
    )
    return subprocess.run(
        ["timeout", "20", "mount", "-t", "cifs", unc, str(where), "-o", given],
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        encoding=files.ENCODING,
        errors=files.ERRORS,
        check=False,
    )


class Share:
    def __init__(self, unc: str, credentials: str | Path, log: Path) -> None:
        self.unc, self.credentials, self.log = unc.replace("\\", "/"), credentials, log
        self.root = MOUNT

    def _mount(self) -> None:
        said = mount(self.unc, MOUNT, self.credentials).stdout
        with self.log.open("ab") as log:
            log.write(files.to_bytes(said))

    def mounted(self) -> bool:
        return shell.succeeds("mountpoint", "-q", MOUNT)

    def __enter__(self) -> Self:
        MOUNT.mkdir(parents=True, exist_ok=True)
        if self.mounted():  # left by a run that was killed: maybe the folder of before MGMT_SHARE changed
            shell.done("umount", "-l", MOUNT)
        MOUNT.chmod(0o700)
        if float(hardware.read(hardware.PROC / "uptime").split()[0]) < BOOT_SECONDS:
            server = self.unc.removeprefix("//").partition("/")[0]
            end = time.monotonic() + WAIT_FOR_SERVER
            # no mount before it answers: without a network the kernel logs an error
            while ports.knock(server, 445, 3) != "open" and time.monotonic() < end:
                time.sleep(2)
        self._mount()
        self.private = tempfile.TemporaryDirectory(prefix="openthinrdp-take.", dir="/run")
        return self

    def __exit__(
        self, kind: type[BaseException] | None, value: BaseException | None, trace: TracebackType | None
    ) -> None:
        shell.done("umount", MOUNT)
        self.private.cleanup()

    def has(self, name: str) -> bool:
        return (self.root / name).is_file()

    def take(self, name: str) -> Path | None:
        """A private copy of a file, its signatures next to it; None when it, or a signature that is there, cannot be
        copied."""
        copy = Path(self.private.name) / name.replace("/", "_")
        signed.forget(copy)
        for suffix in signed.SUFFIXES:
            try:
                files.copy(self.root / f"{name}{suffix}", Path(f"{copy}{suffix}"), LARGEST)
            except OSError as e:
                if suffix and isinstance(e, FileNotFoundError):
                    continue  # no signature: the check says so
                with self.log.open("ab") as log:
                    log.write(files.to_bytes(f"{name}{suffix} not taken: {e.strerror}\n"))
                signed.forget(copy)
                return None
        return copy

    def put(self, source: Path, name: str) -> bool:
        """Whole files only, the manager reads them at any moment: a copy under another name, then one rename."""
        target = self.root / name
        new = Path(f"{target}.{socket.gethostname()}.new")  # others write the same name (SUMMARY.csv)
        # said once: a folder that is full or read-only stays so for every report
        mark = paths.STATE / f"not-written-{name.replace('/', '-')}"
        try:
            shutil.copyfile(source, new)
            os.replace(new, target)
        except OSError as e:
            new.unlink(missing_ok=True)
            events.once(mark, f"report: {name} not written in the management folder: {e.strerror}")
            return False
        events.once(mark, "")
        return True

    def names(self, folder: str, pattern: str = "*") -> list[str]:
        """The names in FOLDER of the management folder that match PATTERN, sorted; none when there is no such folder.
        OSError: it cannot be listed (Path.glob would call that empty)."""
        try:
            with os.scandir(self.root / folder) as entries:
                return sorted(entry.name for entry in entries if fnmatchcase(entry.name, pattern))
        except FileNotFoundError:
            return []
