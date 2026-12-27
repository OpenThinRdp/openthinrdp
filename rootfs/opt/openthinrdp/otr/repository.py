"""The repository of a maker whose program is not in Debian: signed with the maker's own key, looked at by the security
updates too."""

import http.client
import re
from dataclasses import dataclass
from pathlib import Path

from . import apt, device, files, signed

APT = Path("/etc/apt")
KEYRINGS = Path("/usr/share/keyrings")
LONGEST = 120  # seconds for the key to arrive
LARGEST_KEY = 1 << 20  # bytes: more than that is no key


@dataclass(frozen=True)
class Repository:
    source: str  # address, suite and component
    key: str  # the address of its key
    pins: tuple[str, ...]  # the main keys that file may hold: apt trusts every key in it
    keyring: str  # the names of its files here
    list: str  # as the maker's own package calls it, so that it is not there twice
    origin: str

    @property
    def _files(self) -> tuple[Path, Path, Path]:
        return (
            KEYRINGS / self.keyring,
            APT / f"sources.list.d/{self.list}.list",
            APT / f"apt.conf.d/{self.origin}",
        )

    @property
    def _updates(self) -> str:
        """Its packages among the security updates."""
        host = re.sub(r"^https://([^/]+).*", r"\1", self.source)
        return f'Unattended-Upgrade::Origins-Pattern {{\n        "site={host}";\n}};\n'

    def _fetched(self) -> bytes:
        """Its key; Refused when it is not the one known. A maker that changes key is refused until PINS has the new
        one."""
        import urllib.request  # slow to load, and the kiosk reads the table of the browsers at its start

        try:
            # an https address of the table of this program, its answer checked by fingerprint
            # nosemgrep: python.lang.security.audit.dynamic-urllib-use-detected.dynamic-urllib-use-detected
            with urllib.request.urlopen(self.key, timeout=LONGEST) as answer:
                key = bytes(answer.read(LARGEST_KEY))
        except (OSError, http.client.HTTPException) as why:
            raise apt.Refused(f"its key could not be fetched: {why}") from why
        found = signed.openpgp_fingerprints(key)
        if not found or not set(found) <= set(self.pins):
            raise apt.Refused("its key is not the one expected (fingerprint)")
        return key

    def add(self) -> None:
        """Its packages can be installed; Refused says why they cannot."""
        key = self._fetched()
        keyring, sources, updates = self._files
        try:
            files.write(keyring, key)
            files.write(sources, f"deb [arch={device.architecture()} signed-by={keyring}] {self.source}\n")
            files.write(updates, self._updates)
        except OSError as why:
            raise apt.Refused(f"its repository could not be put in place: {why}") from why
        if not apt.refresh(now=True):
            raise apt.Refused("its package lists could not be fetched")

    def remove(self) -> None:
        keyring, sources, updates = self._files
        keyring.unlink(missing_ok=True)
        sources.unlink(missing_ok=True)
        if files.read(updates) == self._updates:  # one file for all the browsers: of this one only
            updates.unlink()
