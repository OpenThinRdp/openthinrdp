"""run security_updates: whether Debian's security updates fit on the disk (0) or wait (1), asked before each run of
theirs (ExecCondition of apt-daily-upgrade.service). unattended-upgrades does not look, and a disk full in the middle of
dpkg leaves half-installed packages."""

import sys

from . import apt, disk, paths
from .events import once

SAID = paths.RUN / "openthinrdp-security-room"  # the device looks every 12 hours, and says it once per start


def main() -> int:
    try:
        # all the upgrades there are, on the safe side: the security ones are some of them
        why = disk.lacks(apt.cost("upgrade"))
    except apt.Refused:
        return 0  # apt itself will say what is wrong
    once(SAID, "no room" if why else "", f"Debian security updates wait: {why}")
    return 1 if why else 0


if __name__ == "__main__":
    sys.exit(main())
