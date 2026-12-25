"""run firmware: what this hardware lacks, from the Debian mirror (openthinrdp-firmware.timer, an update).
run firmware catalog: which package each file is in (the build of the image)."""

import sys

from . import catalog, missing

match sys.argv[1:]:
    case []:
        missing.install()  # what cannot be had is in the events: no failed unit for it
    case ["catalog"]:
        catalog.update(whole=True)
    case _:
        sys.exit("usage: run firmware [catalog]")
