"""The licence of a site for what is paid: the sign-in with a PIN or a badge. It takes one file, active.txt with its two
signatures made with the licence key of the project (management/publish): the list of the licences in force.
- "OTR-ACTIVE 4", then only lines of 64 hex digits, sorted: a line for each site and module in force (entry()), made-up
  ones among them, one with the number of the list and those of a second pair of signatures (opened()). The list is
  public and names nobody.
- The ID of the site is the fingerprint of its OpenPGP key (update-key.asc, "site-key.sh show").
Up to the end of February 2027 the sign-in is free for everybody (FREE_BEFORE): no list is needed. After that,
the licence is active while the line of this site is in a list whose second signatures are at most VALID
seconds old. It comes in license\\
of the management folder; a device set up for the sign-in also gets it by itself from the website of the project.

What is remembered: the highest number of a list seen, the newest moment of it and the latest moment seen. A list with
a lower number, or an older one with the same, counts no more, and with the clock more than SLACK behind the latest
moment nothing counts. A newer list starts the moment again: a clock that was far ahead is put right by it."""

import hashlib
import re
import tempfile
import time
from dataclasses import dataclass
from datetime import UTC, date, datetime
from datetime import time as midnight
from pathlib import Path
from typing import NamedTuple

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
VALID = 30 * 86400  # seconds a list counts after its moment
SLACK = 86400  # seconds the clock may be behind the latest moment seen
FOLDER = "license"  # in the management folder
LIST = "active.txt"
URL = "https://openthinrdp.com/licenses"
HEADER = "OTR-ACTIVE 4"
ENTRY = re.compile(r"[0-9a-f]{64}")
# Some lines are AES-256 (two blocks) under KEY of: NUMBER, the number of the list (8 bytes) and 16 random bytes, one
# line; PART, a place (2 bytes) and 24 bytes, PARTS lines, together the moment (8 bytes), an Ed25519 signature and an
# ML-DSA-65 one (_second()). The signatures of the file cover the list without the PART lines.
NUMBER = b"OTRSEQN1"
PART = b"OTRSL4"
PARTS = 141
SECOND = (8, 8 + 64, 8 + 64 + 3309)  # where the moment, the first and the second signature end
KEY = hashlib.sha256(f"{HEADER} key".encode()).hexdigest()
BUILT = paths.HOME / "BUILT"  # the day this version was built (image/customize.sh, make-update.sh)


class Refused(Exception):
    """Why a list is not taken."""


def key() -> signed.Key:
    """The public half of the licence key of the project."""
    keys = paths.HOME / "keys"
    return signed.Key("the licences", keys / "openthinrdp-license.asc", keys / "openthinrdp-license-mldsa.pem")


def second_key() -> tuple[Path, Path]:
    """The public halves of the second pair: Ed25519 and ML-DSA-65, PEM."""
    keys = paths.HOME / "keys"
    return keys / "openthinrdp-license-2.pem", keys / "openthinrdp-license-2-mldsa.pem"


@dataclass(frozen=True)
class Active:
    """A list of the licences in force."""

    moment: int  # of its second signatures, seconds since 1970
    number: int  # grows with every list signed with the licence key
    entries: frozenset[str]


def entry(site: str, module: str) -> str:
    """The line of a site and module in the list: it does not turn back into them."""
    return hashlib.sha256(f"{HEADER}\0{site}\0{module}".encode()).hexdigest()


def _decrypted(lines: list[str]) -> list[tuple[str, bytes]]:
    """Each of the LINES with what it holds under KEY."""
    data = bytes.fromhex("".join(lines)).decode(files.ENCODING, files.ERRORS)
    done = shell.run("openssl", "enc", "-d", "-aes-256-ecb", "-nopad", "-K", KEY, stdin=data)
    clear = files.to_bytes(done.stdout)
    if done.returncode or len(clear) != 32 * len(lines):
        raise Refused("not a list of licences")
    return [(line, clear[32 * at : 32 * at + 32]) for at, line in enumerate(lines)]


def opened(lines: list[str]) -> tuple[list[str], int, bytes]:
    """Of the LINES after the header: those the signatures of the file cover, the number of the list and the second
    part. Refused without exactly one number and every place of the second part once."""
    rows = _decrypted(lines)
    covered = [line for line, row in rows if not row.startswith(PART)]
    numbers = [int.from_bytes(row[8:16]) for _, row in rows if row.startswith(NUMBER)]
    parts = sorted((int.from_bytes(row[6:8]), row[8:]) for _, row in rows if row.startswith(PART))
    if len(numbers) != 1 or [place for place, _ in parts] != list(range(PARTS)):
        raise Refused("not a list of licences")
    return covered, numbers[0], b"".join(part for _, part in parts)[: SECOND[-1]]


