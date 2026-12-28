"""The licence of a site for what is paid: the sign-in with a PIN or a badge. A licence is license.json with its two
signatures, made with the licence key of the project (management/publish/add-license.sh). It names the site by the
fingerprint of its OpenPGP key (update-key.asc, "site-key.sh show"):
{"v": 1, "site": "<40 hex>", "modules": ["signin"], "issued": "YYYY-MM-DD", "until": "YYYY-MM-DD", "name": "..."}
"until" is its last day; without it the licence is for good. Every *.json in license\\ of the management folder is one;
the device keeps each good one it has seen, and the one that lasts longest counts.

Without a synchronized clock the day is the latest of three: the clock of the device (its chip goes on without a
network), the day this version was built and the last day a synchronized clock said. A clock put back, or one that lost
its battery, gives no more time; one never synchronized that is behind everything else counts for nothing."""

import hashlib
import json
from dataclasses import dataclass
from datetime import date
from pathlib import Path

from . import events, files, paths, signed
from .report.share import Share
from .report.trust import say_once

MODULE = "signin"
WARN_DAYS = 30
FOLDER = "license"  # in the management folder
SYNCHRONIZED = Path("/run/systemd/timesync/synchronized")  # there once systemd-timesyncd has set the clock
BUILT = paths.HOME / "BUILT"  # the day this version was built (image/customize.sh, make-update.sh)


class Refused(Exception):
    """Why a licence gives nothing to this device."""


def key() -> signed.Key:
    """The public half of the licence key of the project."""
    keys = paths.HOME / "keys"
    return signed.Key("the licences", keys / "openthinrdp-license.asc", keys / "openthinrdp-license-mldsa.pem")


@dataclass(frozen=True)
class Licence:
    modules: list[str]
    until: date  # its last day; date.max: for good


def kept() -> Path:
    """The folder of the licences the device keeps."""
    return paths.ETC / "license"


def _seen() -> Path:
    """The last day a synchronized clock said."""
    return paths.STATE / "clock-seen"


def _day(file: Path) -> date:
    """The day written in FILE; the earliest there is when it says none."""
    try:
        return date.fromisoformat(files.value(file))
    except ValueError:
        return date.min


def today() -> date:
    """The day that counts."""
    return date.today() if SYNCHRONIZED.exists() else max(date.today(), _day(BUILT), _day(_seen()))


def site_id() -> str:
    """ "" without the key of a site, and with several keys in its place: each would pass for the site."""
    try:
        found = signed.openpgp_fingerprints(signed.site().openpgp.read_bytes())
    except OSError:
        return ""
    return found[0] if len(found) == 1 and found[0] != "unknown" else ""


def read(file: Path) -> Licence:
    """What the licence FILE gives this site; Refused says why nothing."""
    signer = key()
    try:
        if not (signer.signed(file) and signer.signed_mldsa(file)):
            raise Refused("its two signatures are not those of the licence key")
        said = json.loads(file.read_bytes())
        version, site, given = said["v"], said["site"], said["modules"]
        until = date.fromisoformat(said["until"]) if "until" in said else date.max
    except OSError as why:
        raise Refused(f"it cannot be read now: {why.strerror}") from why
    except (ValueError, KeyError, TypeError) as why:
        raise Refused("not a licence file") from why
    if version != 1 or not isinstance(given, list):
        raise Refused("a form of licence this version does not know")
    if not site_id() or site != site_id():
        raise Refused(f"it is for another site ({site}), this device is of {site_id() or 'none: no site key'}")
    return Licence(given, until)


def until() -> date | None:
    """The last day of the longest licence of the sign-in kept here; None without one."""
    days = []
    for file in kept().glob("*.json"):
        try:
            licence = read(file)
        except Refused:
            continue
        if MODULE in licence.modules:
            days.append(licence.until)
    return max(days, default=None)


def _left() -> int | None:
    """The days the licence still runs, today with them; 0 or less: over; None: there is none."""
    last = until()
    return None if last is None else (last - today()).days + 1


def state() -> str:
    """yes, expiring (its last WARN_DAYS), expired, or no (no licence of this site)."""
    left = _left()
    if left is None:
        return "no"
    if left <= 0:
        return "expired"
    return "expiring" if left <= WARN_DAYS else "yes"


def allowed() -> bool:
    return state() in ("yes", "expiring")


def days_to_warn() -> int:
    """The days left to a licence in its last WARN_DAYS; 0 = nothing to say."""
    left = _left()
    return left if left is not None and 0 < left <= WARN_DAYS else 0


def note_date() -> None:
    """As root, at every report: the day of the synchronized clock, for when it is not."""
    if SYNCHRONIZED.exists():
        files.update(_seen(), f"{date.today()}\n")


def take(share: Share) -> None:
    """The licences of the management folder that give this site something, added to those kept."""
    refused = []
    for name in share.names(FOLDER, "*.json"):
        if copy := share.take(f"{FOLDER}/{name}"):
            try:
                _keep(copy, read(copy))
            except Refused as why:
                refused.append(f"{name}: {why}")
    say_once("license", f"licence of the management folder not taken: {'; '.join(refused)}" if refused else "")


def _keep(copy: Path, licence: Licence) -> None:
    """Under a name of its own content: none ever takes the place of another."""
    target = kept() / f"{hashlib.sha256(copy.read_bytes()).hexdigest()[:16]}.json"
    new = [(Path(f"{target}{suffix}"), Path(f"{copy}{suffix}").read_bytes()) for suffix in signed.SUFFIXES]
    if all(file.is_file() and file.read_bytes() == data for file, data in new):
        return
    kept().mkdir(mode=0o755, exist_ok=True)
    for file, data in new:
        files.write(file, data)
    last = "for good" if licence.until == date.max else f"until {licence.until}"
    events.event(
        f"licence of this site taken from the management folder: {', '.join(map(str, licence.modules))}, {last}"
    )
