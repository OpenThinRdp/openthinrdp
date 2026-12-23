"""stats.sh: the anonymous data for the project (ANON_STATS; docs/privacy.md says the same, item by item). Runs as root,
from the report.    stats.sh: send when due.    stats.sh --print: what would be sent ("event key=value"), nothing is
sent.

full (the default)  once a week what the device is, how it is used and how well it runs ("otr_week"); what went wrong at
once errors              only what went wrong ("otr_errors"), at once: counts per kind, with a code or a name, and on
what off                 nothing Never: the name of the device, its addresses, users, domain, servers, settings or
anything typed. Sent to PostHog in the EU: no person profile; the country and city PostHog finds from the address are
kept, the address is not. Every event carries a random number made on the device at its first send, nothing derived from
the hardware or a name; turning the data off deletes it."""

import fcntl
import json
import os
import re
import statistics
import sys
import time
import urllib.request
import uuid
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path

from . import conf, disk, files, hardware, paths, shell
from .net import wifi
from .settings import central

URL = "https://eu.i.posthog.com/batch/"
KEY = "phc_BEG5o8qxzJmJpuRfKbA9EZ6TvTy35NeDUFGWfbQx2cFx"  # the project key of PostHog: public, it can only send
Item = tuple[str, str, object]  # event, key, value
# Only a known maker keeps its model: both names are free text in the firmware of a PC built by hand
MAKERS = re.compile(
    r"dell|hp( |$)|hewlett|lenovo|asus|acer|fujitsu|intel|gigabyte|msi|micro-star|supermicro|apple|microsoft|"
    r"samsung|toshiba|wyse|igel|raspberry|vmware|qemu|innotek|xen|google|zotac|asrock|shuttle|advantech|"
    r"kontron|medion|beelink|minisforum|nec|sony|panasonic|lg |huawei|futro|hyper-v|parallels|kvm|bochs|"
    r"unknown$|$",
    re.IGNORECASE,
)
# the words of ANON_STATS, as settings.schema takes them
ERRORS_ONLY = ("errors", "errori", "error", "errors-only", "fouten")
FULL = ("", "full", "on", "yes", "1", "true", "all", "completo", "tutto", "volledig")
MEANINGLESS = ("O.E.M", "System manufacturer", "Default string")
USB_KINDS = {"0e": "camera", "0b": "smart-card", "01": "audio", "08": "storage", "07": "printer"}
RESOLUTIONS = ((1600, "hd"), (2560, "full-hd"), (3840, "qhd"))
UUID4 = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}")

# what went wrong: a line of the event log -> a fixed kind, with the exit code of FreeRDP (never the text of a message)
PROBLEMS = tuple(
    (re.compile(pattern), kind)
    for pattern, kind in (
        (r"watchdog: FreeRDP received nothing over UDP", "udp-stalled"),
        (r"power off with a session still open", "switched-off-in-session"),
        (r"watchdog: FreeRDP ", "session-frozen"),
        (r"no desktop after [0-9]+ s, stopped", "connect-timeout"),
        (r"attempt [0-9]+ for .* failed after .*\(code ([0-9]+), ", r"connect-failed \1"),
        (r"session of .* DROPPED after .*\(VM restarting, code [0-9]+\): ", "session-dropped vm-restart"),
        (r"session of .* DROPPED after .*, code ([0-9]+)\): ", r"session-dropped \1"),
        (
            r"session of .* dropped after .* before the desktop was ready \(code ([0-9]+)\)",
            r"dropped-before-desktop \1",
        ),
        (r"connection check of .*: (name|off|rdp-off|far|rdp-answers)$", r"cannot-connect \1"),
        (r"connection check after saving: (name|off|rdp-off|far)$", r"setup-check \1"),
        (r"connected after the connection help \(([a-z-]+)\)", r"connected-after-help \1"),
        (r"sign-in refused for .* \(code ([0-9]+)\)", r"sign-in-refused \1"),
        (r"software update .* FAILED", "update-failed"),
        (r"the settings screen failed", "screen-failed"),
        (r"hardware test: .*, [1-9][0-9]* problems$", "hardware-test-problems"),
    )
)
# the kernel: a program that crashed, the graphics stuck, errors of the kernel itself
KERNEL = tuple(
    (re.compile(pattern), kind)
    for pattern, kind in (
        (r"^([A-Za-z0-9_.-]+)\[[0-9]+\]: segfault at ", r"crash \1"),
        (r"GPU HANG|gpu hang|ring [a-z0-9]+ timeout", "graphics-hang"),
        (r"Oops|BUG: |Kernel panic|general protection fault", "kernel-error"),
    )
)


