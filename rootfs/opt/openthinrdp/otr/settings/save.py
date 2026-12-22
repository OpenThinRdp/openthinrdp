"""Check the settings of a file, save them, put them to use: save-config.sh.

Nothing changes before everything is valid; what is wrong goes to stdout, a line each, with exit code 1. A line "NOTE: ..."
goes with a save that was done.
"""
import argparse
import contextlib
import fcntl
import hashlib
import os
import subprocess
import sys
from collections.abc import Iterator
from pathlib import Path

from .. import conf, events, files, paths, texts
from . import apply, central, kiosk, pin, schema
from .check import Check
from .device import Device, started_by_kiosk

LIMIT = 65536           # bytes read of a file of the kiosk
LOCK = Path("/run/openthinrdp-settings.lock")


class Failed(Exception):
    """Lines to say; nothing was saved."""


@contextlib.contextmanager
def lock() -> Iterator[None]:
    """One save at a time: the settings page and the folder never write over each other what they read before."""
    with open(LOCK, "w", encoding="ascii") as f:
        fcntl.flock(f, fcntl.LOCK_EX)
        yield


def explained(check: Check, say: texts.Texts) -> list[str]:
    return [f"- {say.say(text)}{' ' + detail if detail else ''}" for text, detail in check.errors]


def read_given(path: str, device: Device) -> dict[str, str] | None:
    """The file of the kiosk is read with the rights of the kiosk, and never through a link: it cannot name a file of root."""
    if not device.from_kiosk:
        return conf.parse(files.read(Path(path))) if Path(path).is_file() else None
    if os.path.islink(path) or not os.path.isfile(path):
        return None
    uid, gid = int(os.environ["SUDO_UID"]), int(os.environ.get("SUDO_GID", os.environ["SUDO_UID"]))
    head = subprocess.run(["head", "-c", str(LIMIT), "--", path], user=uid, group=gid, extra_groups=[], capture_output=True, check=False)
    return conf.parse(head.stdout.decode(files.ENCODING, files.ERRORS)) if head.returncode == 0 else None


def printed(check: Check) -> list[str]:
    """Every setting in its stored form, the secrets as a hash: central-apply.sh compares like with like."""
    def secret(value: str) -> str:
        return hashlib.sha256(files.to_bytes(value)).hexdigest() if value else ""

    def wifi(number: str) -> str:
        network = check.values[f"WIFI_SSID{number}"]
        used = check.values["WIFI_SECURITY"] == "psk" if not number else network
        return secret(check.wifi_keys.get(number) or check.device.wifi_key(network)) if used else ""

    lines = [f"{k}={check.values.get(k, '')}" for k in check.settings.keys]
    lines += [f"WIFI_PSK{n}={wifi(n)}" for n in ("", "_2", "_3", "_4")]
    lines.append(f"MGMT_PASSWORD={secret(check.given.get('MGMT_PASSWORD') or check.device.folder_password)}")
    lines.append(f"EAP_PASSWORD={secret(check.given.get('EAP_PASSWORD') or check.device.eap_password)}")
    return lines


def store(check: Check) -> None:
    """The settings file of the device: only what differs from the organization's and the project's. ANON_STATS stays even
    when it is the same: the line says that somebody chose it."""
    kept = [k for k in check.settings.keys if (k in check.given or k in check.settings.device) and k not in ("HOSTNAME", pin.KEY)]
    lines = [f"{k}={check.values[k]}\n" for k in kept if k == "ANON_STATS" or check.values[k] != check.settings.base(k)]
    where = pin.OWN
    try:
        paths.ETC.mkdir(parents=True, exist_ok=True)
        if pin.KEY in check.given or pin.OWN.exists():
            pin.store(check.values[pin.KEY], check.settings)
        where = paths.CONF
        files.write(where, "".join(["# Settings of this device, written by save-config.sh. See /opt/openthinrdp/defaults.conf.\n", *lines]))
    except OSError as e:
        raise Failed("BAD_WRITE", str(where)) from e


def commit(check: Check) -> list[str]:
    """Saved and in use; the programs that failed to put them to use."""
    store(check)
    return apply.everything(check)


def notes(check: Check, pending: list[str], outdated: list[str], failed: list[str]) -> list[tuple[str, str]]:
    """What the person must know of a save that was done; the events say it too."""
    said = []
    if pending:
        events.event(f"settings changed with the PIN over the management folder, kept for the file of this device in the folder: {' '.join(pending)}")
        said.append(("PENDING_FOR_MANAGER", " ".join(pending)))
    if failed:
        events.event(f"settings: saved, but not all of them are in use yet: {' '.join(failed)} failed")
        said.append(("BAD_APPLY", ""))
    if outdated:
        events.event(f"settings: saved values not valid any more, back to the project default: {' '.join(outdated)}")
        said.append(("BAD_HEALED", " ".join(outdated)))
    if check.lost_language:
        events.event(f"settings: language {check.lost_language} has no file on this device "
                     "(not in the image, not in config\\lang of the management folder): English")
    if check.lost_wifi_key:
        network = check.values["WIFI_SSID"]
        events.event(f"settings: the Wi-Fi key of {network} is not readable on this device (TPM: {apply.secret_mode()}), other settings saved")
        said.append(("BAD_WIFIKEYLOST", network))
    return said


def _run(given: dict[str, str], device: Device, say: texts.Texts, settings: conf.Layers, *, heal: bool, only_check: bool) -> list[str]:
    with_pin = device.from_kiosk and not only_check and kiosk.pin_given(given, settings)
    check = Check(given, settings, schema.load(), device, lenient=heal)
    pending = kiosk.pending(check, with_pin=with_pin) if device.from_kiosk else []
    outdated = [] if check.errors else check.outdated
    if outdated:
        check = check.mended()
    if check.errors:
        raise Failed(*explained(check, say))
    if only_check:
        return [] if device.from_kiosk else printed(check)
    store(check)
    if pending:
        central.keep_pending({k: check.values[k] for k in pending})
    failed = apply.everything(check)
    return [f"NOTE: {say.say(text, value)}" for text, value in notes(check, pending, outdated, failed)]


def save(given: dict[str, str] | None, device: Device, *, heal: bool = False, only_check: bool = False) -> tuple[bool, list[str]]:
    """Done or not, and the lines to say, in the language of the device."""
    with lock():
        device.prepare()
        settings = conf.Layers()
        say = texts.Texts(settings.get("LANGUAGE"))
        try:
            if given is None:
                raise Failed("BAD_NODATA")
            return True, _run(given, device, say, settings, heal=heal, only_check=only_check)
        except schema.Missing as e:
            return False, [str(e)]
        except kiosk.Refused as e:
            return False, [say.say(*e.args)]
        except Failed as e:
            return False, list(e.args) if e.args[0].startswith("- ") else [say.say(*e.args)]


def main(arguments: list[str]) -> int:
    sys.stdout.reconfigure(encoding=files.ENCODING, errors=files.ERRORS)      # type: ignore[union-attr]
    parser = argparse.ArgumentParser(prog="save-config.sh", description="Check, save and apply the settings of a file.")
    parser.add_argument("file", help="KEY=value lines; a key not in it keeps its value")
    parser.add_argument("--print", action="store_true", help="only check, and print every setting in its stored form")
    parser.add_argument("--heal", action="store_true", help="a saved value not valid any more goes back to its default")
    options = parser.parse_args(arguments)
    device = Device(for_kiosk=started_by_kiosk())
    done, lines = save(read_given(options.file, device), device, heal=options.heal, only_check=options.print)
    for line in lines:
        print(line)
    return 0 if done else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
