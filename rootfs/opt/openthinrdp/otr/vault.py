"""run vault boot | host-keys [create]: the secrets of the device, as root.

The account of the management folder, the Wi-Fi keys, the SSH host keys, the VPN key and profile, the 802.1X password and key,
the password remembered. With a TPM 2.0 (and TPM_SECRETS=on, the default) they are kept encrypted with a key that never leaves
it (systemd-creds, no PCRs: a firmware update or a Secure Boot change does not lose them) and decrypted into memory: a disk
taken out of the device gives nothing. Else they are files of root. A secret never goes on a command line or in a log.

boot (openthinrdp-secrets.service, before the network and SSH): those of the TPM out into memory, the plain files of a device set
up before into the TPM, or back out of it with TPM_SECRETS=off. host-keys: sshd told where its keys are (exit 0: told anew);
with "create", keys made first when there is none.
"""
import re
import shutil
import subprocess
import sys
import time
from dataclasses import dataclass
from pathlib import Path

from . import conf, events, files, paths, shell

SEALED = paths.ETC / "sealed"                          # encrypted by the TPM
MEMORY = paths.RUN / "openthinrdp/secrets"             # decrypted
SSH = Path("/etc/ssh")
HOST_KEYS = ("ed25519", "ecdsa", "rsa")
SSHD = SSH / "sshd_config.d/00-openthinrdp-hostkeys.conf"
# where each secret is without a TPM
PLAIN = {
    "smb.cred": paths.ETC / "smb.cred",
    "wifi.conf": Path("/etc/wpa_supplicant/openthinrdp-wifi.conf"),
    "wifi-known": paths.ETC / "wifi-known",
    **{f"ssh_host_{kind}_key": SSH / f"ssh_host_{kind}_key" for kind in HOST_KEYS},
    "vpn-wg.key": paths.ETC / "vpn/wg.key",
    "vpn-wg.psk": paths.ETC / "vpn/wg.psk",
    "vpn-openvpn.conf": paths.ETC / "vpn/openvpn.conf",
    "vpn-openvpn.auth": paths.ETC / "vpn/openvpn.auth",
    "eap-password": paths.ETC / "dot1x/password",
    "eap-client.key": paths.ETC / "dot1x/client.key",
    "rdp-login": paths.ETC / "rdp-login",
}
# these keep their usual path, a link to the copy in memory: what reads them (the network above all) does not change
LINKED = ("smb.cred", "wifi.conf", "eap-client.key")
WAITS = (0, 2, 5)           # a TPM may answer late or fail once, a firmware TPM still busy at power on
GIVEN_UP = 3                # starts in a row


def creds(*arguments: str, data: bytes = b"") -> bytes | None:
    """What systemd-creds gives for DATA, None when it fails. Secrets go through pipes only."""
    done = subprocess.run(["systemd-creds", *arguments], input=data, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, check=False)
    return done.stdout if done.returncode == 0 else None


def setting() -> str:
    """TPM_SECRETS, "on" or "off". The central settings first: the last copies of the folder count before they are applied,
    so that a folder that says off keeps every device out of the TPM from the first start."""
    for name in ("central-host.conf", "central-common.conf"):
        text = (files.read(paths.STATE / name) or "").removeprefix("\ufeff").replace("\r", "")
        found = re.search(r"^[ \t]*TPM_SECRETS[ \t]*=[ \t]*([A-Za-z0-9]+)", text, re.MULTILINE)
        if found:
            value = found[1]
            break
    else:
        value = conf.Layers().get("TPM_SECRETS")
    return "off" if value.lower() in ("off", "no", "false", "0") else "on"


def tpm() -> bool:
    """A TPM 2.0 that systemd can use: firmware, driver, device and libraries."""
    return shutil.which("systemd-creds") is not None and shell.succeeds("systemd-analyze", "has-tpm2")


def enabled() -> bool:
    return setting() != "off" and tpm()


