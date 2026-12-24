"""What the device is and does, for the values of the status: whatever more than one of them needs is read once."""

import socket
from functools import cached_property
from pathlib import Path

from .. import conf, device, files, hardware, net, paths, secret, shell

UNATTENDED = Path("/var/log/unattended-upgrades/unattended-upgrades.log")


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
    def unattended_log(self) -> str:
        return files.read(UNATTENDED) or ""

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
        """signin-key.sh status: the TPM, its lockout, who is enrolled here (never a secret)."""
        return shell.output(paths.HOME / "signin-key.sh", "status")
