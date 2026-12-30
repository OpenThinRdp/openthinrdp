"""The licence of a site for what is paid: the sign-in with a PIN or a badge. It takes one file, active.txt with its two
signatures made with the licence key of the project (management/publish): the list of the licences in force.
- "OTR-ACTIVE 3", then only lines of 64 hex digits, sorted: a line for each site and module in force (entry()), made-up
  ones among them, and one that says when the list was signed (moment_of()). The list is public and names nobody.
- The ID of the site is the fingerprint of its OpenPGP key (update-key.asc, "site-key.sh show").
Up to the end of February 2027 the sign-in is free for everybody (FREE_BEFORE): no list is needed. After that,
the licence is active while the line of this site is in a list signed at most VALID seconds ago. It comes in license\\
of the management folder; a device set up for the sign-in also gets it by itself from the website of the project.

What is remembered: when the newest list seen was signed, and the latest moment seen. A list older than the newest one
counts no more, and with the clock more than SLACK behind the latest moment nothing counts. A newer list starts the
moment again: a clock that was far ahead is put right by it."""

import hashlib
import re
import tempfile
import time
from dataclasses import dataclass
from datetime import UTC, date, datetime
from datetime import time as midnight
from pathlib import Path

from . import conf, events, files, paths, shell, signed
from .report.share import Share
from .updates import work
from .updates.source import Folder, Silent, Source, Web, get_signed

MODULE = "signin"
# The sign-in with a PIN or a badge is free for everybody up to 28 February 2027 included, as 0.5.0 promised: before
# this moment (2027-03-01T00:00:00Z) it is active without a list. The manager has the same number
# (LicenceService.SignInFreeBefore); tests/fixtures/license-active.json holds it for both.
FREE_BEFORE = 1803859200
WAYS = ("pin", "badge", "badge-pin")  # of SIGNIN, those that need the licence
VALID = 30 * 86400  # seconds a list counts after it was signed
SLACK = 86400  # seconds the clock may be behind the latest moment seen
FOLDER = "license"  # in the management folder
LIST = "active.txt"
URL = "https://openthinrdp.com/licenses"
HEADER = "OTR-ACTIVE 3"
ENTRY = re.compile(r"[0-9a-f]{64}")
# the line of the moment: AES-256 (two blocks) of MARK, the seconds (8 bytes) and 16 random bytes, under this key
MARK = b"OTRWHEN1"
MOMENT_KEY = hashlib.sha256(f"{HEADER} time".encode()).hexdigest()
BUILT = paths.HOME / "BUILT"  # the day this version was built (image/customize.sh, make-update.sh)


class Refused(Exception):
    """Why a list is not taken."""


def key() -> signed.Key:
    """The public half of the licence key of the project."""
    keys = paths.HOME / "keys"
    return signed.Key("the licences", keys / "openthinrdp-license.asc", keys / "openthinrdp-license-mldsa.pem")


@dataclass(frozen=True)
class Active:
    """A list of the licences in force."""

    moment: int  # when it was signed, seconds since 1970
    entries: frozenset[str]


def entry(site: str, module: str) -> str:
    """The line of a site and module in the list: it does not turn back into them."""
    return hashlib.sha256(f"{HEADER}\0{site}\0{module}".encode()).hexdigest()


def moment_of(lines: list[str]) -> int:
    """When the list of LINES was signed: from the only line that opens with MARK. Refused without exactly one."""
    data = bytes.fromhex("".join(lines)).decode(files.ENCODING, files.ERRORS)
    done = shell.run("openssl", "enc", "-d", "-aes-256-ecb", "-nopad", "-K", MOMENT_KEY, stdin=data)
    clear = files.to_bytes(done.stdout)
    found = [clear[at + 8 : at + 16] for at in range(0, len(clear), 32) if clear[at : at + 8] == MARK]
    if done.returncode or len(found) != 1:
        raise Refused("not a list of licences")
    return int.from_bytes(found[0])


def kept() -> Path:
    """The folder of the list the device keeps."""
    return paths.ETC / "license"


def site_id() -> str:
    """ "" without the key of a site, and with several keys in its place: each would pass for the site."""
    try:
        found = signed.openpgp_fingerprints(signed.site().openpgp.read_bytes())
    except OSError:
        return ""
    return found[0] if len(found) == 1 and found[0] != "unknown" else ""


