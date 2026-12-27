"""What the device takes from config\\ of the management folder: settings and jobs, languages, certificates, SSH
keys."""

import hashlib
import os
import re
from fnmatch import fnmatchcase
from pathlib import Path

from .. import authorities, conf, events, files, paths, shell, texts
from ..apply import Run, by_the_clock
from ..jobs import FILE
from ..settings import central, folder
from ..ssh_keys import well_formed
from .trust import Mode, Trust, say_once, says

GROUP_FILE = re.compile(r"config/groups/[^/]+/[^/]+")


def copy_whole(source: Path, target: Path, mode: int = 0o600) -> None:
    """Whole, with its mode: for root only unless said, the settings may hold the Wi-Fi key."""
    files.update(target, files.old(source), mode)


def host_file(trust: Trust, name: str) -> str:
    """The file of this device in a group folder; with a manifest in force only one it lists (a copy put in the folder
    of another group does not move the device there). "" when it has none."""
    if trust.mode is Mode.MANIFEST and trust.manifest:
        listed = (
            n
            for n in trust.manifest.files
            if GROUP_FILE.fullmatch(n) and n.endswith(f"/{name}.conf") and trust.share.has(n)
        )
        return next(listed, "")
    places = (f"config/groups/{group}/{name}.conf" for group in trust.share.names("config/groups"))
    return next(filter(trust.share.has, places), "")


def settings(trust: Trust, name: str, login: str, layers: conf.Layers) -> None:
    """The central settings as the last good copies, and the group of the device: config\\groups\\<group>\\ holds
    _group.conf and the files of its devices. A device with no file in a group folder: its DEVICE_GROUP, else the group
    named as the account of the folder; its own file then in config\\<hostname>.conf."""
    host = host_file(trust, name)
    group = (
        Path(host).parent.name if host else layers.get("DEVICE_GROUP") or conf.parse(login).get("username", "").lower()
    )
    host = host or f"config/{name}.conf"
    shared = f"config/groups/{group}/_group.conf"
    named = re.fullmatch(r"[A-Za-z0-9_-][A-Za-z0-9._-]{0,63}", group) and trust.share.has(shared)
    for scope, source in (("common", "config/common.conf"), ("group", shared if named else ""), ("host", host)):
        setting_file(trust, scope, source)
    keys = central.keys() or set()
    if not central.unread():  # else the list of before stays: the screens go on not offering those keys
        files.update(paths.STATE / "central-keys", "".join(f"{k}\n" for k in sorted(keys)))
    missing_language()
    if trust.mode is not Mode.HOLD:
        mark = paths.STATE / "central-group-name"
        if named or host.startswith("config/groups/"):
            files.update(mark, f"{group}\n")
        else:
            mark.unlink(missing_ok=True)
    jobs(trust)


def setting_file(trust: Trust, scope: str, name: str) -> None:
    target = paths.STATE / f"central-{scope}.conf"
    lost = paths.STATE / "central-host.missing"
    if name and trust.share.has(name):
        if not (copy := trust.fetch(name)):
            return
        copy_whole(copy, target)
        if scope == "host":
            lost.unlink(missing_ok=True)
        if scope == "common":
            signing(trust, copy)
    elif trust.gone_keep(name) and target.is_file():
        return
    elif scope == "host" and target.is_file():
        # moved by hand, a folder copied in part, a group this version does not know: its last settings stay (no
        # exceptions is an EMPTY file, which the manager writes, never a missing one)
        if not lost.exists():
            events.event(
                f"central configuration: no file of this device in the folder ({Path(name).name}), its last settings "
                "kept"
            )
            lost.touch()
    else:
        target.unlink(missing_ok=True)


