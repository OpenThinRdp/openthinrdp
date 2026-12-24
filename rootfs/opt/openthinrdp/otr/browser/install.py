"""run browser.install: the browser of the settings on the device and no other, none without a web page. It takes
minutes: the settings saved and the start of the device run it in a unit of its own (start). The security updates keep
it up to date."""

import os
import sys

from .. import apt, conf, device, files, need, paths, shell
from ..events import event
from . import CHROMIUM, TABLE, Browser, available, policy, wanted

STATE = paths.STATE / "browser-state"  # "NAME: installed", what came of the last run
LOCK = paths.RUN / "openthinrdp-browser.lock"
LOCK_WAIT = 300
UNIT = "openthinrdp-browser-install"  # the kiosk waits for its end
NO_PAGE = "no web page in the settings"
NONE = f"none: no browser ({NO_PAGE})"
MAKERS_JOB_OFF = 'repo_add_once="false"\nrepo_reenable_on_distupgrade="false"\n'


def settled(settings: conf.Layers) -> bool:
    """Nothing to install or remove."""
    state, browser = files.value(STATE), wanted(settings)
    there = apt.installed()
    if browser is None:
        return state == NONE or not (state or CHROMIUM.package in there)
    if browser.name not in available():
        return state == unavailable(browser)
    return state == f"{browser.name}: installed" and browser.package in there


def unavailable(browser: Browser) -> str:
    return f"{browser.name}: not available on {device.architecture()}"


def start(settings: conf.Layers, *options: str) -> None:
    """In the background, when there is something to do. OPTIONS: of systemd-run."""
    if not settled(settings):
        shell.apart(UNIT, paths.HOME / "run", "browser.install", options=options)


def remove(browser: Browser, why: str = "") -> None:
    """Its repository only once its packages are gone: a browser left on the disk still gets its updates."""
    if packages := apt.installed(browser.family):
        apt.remove(*packages)
        event(f"browser: {browser.label} removed{why and f' ({why})'}")
    if browser.repository:
        browser.repository.remove()


def install(browser: Browser) -> None:
    event(f"browser: installing {browser.label}")
    if browser.repository:
        browser.repository.add()
    else:
        apt.refresh()
    if browser.defaults:
        browser.defaults.write_text(MAKERS_JOB_OFF)
    apt.add(browser.package)
    event(f"browser: {browser.label} installed")


def settle(browser: Browser | None) -> None:
    """Chromium goes last: it opens the pages until the browser chosen is there."""
    for other in TABLE.values():
        if other not in (browser, CHROMIUM):
            remove(other)
    if browser is CHROMIUM:
        need.add("chromium")
        return
    if browser and browser.package not in apt.installed():
        install(browser)
    remove(CHROMIUM, f"{browser.label} chosen" if browser else NO_PAGE)


def main() -> int:
    with files.locked(LOCK, float(os.environ.get("OTR_LOCK_WAIT", LOCK_WAIT))) as mine:
        if not mine:
            event("browser: another install did not finish in time, gave up")
            return 1
        settings = conf.Layers()
        browser = wanted(settings)
        if browser and browser.name not in available():
            files.write(STATE, f"{unavailable(browser)}\n")
            event(f"browser: {browser.name} not available on {device.architecture()}")
            return 1
        name = browser.name if browser else "none"
        files.write(STATE, f"{name}: installing\n")
        try:
            settle(browser)
        except apt.Refused as why:
            files.write(STATE, f"{name}: failed\n")
            event(f"browser: the change to {name} failed ({why}), tried again at the next start")
            return 1
        files.write(STATE, f"{name}: installed\n" if browser else f"{NONE}\n")
        policy.write(settings)  # the packages may have touched its folders
    return 0


if __name__ == "__main__":
    sys.exit(main())
