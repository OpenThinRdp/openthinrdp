"""A secret of the device: the account of the management folder, the Wi-Fi keys, the SSH host keys, the VPN key and
profile, the 802.1X password and key, the password remembered, the key of the secrets of the management folder.

With a TPM 2.0 (and TPM_SECRETS=on, the default) they are kept encrypted with a key that never leaves it
(systemd-creds, no PCRs: a firmware update or a Secure Boot change does not lose them) and decrypted into memory: a disk
taken out of the device gives nothing. Else they are files of root. A secret never goes on a command line or in a
log."""

import shutil
import time
from dataclasses import dataclass
from pathlib import Path

from . import conf, events, files, paths, shell
from .settings import central, kinds, schema

SEALED = paths.ETC / "sealed"  # encrypted by the TPM
MEMORY = paths.RUN / "openthinrdp/secrets"  # decrypted
SSH = Path("/etc/ssh")
HOST_KEYS = tuple(f"ssh_host_{kind}_key" for kind in ("ed25519", "ecdsa", "rsa"))
# where each secret is without a TPM
PLAIN = {
    "smb.cred": paths.ETC / "smb.cred",
    "wifi.conf": Path("/etc/wpa_supplicant/openthinrdp-wifi.conf"),
    "wifi-known": paths.ETC / "wifi-known",
    **{key: SSH / key for key in HOST_KEYS},
    "vpn-wg.key": paths.ETC / "vpn/wg.key",
    "vpn-wg.psk": paths.ETC / "vpn/wg.psk",
    "vpn-openvpn.conf": paths.ETC / "vpn/openvpn.conf",
    "vpn-openvpn.auth": paths.ETC / "vpn/openvpn.auth",
    "eap-password": paths.ETC / "dot1x/password",
    "eap-client.key": paths.ETC / "dot1x/client.key",
    "rdp-login": paths.ETC / "rdp-login",
    "proxy-password": paths.ETC / "proxy-password",
    "settings.key": paths.ETC / "settings.key",
}
# these keep their usual path, a link to the copy in memory: what reads them (the network above all) does not change
LINKED = ("smb.cred", "wifi.conf", "eap-client.key")
WAITS = (0, 2, 5)  # a TPM may answer late or fail once, a firmware TPM still busy at power on
GIVEN_UP = 3  # starts in a row
TPM_LONGEST = 60  # seconds a TPM may take to answer
SILENT = 600  # seconds one that did not is not asked again: one wait at a start, not one for each secret
_silent_until = 0.0


def creds(*arguments: str, data: bytes = b"") -> bytes | None:
    """What systemd-creds gives for DATA, None when it fails or does not answer. Secrets go through pipes only."""
    global _silent_until
    if time.monotonic() < _silent_until:
        return None
    sent = data.decode(files.ENCODING, files.ERRORS)
    done = shell.run("systemd-creds", *arguments, stdin=sent, timeout=TPM_LONGEST)
    if done.returncode == shell.TOO_LONG:
        _silent_until = time.monotonic() + SILENT
        events.event(f"TPM: no answer in {TPM_LONGEST} s, not asked again for {SILENT // 60} minutes")
    return files.to_bytes(done.stdout) if done.returncode == 0 else None


def setting() -> str:
    """TPM_SECRETS, "on" or "off". The files of the folder first: their last copies count before they are applied, so
    that a folder that says off keeps every device out of the TPM from the first start."""
    given: dict[str, str] = {}
    for copy in central.copies().values():
        given |= {key: value for key, value in central.parse(copy).items() if value}
    known = schema.load()
    typed = given.get("TPM_SECRETS") or conf.Layers().get("TPM_SECRETS")
    return kinds.choice(known, known.settings["TPM_SECRETS"], typed)[0] if typed else "on"  # nothing said: the default


def tpm() -> bool:
    """A TPM 2.0 that systemd can use: firmware, driver, device and libraries."""
    there = shutil.which("systemd-creds") is not None
    return there and shell.succeeds("systemd-analyze", "has-tpm2", timeout=TPM_LONGEST)


def enabled() -> bool:
    return setting() != "off" and tpm()


