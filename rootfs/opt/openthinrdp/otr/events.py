"""The events of the device: one line each, read by the report and by who looks at the device."""
import fcntl
import time

from . import files, paths


def event(text: str) -> None:
    line = f"{time.strftime('%Y-%m-%d %H:%M:%S')} {' '.join(text.splitlines())}\n"
    try:
        with open(paths.EVENTS, "ab") as f:
            fcntl.flock(f, fcntl.LOCK_EX)      # report.sh shortens the file under the same lock
            f.write(files.to_bytes(line))
    except OSError:
        pass                                    # a full disk stops no work
