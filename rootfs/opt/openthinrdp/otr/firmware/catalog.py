"""Which package a firmware file is in. Written when the image is built, with every package installed, and kept up to
date from dpkg: once a package is removed dpkg forgets its files, the catalog does not."""

import os
from pathlib import Path, PurePosixPath

from .. import files, paths, shell
from . import installed

CATALOG = paths.STATE / "firmware.map"  # "file<TAB>package": some names hold spaces
DPKG = Path("/var/lib/dpkg/status")  # changed by every install and removal
FOLDER = "/lib/firmware/"


def files_of(package: str) -> list[str]:
    """Its files, by their names below the firmware folder. From the records alone: at the installation the files are
    not on the disk yet, and only the names tell a folder from a file."""
    listed = files.lines(shell.output("dpkg-query", "-L", package))
    names = [name for _, _, name in (line.partition(FOLDER) for line in listed if line.startswith("/")) if name]
    folders = {str(folder) for name in names for folder in PurePosixPath(name).parents}
    return [name for name in names if name not in folders]


def bare(name: str) -> str:
    """The name a driver asks for: the kernel looks for the compressed file by itself."""
    return name.removesuffix(".xz").removesuffix(".zst")


def _read() -> dict[str, str]:
    lines = files.lines(files.old(CATALOG))  # not read: never written again without what it knew
    return {name: package for name, _, package in (line.partition("\t") for line in lines)}


def update(*, whole: bool = False) -> dict[str, str]:
    """The package of each file. A file that moved to another package has its new one. WHOLE: also when no package
    changed since it was written."""
    known = _read()
    # the catalog carries the time of the records it was made from: the same or not, never older or newer (the clock)
    records = DPKG.stat().st_mtime_ns
    if known and not whole and CATALOG.stat().st_mtime_ns == records:
        return known
    known |= {bare(name): package for package in installed() for name in files_of(package)}
    files.write(CATALOG, "".join(f"{name}\t{package}\n" for name, package in sorted(known.items())))
    os.utime(CATALOG, ns=(records, records))
    return known
