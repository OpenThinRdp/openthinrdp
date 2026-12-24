"""The band above the sign-in screen: a security notice of the project, or a newer version."""

import asyncio
import re
from pathlib import Path

from .. import conf, events, files, paths, tasks
from ..session.person import Button, Message, ok
from .screens.corners import Band
from .state import Kiosk

ANSWER_MOST = 600  # seconds: the package is downloaded and checked before the answer


def _read(file: Path) -> dict[str, str]:
    return conf.parse(files.read(file))


def band(kiosk: Kiosk) -> Band | None:
    """None = nothing to say, or closed already since the kiosk started."""
    say, notice, newer = kiosk.say, _read(paths.NOTICE), _read(paths.NEWER)
    name, version = notice.get("id", ""), newer.get("version", "")
    close = [Button("close", say.show("CLOSE"), main=True)]
    if name and notice.get("text") and name not in kiosk.closed:
        text = "\n".join(filter(None, (notice["text"], notice.get("url"))))
        if notice.get("managed") == "yes" or kiosk.settings.get("UPDATE_FROM") != "github":
            return Band(
                say.show("NOTICE_T"), f"{text}\n\n{say.show('NOTICE_MANAGED')}", close, lambda _: kiosk.closed.add(name)
            )
        buttons = [Button("later", say.show("NOTICE_LATER")), Button("update", say.show("NOTICE_UPDATE"), main=True)]
        return Band(say.show("NOTICE_T"), text, buttons, lambda pressed: _pressed(kiosk, name, pressed))
    if re.fullmatch(r"[0-9A-Za-z._-]+", version) and version not in kiosk.closed:
        text = say.show("NEWER_SECURITY" if newer.get("security_missing") == "yes" else "NEWER", version)
        return Band(say.show("NEWER_T"), text, close, lambda _: kiosk.closed.add(version))
    return None


def _pressed(kiosk: Kiosk, name: str, pressed: str) -> None:
    kiosk.closed.add(name)
    if pressed == "update":
        tasks.alone(_update(kiosk, name))


async def _update(kiosk: Kiosk, name: str) -> None:
    """Asked to the updater (otr/updates), which says "started" or why not."""

    def answered() -> int:
        return paths.UPDATE_ANSWER.stat().st_mtime_ns if paths.UPDATE_ANSWER.is_file() else 0

    before = answered()
    paths.UPDATE_ASKED.write_text(f"{name}\n")
    events.event(f"software update: asked now on the device, from the security notice {name}")
    for _ in range(ANSWER_MOST):
        await asyncio.sleep(1)
        if answered() != before:
            break
    said = files.value(paths.UPDATE_ANSWER) if answered() != before else ""
    say, started = kiosk.say, said == "started"
    text = say.show("NOTICE_STARTED") if started else say.show("NOTICE_NOT_STARTED", said or "-")
    message = Message("info" if started else "warn", say.show("NOTICE_T"), text)
    await kiosk.screens.ask(message, ok(say), seconds=60)