@dataclass(frozen=True)
class Secret:
    name: str

    @property
    def plain(self) -> Path:
        return PLAIN[self.name]

    @property
    def _cred(self) -> Path:
        return SEALED / f"{self.name}.cred"

    @property
    def _memory(self) -> Path:
        return MEMORY / self.name

    @property
    def _fails(self) -> Path:
        """The starts in a row the TPM did not give it back: of the sealed file, gone with it."""
        return SEALED / f"{self.name}.fails"

    def sealed(self) -> bool:
        return self._cred.is_file() and self._cred.stat().st_size > 0

    def path(self) -> Path:
        """The file to read it from. It may not be there."""
        if not self.sealed():
            return self.plain
        if not self._memory.is_file() or not self._memory.stat().st_size:
            self._unseal()
        return self._memory

    def unreadable(self) -> bool:
        """There is one and the TPM does not give it back now: nothing is made or written over it."""
        return (self.sealed() or self.plain.is_file()) and self.read() is None

    def read(self) -> str | None:
        return files.read(self.path())

    def keep(self, text: str) -> bool:
        """In the TPM when enabled, else a file of root. False: not written, what was there stays."""
        try:
            if enabled():
                if self._seal(text):
                    return True
            elif self.sealed() and setting() != "off":  # moved into it again at a start that it answers
                events.event(f"secret {self.name}: the TPM did not answer, kept in a root-only file")
        except OSError:
            pass
        return self._keep_plain(text)

    def _seal(self, text: str) -> bool:
        """Read back and compared before the plain file goes."""
        SEALED.mkdir(mode=0o700, parents=True, exist_ok=True)
        files.sync(SEALED.parent)
        new = SEALED / f"{self.name}.cred.new"
        data = files.to_bytes(text)
        # one writer of NEW at a time; the other holding it past its time is not waited for more
        with files.locked(SEALED / ".lock", 2 * TPM_LONGEST):
            return self._seal_as(new, data, text)

    def _seal_as(self, new: Path, data: bytes, text: str) -> bool:
        made = creds("encrypt", "--with-key=tpm2", "--tpm2-pcrs=", f"--name={self.name}", "-", str(new), data=data)
        if made is None or creds("decrypt", f"--name={self.name}", str(new), "-") != data:
            new.unlink(missing_ok=True)
            events.event(f"secret {self.name}: the TPM did not give it back correctly, kept in a root-only file")
            return False
        new.chmod(0o600)
        files.replace(new, self._cred)
        self._fails.unlink(missing_ok=True)
        self._remember(text)
        self._sealed()
        return True

    def _sealed(self) -> None:
        """No plain copy next to the sealed one: one made again by an upgrade is never used."""
        if self.name in LINKED:
            self._link()
        else:
            self.plain.unlink(missing_ok=True)

    def _keep_plain(self, text: str) -> bool:
        try:
            self.plain.parent.mkdir(parents=True, exist_ok=True)
            files.write(self.plain, text, 0o600)
        except OSError:
            return False
        for file in (self._cred, self._memory, self._fails):
            file.unlink(missing_ok=True)
        return True

    def forget(self) -> bool:
        """Gone from everywhere; False: there was none."""
        there = self.plain.exists() or self.plain.is_symlink() or self._cred.exists()
        for file in (self.plain, self._cred, self._memory, self._fails):
            file.unlink(missing_ok=True)
        return there

    def _unseal(self) -> bool:
        """Into memory. False: the TPM does not give it back (another TPM, or cleared)."""
        data = creds("decrypt", f"--name={self.name}", str(self._cred), "-")
        if data is None:
            return False
        self._remember(data.decode(files.ENCODING, files.ERRORS))
        return True

    def _remember(self, text: str) -> None:
        MEMORY.mkdir(mode=0o700, parents=True, exist_ok=True)
        files.write(self._memory, text, 0o600)

    def _link(self) -> None:
        if self.plain.is_symlink() and self.plain.readlink() == self._memory:
            return
        self.plain.parent.mkdir(parents=True, exist_ok=True)
        self.plain.unlink(missing_ok=True)
        self.plain.symlink_to(self._memory)

    def start(self, move: bool, back: bool) -> str:
        """At a start: what happened that the events say ("moved", "back", "retry", "lost" or nothing)."""
        if not self.sealed():
            if move and self.plain.is_file() and not self.plain.is_symlink() and self.plain.stat().st_size:
                self.keep(files.old(self.plain))
                return "moved" if self.sealed() else ""
            return ""
        for wait in WAITS:
            time.sleep(wait)
            if self._unseal():
                break
        else:
            return self._failed()
        self._fails.unlink(missing_ok=True)
        if back:
            return "back" if self._keep_plain(files.old(self._memory)) else ""
        self._sealed()
        return ""

    def _failed(self) -> str:
        """Given up only after GIVEN_UP starts in a row: set aside, never tried again."""
        try:
            count = int(files.read(self._fails) or 0) + 1
        except ValueError:  # a file that cannot be read (bytes a power cut left) counts no start
            count = 1
        if count < GIVEN_UP:
            files.write(self._fails, f"{count}\n")
            return "retry"
        self._fails.unlink(missing_ok=True)
        self._cred.replace(SEALED / f"{self.name}.cred.unreadable")
        if self.name in LINKED:
            self.plain.unlink(missing_ok=True)
        return "lost"


SMB, WIFI, EAP_PASSWORD = Secret("smb.cred"), Secret("wifi.conf"), Secret("eap-password")
PROXY_PASSWORD = Secret("proxy-password")
SETTINGS_KEY = Secret("settings.key")  # opens the secrets of the management folder (sealed.py)


def mode() -> str:
    """What the status of the device says."""
    if any(Secret(name).sealed() for name in PLAIN):
        return "tpm"
    if setting() == "off":
        return "file (TPM_SECRETS=off)"
    return "tpm (nothing stored yet)" if tpm() else "file (no TPM)"
