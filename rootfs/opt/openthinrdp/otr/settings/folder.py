"""The settings of the management folder put to use: run settings.folder, at every report.

The report keeps the last good copies of the files of the folder (central-common, -group, -host.conf). Here they become
one set of settings, checked as those typed at the device; an invalid one is refused whole and the last good settings
stay."""

import hashlib
import re
import sys
import time

from .. import conf, events, files, paths, sealed, texts
from . import central, kiosk, pin, save, schema, values
from .check import Check
from .device import Device

SCOPES = central.SCOPES
SECRETS = (*values.WIFI_KEYS, "MGMT_PASSWORD", "EAP_PASSWORD", "PROXY_PASSWORD")
# without these the device would be lost to its manager
NEVER_RELEASED = {"HOSTNAME", "MGMT_SHARE", "MGMT_USER", *SECRETS}
STATUS = paths.STATE / "central-status"
MANAGED = paths.STATE / "central-managed"  # the keys the folder set at the last run
REJECTED = paths.STATE / "central-rejected"  # the files refused, said once
KEPT = paths.STATE / "central-release-failed"
NOT_APPLIED = paths.STATE / "central-not-applied"  # the programs and secrets that failed, tried again
WAITING = paths.STATE / "central-secrets-waiting"  # the secrets not encrypted for this device yet, said once


class Folder:
    """The settings the folder gives this device."""

    def __init__(self, known: set[str], own: set[str]) -> None:
        self.copies = central.copies()
        self.given: dict[str, str] = {}
        for scope, text in self.copies.items():
            # what identifies one device is never taken from the site's or a group's file
            self.given |= {
                k: v for k, v in central.parse(text).items() if k in known and (scope == "host" or k not in own)
            }
        self.waiting = self._open_secrets()

    def _open_secrets(self) -> list[str]:
        """The encrypted secrets in clear. One not encrypted for this device counts as not given (the device keeps its
        own); their names."""
        waiting = []
        for key in [k for k in SECRETS if sealed.is_sealed(self.given.get(k, ""))]:
            plain = sealed.opened(key, self.given[key])
            if plain is None:
                del self.given[key]
                waiting.append(key)
            else:
                self.given[key] = plain
        return waiting

    @property
    def signature(self) -> str:
        return hashlib.sha256(files.to_bytes("\0".join(self.copies.values()))).hexdigest()

    def add_pending(self, forbidden: set[str]) -> None:
        """What was changed at the device with its PIN counts more, until the manager has put it in the file of the
        device. Checked again: the file may not hold what the device could not have saved."""
        waiting = central.parse(files.read(central.PENDING) or "")
        for key in [k for k, v in waiting.items() if self.given.get(k) == v]:
            events.event(f"settings changed with the PIN: {key} is now in the file of this device")
            del waiting[key]
        if refused := sorted(waiting.keys() & forbidden):
            names = " ".join(refused)
            events.event(f"settings changed with the PIN NOT applied, not to be changed at the device: {names}")
            waiting = {k: v for k, v in waiting.items() if k not in forbidden}
        self.given |= waiting
        if waiting:
            files.write(central.PENDING, "".join(f"{k}={v}\n" for k, v in waiting.items()), 0o600)
        else:
            central.PENDING.unlink(missing_ok=True)

    def hide(self, text: str) -> str:
        """A refused value may be a secret: the events and the status go to the folder."""
        text = re.sub(r"(?<=:)[^:/@\s'\"]+(?=@)", "(hidden)", text)  # a password written in PROXY, by mistake
        for value in (self.given.get(k, "") for k in SECRETS):
            text = text.replace(value, "(hidden)") if len(value) >= 3 else text
        return text


