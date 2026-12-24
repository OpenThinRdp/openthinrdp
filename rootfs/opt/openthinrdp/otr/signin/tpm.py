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


class Failed(Exception):
    """What it answered, whole in its argument; as text, short for the events."""

    def __str__(self) -> str:
        return " ".join(str(self.args[0]).split())[:200]


def there() -> bool:
    version = files.value(hardware.SYS / "class/tpm/tpm0/tpm_version_major")
    return DEVICE.is_char_device() and version == "2" and shutil.which("tpm2_hmac") is not None


def passwords() -> set[str]:
    """Of what one is set: "lockout", "endorsement", "owner"."""
    return set(re.findall(r"(\w+)AuthSet: *1", shell.output("tpm2_getcap", "properties-variable", env=TOOLS)))


def bank() -> str:
    """The hashes it keeps of the start of the device (PCR)."""
    for name in ("sha256", "sha1"):
        if re.search(r"\b7 *: *0x", shell.output("tpm2_pcrread", f"{name}:7", env=TOOLS)):
            return name
    raise Failed("the TPM keeps no PCR 7")


def run(*command: str | Path, typed: str = "") -> None:
    """A program that works with the TPM. What it is TYPED no list of processes shows."""
    done = subprocess.run(
        command,
        input=files.to_bytes(typed),
        stdout=subprocess.DEVNULL,
        stderr=subprocess.PIPE,
        check=False,
        env={**os.environ, **TOOLS, **OPENSSL},
    )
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