def signing(trust: Trust, common: Path) -> None:
    """Before any manifest: signing goes off only with a common.conf signed with the key of the site that says so (a
    signed file of a device put in the place of common.conf, with no CONFIG_SIGNED line, leaves it on)."""
    required = paths.STATE / "signed.required"
    if not (trust.manifest and trust.manifest.signed == "off") and says(common, "required"):
        required.touch()
    if (
        required.exists()
        and not (paths.STATE / "manifest.seen").exists()
        and trust.signed_by_site(common)
        and says(common, "off")
    ):
        required.unlink()
        events.event("central configuration: signing turned off by the signed common.conf")


def missing_language() -> None:
    """A language of the central settings with no file here: the device speaks English, said once."""
    given: dict[str, str] = {}
    for scope in folder.SCOPES:
        given |= central.parse(files.read(paths.STATE / f"central-{scope}.conf") or "")
    language = given.get("LANGUAGE", "").lower()
    missing = re.fullmatch(r"[a-z]{2}", language) and not texts.file_of(language)
    say_once(
        "lang-missing",
        f"language {language} of the central settings: no file on this device (not in the image, not in "
        "config\\lang of the management folder), English used"
        if missing
        else "",
    )


def jobs(trust: Trust) -> None:
    """The scheduled jobs (otr/schedule.py runs them): signed as the settings are; gone from the folder = none."""
    name, had = "config/jobs.conf", FILE.exists()
    if copy := trust.fetch(name):
        copy_whole(copy, FILE, 0o644)
    elif not trust.share.has(name) and not trust.gone_keep(name):
        FILE.unlink(missing_ok=True)
    if FILE.exists() != had:
        by_the_clock(Run(conf.Layers(), now=True))


def languages(trust: Trust) -> None:
    """The languages of config\\lang\\ (read as text, never run), taken only when texts.check finds nothing but texts. A
    language of the image is replaced only by a file signed with the key of the site (or the same text): who can write
    in the folder must not change the words of the device's own languages."""
    own = paths.STATE / "lang"
    own.mkdir(parents=True, exist_ok=True)
    for old in own.glob("*.sh"):  # the old form is not read
        old.unlink()
    for name in trust.share.names("config/lang", "*.txt"):
        code = name.removesuffix(".txt")
        if re.fullmatch(r"[a-z]{2}", code) and code != "en" and (copy := trust.fetch(f"config/lang/{name}")):
            language(trust, code, copy, own / name)
    for target in own.glob("*.txt"):
        name = f"config/lang/{target.name}"
        if not trust.share.has(name) and not trust.gone_keep(name):
            target.unlink()
            events.event(f"language {target.stem} removed from the management folder")


def language(trust: Trust, code: str, copy: Path, target: Path) -> None:
    text = copy.read_bytes().removeprefix(b"\xef\xbb\xbf").replace(b"\r", b"")
    image = paths.HOME / "lang" / target.name
    of_image = image.read_bytes() if image.is_file() else None
    signed = trust.site_signed(f"config/lang/{target.name}", copy)
    if of_image is not None and not signed and text != of_image:
        target.unlink(missing_ok=True)
        say_once(f"lang-{code}", f"language {code}: a language of the image is replaced only by a signed file")
        return
    try:
        notes = texts.check(copy, code)
    except texts.Unfit as why:
        target.unlink(missing_ok=True)
        say_once(f"lang-{code}", f"language {code} from the management folder refused: {why}")
        return
    say_once(f"lang-{code}", "")
    if not target.is_file() or target.read_bytes() != text:
        files.write(target, text.decode(files.ENCODING, files.ERRORS))
        unsigned = "" if signed or text == of_image else " (not signed)"
        events.event(f"language {code} from the management folder{unsigned}")
        if notes:
            events.event(f"language {code}: {'; '.join(notes)}")


