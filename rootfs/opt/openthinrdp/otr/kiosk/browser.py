"""The web page of the sign-in screen, and the page that is the whole kiosk (WEB_BUTTON=kiosk)."""

import asyncio
import contextlib
import hashlib
import os
import re
import shutil
import signal
import time
from pathlib import Path

from .. import client, conf, events, files, paths, shell, tasks, x11
from ..browser import CHROMIUM, UNIT, Browser, chosen, wanted
from ..session.person import Message, ok
from ..tasks import first
from .state import Kiosk

INSTALLING = 600  # seconds for a browser chosen in the settings to be installed (otr/browser/install.py)
UNUSED = 60  # seconds without input before the page of the kiosk is loaded again
CLOSING = 5
CHROMIUM_OPTIONS = (
    "--no-first-run",
    "--no-default-browser-check",
    "--password-store=basic",
    "--disable-features=Translate,MediaRouter",
)
FULL_SCREEN = (
    "--noerrdialogs",
    "--disable-infobars",
    "--disable-session-crashed-bubble",
    "--overscroll-history-navigation=0",
)


async def _installed(kiosk: Kiosk, browser: Browser) -> str:
    """Its program; "" when it cannot be had. No browser is in the image: the first page that needs one waits for it."""
    if program := shutil.which(browser.package):
        return program
    say = kiosk.say
    with kiosk.screens.busy(say.show("BROWSER_INSTALL_T"), say.show("BROWSER_INSTALL")):
        if browser is CHROMIUM:
            await client.request("browser.install")
        else:  # started when the setting was saved, or at the start of the device
            end = time.monotonic() + INSTALLING
            while (await shell.answer("systemctl", "is-active", UNIT)).strip() == "active" and time.monotonic() < end:
                await asyncio.sleep(2)
    if program := shutil.which(browser.package):
        return program
    message = Message("error", say.show("NO_BROWSER"), say.show("BROWSER_INSTALL_FAIL"))
    await kiosk.screens.ask(message, ok(say), seconds=8)
    return ""


def _usable(settings: conf.Layers) -> Browser:
    """The one chosen. On a device with no web page nobody installs it: the report of the hardware then has Chromium."""
    browser = chosen(settings)
    return browser if wanted(settings) or shutil.which(browser.package) else CHROMIUM


async def _trust(database: Path) -> None:
    """The authorities of the organization, for Chromium and its kin (Firefox has them from its policies): those of now
    and no other. The name holds the certificate's digest, so a renewed one takes the place of the old."""
    wanted = {f"otr-{hashlib.sha256(f.read_bytes()).hexdigest()[:16]}": f for f in (paths.ETC / "ca").glob("*.crt")}
    certutil = ("certutil", "-d", f"sql:{database}")
    if not (database / "cert9.db").is_file():
        if not wanted:
            return
        database.mkdir(parents=True, exist_ok=True)
        await shell.answer(*certutil, "-N", "--empty-password")
    known = set(re.findall(r"^(otr-.*?)\s+\S*,\S*,\S*\s*$", await shell.answer(*certutil, "-L"), re.MULTILINE))
    for name in known - wanted.keys():
        await shell.answer(*certutil, "-D", "-n", name)
    for name in wanted.keys() - known:
        await shell.answer(*certutil, "-A", "-t", "C,,", "-n", name, "-i", str(wanted[name]))


def _firefox(profile: Path, scale: float, *, kiosk: bool) -> list[str]:
    """The scale goes into its profile (1.0 at 100%: a value once written stays)."""
    profile.mkdir(parents=True, exist_ok=True)
    (profile / "user.js").write_text(f'user_pref("layout.css.devPixelsPerPx", "{scale if scale != 1 else -1.0}");\n')
    return ["--no-remote", "--profile", str(profile), "--class", "OtrWeb", *(["--kiosk"] if kiosk else [])]


def _chromium(profile: Path, scale: float, how: str) -> list[str]:
    preferences = profile / "Default/Preferences"
    if said := files.read(preferences):  # after a hard power off it would ask to restore the pages
        clean = said.replace('"exit_type":"Crashed"', '"exit_type":"Normal"').replace(
            '"exited_cleanly":false', '"exited_cleanly":true'
        )
        if clean != said:
            files.write(preferences, clean, 0o600)
    page = {"kiosk": ("--kiosk", *FULL_SCREEN), "app": ("--start-maximized",), "browser": ("--start-maximized",)}[how]
    return [
        f"--user-data-dir={profile}",
        "--class=OtrWeb",
        *CHROMIUM_OPTIONS,
        *page,
        *([f"--force-device-scale-factor={scale}"] if scale != 1 else []),
    ]


async def show(kiosk: Kiosk, address: str, how: str) -> None:
    """HOW (WEB_BUTTON): app = only the sites allowed, browser = free, kiosk = full screen. Until the person closes it;
    the page of the kiosk also when its settings change. The profile stays, for the cookies; the passwords are not kept
    (otr/browser/policy.py)."""
    browser = _usable(kiosk.settings)
    program = await _installed(kiosk, browser)
    if not program:
        return
    profile, scale = Path.home() / ".config" / ("otr-kiosk" if how == "kiosk" else "otr-web"), kiosk.display.look.scale
    if browser.name == "firefox":
        command = [*_firefox(profile.with_name(f"{profile.name}-ff"), scale, kiosk=how == "kiosk"), address]
    else:
        await _trust(Path.home() / ".pki/nssdb")
        command = [*_chromium(profile, scale, how), f"--app={address}" if how == "app" else address]
    events.event(f"{'kiosk page: opening' if how == 'kiosk' else f'{how} opened:'} {address}")
    process = await asyncio.create_subprocess_exec(
        program, *command, stdout=asyncio.subprocess.DEVNULL, stderr=asyncio.subprocess.DEVNULL, start_new_session=True
    )
    try:
        await (first(process.wait(), _reload(kiosk), _other_page(kiosk, address)) if how == "kiosk" else process.wait())
    finally:
        await _close(process)


async def _close(process: asyncio.subprocess.Process) -> None:
    """No window of it stays behind the sign-in screen."""
    for how in (signal.SIGTERM, signal.SIGKILL):
        with contextlib.suppress(ProcessLookupError, TimeoutError):
            os.killpg(process.pid, how)
            async with asyncio.timeout(CLOSING):
                await process.wait()


async def _reload(kiosk: Kiosk) -> None:
    """The changes of the site, or the way out of an error page: every KIOSK_RELOAD_MIN minutes, when nobody uses it."""
    minutes = kiosk.settings.number("KIOSK_RELOAD_MIN", 10)
    while minutes:
        await asyncio.sleep(minutes * 60)
        while x11.idle() < UNUSED:
            await asyncio.sleep(UNUSED)
        x11.press("F5")
    await tasks.never()


async def _other_page(kiosk: Kiosk, address: str) -> None:
    while not kiosk.replaced and (kiosk.settings.get("WEB_BUTTON"), kiosk.settings.get("KIOSK_URL")) == (
        "kiosk",
        address,
    ):
        await kiosk.changed.wait()
        await kiosk.reload()
    events.event("kiosk page: settings or kiosk changed, closed to reopen it")
