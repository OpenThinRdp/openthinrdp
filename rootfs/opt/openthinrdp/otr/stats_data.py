"""What would be sent now (stats.py sends it): what the device is, what is set up on it, how it is used and what went
wrong, as (event, key, value)."""

import os
import re
import time
from collections import Counter
from datetime import datetime
from pathlib import Path

from . import conf, device, disk, events, files, hardware, paths
from .net import wifi
from .settings import central, values
from .stats_hardware import controllers, plugged, test_results, yes
from .stats_log import Item, accesses, first_desktop, problems, usage, when

# Only a known maker keeps its model: both names are free text in the firmware of a PC built by hand
MAKERS = re.compile(
    r"dell|hp( |$)|hewlett|lenovo|asus|acer|fujitsu|intel|gigabyte|msi|micro-star|supermicro|apple|microsoft|"
    r"samsung|toshiba|wyse|igel|raspberry|vmware|qemu|innotek|xen|google|zotac|asrock|shuttle|advantech|"
    r"kontron|medion|beelink|minisforum|nec|sony|panasonic|lg |huawei|futro|hyper-v|parallels|kvm|bochs|"
    r"unknown$|$",
    re.IGNORECASE,
)
WEEK = 7 * 86400  # seconds
MEANINGLESS = ("O.E.M", "System manufacturer", "Default string")
RESOLUTIONS = ((1600, "hd"), (2560, "full-hd"), (3840, "qhd"))


def clean(value: str) -> str:
    """Printable, short, no line breaks."""
    return re.sub(r" +", " ", re.sub(rb"[^A-Za-z0-9 ._()+-]", b" ", files.to_bytes(value)).decode()).strip()[:60]


class Stamps:
    """Files whose time says what was sent, up to when. On a full disk one cannot be written and the same data would go
    again at every report: it is then kept in memory, and whatever reads takes the newer of the two."""

    memory = Path("/run/openthinrdp/stats")

    def copies(self, name: str) -> list[Path]:
        """Those there are, the newest last."""
        found = [f for f in (paths.STATE / name, self.memory / name) if f.is_file()]
        return sorted(found, key=lambda f: f.stat().st_mtime)

    def time(self, name: str) -> int:
        """One of the future (a clock set back) is a week old: nothing waits for the clock to catch up."""
        found, now = max((int(f.stat().st_mtime) for f in self.copies(name)), default=0), int(time.time())
        return found if found <= now else now - WEEK

    def has(self, name: str) -> bool:
        return bool(self.copies(name))

    def text(self, name: str) -> str:
        found = self.copies(name)
        return files.value(found[-1]) if found else ""

    def set(self, name: str, now: int, text: str | None = None) -> None:
        kept = self.memory / name
        try:
            self._write(paths.STATE / name, now, text)
        except OSError:
            self.memory.mkdir(parents=True, exist_ok=True)
            self._write(kept, now, text)
        else:
            kept.unlink(missing_ok=True)

    def forget(self, name: str) -> None:
        for copy in self.copies(name):
            copy.unlink()

    @staticmethod
    def _write(path: Path, now: int, text: str | None) -> None:
        if text is not None:
            path.write_text(f"{text}\n")
        path.touch()
        os.utime(path, (now, now))


def _before_this_version(line: str) -> bool:
    """An event written before this version was installed."""
    version = paths.HOME / "VERSION"
    return line[:19] < when(version.stat().st_mtime if version.is_file() else 0)


def _minutes(first: str, last: str) -> int | None:
    """From one event to the other; None when a time cannot be read."""
    try:
        start, end = (datetime.strptime(x[:19], events.TIME) for x in (first, last))
    except ValueError:
        return None
    return int((end - start).total_seconds()) // 60


def installation() -> list[tuple[str, object]]:
    """A live stick: whether it keeps its settings. An installed system: whether Windows is beside it."""
    if not hardware.live():
        menu = files.read(Path("/boot/grub/grub.cfg"))
        return [] if menu is None else [("alongside_windows", yes("Windows Boot Manager" in menu))]
    # why a stick keeps nothing (otr/install/stick.py): on, made, off, no-room, not-a-live-stick
    why = re.sub("[^a-z ]", "", files.value(paths.PERSIST))[:20].replace(" ", "-")
    saved = any(Path("/run/live/persistence").glob("*"))
    return [("live_saved_settings", yes(saved)), ("live_persistence", why)]


