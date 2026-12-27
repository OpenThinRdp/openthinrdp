"""What the device takes from config\\ of the management folder, and on what terms. One place decides; the parts only
ask.

Signing required (CONFIG_SIGNED=required, from a signed common.conf): every file needs its .sig, made by the manager
with the key of the site this device has (update-key.asc), and with the post-quantum one as signed.py wants it. A file
without is not taken: its last good copy stays, said once; a missing file does not release anything either. The signed
manifest (config\\MANIFEST.conf and its .sig): every file of config\\ with its sha256, signed together with the key of
the site, and a SERIAL that only grows. With signing required and a valid manifest, a file is taken only as the manifest
lists it, and one it leaves out is removed; an older manifest is never taken again. Signing required is sticky: only a
valid manifest saying off, or, before any manifest was taken, a common.conf signed with the key of the site that says
CONFIG_SIGNED=off, turns it off. A device that took a manifest once and finds none valid takes nothing of config\\:
every last good copy stays."""

import hashlib
import re
from dataclasses import dataclass, field
from enum import StrEnum
from pathlib import Path

from .. import conf, events, files, paths, signed
from .share import Share

MANIFEST = "config/MANIFEST.conf"
LARGEST = 1024 * 1024
FILE_LINE = re.compile(r"FILE ([0-9a-f]{64}) (config/[A-Za-z0-9._/-]+)")


class Mode(StrEnum):
    FREE = "free"  # no signing
    SIG = "sig"  # each file with its signature
    MANIFEST = "manifest"  # only what the signed manifest lists
    HOLD = "hold"  # nothing: a manifest is expected and there is no valid one


class Refused(Exception):
    """Why a manifest is not taken."""


@dataclass(frozen=True)
class Manifest:
    serial: int
    signed: str  # required or off
    files: dict[str, str] = field(default_factory=dict)  # name -> sha256


def parse_manifest(text: str) -> Manifest:
    """Refused when any line is not understood."""
    values, listed = {}, {}
    for number, line in enumerate(text.removesuffix("\n").split("\n"), 1):
        line = line.removesuffix("\r")
        key, equals, value = line.partition("=")
        if not line or line.startswith("#"):
            continue
        if equals and key in ("FORMAT", "SERIAL", "CONFIG_SIGNED"):
            values[key] = value
        elif (entry := FILE_LINE.fullmatch(line)) and "/../" not in f"/{entry[2]}/":
            listed[entry[2]] = entry[1]
        else:
            raise Refused(f"line {number} not understood")
    if values.get("FORMAT") != "1":
        raise Refused(f"format {values.get('FORMAT') or 'missing'} not known by this version")
    if not re.fullmatch(r"[0-9]{1,15}", values.get("SERIAL", "")):
        raise Refused("SERIAL missing or not a number")
    if values.get("CONFIG_SIGNED") not in ("required", "off"):
        raise Refused("CONFIG_SIGNED missing or not required/off")
    return Manifest(int(values["SERIAL"]), values["CONFIG_SIGNED"], listed)


def says(path: Path, value: str) -> bool:
    """The file of the folder has CONFIG_SIGNED with this value, in capitals or not: written by hand too, the signature
    is asked for."""
    said = re.findall(r"(?im)^\ufeff?[ \t]*CONFIG_SIGNED[ \t]*=[ \t]*(.*?)[ \t\r]*$", files.read(path) or "")
    return bool(said) and said[-1].lower() == value


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def say_once(key: str, text: str) -> None:
    """Said once until the message changes (every report would repeat it); "" forgets it."""
    say_once_as("said", key, text)


def say_once_as(prefix: str, key: str, text: str) -> None:
    """say_once(), with marks of the name PREFIX."""
    # the names of the marks are on the disks of installed devices
    # only the name of a mark, not a protection
    # nosemgrep: python.lang.security.insecure-hash-algorithms-md5.insecure-hash-algorithm-md5
    events.once(paths.STATE / f"{prefix}-{hashlib.md5(files.to_bytes(key)).hexdigest()[:8]}", text)