def read_active(file: Path) -> Active:
    """The list of the licences in force in FILE, signed both ways with the licence key; Refused says why it is none."""
    signer = key()
    try:
        if not (signer.signed(file) and signer.signed_mldsa(file)):
            raise Refused("its two signatures are not those of the licence key")
        lines = files.lines(file.read_bytes().decode("ascii", "replace"))
    except OSError as why:
        raise Refused(f"it cannot be read now: {why.strerror}") from why
    if lines[:1] != [HEADER] or not all(ENTRY.fullmatch(line) for line in lines[1:]):
        raise Refused("not a list of licences")
    return Active(moment_of(lines[1:]), frozenset(lines[1:]))


def active() -> Active | None:
    """The list kept here; None without a good one."""
    if not (kept() / LIST).is_file():
        return None
    try:
        return read_active(kept() / LIST)
    except Refused:
        return None


def _memory_file() -> Path:
    return paths.STATE / "license-seen"


def _memory() -> tuple[int, int]:
    """When the newest list seen was signed, and the latest moment seen."""
    try:
        newest, latest = map(int, files.value(_memory_file()).split())
    except ValueError:
        return 0, 0
    return newest, latest


def _remembered(listed: Active) -> tuple[int, int]:
    """_memory() once LISTED, not older than the newest seen, is the list: a moment further than the list counts is not
    kept, so that a newer list puts a clock that was ahead right."""
    newest, latest = _memory()
    now = int(time.time())
    moment = min(now - now % 3600, listed.moment + VALID + SLACK)
    if listed.moment > newest:
        return listed.moment, max(moment, listed.moment)
    return newest, max(latest, moment)


def _built() -> int:
    """The day this version was built: no moment is before it."""
    try:
        day = date.fromisoformat(files.value(BUILT))
    except ValueError:
        return 0
    return int(datetime.combine(day, midnight(), UTC).timestamp())


def _counts(listed: Active) -> bool:
    if listed.moment < _memory()[0]:
        return False
    now, latest = int(time.time()), _remembered(listed)[1]
    return now >= latest - SLACK and max(now, latest, _built()) - listed.moment <= VALID


def _free(listed: Active | None) -> bool:
    """The promise still holds: neither the clock, nor the day of this version, nor the newest list seen is past it (a
    clock put back gives no more once a list signed after it was seen)."""
    return max(int(time.time()), _built(), _memory()[0], listed.moment if listed else 0) < FREE_BEFORE


def allowed() -> bool:
    """The sign-in is active here: free for everybody, or the licence of this site. Nothing says why it is not."""
    listed = active()
    if _free(listed):
        return True
    site = site_id()
    return bool(site and listed and entry(site, MODULE) in listed.entries and _counts(listed))


def state() -> str:
    """yes or no, as "signin-key.sh status" says it."""
    return "yes" if allowed() else "no"


def note_date() -> None:
    """As root, at every report and after a new list: what is remembered."""
    if (listed := active()) and listed.moment >= _memory()[0]:
        newest, latest = _remembered(listed)
        files.update(_memory_file(), f"{newest} {latest}\n")


def take(share: Share) -> None:
    """The list of the management folder, when it is newer than the one kept."""
    _take_list(Folder(share.root / FOLDER), "of the management folder")


def fetch() -> None:
    """The list from the website of the project: only on a device of a site set up for the sign-in, at most every few
    hours once it answered, never with UPDATE_FROM=off."""
    asked = paths.STATE / "license-asked"
    layers = conf.Layers()
    if layers.get("UPDATE_FROM") == "off" or files.younger(asked, work.GITHUB_PAUSE):
        return
    if layers.get("SIGNIN") not in WAYS or not site_id():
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
        except Refused:
            return
        old = active()
        if new.moment < _memory()[0] or (old and new.moment <= old.moment):
            return
        before = allowed()
        _write(copy, kept() / LIST)
    note_date()
    if allowed() != before:
        events.event(f"licence of this site {'not active' if before else 'active'} (list {where})")


def _write(copy: Path, target: Path) -> None:
    """COPY with its signatures as TARGET."""
    new = [(Path(f"{target}{suffix}"), Path(f"{copy}{suffix}").read_bytes()) for suffix in signed.SUFFIXES]
    target.parent.mkdir(mode=0o755, exist_ok=True)
    for file, data in new:
        files.write(file, data)