class FolderRun:
    def __init__(self) -> None:
        self.device, self.schema = Device(), schema.load()
        pin.migrate()
        self.settings = conf.Layers()
        self.say = texts.Texts(self.settings.get("LANGUAGE"))
        self.folder = Folder({*self.settings.keys, *SECRETS}, set(self.schema.lists["hostonly"]))
        self.now = time.strftime(events.MINUTE)

    def check(self, given: dict[str, str], settings: conf.Layers | None = None) -> Check:
        return Check(given, settings or self.settings, self.schema, self.device, lenient=False)

    def reasons(self, check: Check) -> str:
        return self.folder.hide(" ".join(save.explained(check, self.say)))

    def put_in_use(self, check: Check) -> None:
        """Saved and in use. What failed is kept, said once and tried again at the next report."""
        if failed := save.commit(check, self.say):
            names = " ".join(failed)
            event = f"central configuration saved, but not all of it is in use: {names} failed, tried again later"
            events.once(NOT_APPLIED, names, event)
        elif NOT_APPLIED.exists():
            NOT_APPLIED.unlink()
            events.event("central configuration: all of it is in use now")

    def checked(self) -> tuple[Check, list[str], list[str]]:
        """What the folder gives, checked without the keys it set before and no longer does: they go back to the
        default in the same save. With them when the rest would not be valid without: they stay managed. Nothing is
        changed here. (the check, the keys released, the keys kept)"""
        before = (files.read(MANAGED) or "").split()
        given = self.folder.given
        gone = [k for k in before if k not in given and k not in NEVER_RELEASED and k in self.settings.device]
        released = self.check(given, self.settings.without(gone))
        if not released.errors:
            return released, gone, []
        wanted = self.check(given)
        if not wanted.errors:
            names = " ".join(gone)
            events.once(
                KEPT,
                names,
                "central configuration: keys removed centrally NOT released, the result would be invalid: "
                f"{names} ({self.reasons(released)})",
            )
        return wanted, [], gone

    def reject(self, reasons: str) -> str:
        events.once(
            REJECTED, self.folder.signature, f"central configuration REJECTED (the previous one stays): {reasons}"
        )
        return f"REJECTED {self.now}: {reasons[:120]}"

    def apply(self, wanted: Check, released: list[str]) -> list[str]:
        """One save: the keys that differ, and those released. The keys that differ."""
        self.settings = self.settings.without(released)
        current, new = (conf.parse("\n".join(save.printed(c))) for c in (self.check({}), wanted))
        # a secret the folder does not give stays the device's: it may differ with what goes with it (another network)
        differ = [k for k in new if new[k] != current[k] and (k not in SECRETS or k in self.folder.given)]
        if differ or released or NOT_APPLIED.exists():
            changes = self.check({k: self.folder.given[k] if k in SECRETS else new[k] for k in differ})
            if changes.errors:
                raise save.Failed(self.reasons(changes))
            self.put_in_use(changes)
        if released:
            KEPT.unlink(missing_ok=True)
            names = " ".join(released)
            events.event(f"central configuration: keys no longer managed centrally, back to the defaults: {names}")
        return differ

    def status(self) -> str:
        """The status to write: what is not in use counts, unless the files were refused."""
        status = self._followed()
        status += self._said_waiting()
        if NOT_APPLIED.exists() and not status.startswith("REJECTED"):  # there and not read is still not in line
            failed = files.value(NOT_APPLIED) or "something"
            return f"NOT ALL APPLIED {self.now}: {failed} failed"
        return status

    def _said_waiting(self) -> str:
        """The secrets the manager has not encrypted for this device yet: in the events once, after the status."""
        names = " ".join(self.folder.waiting)
        event = f"central configuration: {names} not encrypted for this device yet, the manager adds it"
        events.once(WAITING, names, event if names else "")
        return f" (waiting for {names})" if names else ""

    def _followed(self) -> str:
        # what was not read is not "no longer set": nothing is released, deleted nor written over, the next report tries
        if lost := central.unread(central.PENDING, MANAGED):
            events.once(paths.STATE / "central-unread", lost, f"central configuration: {lost} cannot be read now")
            return f"NOT ALL APPLIED {self.now}: {lost} cannot be read"
        events.once(paths.STATE / "central-unread", "", "")
        if not self.folder.copies and not files.read(MANAGED) and not NOT_APPLIED.exists():
            return "no central configuration"
        self.folder.add_pending(kiosk.forbidden(self.schema))
        wanted, released, kept = self.checked()
        differ: list[str] = []
        if not wanted.errors:
            differ = self.apply(wanted, released)
        elif self.folder.copies:
            return self.reject(self.reasons(wanted))
        files.write(MANAGED, "".join(f"{k}\n" for k in sorted({*self.folder.given, *kept})))
        if not self.folder.copies:
            return "no central configuration" + (f" (released: {' '.join(released)})" if released else "")
        if differ:
            shown = " ".join(f"{k}(hidden)" if k in SECRETS else k for k in differ)
            events.event(f"central configuration applied: {shown}")
        REJECTED.unlink(missing_ok=True)
        return f"applied {self.now}: {' '.join(differ)}" if differ else f"in line {self.now}"


def main() -> int:
    with files.locked(save.LOCK, save.LOCK_WAIT) as mine:
        if not mine:
            events.event("management folder: not looked at, a save is still going")
            return 0
        run = FolderRun()
        try:
            status = run.status()
        except save.Failed as e:
            status = run.reject(" ".join(e.args))
        except Exception as e:  # the status of the run before would go on saying "applied"
            # the kind alone: the words of an error may hold a secret
            files.write(STATUS, f"NOT ALL APPLIED {run.now}: stopped by an error ({type(e).__name__})\n")
            raise
    files.write(STATUS, status + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
