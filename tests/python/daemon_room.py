"""What the tests of test_daemon*.py share."""

import os
import pwd

ME = os.getuid()


OTHER = 4_000_000  # an account that is not here


def account(uid: int) -> pwd.struct_passwd:
    return pwd.struct_passwd(("kiosk", "x", uid, 77, "", "/", "/bin/sh"))


def broken(given: object, caller: object) -> object:
    raise RuntimeError("the password is hunter2")
    yield
