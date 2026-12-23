"""The security notice of the project: a small signed file that tells the devices below a version of a security problem
fixed in it.

NOTICE.txt in the release tagged "notice", so that it changes without a release: id=, severity=security, fixed_in=,
text_en= (text_<language>= when there are), url= (https, optional). A device of a management folder never asks GitHub:
the manager puts the files in updates\\notice. The last good notice is kept; a device below fixed_in shows it above the
sign-in screen."""

import re
import tempfile
from pathlib import Path

from .. import conf, files, paths, signed
from ..events import event
from ..settings import central
from . import work
from .source import Folder, Release, Silent, get_signed

NAME = "NOTICE.txt"
KEPT = paths.STATE / "notice.txt"
SHOWN = paths.RUN / "openthinrdp-notice"
ASKED = work.DIR / "notice-checked"
GONE = work.DIR / "notice-gone"
BAD = work.DIR / "bad-notice"
PAUSE = 3 * 3600
CONTROL = re.compile(r"[\x00-\x1f\x7f]")


def _publish(settings: conf.Layers) -> None:
    """For the sign-in screen, on a device below the version that fixes the problem."""
    notice, running = conf.parse(files.read(KEPT)), work.running()
    text = CONTROL.sub("", notice.get(f"text_{settings.get('LANGUAGE').lower()}") or notice.get("text_en", ""))[:400]
    if not (text and running) or work.reaches(running, notice["fixed_in"]):
        SHOWN.unlink(missing_ok=True)
        return
    url = notice.get("url", "").strip()
    url = url if re.fullmatch(r"https://[A-Za-z0-9./_~%?=&#:+-]{1,200}", url) else ""
    files.write(
        SHOWN,
        f"id={notice['id']}\ntext={text}\nurl={url}\nmanaged={'yes' if central.managed() else 'no'}\n"
        f"fixed_in={notice['fixed_in']}\n",
    )


def _valid(notice: dict[str, str]) -> bool:
    return bool(
        re.fullmatch(r"[A-Za-z0-9._-]{1,40}", notice.get("id", ""))
        and notice.get("severity") == "security"
        and re.fullmatch(r"[0-9A-Za-z._-]{1,30}", notice.get("fixed_in", ""))
        and notice.get("text_en")
    )


def _take(source: Folder | Release) -> None:
    """The notice there is now takes the place of the one kept."""
    keys = [signed.project()]
    with tempfile.TemporaryDirectory() as folder:
        copy = Path(folder) / NAME
        if not get_signed(source, NAME, copy, keys):
            # gone at the second time: files being replaced on GitHub are missing for a moment
            if GONE.exists():
                KEPT.unlink(missing_ok=True)
                GONE.unlink()
            else:
                GONE.touch()
            return
        GONE.unlink(missing_ok=True)
        text = files.read(copy) or ""
        try:
            signed.verify("notice", copy, keys)
            good = _valid(conf.parse(text))
        except signed.Refused:
            good = False
        if good:
            files.write(KEPT, text)
        elif files.read(BAD) != text:  # said once
            files.write(BAD, text)
            event("security notice ignored: it does not verify (signature or content)")


def check(folder: Path | None = None) -> None:
    """FOLDER = the management folder, mounted; None = GitHub, at most every 3 hours once it answered."""
    settings = conf.Layers()
    if folder:
        source: Folder | Release | None = Folder(folder / "updates/notice")
    elif central.managed() or work.younger(ASKED, PAUSE):
        source = None
    else:
        source = Release(settings.get("UPDATE_GITHUB"), "notice")
    if source:
        try:
            _take(source)
            if not folder:
                ASKED.touch()
        except Silent:
            pass
    _publish(settings)
