"""The network as the settings say, a step of otr/apply.py: networkd, the Wi-Fi and 802.1X."""

import shutil
import sys
from pathlib import Path

from .. import conf, events, files, paths, shell, steps
from . import RECORD, carrier, dot1x, run, switched, wired, wireless
from . import render as text

__all__ = ["switched"]  # apply.py asks it here

NETDIR = Path("/etc/systemd/network")
ASIDE = paths.STATE / "networkd"  # on the old network: what networkd is to be given, out of its sight
FILES = "??-otr-*.network"
CABLE = "openthinrdp-cable.path"  # a cable moved: the fixed address after it
WIFI_ON = paths.STATE / "wifi-on"  # read by openthinrdp-wifi@.service, also before anything applies the settings


def _fixed_nic(settings: conf.Layers) -> str:
    """The adapter of the fixed address: the first with a cable in, else the first. Never the Wi-Fi."""
    if settings.get("NETMODE") != "static":
        return ""
    adapters = wired()
    return next((nic for nic in adapters if carrier(nic)), "") or next(iter(adapters), "")


def write(settings: conf.Layers, folder: Path) -> bool:
    """The files of networkd in FOLDER. True when one changed."""
    wanted = text.networks(settings, _fixed_nic(settings))
    folder.mkdir(parents=True, exist_ok=True)
    stale = [f for f in folder.glob(FILES) if f.name not in wanted]
    for file in stale:
        file.unlink()
    changed = [files.update(folder / name, content) for name, content in wanted.items()]
    return bool(stale or any(changed))


def put_aside() -> None:
    """Out of networkd's sight: started for the VPN on the old network, it would take the adapters too."""
    for file in NETDIR.glob(FILES):
        ASIDE.mkdir(parents=True, exist_ok=True)
        file.replace(ASIDE / file.name)


def follow(settings: conf.Layers) -> None:
    """networkd told when its files change."""
    if write(settings, NETDIR):
        shell.checked(run("networkctl", "reload"))


def wifi_units(settings: conf.Layers) -> None:
    on = settings.get("WIFI") == "on" and shutil.which("wpa_supplicant") is not None
    if on:
        WIFI_ON.touch()
    else:
        WIFI_ON.unlink(missing_ok=True)
    for nic in wireless():
        shell.checked(run("systemctl", "start" if on else "stop", "--no-block", f"openthinrdp-wifi@{nic}.service"))


def _networkd(settings: conf.Layers) -> None:
    """On the old network nothing of it is touched: it stays as it was until the switch (migrate.py) at the next start,
    which takes the settings of now; also after a switch that failed with others."""
    if switched():
        follow(settings)
        return
    put_aside()
    known = any(ASIDE.glob(FILES))
    if write(settings, ASIDE) and known:
        RECORD.unlink(missing_ok=True)
        events.event("network: the new settings take effect at the next start of the device")


def _wifi(settings: conf.Layers) -> None:
    if switched():
        wifi_units(settings)


def apply(settings: conf.Layers) -> None:
    """A step that fails stops no other: a bad address leaves 802.1X, the Wi-Fi and the VPN after it."""
    steps.each("network", (_networkd, _wifi, dot1x.apply_all), settings)


def main(arguments: list[str]) -> int:
    if arguments != ["cable"]:
        print("usage: run net.apply cable", file=sys.stderr)
        return 2
    if switched():
        if (settings := conf.for_a_program()) is None:
            return 1
        follow(settings)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
