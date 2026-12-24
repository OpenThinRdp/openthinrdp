"""run firmware: what this hardware lacks, from the Debian mirror (openthinrdp-firmware.timer, an update).
run firmware catalog: which package each file is in (the build of the image)."""

import sys

from . import catalog, missing

match sys.argv[1:]:
    case []:
        sys.exit(0 if missing.install() else 1)
    case ["catalog"]:
        catalog.update(whole=True)
    case _:
        sys.exit("usage: run firmware [catalog]")
