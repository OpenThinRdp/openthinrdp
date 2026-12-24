"""The certificate authorities of the organization (of the image, of an update, of the manager) in the trust store of
the system, for FreeRDP (RDP_CERT=verify), Python and the others that use it. The browsers have their own."""

import shutil
from pathlib import Path

from . import events, paths, shell

OURS = paths.ETC / "ca"
STORE = Path("/usr/local/share/ca-certificates/openthinrdp")


def _held(folder: Path) -> dict[str, bytes]:
    return {file.name: file.read_bytes() for file in folder.glob("*.crt")}


def install(note: str = "") -> None:
    """Those of now and no other. Written aside first: with an OSError the store is as it was. NOTE goes into the
    event."""
    wanted = _held(OURS)
    if wanted == _held(STORE):
        return
    new = STORE.with_name(f"{STORE.name}.new")
    shutil.rmtree(new, ignore_errors=True)
    new.mkdir(parents=True)
    for name, certificate in wanted.items():
        (new / name).write_bytes(certificate)
    shutil.rmtree(STORE, ignore_errors=True)
    new.rename(STORE)
    if not shell.succeeds("update-ca-certificates", "--fresh"):
        shutil.rmtree(STORE)  # not in use: the next time they are still to do
        raise OSError("update-ca-certificates failed")
    more = f" ({note})" if note else ""
    events.event(f"certificate authorities of the site: {len(wanted)} in the system trust store{more}")
