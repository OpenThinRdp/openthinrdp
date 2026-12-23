"""status\\SUMMARY.csv (one line per device) and the sessions open on the other devices, for the kiosk."""

import os
import re
import time
from calendar import timegm

from .. import conf, files, paths
from .share import Share

COLUMNS = (
    "STATE",
    "HOSTNAME",
    "IP",
    "MAC",
    "NETWORK",
    "DEFAULT_USER",
    "SESSION",
    "UPDATED",
    "TIME_SYNC",
    "MONITORS",
    "FAILED_UNITS",
    "SOFTWARE",
    "FREERDP",
    "CENTRAL_CONFIG",
)
STALE_MINUTES = 15
ELSEWHERE_MINUTES = 10  # a device switched off abruptly does not block anybody
TIMES = re.compile(r"\d{4}-\d\d-\d\d \d\d:\d\d(:\d\d)?")


def minutes_ago(report: dict[str, str], now: float) -> int:
    """Since the report was made; UPDATED_UTC counts when there is one (a device of another time zone must not look
    off)."""
    try:
        if report.get("UPDATED_UTC"):
            then = timegm(time.strptime(report["UPDATED_UTC"], "%Y-%m-%dT%H:%M:%SZ"))
        else:
            then = time.mktime(time.strptime(report.get("UPDATED", ""), "%Y-%m-%d %H:%M:%S"))
    except ValueError:
        then = 0
    return int((now - then) / 60)


def cell(value: str) -> str:
    """Quoted, and one a spreadsheet would read as a formula with an apostrophe."""
    if value.startswith(("=", "+", "@", "-")):
        value = f"'{value}"
    return '"' + value.replace('"', '""') + '"'


def row(report: dict[str, str], now: float) -> str:
    get = {key: report.get(key, "").replace(";", "") for key in COLUMNS}
    minutes = minutes_ago(report, now)
    if minutes > STALE_MINUTES:
        state = f"NOT UPDATED for {minutes} min (off or offline)"
    elif get["FAILED_UNITS"] not in ("", "none"):
        state = "FAILED units"
    else:
        state = "ok"
    return ";".join(cell(state if key == "STATE" else get[key]) for key in COLUMNS)


def elsewhere(reports: list[dict[str, str]], name: str, now: float) -> str:
    """user|hostname|IP of the sessions open on the other devices, from the reports of the last minutes."""
    lines = ""
    for r in reports:
        if r.get("HOSTNAME") == name or minutes_ago(r, now) > ELSEWHERE_MINUTES:
            continue
        if (session := re.fullmatch(r"active \((.*)\)", r.get("SESSION", ""))) and (
            user := re.sub(r"^.*\\|@.*", "", session[1].lower())
        ):
            lines += f"{user}|{r.get('HOSTNAME', '')}|{r.get('IP', '').partition('/')[0]}\n"
    return lines


def due(share: Share, own: dict[str, str], now: float) -> bool:
    """Older than half the interval of the reports, or this device's own line is not what it was (the times apart)."""
    summary = share.root / "status/SUMMARY.csv"
    try:
        # both times are those of the server of the folder
        age = (share.root / f"status/{own['HOSTNAME']}.txt").stat().st_mtime - summary.stat().st_mtime
    except OSError:
        return True
    interval = conf.Layers().get("REPORT_INTERVAL")
    if age >= (int(interval) if re.fullmatch(r"[0-9]{1,6}", interval) else 5) * 30:
        return True
    name = cell(own["HOSTNAME"])
    before = next((line for line in (files.read(summary) or "").splitlines() if line.split(";")[1:2] == [name]), "")
    return TIMES.sub("", before) != TIMES.sub("", row(own, now))


def write(share: Share, own: str) -> None:
    now, device = time.time(), conf.parse(own)
    reports = [
        conf.parse(text) for f in sorted((share.root / "status").glob("*.txt")) if (text := files.read(f)) is not None
    ]
    if due(share, device, now):
        # in status\, the only folder the devices need to write to (docs/management.md#account)
        rows = "".join(f"{row(r, now)}\n" for r in reports)
        new = paths.LOG / "summary.csv"
        new.write_bytes(files.to_bytes(f"\ufeff{';'.join(COLUMNS)}\n{rows}"))
        share.put(new, "status/SUMMARY.csv")
        new.unlink()
    target = paths.STATE / "sessions-elsewhere"
    files.write(target, elsewhere(reports, device["HOSTNAME"], now))
    os.chmod(target, 0o644)
