"""Signing in with a PIN or a badge (SIGNIN=pin, badge, badge-pin): what a person types or shows, the secret, opens a
credential kept in the TPM 2.0 of this device for the Windows user it is for. The manager enrols everybody on every
device where they may sign in; the kiosk only asks "find", through otrd.

Two kinds of credential, chosen by the manager:
    cert      a smart card sign-in: a private key the TPM makes and never gives away (tpm_key.py), and the certificate
              the company's authority issued for it. Windows gets the "PIN" of the card.
    password  without an authority, or without a domain: the Windows password, sealed in the TPM.

The TPM opens either only with the secret, and counts the wrong ones: who takes the device away and starts it with a
system of their own has the few tries an hour of the TPM (lockout.py), not the thousands of a computer. That holds for
what the TPM alone knows, so whose secret it is comes from something else: the user typed, or the badge
(fingerprint.py). A PIN alone at a station has nothing else: it says whose it is too (ALONE). The device counts too,
and stops long before the TPM (attempts.py)."""

import hashlib
import re

from .. import conf, events, files, paths

FOLDER = paths.ETC / "signin"
LOCK = paths.RUN / "openthinrdp-signin.lock"  # the count is read, the TPM answers, the count is written
LOCK_WAIT = 30  # seconds
LINE = 4096  # bytes of a secret typed or sent: a longer one is cut, and no right one
# A badge is as otr/kiosk/badge.py reads it: a reader types as a US keyboard, its letters without Shift. The manager has
# the same rules
PIN = re.compile(r"[0-9]{4,12}")  # of the user typed
ALONE = re.compile(r"[0-9a-z]{4,64}")  # a badge, or the PIN of a station: it says whose it is too
BADGE_AND_PIN = re.compile(r"([0-9a-z]{4,64})\+[0-9]{4,12}")
USER = re.compile(r"[A-Za-z0-9][A-Za-z0-9._@\\-]{0,103}")


def event(text: str) -> None:
    events.event(f"sign-in with a PIN or a badge: {text}")


def named_by_user(settings: conf.Layers) -> bool:
    """A PIN for a desktop of one's own comes with the user it is for."""
    return settings.get("SIGNIN") == "pin" and settings.get("SIGNIN_DESKTOP") == "personal"


def names(secret: str) -> str:
    """The part of a secret that says whose it is; "" when it is not a secret."""
    if both := BADGE_AND_PIN.fullmatch(secret):
        return both[1]
    return secret if ALONE.fullmatch(secret) else ""


def authorization(secret: str) -> str:
    """What the TPM asks to open the credential. 32 characters, the most it takes."""
    return hashlib.sha256(files.to_bytes(f"openthinrdp-signin\n{secret}")).hexdigest()[:32]
