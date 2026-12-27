"""The TPM 2.0 of the device, through tpm2-tools and the TPM provider of OpenSSL."""

import os
import re
import shutil
import subprocess
from pathlib import Path

from .. import files, hardware, paths, shell

DEVICE = Path("/dev/tpmrm0")
OPENSSL = {"OPENSSL_CONF": str(paths.HOME / "lib/openssl-tpm2.cnf"), "TPM2OPENSSL_TCTI": f"device:{DEVICE}"}
TOOLS = {"TPM2TOOLS_TCTI": f"device:{DEVICE}"}


LONGEST = 120  # seconds a program of the TPM may take: a mute one is not waited for
WRONG = "0x98e"  # TPM_RC_AUTH_FAIL: not the authorization, and counted


class Failed(Exception):
    """What it answered, whole in its argument; as text, short for the events."""

    def __str__(self) -> str:
        return " ".join(str(self.args[0]).split())[:200]


def there() -> bool:
    version = files.value(hardware.SYS / "class/tpm/tpm0/tpm_version_major")
    return DEVICE.is_char_device() and version == "2" and shutil.which("tpm2_hmac") is not None


def for_the_kiosk(needed: bool) -> None:
    """The FreeRDP of the kiosk uses a key in the TPM itself, so its account reaches the TPM only while somebody has
    one: an ACL on the device file alone, given and taken at once, and gone at the next start."""
    line = f"a+ {DEVICE} - - - - u:{paths.KIOSK_USER}:{'rw' if needed else '---'}\n"
    shell.checked(shell.run("systemd-tmpfiles", "--create", "-", stdin=line))


def _properties() -> str:
    """Failed when it did not answer: nothing said is not nothing set."""
    if not (said := shell.output("tpm2_getcap", "properties-variable", env=TOOLS)):
        raise Failed("the TPM did not answer")
    return said


def passwords() -> set[str]:
    """Of what one is set: "lockout", "endorsement", "owner"."""
    return set(re.findall(r"(\w+)AuthSet: *1", _properties()))


def wrong_ones() -> tuple[int, int, int]:
    """The wrong authorizations it counted, how many close it, the seconds until it forgets one."""
    found = {name: int(number, 16) for name, number in re.findall(r"TPM2_PT_(\w+): *(0x[0-9A-Fa-f]+)", _properties())}
    try:
        return found["LOCKOUT_COUNTER"], found["MAX_AUTH_FAIL"], found["LOCKOUT_INTERVAL"]
    except KeyError as why:
        raise Failed(f"the TPM does not say its {why}") from why


def run(*command: str | Path, typed: str = "") -> None:
    """A program that works with the TPM. What it is TYPED no list of processes shows."""
    try:
        done = subprocess.run(
            command,
            input=files.to_bytes(typed),
            stdout=subprocess.DEVNULL,
            stderr=subprocess.PIPE,
            check=False,
            timeout=LONGEST,
            env={**os.environ, **TOOLS, **OPENSSL},
        )
    except subprocess.TimeoutExpired:
        raise Failed(f"the TPM did not answer in {LONGEST} seconds") from None
    if done.returncode:
        raise Failed(done.stderr.decode(files.ENCODING, "replace"))


def primary(work: Path) -> Path:
    """The key above ours, in WORK: of the endorsement hierarchy, without a password and the same at every start."""
    key = work / "primary"
    run("tpm2_createprimary", "-Q", "-C", "e", "-g", "sha256", "-G", "ecc", "-c", key)
    return key


def seal(primary: Path, data: Path, authorization: Path, name: Path) -> None:
    """DATA in NAME.pub and NAME.priv, of use only in this TPM."""
    where = ("-u", f"{name}.pub", "-r", f"{name}.priv")
    run("tpm2_create", "-Q", "-C", primary, "-i", data, "-p", f"file:{authorization}", *where)


def load(primary: Path, name: Path, into: Path) -> None:
    run("tpm2_load", "-Q", "-C", primary, "-u", f"{name}.pub", "-r", f"{name}.priv", "-c", into)


def unseal(primary: Path, name: Path, authorization: Path, into: Path) -> bytes:
    """What seal() kept. INTO: a folder in memory."""
    load(primary, name, into / "sealed")
    run("tpm2_unseal", "-Q", "-c", into / "sealed", "-p", f"file:{authorization}", "-o", into / "opened")
    return (into / "opened").read_bytes()
