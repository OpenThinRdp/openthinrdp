"""The licence of a site for what is paid: the sign-in with a PIN or a badge. It takes two files, each with its two
signatures made with the licence key of the project (management/publish):
- license.json, sent to the customer: {"v": 1, "serial": "<32 hex>", "site": "<40 hex>", "modules": ["signin"],
  "issued": "YYYY-MM-DD", "name": "...", "key": "..."}. The site is the fingerprint of its OpenPGP key (update-key.asc,
  "site-key.sh show"); "key" holds the keys of the modules wrapped for the site, for the manager: not read here.
- active.txt, the list of the licences in force: "OTR-ACTIVE 2", "signed=YYYY-MM-DDTHH:MM:SSZ", then a line for each
  licence and module in force, the fingerprint of entry(): the list is public and names no serial and no site.
The sign-in is there while a licence of this site has its line in a list signed at most VALID_DAYS ago: no internet,
no licence. Both files come in license\\ of the management folder; a device with a licence also gets the list by itself
from the website of the project. The newest list seen is kept: an older one never takes its place.

Without a synchronized clock the day is the latest of three: the clock of the device (its chip goes on without a
network), the day this version was built and the last day a synchronized clock said. A clock put back, or one that lost
its battery, gives a list no more days; one never synchronized that is behind everything else counts for nothing."""

import hashlib
import json
import re
import tempfile
from dataclasses import dataclass
from datetime import date
from pathlib import Path

from . import conf, events, files, paths, signed
from .report.share import Share
from .report.trust import say_once
from .updates import work
from .updates.source import Folder, Silent, Source, Web, get_signed

MODULE = "signin"
FRESH_DAYS = 30  # a list older than this is warned about
VALID_DAYS = 45  # and older than this counts no more
FOLDER = "license"  # in the management folder
LIST = "active.txt"
URL = "https://openthinrdp.com/licenses"
HEADER = "OTR-ACTIVE 2"
SERIAL = re.compile(r"[0-9a-f]{32}")
ENTRY = re.compile(r"[0-9a-f]{64}")
SYNCHRONIZED = Path("/run/systemd/timesync/synchronized")  # there once systemd-timesyncd has set the clock
BUILT = paths.HOME / "BUILT"  # the day this version was built (image/customize.sh, make-update.sh)


class Refused(Exception):
    """Why a licence or a list is not taken."""


def key() -> signed.Key:
    """The public half of the licence key of the project."""
    keys = paths.HOME / "keys"
    return signed.Key("the licences", keys / "openthinrdp-license.asc", keys / "openthinrdp-license-mldsa.pem")


@dataclass(frozen=True)
class Licence:
    serial: str
    site: str
    modules: list[str]


@dataclass(frozen=True)
class Active:
    """A list of the licences in force."""

    signed: str  # YYYY-MM-DDTHH:MM:SSZ
    entries: frozenset[str]

    @property
    def day(self) -> date:
        return date.fromisoformat(self.signed[:10])


def entry(serial: str, site: str, module: str) -> str:
    """The line of a licence and module in the list: it does not turn back into them."""
    return hashlib.sha256("\0".join((HEADER, serial, site, module)).encode()).hexdigest()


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


def _checked(file: Path) -> bytes:
    """What FILE holds, signed both ways with the licence key; Refused says why not."""
    signer = key()
    try:
        if not (signer.signed(file) and signer.signed_mldsa(file)):
            raise Refused("its two signatures are not those of the licence key")
        return file.read_bytes()
    except OSError as why:
        raise Refused(f"it cannot be read now: {why.strerror}") from why


def read(file: Path) -> Licence:
    """What the licence FILE gives this site; Refused says why nothing."""
    data = _checked(file)
    try:
        said = json.loads(data)
        version, serial, site, given = said["v"], said["serial"], said["site"], said["modules"]
        good = version == 1 and SERIAL.fullmatch(serial) and isinstance(given, list)
    except (ValueError, KeyError, TypeError) as why:
        raise Refused("not a licence file") from why
    if not good:
        raise Refused("a form of licence this version does not know")
    if not site_id() or site != site_id():
        raise Refused(f"it is for another site ({site}), this device is of {site_id() or 'none: no site key'}")
    return Licence(serial, site, given)


