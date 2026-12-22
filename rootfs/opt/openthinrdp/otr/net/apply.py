"""The network as the settings say (apply.sh): the files of networkd, the supplicants of the Wi-Fi and of 802.1X."""
import shutil
from pathlib import Path

from .. import conf, events, files, paths, shell
from . import render as text
from . import RECORD, dot1x, run, switched, wired, wireless

NETDIR = Path("/etc/systemd/network")
WIFI_ON = paths.STATE / "wifi-on"         # read by openthinrdp-wifi@.service, also before anything applies the settings


def _fixed_nic(settings: conf.Layers) -> str:
    """The adapter of the fixed address: the main one (lib/netif.sh), always a cable."""
    if settings.get("NETMODE") != "static":
        return ""
    main = shell.call("common netif", "main_nic").stdout.decode().strip()
    return next(iter(wired()), "") if main in wireless() else main


def write(settings: conf.Layers) -> bool:
    """True when a file of networkd changed."""
    wanted = text.networks(settings.get, _fixed_nic(settings))
    NETDIR.mkdir(parents=True, exist_ok=True)
    stale = [f for f in NETDIR.glob("??-otr-*.network") if f.name not in wanted]
    for file in stale:
        file.unlink()
    new = {name: t for name, t in wanted.items() if files.read(NETDIR / name) != t}
    for name, content in new.items():
        files.write(NETDIR / name, content)
    return bool(stale or new)


def wifi_units(settings: conf.Layers) -> None:
    on = settings.get("WIFI") == "on" and shutil.which("wpa_supplicant") is not None
    if on:
        WIFI_ON.touch()
    else:
        WIFI_ON.unlink(missing_ok=True)
    for nic in wireless():
        run("systemctl", "start" if on else "stop", "--no-block", f"openthinrdp-wifi@{nic}.service")


def apply(settings: conf.Layers) -> None:
    """On the old network nothing of it is touched: it stays as it was until the switch (migrate.py) at the next start, which takes
    the settings of now; also after a switch that failed with others."""
    known = any(NETDIR.glob("??-otr-*.network"))
    changed = write(settings)
    if switched():
        if changed:
            run("networkctl", "reload")
        wifi_units(settings)
    elif changed and known:
        RECORD.unlink(missing_ok=True)
        events.event("network: the new settings take effect at the next start of the device")
    dot1x.apply_all(settings)


if __name__ == "__main__":
    apply(conf.Layers())
