"""Room on the disk. Whatever installs something asks first: a disk full in the middle of dpkg leaves half-installed packages, and a
session cannot even write its key."""
import os

RESERVE = int(os.environ.get("OTR_DISK_RESERVE_MB", "150"))         # MB always left free: the logs, the settings, a session


def lacks(kb: int) -> str:
    """Why KB more do not fit; "" when they do."""
    disk = os.statvfs("/")
    free, needed = disk.f_bavail * disk.f_frsize >> 20, (kb >> 10) + RESERVE
    return "" if free >= needed else f"not enough room on the disk: {free} MB free, {needed} MB needed"