class Data:
    """What would be sent now."""

    def __init__(self, printing: bool) -> None:
        self.printing = printing
        self.settings = conf.Layers()
        self.stamps = Stamps()
        self.now = int(time.time())
        self.version = device.version()

    def week_since(self) -> int:
        """Since the week sent last; the first time, the week before."""
        return self.stamps.time("stats-sent") if self.stamps.has("stats-sent") else self.now - WEEK

    def week_due(self) -> bool:
        return (
            not self.stamps.has("stats-sent")
            or self.now - self.stamps.time("stats-sent") >= WEEK
            or self.stamps.text("stats-version") != self.version
        )

    def base(self, event: str) -> list[Item]:
        """What the device is, in every event."""
        model = hardware.model()
        maker = clean(f"{model.vendor} {model.product}")
        if not maker or any(word in maker for word in MEANINGLESS):
            maker = "unknown"
        freerdp = re.match(r"[0-9]+\.[0-9]+\.[0-9]+", device.freerdp())
        arch = device.architecture()
        found: list[tuple[str, object]] = [
            ("version", self.version or "unknown"),
            ("freerdp", freerdp[0] if freerdp else "unknown"),
            ("model", maker if MAKERS.match(maker) else "other"),
            ("cpu", clean(hardware.processor()) or clean(os.uname().machine)),
            ("ram_gb", int(hardware.memory()["MemTotal"] / 1048576 + 0.5)),
            ("arch", arch),
            ("mode", "live" if hardware.live() else "installed"),
            ("language", self.settings.get("LANGUAGE")),
        ]
        # the random id of the site the manager wrote: which devices are of one site, never which site
        if re.fullmatch(r"[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}", site := self.settings.get("SITE_ID")):
            found.append(("site", site))
        return [(event, key, value) for key, value in found]

    def place(self, event: str) -> list[Item]:
        """What it connects to and how it is connected now: words of ours, never a name or an address."""
        target = (
            "none" if not self.settings.get("BROKER") else "broker" if self.settings.get("LOAD_BALANCE_INFO") else "pc"
        )
        nic = hardware.route()[1]
        cable = "none" if not nic else "wifi" if nic.startswith("wl") else "cable"
        return [(event, "target", target), (event, "network", cable)]

    def environment(self) -> list[Item]:
        """The environment and what is used (full)."""
        found = self._chosen() + self.screens() + plugged() + installation()
        return [("otr_week", key, value) for key, value in found] + self.place("otr_week")

    def _chosen(self) -> list[tuple[str, object]]:
        """What is set up on it."""
        get = self.settings.get
        networks = [
            name for name in (*(get(f"WIFI_SSID{n}") for n in values.WIFI_NETWORKS), *wifi.known_names()) if name
        ]
        web = get("WEB_BUTTON") or "none"
        web = "kiosk" if get("KIOSK_URL") and web == "none" else web
        paired = any(Path("/var/lib/bluetooth").glob("*/??:??:??:??:??:??"))
        found: list[tuple[str, object]] = [
            ("first", yes(not self.stamps.has("stats-sent"))),
            ("wifi_adapter", yes(hardware.network().wifi)),
            ("wifi_networks", len(networks)),
            ("tpm", yes(hardware.tpm())),
            ("managed", yes(get("MGMT_SHARE"))),
            ("setup", central.setup_kind(self.settings) or "unset"),
            ("gateway", yes(get("RDP_GATEWAY"))),
            ("vpn", get("VPN")),
            ("update_from", get("UPDATE_FROM")),
            ("transport", get("TRANSPORT")),
            ("remember_password", get("REMEMBER_PASSWORD")),
            ("wake_on_lan", yes(get("WAKE_MAC") or any((paths.STATE / "wake").glob("*")))),
            ("bluetooth_paired", yes(paired)),
            ("web", web),
        ]
        if web != "none":
            found.append(("browser", get("BROWSER")))
        return found

    def screens(self) -> list[tuple[str, object]]:
        screens = hardware.screens()
        widest = max((int(w) for s in screens if files.digits(w := s.mode.partition("x")[0])), default=0)
        kind = "unknown" if not widest else next((kind for below, kind in RESOLUTIONS if widest < below), "4k")
        chosen = "native" if self.settings.get("DISPLAY_RESOLUTION") == "native" else "fixed"
        return [
            ("monitors", len(screens)),
            ("resolution_class", kind),
            ("resolution_setting", chosen),
            ("scale_setting", self.settings.get("DISPLAY_SCALE")),
        ]

    def errors(self, since: float) -> list[Item]:
        """Counts per kind, and each kind with its code or name (nothing when nothing went wrong)."""
        found = problems(since)
        counts = Counter(problem.split()[0] for problem in found)
        items: list[Item] = [("otr_errors", f"e_{kind.replace('-', '_')}", counts[kind]) for kind in sorted(counts)]
        items += [("otr_errors", "detail", problem) for problem in sorted(set(found)) if " " in problem]
        # the disk is full: nothing can be written, which is why a device may repeat itself; once a day at most
        if disk.lacks(0) and self.now - self.stamps.time("stats-errors-sent") >= 86400:
            items.append(("otr_errors", "disk_full", "yes"))
        return items

    def accesses(self, level: str) -> list[Item]:
        """One event for each access not sent yet: all of them at full, those that failed at errors only."""
        if level == "off":
            return []
        since = self.stamps.time("stats-access-sent") or self.week_since()
        items: list[Item] = []
        for number, properties in enumerate(accesses(since, level != "full"), 1):
            event = f"otr_access/{number}"
            items += self.base(event) + [(event, key, value) for key, value in properties.items()]
        return items

    def first_connection(self) -> list[Item]:
        """The first desktop of this device, once, with how it got there. A device that had one before this version is
        only marked."""
        if self.stamps.has("stats-first-connection"):
            return []
        lines = events.read(files.old)
        if not (first := first_desktop(lines)):
            return []
        attempts, shown, line = first
        if _before_this_version(line):
            if not self.printing:
                self.stamps.set("stats-first-connection", self.now)
            return []
        if (minutes := _minutes(lines[0], line)) is None:
            return []
        setup = central.setup_kind(self.settings)
        found = (("minutes", minutes), ("failed_attempts", attempts), ("help", shown), ("setup", setup))
        return [("otr_first", key, value) for key, value in found]

    def hardware_report(self) -> list[Item]:
        """What the device is made of and how its test went, once for each run of the test: warnings and failures by
        fixed name, the controllers of network, Wi-Fi, graphics and sound by PCI id and driver ("none": nothing drives
        it)."""
        report = paths.LOG / paths.SELFTEST_LOG
        if not (text := files.read(report)) or int(report.stat().st_mtime) <= self.stamps.time("stats-hardware-sent"):
            return []
        release = os.uname().release.partition("-")[0]
        return [*test_results(text), *controllers(), ("otr_hardware", "kernel", release)]

    def everything(self, level: str, week: bool, since: float) -> list[Item]:
        """All that is due at LEVEL: the week, and what went wrong since SINCE. The count of problems of the week covers
        the whole week, the errors only what was not sent yet."""
        errors, items = self.errors(since), []
        for event, found in (("otr_first", self.first_connection()), ("otr_hardware", self.hardware_report())):
            if found and level != "off":
                items += self.base(event) + found
        if level == "full" and week:
            start = self.week_since()
            kinds = sum(key.startswith("e_") for _, key, _ in (errors if start == since else self.errors(start)))
            items += self.base("otr_week") + self.environment() + usage(start) + [("otr_week", "problems", kinds)]
        if errors and level != "off":
            items += self.base("otr_errors") + self.place("otr_errors") + errors
        return items + self.accesses(level)
