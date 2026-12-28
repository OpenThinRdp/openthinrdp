"""The licence of a site for what is paid: the sign-in with a PIN or a badge, free for everybody until 28 February 2027.
license.json with its two signatures, made with the licence key of the project (management/publish/add-license.sh), in
license\\ of the management folder; the last good one stays on the device. It names the site by the fingerprint of its
OpenPGP key (update-key.asc, "site-key.sh show"): {"v": 1, "site": "<40 hex>", "modules": ["signin"],
"issued": "YYYY-MM-DD", "name": "..."}

A clock that is not synchronized tells nothing: then the trial goes on, unless the clock, when it last was, had passed
its end."""

import json
from datetime import date
from pathlib import Path

from . import events, files, paths, signed
from .report.share import Share
from .report.trust import say_once

MODULE = "signin"
TRIAL_END = date(2027, 3, 1)  # the first day without
WARN_DAYS = 30
NAME = "license/license.json"  # in the management folder
SYNCHRONIZED = Path("/run/systemd/timesync/synchronized")  # there once systemd-timesyncd has set the clock


class Refused(Exception):
    """Why a licence gives nothing to this device."""


def key() -> signed.Key:
    """The public half of the licence key of the project."""
    keys = paths.HOME / "keys"
    return signed.Key("the licences", keys / "openthinrdp-license.asc", keys / "openthinrdp-license-mldsa.pem")


def kept() -> Path:
    return paths.ETC / "license/license.json"


def _ended() -> Path:
    """There while the last synchronized clock said the trial was over."""
    return paths.STATE / "trial-ended"


def site_id() -> str:
    """ "" without the key of a site, and with several keys in its place: each would pass for the site."""
    try:
        found = signed.openpgp_fingerprints(signed.site().openpgp.read_bytes())
    except OSError:
        return ""
    return found[0] if len(found) == 1 and found[0] != "unknown" else ""


def modules(file: Path) -> list[str]:
    """What the licence FILE gives this site; Refused says why nothing."""
    signer = key()
    try:
        if not (signer.signed(file) and signer.signed_mldsa(file)):
            raise Refused("its two signatures are not those of the licence key")
        said = json.loads(file.read_bytes())
        version, site, given = said["v"], said["site"], said["modules"]
    except OSError as why:
        raise Refused(f"it cannot be read now: {why.strerror}") from why
    except (ValueError, KeyError, TypeError) as why:
        raise Refused("not a licence file") from why
    if version != 1 or not isinstance(given, list):
        raise Refused("a form of licence this version does not know")
    if not site_id() or site != site_id():
        raise Refused(f"it is for another site ({site}), this device is of {site_id() or 'none: no site key'}")
    return given


def in_trial() -> bool:
    if SYNCHRONIZED.exists():
        return date.today() < TRIAL_END
    return not _ended().exists()


def state() -> str:
    """yes (a licence of this site), trial, or no."""
    try:
        if kept().is_file() and MODULE in modules(kept()):
            return "yes"
    except Refused:
        pass
    return "trial" if in_trial() else "no"


def allowed() -> bool:
    return state() != "no"


def days_to_warn() -> int:
    """The days of trial left, to a site without a licence in the last WARN_DAYS; 0 = nothing to say."""
    days = (TRIAL_END - date.today()).days
    return days if SYNCHRONIZED.exists() and 0 < days <= WARN_DAYS and state() == "trial" else 0


def note_date() -> None:
    """As root, at every report: what the synchronized clock says of the trial, for when it is not."""
    if SYNCHRONIZED.exists():
        if in_trial():
            _ended().unlink(missing_ok=True)
        else:
            _ended().touch()


def take(share: Share) -> None:
    """The licence of the management folder, if it gives this site something, in place of the one kept."""
    if not share.has(NAME) or not (copy := share.take(NAME)):
        return
    try:
        given = modules(copy)
    except Refused as why:
        say_once("license", f"licence of the management folder not taken: {why}")
        return
    say_once("license", "")
    new = [(Path(f"{kept()}{suffix}"), Path(f"{copy}{suffix}").read_bytes()) for suffix in signed.SUFFIXES]
    if all(target.is_file() and target.read_bytes() == data for target, data in new):
        return
    kept().parent.mkdir(mode=0o755, exist_ok=True)
    for target, data in new:
        files.write(target, data)
    events.event(f"licence of this site taken from the management folder: {', '.join(map(str, given))}")
