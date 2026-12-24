"""run session.keep_log: at shutdown, before the kiosk stops (openthinrdp-keep-log.service). The log of FreeRDP is in
/run, gone at the next start: its end is kept as last-session.log. A FreeRDP still running was switched off in a session
instead of signing out, often because the session was frozen: what it was doing and the whole diagnostics are kept
too."""

import time

from .. import device, events, files, paths, shell
from ..health import bundle
from . import hang

LAST = paths.LOG / "last-session.log"


def main() -> None:
    running = shell.output("pgrep", "-x", "xfreerdp3").split()
    if running:
        hang.report(int(running[0]))
        kept = "its threads in session-hang.log, its log in last-session.log"
        events.event(f"power off with a session still open (FreeRDP {running[0]}): {kept}")
    said = ""
    if before := device.kiosk_file(f"{paths.SESSION_LOG}.prev", 300_000):
        said += f"=== the attempt before\n{before}"
    if last := device.kiosk_file(paths.SESSION_LOG, 2_000_000):
        said += f"=== the last session, until {time.strftime('%Y-%m-%d %H:%M:%S')}\n{last}"
    if said:  # else no session since the start: the one of before stays
        try:
            files.write(LAST, said)
        except OSError as why:
            events.event(f"last session log: could not be written: {why}")
    if running:
        try:
            bundle.collect("power-off")  # sent to the management folder by the next report
        except OSError as why:
            events.event(f"diagnostics at power off: {why}")


if __name__ == "__main__":
    main()
