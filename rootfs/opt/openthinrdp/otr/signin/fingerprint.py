"""Whose secret it is: its HMAC, made with a key that lives in the TPM and answers only while the device starts as it
always does (PCR 7, the state of Secure Boot). Another system started from a stick, or the disk read elsewhere, cannot
make it.

When the start changes for good (Secure Boot switched, its keys or its list of revoked ones updated) the key answers no
more: the manager takes everybody away with the key ("forget all") and enrols them again."""

import contextlib
from pathlib import Path

from .. import files
from . import FOLDER, event, tpm

KEY = FOLDER / "fp"  # .pub, .priv and .bank, the hashes of PCR 7 it is bound to
CHANGED = "0x99d"  # TPM_RC_POLICY_FAIL


class Changed(tpm.Failed):
    """The start of the device is not the one of the key."""


def _file(kind: str) -> Path:
    return KEY.with_suffix(f".{kind}")


def there() -> bool:
    return bool(files.read(_file("priv")))


def forget() -> None:
    for file in KEY.parent.glob(f"{KEY.name}.*"):
        file.unlink()


def make(primary: Path, work: Path) -> None:
    bank, session, policy = tpm.bank(), work / "trial", work / "policy"
    tpm.run("tpm2_startauthsession", "-Q", "-S", session)
    tpm.run("tpm2_policypcr", "-Q", "-S", session, "-l", f"{bank}:7", "-L", policy)
    tpm.run("tpm2_flushcontext", session)
    public, private = work / "fp.pub", work / "fp.priv"
    does = "fixedtpm|fixedparent|sensitivedataorigin|sign"
    tpm.run(
        *("tpm2_create", "-Q", "-C", primary, "-G", "hmac", "-L", policy, "-a", does, "-u", public, "-r", private),
    )
    # the private part last: the key is there when that is
    files.write(_file("bank"), f"{bank}\n", 0o600)
    files.write(_file("pub"), public.read_bytes(), 0o600)
    files.write(_file("priv"), private.read_bytes(), 0o600)
    event(f"fingerprint key made in the TPM (PCR 7, {bank})")


def of(secret: str, primary: Path, work: Path) -> str:
    """In hexadecimal. Changed, or another Failed when the TPM did not answer now."""
    bank = files.value(_file("bank"))
    key, session, text, tag = (work / name for name in ("fp", "session", "text", "tag"))
    tpm.load(primary, KEY, key)
    tpm.run("tpm2_startauthsession", "-Q", "--policy-session", "-S", session)
    try:
        tpm.run("tpm2_policypcr", "-Q", "-S", session, "-l", f"{bank}:7")
        # from a file: of an input of unknown size tpm2_hmac makes a sequence, which the session does not authorize
        files.write(text, f"tag\n{secret}", 0o600)
        tpm.run("tpm2_hmac", "-Q", "-c", key, "-p", f"session:{session}", "-g", "sha256", "-o", tag, text)
    except tpm.Failed as why:
        raise Changed(*why.args) if CHANGED in why.args[0].lower() else why
    finally:
        with contextlib.suppress(tpm.Failed):  # the answer is there, or why there is none
            tpm.run("tpm2_flushcontext", session)
    return tag.read_bytes().hex()


def state(work: Path) -> str:
    """For the manager: "none" made yet, "ok", "broken" on this start, "unknown" when the TPM did not answer now."""
    if not there():
        return "none"
    if not tpm.there():
        return "unknown"
    try:
        of("probe", tpm.primary(work), work)
    except Changed:
        return "broken"
    except tpm.Failed:
        return "unknown"
    return "ok"