def _second(folder: Path, covered: bytes, part: bytes) -> int:
    """The moment of the second PART, once both its signatures are good for the COVERED list."""
    moment = int.from_bytes(part[: SECOND[0]])
    message = folder / "message"
    message.write_bytes(f"{HEADER}\0".encode() + hashlib.sha256(covered).digest() + moment.to_bytes(8))
    for public, start, end in zip(second_key(), SECOND, SECOND[1:], strict=False):
        signature = folder / "signature"
        signature.write_bytes(part[start:end])
        verify = ("openssl", "pkeyutl", "-verify", "-pubin", "-inkey", public, "-rawin")
        if not shell.succeeds(*verify, "-in", message, "-sigfile", signature):
            raise Refused("its signatures are not those of the licence key")
    return moment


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


def _first(folder: Path, covered: bytes, file: Path) -> None:
    """The COVERED list has the signatures of the licence key that are beside FILE."""
    listed, signer = folder / LIST, key()
    listed.write_bytes(covered)
    for suffix in (".sig", ".mldsa"):
        Path(f"{listed}{suffix}").write_bytes(Path(f"{file}{suffix}").read_bytes())
    if not (signer.signed(listed) and signer.signed_mldsa(listed)):
        raise Refused("its two signatures are not those of the licence key")


def read_active(file: Path) -> Active:
    """The list of the licences in force in FILE, signed both ways with each of the two pairs; Refused says why it is
    none."""
    try:
        lines = file.read_bytes().decode("ascii", "replace").split("\n")
        if lines[0] != HEADER or lines[-1] or not all(ENTRY.fullmatch(line) for line in lines[1:-1]):
            raise Refused("not a list of licences")
        covered, number, part = opened(lines[1:-1])
        text = "".join(f"{line}\n" for line in (HEADER, *covered)).encode("ascii")
        with tempfile.TemporaryDirectory() as folder:
            _first(Path(folder), text, file)
            moment = _second(Path(folder), text, part)
    except OSError as why:
        raise Refused(f"it cannot be read now: {why.strerror}") from why
    return Active(moment, number, frozenset(covered))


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


class Seen(NamedTuple):
    """What is remembered: the newest moment of the highest number seen, the latest moment seen and that number."""

    newest: int = 0
    latest: int = 0
    number: int = 0


def _memory() -> Seen:
    try:
        newest, latest, number = map(int, files.value(_memory_file()).split())
    except ValueError:
        return Seen()
    return Seen(newest, latest, number)


def _current(listed: Active, seen: Seen) -> bool:
    """LISTED is not behind what was seen."""
    return (listed.number, listed.moment) >= (seen.number, seen.newest)


def _remembered(listed: Active) -> Seen:
    """_memory() once LISTED, current, is the list: a moment further than the list counts is not kept, so that a newer
    list puts a clock that was ahead right."""
    seen = _memory()
    now = int(time.time())
    moment = min(now - now % 3600, listed.moment + VALID + SLACK)
    if (listed.number, listed.moment) > (seen.number, seen.newest):
        return Seen(listed.moment, max(moment, listed.moment), listed.number)
    return seen._replace(latest=max(seen.latest, moment))


def _built() -> int:
    """The day this version was built: no moment is before it."""
    try:
        day = date.fromisoformat(files.value(BUILT))
    except ValueError:
        return 0
    return int(datetime.combine(day, midnight(), UTC).timestamp())


def _counts(listed: Active) -> bool:
    if not _current(listed, _memory()):
        return False
    now, latest = int(time.time()), _remembered(listed).latest
    return now >= latest - SLACK and max(now, latest, _built()) - listed.moment <= VALID


def _free(listed: Active | None) -> bool:
    """The promise still holds: neither the clock, nor the day of this version, nor the newest list seen is past it (a
    clock put back gives no more once a list of a later moment was seen)."""
    return max(int(time.time()), _built(), _memory().newest, listed.moment if listed else 0) < FREE_BEFORE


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
    if (listed := active()) and _current(listed, _memory()):
        files.update(_memory_file(), " ".join(map(str, _remembered(listed))) + "\n")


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
        if not _current(new, _memory()) or (old and (new.number, new.moment) <= (old.number, old.moment)):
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
