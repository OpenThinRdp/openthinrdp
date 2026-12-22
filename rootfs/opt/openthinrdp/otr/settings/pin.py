"""The hash of the PIN of the settings: in a file of root, never in the settings files anyone can read."""
from .. import conf, files, paths, shell

OWN = paths.ETC / "settings-pin"
SITE = paths.ETC / "settings-pin-site"
KEY = "SETTINGS_PIN_SHA256"
WRONG, LOCKED = 1, 2


def _in(path_text: str | None) -> str | None:
    return None if path_text is None else "".join(path_text.split())


def saved(settings: conf.Layers) -> str:
    own = _in(files.read(OWN))
    return own if own is not None else base(settings)


def base(settings: conf.Layers) -> str:
    site = _in(files.read(SITE))
    return site if site is not None else settings.base(KEY)


def is_set(settings: conf.Layers) -> bool:
    """Whether one is asked, for who cannot read the hash (the kiosk)."""
    for file in (OWN, SITE):
        if file.exists():
            return file.stat().st_size > 0
    return bool(settings.get(KEY))


def store(value: str, settings: conf.Layers) -> None:
    """A PIN like the organization's leaves no file of the device's own."""
    if value == base(settings):
        OWN.unlink(missing_ok=True)
    else:
        files.write(OWN, value, 0o600)


def check(typed: str) -> int:
    """0 = the right one, or none is set; WRONG; LOCKED after too many wrong ones."""
    return shell.call("common", 'otr_pin_check "$(cat)"', stdin=typed, name="save-config.sh").returncode