def read_active(file: Path) -> Active:
    """The list of the licences in force in FILE; Refused says why it is none."""
    lines = files.lines(_checked(file).decode("ascii", "replace"))
    try:
        head, stamp = lines[0], lines[1].removeprefix("signed=")
        date.fromisoformat(stamp[:10])
    except (IndexError, ValueError) as why:
        raise Refused("not a list of licences") from why
    if head != HEADER or not all(ENTRY.fullmatch(line) for line in lines[2:]):
        raise Refused("not a list of licences")
    return Active(stamp, frozenset(lines[2:]))


def entries() -> set[str]:
    """The lines a list must hold one of: those of the licences of the sign-in of this site kept here."""
    found = set()
    for file in kept().glob("*.json"):
        try:
            licence = read(file)
        except Refused:
            continue
        if MODULE in licence.modules:
            found.add(entry(licence.serial, licence.site, MODULE))
    return found


def active() -> Active | None:
    """The list kept here; None without a good one."""
    try:
        return read_active(kept() / LIST)
    except Refused:
        return None


def _state() -> tuple[str, int]:
    """state(), and the days the list kept still counts, today with them."""
    if not (ours := entries()):
        return "no", 0
    if not (kept_list := active()):
        return "expired", 0
    if not ours & kept_list.entries:
        return "removed", 0
    age = (today() - kept_list.day).days
    if age > VALID_DAYS:
        return "expired", 0
    return "expiring" if age > FRESH_DAYS else "yes", VALID_DAYS - age + 1


def state() -> str:
    """yes; expiring (the list not renewed for FRESH_DAYS); expired (older than VALID_DAYS, or never got); removed (a
    licence of this site, not in the list); no (no licence of this site)."""
    return _state()[0]


def allowed() -> bool:
    return state() in ("yes", "expiring")


def days_to_warn() -> int:
    """The days left to a list that is not renewed; 0 = nothing to say."""
    said, left = _state()
    return left if said == "expiring" else 0


def note_date() -> None:
    """As root, at every report: the day of the synchronized clock, for when it is not."""
    if SYNCHRONIZED.exists():
        files.update(_seen(), f"{date.today()}\n")


def take(share: Share) -> None:
    """The licences and the list of the management folder, added to what is kept."""
    refused = []
    for name in share.names(FOLDER, "*.json"):
        if copy := share.take(f"{FOLDER}/{name}"):
            try:
                _keep(copy, read(copy))
            except Refused as why:
                refused.append(f"{name}: {why}")
    say_once("license", f"licence of the management folder not taken: {'; '.join(refused)}" if refused else "")
    _take_list(Folder(share.root / FOLDER), "of the management folder")


def fetch() -> None:
    """The list from the website of the project: only with a licence of this site, at most every few hours once it
    answered, never with UPDATE_FROM=off."""
    asked = paths.STATE / "license-asked"
    if conf.Layers().get("UPDATE_FROM") == "off" or files.younger(asked, work.GITHUB_PAUSE) or not entries():
        return
    try:
        _take_list(Web(URL), "of openthinrdp.com")
    except Silent:
        return
    asked.touch()


def _take_list(source: Source, where: str) -> None:
    """The list of SOURCE, when it is good and newer than the one kept."""
    with tempfile.TemporaryDirectory() as folder:
        copy = Path(folder) / LIST
        if not get_signed(source, LIST, copy, [key()]):
            return
        try:
            new = read_active(copy)
        except Refused as why:
            say_once(f"license list {where}", f"list of the licences {where} not taken: {why}")
            return
        say_once(f"license list {where}", "")
        if (old := active()) and new.signed <= old.signed:
            return
        _write(copy, kept() / LIST)
    if (ours := entries()) and bool(ours & new.entries) != bool(old and ours & old.entries):
        said = "in force" if ours & new.entries else "no longer in force"
        events.event(f"licence of this site {said} (list of {new.signed} {where})")


def _write(copy: Path, target: Path) -> None:
    """COPY with its signatures as TARGET."""
    new = [(Path(f"{target}{suffix}"), Path(f"{copy}{suffix}").read_bytes()) for suffix in signed.SUFFIXES]
    target.parent.mkdir(mode=0o755, exist_ok=True)
    for file, data in new:
        files.write(file, data)


def _keep(copy: Path, licence: Licence) -> None:
    """Under a name of its own content: none ever takes the place of another."""
    target = kept() / f"{hashlib.sha256(copy.read_bytes()).hexdigest()[:16]}.json"
    if all(Path(f"{target}{s}").is_file() for s in signed.SUFFIXES) and target.read_bytes() == copy.read_bytes():
        return
    _write(copy, target)
    events.event(f"licence of this site taken from the management folder: {', '.join(map(str, licence.modules))}")
