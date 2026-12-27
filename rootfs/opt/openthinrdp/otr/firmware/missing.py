"""The firmware this hardware uses and the disk lacks (hardware added later, a disk moved to another PC), from the
Debian mirror. Asked 5 minutes after the start and every hour: what cannot be had is said once."""

import re

from .. import apt, device, events, paths, shell
from . import by_hand, catalog, drivers, installed

LICENCES = paths.HOME / "firmware.debconf"  # accepted for the image too: a removal takes the answer away


def _once(kind: str, packages: set[str], said: str) -> None:
    events.once(paths.RUN / f"openthinrdp-firmware-{kind}", said if packages else "")


def _names(packages: set[str]) -> str:
    return " ".join(sorted(packages))


def _in_mirror(packages: set[str]) -> set[str]:
    """Without those renamed since the catalog was made: apt would refuse the others with them."""
    asked = shell.run("apt-cache", "show", "--no-all-versions", *sorted(packages))
    if asked.returncode in (shell.NOT_RUN, shell.TOO_LONG):  # not "none of them is there"
        raise apt.Refused("apt-cache did not answer")
    found = asked.stdout
    return set(re.findall(r"^Package: (\S+)", found, re.MULTILINE))


def _release() -> tuple[str, ...]:
    """The backports, as the image: the newest hardware is only in their firmware. A mirror of the site may have none,
    and apt refuses a release it does not know."""
    backports = f"{device.codename()}-backports"
    return ("-t", backports) if f",n={backports}," in shell.output("apt-cache", "policy") else ()


def _install(packages: set[str]) -> None:
    if not apt.refresh():
        raise apt.Refused("waiting for the Debian mirror")
    there = _in_mirror(packages)
    lost = packages - there
    _once("unknown", lost, f"firmware: not in the Debian mirror: {_names(lost)}")
    if there:
        shell.succeeds("debconf-set-selections", LICENCES)
        apt.add(*sorted(there), options=_release())
        events.event(f"firmware: installed for this hardware: {_names(there)} (in use from the next start)")


def install() -> None:
    """What cannot be had now is said, and tried again by the next run."""
    if not device.installed():
        return
    known, running = catalog.update(), drivers.loaded()
    wanted = drivers.declared(running) + drivers.not_found()
    lacking = drivers.packages(wanted, running, known) - installed()
    kept_away = lacking & by_hand.removed()
    names = _names(kept_away)
    away = f"used by this hardware but removed by hand, not installed again: {names} (apt-get install {names})"
    _once("by-hand", kept_away, f"firmware: {away}")
    why = ""
    if missing := lacking - kept_away:
        try:
            _install(missing)
        except apt.Refused as refused:
            why = f"firmware: missing: {_names(missing)}, {refused}"
    events.once(paths.RUN / "openthinrdp-firmware-missing", why)
