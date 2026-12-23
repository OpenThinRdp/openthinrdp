#!/usr/bin/env python3
"""The report of the release suite, and the gate of the signing.
report.py write <report.json> <run folder> --version ... <scenario names>   exit 0 only when all passed
report.py gate <report.json> <version> <package sha256> <scenarios folder> [<override reason>]
"""

import json
import os
import subprocess
import sys
import time


def now():
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def tool(*cmd):
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=30)
        return (r.stdout or r.stderr).splitlines()[0]
    except (OSError, subprocess.TimeoutExpired, IndexError):
        return "missing"


def save(path, report):
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        json.dump(report, f, indent=2)
        f.write("\n")


def write(path, run, args):
    opt, names = {}, []
    while args:
        a = args.pop(0)
        if a.startswith("--"):
            opt[a[2:]] = args.pop(0)
        else:
            names.append(a)
    results = []
    for n in names:
        try:
            with open(os.path.join(run, n, "result"), encoding="utf-8") as f:
                _, status, secs, reason = f.read().rstrip("\n").split("\t", 3)
        except (OSError, ValueError):
            status, secs, reason = "not run", "0", "no result written"
        results.append({"name": n, "result": status, "seconds": int(secs), "reason": reason})
    green = bool(results) and all(r["result"] == "pass" for r in results)
    report = {
        "version": opt["version"],
        "commit": opt["commit"],
        "iso_sha256": opt["iso"],
        "package_sha256": opt["package"],
        "date": now(),
        "seconds": int(opt["seconds"]),
        "complete": opt["complete"] == "1",
        "from_versions": opt["old"].split(),
        "green": green,
        "logs": run,
        "tools": {
            "qemu": tool("qemu-system-x86_64", "--version"),
            "docker": tool("docker", "--version"),
            "tesseract": tool("tesseract", "--version"),
            "openssl": tool("openssl", "version"),
            "gpg": tool("gpg", "--version"),
            "kernel": tool("uname", "-r"),
        },
        "scenarios": results,
    }
    save(path, report)
    width = max(len(r["name"]) for r in results)
    for r in results:
        print("%-*s  %-7s  %5d s  %s" % (width, r["name"], r["result"], r["seconds"], r["reason"]))
    print(
        "%s: %d of %d passed, %d s; report %s"
        % (
            "GREEN" if green else "RED",
            sum(r["result"] == "pass" for r in results),
            len(results),
            report["seconds"],
            path,
        )
    )
    if green and not report["complete"]:
        print("only a part of the suite ran: this report does not allow signing")
    sys.exit(0 if green else 1)


def wanted(folder, versions):
    """The scenarios of a run: one per file, one per old version for the files marked "# from-old"."""
    names = []
    for f in sorted(os.listdir(folder)):
        if not f.endswith(".sh"):
            continue
        with open(os.path.join(folder, f), encoding="utf-8") as s:
            old = any(line.startswith("# from-old") for line in s)
        names += [f[:-3] + "-" + v for v in versions or ["<old version>"]] if old else [f[:-3]]
    return names


def refusal(report, version, sha, folder):
    if report is None:
        return "there is no report of the release suite"
    if report.get("version") != version:
        return "the report is of version %s" % report.get("version")
    if report.get("package_sha256") != sha:
        return "the report is of another package (sha256 %s, to be signed %s)" % (report.get("package_sha256"), sha)
    if str(report.get("commit")).endswith("-dirty"):
        return "the ISO and package tested were built with changes not committed"
    if not report.get("complete"):
        return "only a part of the suite ran"
    done = {r["name"]: r["result"] for r in report.get("scenarios", [])}
    bad = sorted(n for n, r in done.items() if r != "pass")
    # every scenario of this tree, so that one added after the run is asked for
    bad += [n + " (not run)" for n in wanted(folder, report.get("from_versions", [])) if n not in done]
    if bad:
        return "not passed: " + ", ".join(bad)
    if not done or not report.get("green"):
        return "the report is not green"
    return None


def gate(path, version, sha, folder, reason=""):
    try:
        with open(path, encoding="utf-8") as f:
            report = json.load(f)
    except (OSError, ValueError):
        report = None
    why = refusal(report, version, sha, folder)
    if why is None:
        print("release suite: green for this package")
        return
    if not reason.strip():
        sys.exit('NOT SIGNED: %s (%s). Run tests/release/run.sh on this package, or -F "<reason>"' % (why, path))
    report = report or {"version": version}
    report.setdefault("overrides", []).append(
        {"date": now(), "package_sha256": sha, "refused_because": why, "reason": reason}
    )
    save(path, report)
    print("WARNING: signed without the yes of the release suite (%s); the reason is in %s" % (why, path))


if __name__ == "__main__":
    if sys.argv[1:2] == ["write"]:
        write(sys.argv[2], sys.argv[3], sys.argv[4:])
    elif sys.argv[1:2] == ["gate"]:
        gate(*sys.argv[2:7])
    else:
        sys.exit(__doc__)
