"""run report.probe: the management folder tried with the settings of the form, before Save; as root, for the settings screen.

Standard input, one KEY=value a line: MGMT_SHARE, MGMT_USER, MGMT_PASSWORD, DOMAIN, and SETTINGS_PIN as typed. The kiosk account
needs the PIN (when one is set), as for a save: it can ask for this without the screen, and the saved password would go, as NTLM,
to whatever server it named. The folder is mounted read-only in a folder of its own, read and unmounted at once. One line out, in
the language of the device; exit 0 only when the folder was read.
"""
import re
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path

from .. import conf, events, files, paths, shell, texts
from ..settings import pin
from ..settings.apply import account_file, split_account
from ..settings.device import Device, started_by_kiosk
from . import share

# what mount.cifs says, and the text for it; nothing said: no answer in time
REASONS = (
    (r"Permission denied|\(13\)|Key has been rejected", "SHARE_TEST_AUTH"),
    (r"No such file or directory|\(2\)|\(6\)", "SHARE_TEST_PATH"),
    (r"resolve|Name or service not known", "SHARE_TEST_NAME"),
    (r"Host is down|timed out|No route to host|Connection refused|\((110|111|112|113)\)|^$", "SHARE_TEST_HOST"),
)


@dataclass(frozen=True)
class Account:
    user: str
    password: str
    domain: str


def same_share(one: str, other: str) -> bool:
    def plain(share: str) -> str:
        return share.replace("\\", "/").lower().rstrip("/")

    return plain(one) == plain(other)


def account(form: dict[str, str], saved: dict[str, str], same_folder: bool) -> Account | None:
    """The account to try. The saved password goes with the saved account and the saved folder only: a new user, or another
    folder, typed without the password is not tried with it."""
    user, domain = split_account(form.get("MGMT_USER", ""), form.get("DOMAIN", ""))
    password = form.get("MGMT_PASSWORD", "")
    if not password and same_folder and user in ("", saved.get("username", "")):
        password = saved.get("password", "")
    if not user:
        user, domain = saved.get("username", ""), domain or saved.get("domain", "")
    return Account(user, password, domain) if user and password else None


def read(unc: str, who: Account) -> tuple[str, str]:
    """The key of the text to show, and what mount.cifs said for it."""
    with tempfile.TemporaryDirectory(prefix="otr-share-test.", dir=paths.RUN) as own:
        folder, credentials = Path(own) / "m", Path(own) / "cred"
        folder.mkdir()
        files.write(credentials, account_file(who.user, who.password, who.domain), 0o600)
        done = share.mount(unc, folder, credentials, "ro")
        try:
            return judge(unc, folder, done.returncode, done.stdout.strip())
        finally:
            if shell.succeeds("mountpoint", "-q", folder):
                shell.succeeds("umount", "-l", folder)


def judge(unc: str, folder: Path, code: int, error: str) -> tuple[str, str]:
    said = f"management folder tested from the settings: {unc}"
    if code == 0:
        try:
            found = {entry.name for entry in folder.iterdir()}
        except OSError:
            events.event(f"{said} mounted, not readable")
            return "SHARE_TEST_AUTH", ""
        events.event(f"{said} read")
        return ("SHARE_TEST_OK" if "config" in found else "SHARE_TEST_NOCONFIG"), ""
    events.event(f"{said} not read ({error or 'no answer in 20 s'})")
    key = next((key for pattern, key in REASONS if re.search(pattern, error)), "SHARE_TEST_OTHER")
    return key, (error.splitlines() or [""])[-1][:160]


def test(form: dict[str, str], settings: conf.Layers) -> tuple[str, str]:
    if started_by_kiosk():
        answer = pin.check(form.get("SETTINGS_PIN", ""), "share-test.sh")
        if answer:
            return ("BAD_PIN_LOCKED" if answer == pin.LOCKED else "BAD_PIN_NEEDED"), ""
    unc = form.get("MGMT_SHARE", "").replace("\\", "/")
    if not re.match(r"//[^/\s]+/[^/\s]", unc):
        return "SHARE_TEST_NONE", ""
    known = settings.get("MGMT_SHARE")
    who = account(form, conf.parse(Device().folder_login), bool(known) and same_share(unc, known))
    return read(unc, who) if who else ("SHARE_TEST_NOACCOUNT", "")


def main() -> int:
    typed = sys.stdin.buffer.read().decode(files.ENCODING, files.ERRORS)
    settings = conf.Layers()
    key, detail = test(conf.parse(typed), settings)
    print(texts.Texts(settings.get("LANGUAGE")).say(key, detail))
    return 0 if key in ("SHARE_TEST_OK", "SHARE_TEST_NOCONFIG") else 1


if __name__ == "__main__":
    sys.exit(main())