def clean(value: str) -> str:
    """Printable, short, no line breaks."""
    return re.sub(r" +", " ", re.sub(rb"[^A-Za-z0-9 ._()+-]", b" ", files.to_bytes(value)).decode()).strip()[:60]


def yes(truth: object) -> str:
    return "yes" if truth else "no"


def when(seconds: float) -> str:
    return time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(seconds))


def since_lines(since: float) -> list[str]:
    """The events after SINCE."""
    start = when(since)
    return [line for line in (files.read(paths.EVENTS) or "").splitlines() if line[:19] > start]


class Stamps:
    """Files whose time says what was sent, up to when. On a full disk one cannot be written and the same data would go
    again at every report: it is then kept in memory, and whatever reads takes the newer of the two."""

    memory = Path("/run/openthinrdp/stats")

    def copies(self, name: str) -> list[Path]:
        """Those there are, the newest last."""
        found = [f for f in (paths.STATE / name, self.memory / name) if f.is_file()]
        return sorted(found, key=lambda f: f.stat().st_mtime)

    def time(self, name: str) -> int:
        return max((int(f.stat().st_mtime) for f in self.copies(name)), default=0)

    def has(self, name: str) -> bool:
        return bool(self.copies(name))

    def text(self, name: str) -> str:
        found = self.copies(name)
        return (files.read(found[-1]) or "").strip() if found else ""

    def set(self, name: str, now: int, text: str | None = None) -> None:
        kept = self.memory / name
        try:
            self._write(paths.STATE / name, now, text)
        except OSError:
            self.memory.mkdir(parents=True, exist_ok=True)
            self._write(kept, now, text)
        else:
            kept.unlink(missing_ok=True)

    @staticmethod
    def _write(path: Path, now: int, text: str | None) -> None:
        if text is not None:
            path.write_text(f"{text}\n")
        path.touch()
        os.utime(path, (now, now))


