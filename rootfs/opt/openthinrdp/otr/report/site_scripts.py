"""config\\scripts\\<name>.sh of the management folder, copied to the device (otr/scripts.py runs the copies). Only
what the signed manifest lists, under its name: a script may run as root."""

from pathlib import Path

from .. import events, files, scripts
from .trust import Mode, Trust, say_once, say_once_as

PLACE = "config/scripts/"


def forget(listed: frozenset[str] = frozenset()) -> None:
    """The copies of the folder go, but those of the names LISTED."""
    for copy in scripts.kept().glob("*.sh"):
        if copy.name not in listed:
            copy.unlink()
            events.event(f"script {copy.stem} removed from the device")


def _why_not(found: Path) -> str:
    """What is wrong with the file of the folder before it is copied."""
    if not scripts.NAME.fullmatch(found.stem):
        return "its name is not 1 to 40 letters, digits, - or _"
    if found.is_symlink():
        return "it is a symbolic link"
    return "it is larger than 64 KB" if found.stat().st_size > scripts.LARGEST else ""


def _take(trust: Trust, found: Path) -> None:
    """One script; one that is refused leaves the copy in use."""
    place = f"{PLACE}{found.name}"
    why, copy = _why_not(found), None
    if not why:
        copy, why = trust.judged(place)
        if not copy:
            return
    say_once_as("script", place, f"script {found.name} of the management folder REFUSED: {why}" if why else "")
    if why or not copy:
        return
    target, content = scripts.kept() / found.name, copy.read_bytes()
    if not target.is_file() or target.read_bytes() != content:
        files.write(target, content)
        events.event(f"script {found.stem} from the management folder")


def sync(trust: Trust) -> None:
    """The copies of the device as the folder has its scripts; nothing changes while no valid manifest holds."""
    if trust.mode is Mode.HOLD:
        return
    signed = trust.mode is Mode.MANIFEST and trust.manifest is not None
    listed = trust.manifest.files if signed and trust.manifest else {}
    forget(frozenset(name.removeprefix(PLACE) for name in listed if name.startswith(PLACE)))
    found = [trust.share.root / PLACE / name for name in trust.share.names(PLACE, "*.sh")]
    say_once(
        "scripts",
        "scripts of the management folder not taken: they need signed configuration (CONFIG_SIGNED=required)"
        if found and not signed
        else "",
    )
    if signed and found:
        scripts.kept().mkdir(parents=True, exist_ok=True)
        scripts.kept().chmod(0o755)  # the kiosk account reads them too
        for script in found:
            _take(trust, script)
