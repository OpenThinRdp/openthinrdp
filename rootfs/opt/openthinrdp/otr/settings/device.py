"""What the check of the settings must know of the device itself: its name, its programs, its secrets."""

import os
import pwd
import re
import shutil
import socket
from functools import cached_property

from .. import conf, files, paths, secret, shell


def started_by_kiosk() -> bool:
    """This program was asked by the kiosk account, through otrd."""
    try:
        return os.getuid() == 0 and os.environ.get("SUDO_UID") == str(pwd.getpwnam(paths.KIOSK_USER).pw_uid)
    except KeyError:
        return False


class Device:
    def __init__(self, *, for_kiosk: bool = False) -> None:
        self.from_kiosk = for_kiosk  # who asks: the kiosk account may change less than root

    @cached_property
    def hostname(self) -> str:
        return socket.gethostname()

    @cached_property
    def has_wpa(self) -> bool:
        return shutil.which("wpa_supplicant") is not None

    @cached_property
    def browsers(self) -> list[str]:
        """Those its processor can have."""
        return shell.call("common browsers", 'bro_names "$(otr_arch)"').stdout.decode().split()

    @property
    def eap_password(self) -> str:
        return (secret.Secret("eap-password").read() or "").split("\n")[0]

    @property
    def folder_login(self) -> str:
        """The file with the account of the management folder, as mount.cifs reads it."""
        return secret.Secret("smb.cred").read() or ""

    @property
    def folder_password(self) -> str:
        return conf.parse(self.folder_login).get("password", "")

    @cached_property
    def _wifi_keys(self) -> dict[str, str]:
        """The key of each network of the Wi-Fi file, by the name as it is written there (in quotes, or in hex)."""
        keys: dict[str, str] = {}
        for block in re.findall(r"network=\{(.*?)\n\s*\}", secret.Secret("wifi.conf").read() or "", re.DOTALL):
            lines = dict(line.strip().partition("=")[::2] for line in block.split("\n"))
            if lines.get("psk"):
                keys.setdefault(lines.get("ssid", ""), lines["psk"])
        return keys

    def wifi_key(self, network: str) -> str:
        return self._wifi_keys.get(f'"{network}"') or self._wifi_keys.get(files.to_bytes(network).hex(), "")
