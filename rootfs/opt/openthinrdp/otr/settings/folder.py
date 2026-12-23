"""The settings of the management folder put to use: central-apply.sh, at every report.

report.sh keeps the last good copies of the files of the folder (central-common, -group, -host.conf). Here they become
one set of settings, checked as those typed at the device; an invalid one is refused whole and the last good settings
stay."""

import hashlib
import re
import sys
import time
from pathlib import Path

from .. import conf, events, files, paths, texts
from . import central, save, schema
from .check import Check
from .device import Device

SCOPES = ("common", "group", "host")
SECRETS = ("WIFI_PSK", "WIFI_PSK_2", "WIFI_PSK_3", "WIFI_PSK_4", "MGMT_PASSWORD", "EAP_PASSWORD")
NEVER_RELEASED = {"HOSTNAME", "MGMT_SHARE", *SECRETS}  # without them the device would be lost to its manager
STATUS = paths.STATE / "central-status"
MANAGED = paths.STATE / "central-managed"  # the keys the folder set at the last run
REJECTED = paths.STATE / "central-rejected"  # the files refused, said once
KEPT = paths.STATE / "central-release-failed"
NOT_APPLIED = paths.STATE / "central-not-applied"  # the programs and secrets that failed, tried again


def parse(text: str) -> dict[str, str]:
    """A file written by the manager or by hand: spaces around the = and the lines, the last line of a key wins."""
    lines = re.findall(
        r"^[ \t]*([A-Z][A-Z0-9_]*)[ \t]*=[ \t]*(.*?)[ \t\r]*$", text.removeprefix("\ufeff"), re.MULTILINE
    )
    return dict(lines)


class Folder:
    """The settings the folder gives this device."""

    def __init__(self, known: set[str], own: set[str]) -> None:
        self.copies = {
            scope: text for scope in SCOPES if (text := files.read(paths.STATE / f"central-{scope}.conf")) is not None
        }
        self.given: dict[str, str] = {}
        for scope, text in self.copies.items():
            # what identifies one device is never taken from the site's or a group's file
            self.given |= {k: v for k, v in parse(text).items() if k in known and (scope == "host" or k not in own)}

    @property
    def signature(self) -> str:
        return hashlib.sha256(files.to_bytes("\0".join(self.copies.values()))).hexdigest()

    def add_pending(self) -> None:
        """What was changed at the device with its PIN counts more, until the manager has put it in the file of the
        device."""
        waiting = parse(files.read(central.PENDING) or "")
        for key in [k for k, v in waiting.items() if self.given.get(k) == v]:
            events.event(f"settings changed with the PIN: {key} is now in the file of this device")
            del waiting[key]
        self.given |= waiting
        if waiting:
            files.write(central.PENDING, "".join(f"{k}={v}\n" for k, v in waiting.items()), 0o600)
        else:
            central.PENDING.unlink(missing_ok=True)

    def hide(self, text: str) -> str:
        """A refused value may be a secret: the events and the status go to the folder."""
        for value in (self.given.get(k, "") for k in SECRETS):
            text = text.replace(value, "(hidden)") if len(value) >= 3 else text
        return text


def once(mark: Path, said: str, event: str) -> None:
    """The event, unless the last one was about the same."""
    if files.read(mark) != said:
        events.event(event)
        files.write(mark, said)


class Run:
    def __init__(self) -> None:
        self.device, self.schema = Device(), schema.load()
        self.device.prepare()
        self.settings = conf.Layers()
        self.say = texts.Texts(self.settings.get("LANGUAGE"))
        self.folder = Folder({*self.settings.keys, *SECRETS}, set(self.schema.lists["hostonly"]))
        self.now = time.strftime("%Y-%m-%d %H:%M")

    def check(self, given: dict[str, str]) -> Check:
        return Check(given, self.settings, self.schema, self.device, lenient=False)

    def reasons(self, check: Check) -> str:
        return self.folder.hide(" ".join(save.explained(check, self.say)))

    def put_in_use(self, check: Check) -> None:
        """Saved and in use. What failed is kept, said once and tried again at the next report."""
        if failed := save.commit(check):
            names = " ".join(failed)
            event = f"central configuration saved, but not all of it is in use: {names} failed, tried again later"
            once(NOT_APPLIED, names, event)
        elif NOT_APPLIED.exists():
            NOT_APPLIED.unlink()
            events.event("central configuration: all of it is in use now")

    def release(self) -> tuple[list[str], list[str]]:
        """The keys the folder set before and no longer does go back to the default: (released, kept because the rest
        would not be valid without them)."""
        before = (files.read(MANAGED) or "").split()
        gone = [
            k for k in before if k not in self.folder.given and k not in NEVER_RELEASED and k in self.settings.device
        ]
        if not gone:
            return [], []
        names, settings = " ".join(gone), self.settings
        self.settings = settings.without(gone)
        check = self.check({})
        if check.errors:
            self.settings = settings
            once(
                KEPT,
                names,
                "central configuration: keys removed centrally NOT released, the result would be invalid: "
                f"{names} ({self.reasons(check)})",
            )
            return [], gone
        self.put_in_use(check)
        KEPT.unlink(missing_ok=True)
        events.event(f"central configuration: keys no longer managed centrally, back to the defaults: {names}")
        return gone, []

    def reject(self, reasons: str) -> str:
        once(REJECTED, self.folder.signature, f"central configuration REJECTED (the previous one stays): {reasons}")
        return f"REJECTED {self.now}: {reasons[:120]}"

    def apply(self) -> str:
        """The status to write."""
        wanted = self.check(self.folder.given)
        if wanted.errors:
            return self.reject(self.reasons(wanted))
        current, new = (conf.parse("\n".join(save.printed(c))) for c in (self.check({}), wanted))
        differ = [k for k in new if new[k] != current[k]]
        if differ or NOT_APPLIED.exists():
            changes = self.check({k: self.folder.given[k] if k in SECRETS else new[k] for k in differ})
            if changes.errors:
                return self.reject(self.reasons(changes))
            self.put_in_use(changes)
        if differ:
            shown = " ".join(f"{k}(hidden)" if k in SECRETS else k for k in differ)
            events.event(f"central configuration applied: {shown}")
        REJECTED.unlink(missing_ok=True)
        return f"applied {self.now}: {' '.join(differ)}" if differ else f"in line {self.now}"

    def status(self) -> str:
        """The status to write: what is not in use counts, unless the files were refused."""
        status = self._followed()
        if (failed := files.read(NOT_APPLIED)) and not status.startswith("REJECTED"):
            return f"NOT ALL APPLIED {self.now}: {failed} failed"
        return status

    def _followed(self) -> str:
        if not self.folder.copies and not files.read(MANAGED) and not NOT_APPLIED.exists():
            return "no central configuration"
        self.folder.add_pending()
        released, kept = self.release()
        files.write(MANAGED, "".join(f"{k}\n" for k in sorted({*self.folder.given, *kept})))
        if not self.folder.copies:
            if NOT_APPLIED.exists():
                self.put_in_use(self.check({}))
            return "no central configuration" + (f" (released: {' '.join(released)})" if released else "")
        return self.apply()


def main() -> int:
    with save.lock():
        run = Run()
        try:
            status = run.status()
        except save.Failed as e:
            status = run.reject(run.say.say(*e.args))
    files.write(STATUS, status + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