class Trust:
    """Reads the manifest of the folder and decides the mode; then judges file by file."""

    def __init__(self, share: Share, settings: conf.Layers) -> None:
        self.share = share
        self.pq_why = ""
        self.manifest = self._manifest()
        self.signed = self._signed_asked(settings)
        self.mode = Mode.FREE if not self.signed else Mode.MANIFEST if self.manifest else Mode.SIG
        if self.signed and not self.manifest and (paths.STATE / "manifest.seen").exists():
            self.mode = Mode.HOLD
        self._say_state()

    def _signed_asked(self, settings: conf.Layers) -> bool:
        """Once asked, signing stays required until a manifest says off."""
        required = paths.STATE / "signed.required"
        asked = settings.get("CONFIG_SIGNED") == "required" or says(paths.STATE / "central-common.conf", "required")
        # a manifest saying off is not undone by the settings it is about to replace
        if asked and not (self.manifest and self.manifest.signed == "off"):
            required.touch()
        return asked or required.exists()

    def _say_state(self) -> None:
        say_once(
            "manifest-hold",
            "central configuration: signing required and no valid manifest in the folder: nothing taken, "
            "the last good settings stay"
            if self.mode is Mode.HOLD
            else "",
        )
        if self.manifest and self.mode is Mode.MANIFEST:
            missing = "".join(f"{n} " for n in sorted(n for n in self.manifest.files if not self.share.has(n))[:5])
            say_once(
                "manifest-missing",
                f"central configuration: in the signed manifest but not in the folder, their last copies "
                f"kept: {missing}"
                if missing
                else "",
            )

    def _manifest(self) -> Manifest | None:
        if not self.share.has(MANIFEST):
            return None
        try:
            manifest = self._read_manifest()
        except Refused as why:
            say_once(
                "manifest",
                f"central configuration: the manifest of the folder (config\\MANIFEST.conf) not taken: {why}",
            )
            return None
        required = paths.STATE / "signed.required"
        files.update(paths.STATE / "manifest.serial", f"{manifest.serial}\n")
        (paths.STATE / "manifest.seen").touch()
        if manifest.signed == "required":
            required.touch()
        else:
            required.unlink(missing_ok=True)
        say_once("manifest", "")
        return manifest

    def _read_manifest(self) -> Manifest:
        copy = self.share.take(MANIFEST)
        if not copy:
            raise Refused("it cannot be copied")
        if copy.stat().st_size > LARGEST:
            raise Refused("larger than 1 MB")
        if not self.signed_by_site(copy):
            raise Refused(self.pq_why or "not signed with the key of the site")
        manifest = parse_manifest(files.read(copy) or "")
        try:
            last = files.old(paths.STATE / "manifest.serial").strip()
        except OSError as why:  # not known is not "none": an older one would be taken
            raise Refused(f"the SERIAL of the last one cannot be read now ({why.strerror})") from why
        if re.fullmatch(r"[0-9]{1,15}", last) and manifest.serial < int(last):
            raise Refused(f"older than the one already taken (SERIAL {manifest.serial} < {int(last)})")
        return manifest

    def signed_by_site(self, copy: Path) -> bool:
        """pq_why = signed, but its post-quantum signature does not do."""
        self.pq_why = ""
        try:
            signed.verify("config", copy, [signed.site()])
        except signed.NotSigned:
            return False
        except signed.Refused as why:
            self.pq_why = str(why)
            return False
        return True

    def listed(self, name: str, copy: Path) -> bool:
        return self.manifest is not None and self.manifest.files.get(name) == sha256(copy)

    def site_signed(self, name: str, copy: Path) -> bool:
        """Really signed with the key of the site, or the very file a valid manifest lists."""
        return self.signed_by_site(copy) or self.listed(name, copy)

    def refusal(self, name: str, copy: Path) -> str:
        """Why the file is not taken as the settings want it; "" when it is."""
        if not self.signed:
            return ""
        if not self.manifest:
            if self.signed_by_site(copy):
                return ""
            return f"is signed, but {self.pq_why}" if self.pq_why else "is not signed with the site key"
        if self.listed(name, copy):
            return ""
        if name in self.manifest.files:
            return "is not the file the signed manifest lists (another sha256)"
        return "is not in the signed manifest"

    def judged(self, name: str) -> tuple[Path | None, str]:
        """The private copy of a file of the folder, and why it is not taken as the settings want it ("" when it is).
        (None, ""): not there, or not copied."""
        if not self.share.has(name) or not (copy := self.share.take(name)):
            return None, ""
        return copy, self.refusal(name, copy)

    def fetch(self, name: str) -> Path | None:
        """The private copy of a file of the folder that may be used; None: not there, not copied or refused."""
        if self.mode is Mode.HOLD:
            return None
        copy, why = self.judged(name)
        if copy:
            say_once_as(
                "unsigned-",
                name,
                f"central configuration: {name} {why}: not taken, the last good settings stay" if why else "",
            )
        return None if why else copy

    def gone_keep(self, name: str) -> bool:
        """A file gone from the folder: its last copy stays with signing on, unless a valid manifest leaves it out
        (removed by the manager); one the manifest lists but the folder lacks is a folder copied in part."""
        return self.signed and (not self.manifest or name in self.manifest.files)
