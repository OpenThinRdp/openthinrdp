"""The logo and the background picture of the management folder: config\\branding\\<hostname>\\<x>.png, else
config\\branding\\<x>.png, else the image's own; copied to /var/lib/openthinrdp/branding, on the terms of Trust. A file
that is refused or cannot be copied leaves the picture in use."""

from pathlib import Path

from .. import events, files, paths
from .trust import Mode, Trust, sha256

LARGEST = 2 * 1024 * 1024
# what a picture is called in the events, and its largest width and height in pixels
PICTURES = {"logo": ("logo", 400, 240), "splash": ("background picture", 1024, 640)}


def fits(file: Path, width: int, height: int) -> bool:
    """A PNG no larger than LARGEST, its size in pixels (the IHDR chunk) within the limits."""
    if file.stat().st_size > LARGEST:
        return False
    head = file.read_bytes()[:24]
    return (
        head[:8] == b"\x89PNG\r\n\x1a\n"
        and len(head) == 24
        and 1 <= int.from_bytes(head[16:20], "big") <= width
        and 1 <= int.from_bytes(head[20:24], "big") <= height
    )


def _reject(kept: Path, name: str, copy: Path, why: str, origin: str) -> None:
    """Said once per file."""
    seen, mark = kept / "rejected", f"{name} {sha256(copy)}"
    before = files.read(seen) or ""
    if mark not in before.split("\n"):
        files.write(seen, f"{before}{mark}\n")
        events.event(f"{PICTURES[name][0]} of the management folder REJECTED ({origin}): {why}")


def _removed(trust: Trust, places: list[str], target: Path, what: str) -> str | None:
    """No picture of this name in the folder: the image's own; None while the folder may be copied in part."""
    # with signing on, one the signed manifest lists is a folder copied in part
    if trust.mode is Mode.MANIFEST and trust.manifest and any(place in trust.manifest.files for place in places):
        return None
    if target.exists():
        target.unlink()
        events.event(f"{what} removed from the management folder: back to the image's own")
    return "image"


def _take(trust: Trust, kept: Path, name: str, device: str) -> str | None:
    """Where the picture in use now comes from: device, common or image; None: as before."""
    what, width, height = PICTURES[name]
    target = kept / f"{name}.png"
    places = {f"config/branding/{device}/{name}.png": "device", f"config/branding/{name}.png": "common"}
    place = next((p for p in places if trust.share.has(p)), None)
    if place is None:
        return _removed(trust, list(places), target, what)
    if not (copy := trust.share.take(place)):
        return None
    why = trust.refusal(place, copy) or (
        "" if fits(copy, width, height) else f"not a PNG, or over 2 MB or {width}x{height} pixels"
    )
    if why:
        _reject(kept, name, copy, why, places[place])
        return None
    if not target.is_file() or copy.read_bytes() != target.read_bytes():
        files.write(target, copy.read_bytes())
        events.event(f"{what} from the management folder ({places[place]})")
    return places[place]


def sync(trust: Trust, device: str) -> None:
    kept = paths.STATE / "branding"
    kept.mkdir(parents=True, exist_ok=True)
    before = dict(line.partition("=")[::2] for line in (files.read(kept / "source") or "").split("\n") if line)
    now = {name: _take(trust, kept, name, device) or before.get(name) for name in PICTURES}
    files.write(kept / "source", "".join(f"{name}={origin}\n" for name, origin in now.items() if origin))
