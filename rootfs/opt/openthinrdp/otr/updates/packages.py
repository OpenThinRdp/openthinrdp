"""The packages of Debian that come in a package of OpenThinRDP: FreeRDP and the others built here."""

from pathlib import Path

from .. import device, shell


def debs(package: Path) -> list[Path]:
    """Those for this device, of debs/ and debs/ARCHITECTURE: a Raspberry Pi never gets the FreeRDP of a PC."""
    ours = device.architecture()
    found = [*sorted((package / "debs").glob("*.deb")), *sorted((package / "debs" / ours).glob("*.deb"))]
    return [deb for deb in found if shell.output("dpkg-deb", "-f", deb, "Architecture").strip() in (ours, "all")]
