"""What the tests of test_daemon*.py share."""

import os
import pwd
from collections.abc import Generator, Mapping

ME = os.getuid()


OTHER = 4_000_000  # an account that is not here


def account(uid: int) -> pwd.struct_passwd:
    return pwd.struct_passwd(("kiosk", "x", uid, 77, "", "/", "/bin/sh"))


def broken(given: Mapping[str, object], caller: Mapping[str, str]) -> Generator[str, None, int]:
    raise RuntimeError("the password is hunter2")
    yield