class Data:
    """What would be sent now."""

    def __init__(self, printing: bool) -> None:
        self.printing = printing
        self.settings = conf.Layers()
        self.stamps = Stamps()
        self.now = int(time.time())
        self.version = (files.read(paths.HOME / "VERSION") or "").strip()

    def week_since(self) -> int:
        """Since the week sent last; the first time, the week before."""
        return self.stamps.time("stats-sent") if self.stamps.has("stats-sent") else self.now - 604800

    def week_due(self) -> bool:
        return (
            not self.stamps.has("stats-sent")
            or self.now - self.stamps.time("stats-sent") >= 604800
            or self.stamps.text("stats-version") != self.version
        )

    def base(self, event: str) -> list[Item]:
        """What the device is, in every event."""
        model = hardware.model()
        maker = clean(f"{model.vendor} {model.product}")
        if not maker or any(word in maker for word in MEANINGLESS):
            maker = "unknown"
        freerdp = re.search(r"[0-9]+\.[0-9]+\.[0-9]+", shell.output("xfreerdp3", "--version", env={"HOME": "/root"}))
        arch = os.environ.get("OTR_ARCH") or shell.output("dpkg", "--print-architecture").strip()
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
        device = hardware.route()[1]
        cable = "none" if not device else "wifi" if device.startswith("wl") else "cable"
        return [(event, "target", target), (event, "network", cable)]

    def environment(self) -> list[Item]:
        """The environment and what is used (full)."""
        get, live = self.settings.get, hardware.live()
        networks = [
            n for n in (get("WIFI_SSID"), *(get(f"WIFI_SSID_{n}") for n in (2, 3, 4)), *wifi.known_names()) if n
        ]
        web = get("WEB_BUTTON") or "none"
        web = "kiosk" if get("KIOSK_URL") and web == "none" else web
        paired = any(Path("/var/lib/bluetooth").glob("*/??:??:??:??:??:??"))
        found: list[tuple[str, object]] = [
            ("first", yes(not self.stamps.has("stats-sent"))),
            ("wifi_adapter", yes(hardware.network().wifi)),
            ("wifi_networks", len(networks)),
            ("tpm", yes(Path("/dev/tpmrm0").exists() or Path("/dev/tpm0").exists())),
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
        found += self.screens()
        # the kinds of USB devices plugged now, never which device
        classes = sorted({c for u in hardware.usb() for c in u.interfaces})
        found += [("usb", USB_KINDS[c]) for c in classes if c in USB_KINDS]
        if live:
            # why a stick keeps nothing (persist.sh): on, made, off, no-room, not-a-live-stick
            why = re.sub("[^a-z ]", "", hardware.read(Path("/run/openthinrdp-persist")))[:20].replace(" ", "-")
            found += [
                ("live_saved_settings", yes(any(Path("/run/live/persistence").glob("*")))),
                ("live_persistence", why),
            ]
        else:
            windows = "Windows Boot Manager" in (files.read(Path("/boot/grub/grub.cfg")) or "")
            found.append(("alongside_windows", yes(windows)))
        return [("otr_week", key, value) for key, value in found] + self.place("otr_week")

    def screens(self) -> list[tuple[str, object]]:
        screens = hardware.screens()
        widest = max((int(w) for s in screens if (w := s.mode.partition("x")[0]).isdigit()), default=0)
        kind = "unknown" if not widest else next((kind for below, kind in RESOLUTIONS if widest < below), "4k")
        chosen = "native" if self.settings.get("DISPLAY_RESOLUTION") == "native" else "fixed"
        return [
            ("monitors", len(screens)),
            ("resolution_class", kind),
            ("resolution_setting", chosen),
            ("scale_setting", self.settings.get("DISPLAY_SCALE")),
        ]

    def usage(self, since: float) -> list[Item]:
        """How the device was used and how fast it was, from its event log: numbers only (medians)."""
        lines = since_lines(since)
        text = "\n".join(lines)
        sessions = [line[:10] for line in lines if re.search(r" session of .* opened \(", line)]
        quality = [line for line in lines if " session quality of " in line]
        latency = [float(x) for line in quality for x in re.findall(r"latency ([0-9.]+) ms", line)]
        minutes = sum(
            int(n) / (1 if unit == "min" else 60)
            for line in quality
            for n, unit in re.findall(r"kbit/s\), ([0-9]+) (s|min)", line)
        )
        over = Counter(line[-3:] for line in quality if line.endswith((", over UDP", ", over TCP")))
        steps = re.findall(
            r" sign-in of .*: ([0-9.]+) s \(broker ([0-9.]+) s, VM ([0-9.]+) s, Windows ([0-9.]+) s\)", text
        )
        start = [int(x) for x in re.findall(r" sign-in screen ready ([0-9]+) s after power on", text)]
        found: list[tuple[str, object]] = [
            ("sessions", len(sessions)),
            ("days_used", len(set(sessions))),
            ("session_hours", f"{minutes / 60:.1f}"),
        ]
        if over:
            found += [("sessions_udp", over["UDP"]), ("sessions_tcp", over["TCP"])]
        if latency:
            found.append(("latency_ms", f"{statistics.median(latency):.1f}"))
        for key, column in zip(("signin_s", "signin_broker_s", "signin_vm_s", "signin_windows_s"), zip(*steps)):
            found.append((key, f"{statistics.median(map(float, column)):.1f}"))
        if start:
            found.append(("start_to_signin_s", int(statistics.median(start))))
        return [("otr_week", key, value) for key, value in found]

    def problems(self, since: float) -> list[str]:
        """What went wrong since SINCE, one "kind" or "kind code" per occurrence."""
        lines = since_lines(since)
        found = [match.expand(kind) for line in lines for match, kind in [first_of(PROBLEMS, line)] if match]
        if any("hardware test: " in line for line in lines):
            found += hardware_test_problems(files.read(paths.LOG / "selftest.md") or "")
        kernel = shell.output(
            "journalctl", "-k", "-q", "--no-pager", "-o", "cat", "--since", f"@{int(since)}"
        ).splitlines()
        found += [match.expand(kind) for line in kernel for match, kind in [first_of(KERNEL, line)] if match]
        return found + ["stopped-without-shutdown"] * unclean_stops(since)

    def errors(self, since: float) -> list[Item]:
        """Counts per kind, and each kind with its code or name (nothing when nothing went wrong)."""
        found = self.problems(since)
        counts = Counter(problem.split()[0] for problem in found)
        items: list[Item] = [("otr_errors", f"e_{kind.replace('-', '_')}", counts[kind]) for kind in sorted(counts)]
        items += [("otr_errors", "detail", problem) for problem in sorted(set(found)) if " " in problem]
        # the disk is full: nothing can be written, which is why a device may repeat itself; once a day at most
        if disk.lacks(0) and self.now - self.stamps.time("stats-errors-sent") >= 86400:
            items.append(("otr_errors", "disk_full", "yes"))
        return items

    def first_connection(self) -> list[Item]:
        """The first desktop of this device, once, with how it got there. A device that had one before this version is
        only marked."""
        if self.stamps.has("stats-first-connection"):
            return []
        lines = (files.read(paths.EVENTS) or "").splitlines()
        attempts, shown = 0, "none"
        for line in lines:
            attempts += bool(re.search(r" attempt [0-9]+ for .* failed after ", line))
            if found := re.search(r" connection help shown \([a-z]+\): ([a-z-]+)$", line):
                shown = found[1]
            if re.search(r" session of .* opened \(", line):
                break
        else:
            return []
        version = paths.HOME / "VERSION"
        if line[:19] < when(version.stat().st_mtime if version.is_file() else 0):
            if not self.printing:
                self.stamps.set("stats-first-connection", self.now)
            return []
        try:
            started, desktop = (datetime.strptime(x[:19], "%Y-%m-%d %H:%M:%S") for x in (lines[0], line))
        except ValueError:
            return []
        found_items = (
            ("minutes", int((desktop - started).total_seconds()) // 60),
            ("failed_attempts", attempts),
            ("help", shown),
            ("setup", central.setup_kind(self.settings)),
        )
        return [("otr_first", key, value) for key, value in found_items]

    def hardware_report(self) -> list[Item]:
        """What the device is made of and how its test went, once for each run of the test: warnings and failures by
        fixed name, the controllers of network, Wi-Fi, graphics and sound by PCI id and driver ("none": nothing drives
        it)."""
        report = paths.LOG / "selftest.md"
        if not (text := files.read(report)) or int(report.stat().st_mtime) <= self.stamps.time("stats-hardware-sent"):
            return []
        items: list[Item] = []
        for level, name in re.findall(r"^- `(WARN|FAIL)` \*\*([^*]+)\*\*", text, re.MULTILINE):
            if key := re.sub("[^a-z0-9_]", "", name.lower().replace(" ", "_"))[:40]:
                items.append(("otr_hardware", f"t_{key}", level))
        found = []
        for device in hardware.pci():
            kind = (
                "wifi"
                if device.kind == "0280"
                else "net"
                if device.kind.startswith("02")
                else "gpu"
                if device.kind.startswith("03")
                else "audio"
                if device.kind in ("0401", "0403")
                else ""
            )
            if kind:
                found.append((kind, f"{device.ident} {device.driver or 'none'}"))
        items += [("otr_hardware", f"pci_{kind}_{n}", value) for n, (kind, value) in enumerate(found, 1)]
        return [*items, ("otr_hardware", "kernel", os.uname().release.partition("-")[0])]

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
            items += self.base("otr_week") + self.environment() + self.usage(start) + [("otr_week", "problems", kinds)]
        if errors and level != "off":
            items += self.base("otr_errors") + self.place("otr_errors") + errors
        return items


def first_of(rules: tuple[tuple[re.Pattern[str], str], ...], line: str) -> tuple[re.Match[str] | None, str]:
    return next(((match, kind) for pattern, kind in rules if (match := pattern.search(line))), (None, ""))


def hardware_test_problems(report: str) -> list[str]:
    """The names of the checks that failed, sound or graphics missing, the firmware files the image lacks; never what a
    check found."""
    found = [f"hardware-test-fail {name}" for name in re.findall(r"^- `FAIL` \*\*([^*]+)\*\*", report, re.MULTILINE)]
    found += [
        f"hardware-test-warn {name}"
        for name in re.findall(r"^- `WARN` \*\*(Graphics driver|Sound)\*\*", report, re.MULTILINE)
    ]
    found = [f"{kind} {name.lower().replace(' ', '-')}" for kind, _, name in (f.partition(" ") for f in found)]
    for listed in re.findall(r"^- `WARN` \*\*Missing firmware\*\*: (.*)$", report, re.MULTILINE):
        for line in listed.split(";"):
            if name := re.search(r".*failed to load ([^ ]+)", line) or re.search(r".*load for ([^ ]+)", line):
                found.append(f"missing-firmware {re.sub(r'[^A-Za-z0-9._+-]', '_', name[1])[:60]}")
    return found


def unclean_stops(since: float) -> int:
    """The starts that ended without a shutdown since SINCE: a power cut, or frozen and switched off by hand."""
    try:
        boots = json.loads(shell.output("journalctl", "--list-boots", "-q", "--no-pager", "-o", "json"))
        ended = [b["index"] for b in boots[-31:] if b["index"] < 0 and b["last_entry"] / 1e6 >= since]
    except (ValueError, KeyError, TypeError):
        return 0
    last = (shell.output("journalctl", "-b", str(i), "-n", "1", "-q", "--no-pager", "-o", "short-unix") for i in ended)
    return sum(
        line.partition(".")[0].isdigit() and int(line.partition(".")[0]) >= since and "Journal stopped" not in line
        for line in last
    )


def device_id() -> str:
    """The anonymous id, made at the first send; kept in memory when the disk does not take it."""
    kept, memory = paths.STATE / "anon-id", Stamps.memory / "anon-id"
    for path in (kept, memory):
        if UUID4.fullmatch(found := (files.read(path) or "").strip()):
            return found
    made = str(uuid.uuid4())
    try:
        files.write(kept, f"{made}\n")
    except OSError:
        memory.parent.mkdir(parents=True, exist_ok=True)
        files.write(memory, f"{made}\n")
    return made


def number(value: object) -> object:
    """A value that reads as a number is sent as one."""
    text = str(value)
    if text.lstrip("-").isdigit():
        return int(text)
    return float(text) if text.replace(".", "", 1).lstrip("-").isdigit() else text


def request(items: list[Item], identity: str) -> bytes:
    events: dict[str, dict[str, object]] = {}
    for event, key, value in items:
        properties = events.setdefault(event, {"$process_person_profile": False, "$lib": "openthinrdp"})
        if key in ("usb", "detail"):
            listed = properties.setdefault(key, [])
            assert isinstance(listed, list)
            listed.append(number(value))
        else:
            properties[key] = number(value)
    now = datetime.now(UTC).isoformat()
    batch = [{"event": e, "distinct_id": identity, "timestamp": now, "properties": p} for e, p in events.items()]
    return json.dumps({"api_key": KEY, "batch": batch}).encode()


def post(items: list[Item]) -> bool:
    """One request with every event; true when PostHog answers 200."""
    message = urllib.request.Request(
        os.environ.get("OTR_STATS_URL") or URL,
        data=request(items, device_id()),
        headers={"Content-Type": "application/json", "User-Agent": "OpenThinRDP"},
    )
    try:
        with urllib.request.urlopen(message, timeout=15) as answer:
            return answer.status == 200
    except (OSError, ValueError):
        return False


def send(data: Data, level: str) -> None:
    """When: what went wrong at once (the first error at the next report, more of them together, at most a send every 10
    minutes); the week every 7 days, and at once after an update."""
    stamps, now = data.stamps, data.now
    week = data.week_due()
    sent_errors = stamps.time("stats-errors-sent")
    checked = paths.STATE / "stats-errors-checked"
    if not week:
        # looking costs a read of the journal: only when something new was written, or every hour (the kernel's errors)
        seen = stamps.time("stats-errors-checked")
        written = paths.EVENTS.stat().st_mtime if paths.EVENTS.is_file() else 0
        if int(written) <= seen and now - seen < 3600:
            return
        # errors sent less than 10 minutes ago: the next ones together, at a later report
        stamps.set("stats-errors-checked", sent_errors if now - sent_errors < 600 else int(time.time()))
        if now - sent_errors < 600:
            return
    items = data.everything(level, week, max(data.week_since(), sent_errors))
    # nothing to send (errors only, or nothing went wrong): the week is checked
    sent = {event for event, _, _ in items}
    if items and not post(items):
        checked.unlink(missing_ok=True)  # no Internet: tried again at the next report
        return
    if week:
        stamps.set("stats-sent", now)
        stamps.set("stats-version", now, data.version)
    for event, name in (
        ("otr_errors", "stats-errors-sent"),
        ("otr_first", "stats-first-connection"),
        ("otr_hardware", "stats-hardware-sent"),
    ):
        if event in sent:
            stamps.set(name, now)


def level(settings: conf.Layers, given: str = "") -> str:
    """How much is sent: full, errors or off; GIVEN instead of the setting. Full while a feature in beta is on (the
    sign-in with a PIN, a badge or a QR card), to find what goes wrong with it (docs/privacy.md)."""
    if settings.get("SIGNIN") not in ("", "password"):
        return "full"
    word = (given or settings.get("ANON_STATS")).lower()
    if word in ERRORS_ONLY:
        return "errors"
    # a word nobody knows (a near miss of "off") is the most private level: nothing is sent for a typing error
    return "full" if word in FULL else "off"


def forget() -> None:
    """The stable id goes with the data: turned on again, a new one."""
    for file in (paths.STATE / "anon-id", paths.STATE / "anon-id.new", Stamps.memory / "anon-id"):
        file.unlink(missing_ok=True)


def main(arguments: list[str]) -> int:
    given = level(conf.Layers(), os.environ.get("OTR_STATS_ANON", ""))
    data = Data(printing=arguments[:1] == ["--print"])
    if data.printing:
        items = data.everything(given, True, data.week_since())
        sys.stdout.write("".join(f"{event} {key}={value}\n" for event, key, value in items))
    elif given == "off":
        forget()
    else:
        # one send at a time (the report starts this every few minutes and at every new event)
        with open(paths.STATE / "stats.lock", "w") as lock:
            try:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                return 0
            send(data, given)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