def _authorities(trust: Trust) -> tuple[list[tuple[str, Path]], bool]:
    """The certificates of the folder that can be taken, and whether the set of the device must stay as it is."""
    taken, keep = [], trust.mode is Mode.HOLD
    for name in trust.share.names("config/ca", "*.crt"):
        if not (copy := trust.fetch(f"config/ca/{name}")):
            keep = True
        elif shell.succeeds("openssl", "x509", "-in", copy, "-noout"):
            taken.append((name, copy))
        elif not shell.succeeds("openssl", "version"):  # it does not run: not a certificate to take away
            keep = True
    # those the device has or the manifest lists: one of them gone from the folder may have to stay
    known = {n for n in (trust.manifest.files if trust.manifest else ()) if fnmatchcase(n, "config/ca/*.crt")}
    known |= {f"config/ca/{old.name.removeprefix('mgmt-')}" for old in (paths.ETC / "ca").glob("mgmt-*.crt")}
    return taken, keep or any(not trust.share.has(n) and trust.gone_keep(n) for n in known)


def certificates(trust: Trust) -> None:
    """The certificates of the CAs of the manager (config\\ca\\*.crt, signed as the settings) into the trust store; gone
    from the folder = gone from the device. One that cannot be taken keeps the whole set as it is: never fewer
    authorities because of a file that did not arrive."""
    taken, keep = _authorities(trust)
    # the form of the hash is that of the devices already installed
    digest = hashlib.sha256(
        "".join(f"{hashlib.sha256(c.read_bytes()).hexdigest()}  -\n" for _, c in taken).encode()
    ).hexdigest()
    seen = paths.STATE / "central-ca.hash"
    if keep or files.value(seen) == digest:
        return
    store = paths.ETC / "ca"
    store.mkdir(parents=True, exist_ok=True)
    seen.unlink(missing_ok=True)  # cut half way, the store is made again whatever the folder says by then
    for old in store.glob("mgmt-*.crt"):
        old.unlink()
    for name, copy in taken:
        files.write(store / f"mgmt-{name}", copy.read_bytes())
    authorities.install(f"{len(taken)} from the manager")
    files.write(seen, f"{digest}\n")


def apply_keys(keys: Path, text: str) -> None:
    files.write(keys, text)
    shell.done(paths.HOME / "run", "apply", "now")


def _revoke(keys: Path, image: Path, used: Path) -> None:
    """Back to the keys of the image."""
    back = files.old(image)  # read before "used" goes: not read, it is tried again, never emptied
    apply_keys(keys, back)
    os.replace(used, f"{used}.old")  # after the keys are back: cut before, it is done again
    events.event(
        "SSH keys of the management folder removed (config\\authorized_keys is gone, as signed or at two "
        "reports in a row): back to the keys of the image"
    )


def ssh_keys(trust: Trust) -> None:
    """The SSH keys of the administrators: config\\authorized_keys, only well-formed public key lines. Removed from the
    folder after being used = keys revoked: back to the keys of the image."""
    name, keys = "config/authorized_keys", paths.ETC / "authorized_keys"
    image, used, gone = (paths.STATE / f"authorized_keys.{what}" for what in ("image", "central", "gone"))
    if not image.exists():
        files.write(image, files.old(keys))
    if trust.share.has(name):
        gone.unlink(missing_ok=True)
    elif used.is_file() and not trust.gone_keep(name):
        # with signing off, a missing file may be a partial copy or a mount glitch: revoked when missing at two reports
        if not trust.signed and not gone.exists():
            gone.touch()
            events.event(
                "SSH keys of the management folder: config\\authorized_keys is missing, the keys in use are kept until "
                "the next report"
            )
        else:
            gone.unlink(missing_ok=True)
            _revoke(keys, image, used)
    if not (copy := trust.fetch(name)):
        return
    used.touch()
    lines = well_formed(copy.read_bytes())
    text = "".join(f"{line}\n" for line in lines)
    # no valid key line: the file in use stays (an empty authorized_keys locks the administrators out)
    say_once(
        "ssh-no-key",
        ""
        if lines
        else "SSH keys of the management folder: no valid key line in config\\authorized_keys, those in use are kept",
    )
    if lines and text != files.read(keys):
        events.event(f"SSH keys updated from the management folder ({len(lines)})")
        apply_keys(keys, text)
