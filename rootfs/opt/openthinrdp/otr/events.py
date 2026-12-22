"""The events of the device: one line each, read by the report and by who looks at the device."""
import fcntl
import time

from . import files, paths


def event(text: str) -> None:
    line = f"{time.strftime('%Y-%m-%d %H:%M:%S')} {' '.join(text.splitlines())}\n"
    try:
        with open(paths.EVENTS, "ab") as f:
            fcntl.flock(f, fcntl.LOCK_EX)      # shorten() takes it too
            f.write(files.to_bytes(line))
    except OSError:
        pass                                    # a full disk stops no work


def shorten(over: int = 3000, keep: int = 2000) -> None:
    """The log never grows past OVER lines. The same file, which the kiosk writes too, under the lock of its writers."""
    try:
        with open(paths.EVENTS, "r+b") as f:
            fcntl.flock(f, fcntl.LOCK_EX)
            lines = f.readlines()
            if len(lines) > over:
                f.seek(0)
                f.writelines(lines[-keep:])
                f.truncate()
    except OSError:
        pass
