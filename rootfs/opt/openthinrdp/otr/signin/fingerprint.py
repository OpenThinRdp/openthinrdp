"""Whose secret it is: its HMAC, made with a key that lives in the TPM, so that nobody can look for it from the disk
alone.

It is a name, not a protection: whoever has the device and is root on it (started from a stick) can ask for as many as
the TPM makes, thousands in an hour, and no limit of the TPM counts them. So it is never made of a PIN that comes with
something else: of a badge and a PIN it is of the badge, and where the user is typed there is none."""

from pathlib import Path

from .. import files
from . import FOLDER, event, tpm

KEY = FOLDER / "fp"  # .pub and .priv
OF_ANOTHER = "0x1df"  # TPM_RC_INTEGRITY: the TPM was cleared, or the disk comes from another device


class Lost(tpm.Failed):
    """The key is not of this TPM, nor is anything else made with it."""


def there() -> bool:
    """OSError: it is, and cannot be read now: one made over it would open nothing of those enrolled."""
    return bool(files.old(KEY.with_suffix(".priv")))


def forget() -> None:
    for file in KEY.parent.glob(f"{KEY.name}.*"):
        file.unlink()


def make(primary: Path, work: Path) -> None:
    public, private = work / "fp.pub", work / "fp.priv"
    # noda: it has no authorization to guess, and answers when the TPM takes no more wrong ones for the others
    does = "fixedtpm|fixedparent|sensitivedataorigin|userwithauth|noda|sign"
    tpm.run("tpm2_create", "-Q", "-C", primary, "-G", "hmac", "-a", does, "-u", public, "-r", private)
    # the private part last: the key is there when that is
    files.write(KEY.with_suffix(".pub"), public.read_bytes(), 0o600)
    files.write(KEY.with_suffix(".priv"), private.read_bytes(), 0o600)
    event("fingerprint key made in the TPM")


def _load(primary: Path, work: Path) -> Path:
    key = work / "fp"
    try:
        tpm.load(primary, KEY, key)
    except tpm.Failed as why:
        raise Lost(*why.args) if OF_ANOTHER in why.args[0].lower() else why
    return key


def of(text: str, primary: Path, work: Path) -> str:
    """In hexadecimal. Lost, or another Failed when the TPM did not answer now."""
    key, typed, tag = _load(primary, work), work / "text", work / "tag"
    files.write(typed, f"tag\n{text}", 0o600)
    tpm.run("tpm2_hmac", "-Q", "-c", key, "-g", "sha256", "-o", tag, typed)
    return tag.read_bytes().hex()


def state(work: Path) -> str:
    """For the manager: "none" made yet, "ok", "lost", "unknown" when the TPM did not answer now."""
    if not there():
        return "none"
    if not tpm.there():
        return "unknown"
    try:
        _load(tpm.primary(work), work)
    except Lost:
        return "lost"
    except tpm.Failed:
        return "unknown"
    return "ok"
