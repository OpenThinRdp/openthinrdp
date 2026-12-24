"""run rdp_action: FreeRDP's /action-script (only with SESSION_CLOSE_KEY, through rdp-action.sh). The key of the site
closes the session, as a disconnect from Windows does. Runs as the kiosk account, started by FreeRDP:
    key          the combinations FreeRDP watches, one a line, in its own form (lower case, the modifiers in the order
                 shift, ctrl, alt, super, then the key: "ctrl+alt+q")
    key COMBO    one of them pressed: "key-local" = the keys are not sent to Windows
    xevent       the X events FreeRDP may report: none"""

import os
import subprocess
import sys

from . import conf, paths


def close() -> None:
    """The mark tells the session that FreeRDP ends because of the key: no reconnection."""
    (paths.KIOSK_RUN / paths.CLOSED_BY_KEY).touch()
    print("key-local")
    # FreeRDP waits for this program and its output: it is killed right after, not under it
    subprocess.Popen(
        ["sh", "-c", f"sleep 0.3; pkill -TERM -u {os.getuid()} -x xfreerdp3"],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        start_new_session=True,
    )


def main(arguments: list[str]) -> int:
    match arguments:
        case ["key", *pressed]:
            key = conf.Layers().get("SESSION_CLOSE_KEY")
            if key and (not pressed or not pressed[0]):
                print(key)
            elif key and pressed[0] == key:
                close()
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