@dataclass(frozen=True)
class Secret:
    name: str

    @property
    def plain(self) -> Path:
        return PLAIN[self.name]

    @property
    def cred(self) -> Path:
        return SEALED / f"{self.name}.cred"

    @property
    def memory(self) -> Path:
        return MEMORY / self.name

    def sealed(self) -> bool:
        return self.cred.is_file() and self.cred.stat().st_size > 0

    def path(self) -> Path:
        """The file to read it from. It may not be there."""
        if not self.sealed():
            return self.plain
        if not self.memory.is_file() or not self.memory.stat().st_size:
            self.unseal()
        return self.memory

    def read(self) -> str | None:
        return files.read(self.path())

    def keep(self, text: str) -> bool:
        """In the TPM when enabled, else a file of root. False: not written, what was there stays."""
        return (enabled() and self.seal(text)) or self.keep_plain(text)

    def seal(self, text: str) -> bool:
        """Read back and compared before the plain file goes."""
        SEALED.mkdir(mode=0o700, parents=True, exist_ok=True)
        new = SEALED / f"{self.name}.cred.new"
        data = files.to_bytes(text)
        made = creds("encrypt", "--with-key=tpm2", "--tpm2-pcrs=", f"--name={self.name}", "-", str(new), data=data)
        if made is None or creds("decrypt", f"--name={self.name}", str(new), "-") != data:
            new.unlink(missing_ok=True)
            events.event(f"secret {self.name}: the TPM did not give it back correctly, kept in a root-only file")
            return False
        new.chmod(0o600)
        new.replace(self.cred)
        self.remember_in_memory(text)
        if self.name in LINKED:
            self.link()
        else:
            self.plain.unlink(missing_ok=True)
        return True

    def keep_plain(self, text: str) -> bool:
        try:
            self.plain.parent.mkdir(parents=True, exist_ok=True)
            files.write(self.plain, text, 0o600)
        except OSError:
            return False
        self.cred.unlink(missing_ok=True)
        self.memory.unlink(missing_ok=True)
        return True

    def forget(self) -> bool:
        """Gone from everywhere; False: there was none."""
        there = self.plain.exists() or self.plain.is_symlink() or self.cred.exists()
        for file in (self.plain, self.cred, self.memory):
            file.unlink(missing_ok=True)
        return there

    def unseal(self) -> bool:
        """Into memory. False: the TPM does not give it back (another TPM, or cleared)."""
        data = creds("decrypt", f"--name={self.name}", str(self.cred), "-")
        if data is None:
            return False
        self.remember_in_memory(data.decode(files.ENCODING, files.ERRORS))
        return True

    def remember_in_memory(self, text: str) -> None:
        MEMORY.mkdir(mode=0o700, parents=True, exist_ok=True)
        files.write(self.memory, text, 0o600)

    def link(self) -> None:
        if self.plain.is_symlink() and self.plain.readlink() == self.memory:
            return
        self.plain.parent.mkdir(parents=True, exist_ok=True)
        self.plain.unlink(missing_ok=True)
        self.plain.symlink_to(self.memory)

    def start(self, move: bool, back: bool) -> str:
        """At a start: what happened that the events say ("moved", "back", "retry", "lost" or nothing)."""
        if not self.sealed():
            if move and self.plain.is_file() and not self.plain.is_symlink() and self.plain.stat().st_size:
                self.keep(files.read(self.plain) or "")
                return "moved" if self.sealed() else ""
            return ""
        fails = SEALED / f"{self.name}.fails"
        if not any(time.sleep(wait) or self.unseal() for wait in WAITS):
            return self.failed(fails)
        fails.unlink(missing_ok=True)
        if back:
            return "back" if self.keep_plain(files.read(self.memory) or "") else ""
        if self.name in LINKED:
            self.link()
        else:
            self.plain.unlink(missing_ok=True)      # a plain copy (keys made again by an upgrade) is never used
        return ""

    def failed(self, fails: Path) -> str:
        """Given up only after GIVEN_UP starts in a row: set aside, never tried again."""
        count = int((files.read(fails) or "0").strip() or 0) + 1
        if count < GIVEN_UP:
            fails.write_text(f"{count}\n")
            return "retry"
        fails.unlink(missing_ok=True)
        self.cred.replace(SEALED / f"{self.name}.cred.unreadable")
        if self.name in LINKED:
            self.plain.unlink(missing_ok=True)
        return "lost"


def mode() -> str:
    """What the status of the device says."""
    if any(Secret(name).sealed() for name in PLAIN):
        return "tpm"
    if setting() == "off":
        return "file (TPM_SECRETS=off)"
    return "tpm (nothing stored yet)" if tpm() else "file (no TPM)"


def sshd_told() -> bool:
    """sshd reads the host keys of the TPM from memory, through a file of its own. True: that file changed."""
    keys = [Secret(f"ssh_host_{kind}_key") for kind in HOST_KEYS]
    lines = "".join(f"HostKey {key.path()}\n" for key in keys if key.sealed())
    if not lines:
        if not SSHD.exists():
            return False
        SSHD.unlink()
        return True
    text = f"# OpenThinRDP (otr/vault.py): the host keys are kept in the TPM and read from memory\n{lines}"
    if files.read(SSHD) == text:
        return False
    SSHD.parent.mkdir(parents=True, exist_ok=True)
    files.write(SSHD, text)
    return True


def new_host_keys() -> None:
    shell.succeeds("ssh-keygen", "-A")
    if not enabled():
        return
    for kind in HOST_KEYS:
        key = Secret(f"ssh_host_{kind}_key")
        if text := files.read(key.plain):
            key.keep(text)


def host_keys(create: bool) -> bool:
    """The image has none (every device its own): CREATEd at first use. True: sshd was told anew."""
    if create and not any(SSH.glob("ssh_host_*_key")) and not any(SEALED.glob("ssh_host_*_key.cred")):
        new_host_keys()
    return sshd_told()


def at_boot() -> None:
    paths.LOG.mkdir(parents=True, exist_ok=True)
    MEMORY.mkdir(mode=0o700, parents=True, exist_ok=True)
    # The driver may still be loading. Waited for only when the firmware declares a TPM 2.0: most old thin clients have none
    if Path("/sys/firmware/acpi/tables/TPM2").exists() and not Path("/dev/tpmrm0").exists():
        shell.succeeds("udevadm", "wait", "--timeout=10", "/dev/tpmrm0")
    move, back = enabled(), setting() == "off"
    found: dict[str, list[str]] = {}
    for name in PLAIN:
        found.setdefault(Secret(name).start(move, back), []).append(name)
    said = {
        "moved": "secrets moved into the TPM: {} (plain files deleted; on flash memory old blocks may survive until overwritten)",
        "back": "secrets back to root-only files (TPM_SECRETS=off): {}",
        "retry": f"secrets not readable from the TPM at this start: {{}} (kept, tried again at the next start; given up after "
                 f"{GIVEN_UP} starts in a row)",
        "lost": "secrets NOT readable from the TPM: {} (TPM cleared or replaced, or the disk moved to another device): "
                "set them again",
    }
    for outcome, text in said.items():
        if names := found.get(outcome):
            events.event(text.format(" ".join(names)))
    sshd_told()             # sshd starts after this: it must already know where its keys are


def main(arguments: list[str]) -> int:
    match arguments:
        case ["boot"]:
            at_boot()
        case ["host-keys"]:
            return 0 if host_keys(False) else 1
        case ["host-keys", "create"]:
            return 0 if host_keys(True) else 1
        case _:
            print("usage: vault boot | host-keys [create]", file=sys.stderr)
            return 2
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
