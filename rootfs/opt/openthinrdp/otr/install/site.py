"""The files of the organization on the stick: the manager writes them after the image of the ISO, on a small partition
of their own (MBR type 0xda, no file system: Windows offers neither to open nor to format it), as a tar whose first
member is OPENTHINRDP-SITE. The card of a Raspberry Pi has one too (image/rpi/inside.sh).

run install.site: at the start of a live system or of a Raspberry Pi, before the secrets and the settings are read
(openthinrdp-site-stick.service), when the stick was written again. bring(): at the end of an installation.

Nothing on the stick is signed, and it can replace the update keys and the SSH keys let in: that is what it is for. Who
can plug one into the device decides what the device trusts: the stick is kept as the key of the organization."""

import hashlib
import io
import re
import tarfile
from pathlib import Path

from .. import device, events, files, paths, secret, shell
from ..settings import pin
from . import system
from .stick import disk_of, source_of

MARK = "OPENTHINRDP-SITE"
TYPE = 0xDA
MOST = 32 << 20  # bytes: the partition is 16 MiB
NAMES = re.compile(
    r"site\.conf|smb\.cred|update-key\.asc|update-key-mldsa\.pem|authorized_keys|ca/[A-Za-z0-9._-]{1,80}\.crt"
)
TAKEN = paths.STATE / "site-stick"  # the hash of what was taken last
PI = Path("/usr/local/sbin/openthinrdp-growroot")  # only in its image


def _is_site(part: str) -> bool:
    with open(part, "rb") as f:
        return f.read(100).rstrip(b"\0") == MARK.encode()


def partition(disk: str) -> Path | None:
    """The one of the site on DISK."""
    with open(disk, "rb") as f:
        table = f.read(512)
    for name in (system.ask("lsblk", "-lnpo", "NAME", disk) or "").split()[1:]:
        number = re.fullmatch("p?([1-4])", name.removeprefix(disk))
        if number and table[446 + 16 * (int(number[1]) - 1) + 4] == TYPE and _is_site(name):
            return Path(name)
    return None


def read(source: Path) -> bytes:
    """Once: what is checked and what is taken are the same bytes, whatever a stick answers the second time."""
    with source.open("rb") as f:
        return f.read(MOST + 1)


def unpack(data: bytes) -> dict[str, bytes] | None:
    """The files by name. None when anything in it is not a file of a site: a name of another kind, a link, a device."""
    try:
        with tarfile.open(fileobj=io.BytesIO(data), mode="r:") as tar:
            mark, *members = (member for member in tar if not (member.isdir() and member.name == "ca"))
            if mark.name != MARK or not all(m.isreg() and NAMES.fullmatch(m.name) for m in members):
                return None
            return {m.name: (tar.extractfile(m) or io.BytesIO()).read() for m in members}
    except (tarfile.TarError, ValueError):  # no tar, or an empty one
        return None


def _with_pin(site: bytes) -> bool:
    return any(line.startswith(f"{pin.KEY}=".encode()) for line in site.split(b"\n"))


def put(found: dict[str, bytes]) -> None:
    for name, content in found.items():
        target = paths.ETC / name
        if name == "smb.cred":  # of root alone, and the one in the TPM goes: the start of the secrets seals this one
            secret.Secret(name).forget()
        target.parent.mkdir(parents=True, exist_ok=True)
        # the SSH keys too: sshd reads them as otradmin
        files.write(target, content.decode(files.ENCODING, files.ERRORS), 0o600 if name == "smb.cred" else 0o644)
        # A PIN hash in it takes the place of the one before (settings/pin.py); without one there is no PIN of the site
        # any more. After the write: cut in between, or the stick pulled out, the device is not left without its PIN
        if name == "site.conf" and not _with_pin(content):
            pin.SITE.unlink(missing_ok=True)
    events.event(f"site: the settings of the site taken from the stick ({len(found)} files)")


def take(data: bytes) -> bool:
    found = unpack(data) if len(data) <= MOST else None
    if found is None:
        events.event("site: the partition of the site on the stick holds other files: nothing taken")
        return False
    put(found)
    return True


def bring(installed_from: str) -> None:
    if Path(installed_from).is_block_device() and (source := partition(disk_of(installed_from))):
        take(read(source))


def _started_from() -> str:
    """The stick of a live system, the card of a Raspberry Pi, whose image is the installed system."""
    if PI.exists():
        return source_of(Path("/"))
    return source_of(system.MEDIUM) if device.on_stick() else ""


def main() -> None:
    if not (started := _started_from()):
        return
    shell.succeeds("udevadm", "settle", "-t", "5")
    if source := partition(disk_of(started)):
        data = read(source)
        digest = hashlib.sha256(data).hexdigest()
        if files.value(TAKEN) != digest and take(data):
            files.update(TAKEN, f"{digest}\n")


if __name__ == "__main__":
    main()
