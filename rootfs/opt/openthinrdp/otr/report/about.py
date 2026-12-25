"""What the device is and does, for the values of the status: whatever more than one of them needs is read once."""

import re
import socket
from functools import cached_property
from pathlib import Path

from .. import conf, device, files, hardware, net, paths, secret, shell

UNATTENDED = Path("/var/log/unattended-upgrades/unattended-upgrades.log")


def unattended(log: str) -> tuple[str, str]:
    """The last real run of unattended-upgrades and the last one that installed something (dry runs do not count)."""
    check, installed = "never", "never"
    for run in re.split(r"(?=^.*Starting unattended upgrades script)", log, flags=re.MULTILINE):
        if "Starting unattended upgrades script" not in run or "dry-run" in run:
            continue
        day, clock = run.split()[:2]
        check = f"{day} {clock[:8]}"
        said = re.findall(r"^.*Packages that will be upgraded:(.*)$", run, re.MULTILINE)
        if said and (count := len(said[-1].split())):
            installed = f"{check} ({count} packages)"
    return check, installed


class Facts:
    def __init__(self) -> None:
        self.settings = conf.Layers()
        self.name = socket.gethostname()
        self.network = hardware.network()
        self.model = hardware.model()
        self.nic = self.network.main
        self.address = net.address(self.nic)
        self.gateway, routed = hardware.route()
        # no address on the main adapter: the one of the default route (the device is reachable there)
        if not self.address and (address := net.address(routed)):
            self.nic, self.address = routed, address

    @cached_property
    def unattended(self) -> tuple[str, str]:
        return unattended(files.read(UNATTENDED) or "")

    @cached_property
    def journal_errors(self) -> list[str]:
        """Of this start."""
        asked = shell.run("journalctl", "-b", "-p", "err", "--no-pager", "-q")
        if asked.returncode:  # not "no error"
            raise OSError("journalctl did not answer")
        return files.lines(asked.stdout)

    @staticmethod
    def kiosk(name: str, last: int) -> str:
        """The first line of what the kiosk left in a file of its own."""
        return device.kiosk_file(name, last).partition("\n")[0]

    @cached_property
    def credentials(self) -> Path:
        """The file with the account of the management folder."""
        return secret.Secret("smb.cred").path()

    @cached_property
    def folder_login(self) -> str:
        return files.read(self.credentials) or ""

    @cached_property
    def session_user(self) -> str | None:
        return device.session()

    @property
    def in_session(self) -> bool:
        return self.session_user is not None

    @cached_property
    def signin(self) -> str:
        """The TPM, its lockout, who is enrolled here (never a secret)."""
        return shell.output(paths.HOME / "run", "signin", "status")
