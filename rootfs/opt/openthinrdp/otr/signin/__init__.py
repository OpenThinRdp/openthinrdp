"""Signing in with a PIN or a badge (SIGNIN=pin, badge, badge-pin): what a person types or shows, the secret, opens a
credential kept in the TPM 2.0 of this device for the Windows user it is for. The manager enrols everybody on every
device where they may sign in; the kiosk only asks "find", through otrd.

Two kinds of credential, chosen by the manager:
    cert      a smart card sign-in: a private key the TPM makes and never gives away (tpm_key.py), and the certificate
              the company's authority issued for it. Windows gets the "PIN" of the card.
    password  without an authority, or without a domain: the Windows password, sealed in the TPM.

The TPM opens either only with the secret, and counts the wrong ones. Whose secret it is, its fingerprint tells
(fingerprint.py): one of nobody never reaches the keys, the TPM counts nothing and the device does (attempts.py). The
TPM keeps its own limit below that: its lockout has a password of the manager, so nobody at the device clears it."""

import hashlib
import re

from .. import events, files, paths

FOLDER = paths.ETC / "signin"
LOCK = paths.RUN / "openthinrdp-signin.lock"  # the count is read, the TPM answers, the count is written
LOCK_WAIT = 30  # seconds
# A PIN, a badge as otr/kiosk/badge.py reads it (a reader types as a US keyboard, its letters without Shift), or the
# badge, a + and the PIN. The manager has the same rule
SECRET = re.compile(r"[0-9a-z]{4,64}(\+[0-9]{4,12})?")
USER = re.compile(r"[A-Za-z0-9][A-Za-z0-9._@\\-]{0,103}")


def event(text: str) -> None:
    events.event(f"sign-in with a PIN or a badge: {text}")


def authorization(secret: str) -> str:
    """What the TPM asks for the credentials: never the secret itself, as Windows gets this as the PIN of the smart
    card. 32 characters, the most a TPM takes."""
    return hashlib.sha256(files.to_bytes(f"openthinrdp-signin\n{secret}")).hexdigest()[:32]
