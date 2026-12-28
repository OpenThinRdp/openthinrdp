"""limits.py <repository>: fails naming what of the thin client is over a limit of its style. Python: in a function
statements, decisions, local variables, parameters and nesting; functions in a file; characters in a line. Shell
scripts of rootfs, image and management: functions in a file, characters in a line. And the lenient reads of the
product, in each file no more and no less than the table says."""

import ast
import re
import sys
from collections.abc import Iterator
from pathlib import Path

LIMITS = {"statements": 30, "decisions": 15, "variables": 10, "parameters": 5, "nesting": 3}
FUNCTIONS = 25  # in a file
WIDTH = 120  # of a line, in strings and comments too
# the lines of shell that stay over the width: the file, and how each of them starts
SHELL_EXCEPTIONS = {
    # the table of the browsers: one browser a line, its fields addresses and fingerprints
    "rootfs/opt/openthinrdp/lib/browsers.sh": ("brave|", "chrome|", "edge|"),
}

# a read that gives "" or None for what is not there also gives it for what cannot be read: how many each file of the
# product has (under rootfs/opt/openthinrdp), a number that only goes down
LENIENT = re.compile(r"\b(?:files\.(?:read|value)|shell\.output)\(")
READS = """
    otr/apply.py=3 otr/boot.py=1 otr/broadcom/build.py=3 otr/broadcom/card.py=2 otr/browser/install.py=1
    otr/connect.py=1 otr/device.py=6 otr/elsewhere.py=1 otr/events.py=1 otr/firmware/catalog.py=1
    otr/firmware/drivers.py=4 otr/firmware/missing.py=1 otr/hardware.py=1 otr/health/bundle.py=12
    otr/health/selftest.py=6 otr/install/__main__.py=3 otr/install/disks.py=7 otr/install/finish.py=1
    otr/install/keep.py=4 otr/install/site.py=1 otr/install/stick.py=5 otr/kerberos.py=1 otr/kiosk/browser.py=1
    otr/licensing.py=1
    otr/kiosk/diagnostics.py=2 otr/kiosk/network.py=1 otr/kiosk/notice.py=2 otr/kiosk/offer.py=1
    otr/kiosk/screens/fields.py=1 otr/kiosk/screens/settings.py=1 otr/kiosk/screens/style.py=1
    otr/kiosk/screens/text.py=1 otr/kiosk/screens/usb_corner.py=1 otr/net/__init__.py=3 otr/net/dot1x.py=1
    otr/net/dot1x_port.py=2 otr/net/eap.py=3 otr/net/migrate_device.py=1 otr/net/openvpn.py=3 otr/net/wg.py=6
    otr/net/wifi_adapter.py=2 otr/redirect.py=2 otr/remember.py=1 otr/remote_screen/__main__.py=2
    otr/remote_screen/bridge.py=1 otr/report/about.py=3 otr/report/machine.py=2 otr/report/network.py=1
    otr/report/parts.py=3 otr/report/pictures.py=2 otr/report/run.py=3 otr/report/session.py=1
    otr/report/status.py=10 otr/report/summary.py=2 otr/report/trust.py=2 otr/repository.py=1 otr/schedule.py=6
    otr/scripts.py=2 otr/secret.py=2 otr/session/hang.py=3 otr/session/keep_log.py=1 otr/session/run.py=1
    otr/settings/central.py=2 otr/settings/folder.py=4 otr/settings/pin.py=1 otr/settings/save.py=1
    otr/settings/schema.py=1 otr/signin/enrol.py=4 otr/signin/tpm.py=2 otr/splash.py=2 otr/stats.py=1
    otr/stats_data.py=4 otr/stats_log.py=4 otr/texts.py=4 otr/updates/check.py=4 otr/updates/install.py=2
    otr/updates/notice.py=1 otr/updates/packages.py=2 otr/updates/source.py=1 otr/updates/work.py=1
    otr/usb/__init__.py=1 otr/usb/disks.py=1 otr/usb/mount.py=1 otr/vault.py=1
"""

Function = ast.FunctionDef | ast.AsyncFunctionDef
NESTING = (ast.If, ast.For, ast.AsyncFor, ast.While, ast.Try, ast.With, ast.AsyncWith, ast.Match)
BRANCHES = (ast.If, ast.For, ast.AsyncFor, ast.While, ast.ExceptHandler, ast.IfExp, ast.comprehension, ast.match_case)


def own(node: ast.AST) -> Iterator[ast.AST]:
    """What is written in NODE itself, not in the functions and classes inside it."""
    for child in ast.iter_child_nodes(node):
        if not isinstance(child, (Function, ast.ClassDef, ast.Lambda)):
            yield child
            yield from own(child)


def depth(node: ast.AST, level: int = 0) -> int:
    deepest = level
    for child in ast.iter_child_nodes(node):
        if isinstance(child, (Function, ast.ClassDef)):
            continue
        elif_ = isinstance(node, ast.If) and node.orelse == [child] and isinstance(child, ast.If)
        deepest = max(deepest, depth(child, level + (isinstance(child, NESTING) and not elif_)))
    return deepest


def measures(function: Function) -> dict[str, int]:
    nodes = list(own(function))
    given = function.args
    parameters = {a.arg for a in given.posonlyargs + given.args + given.kwonlyargs}
    stored = {n.id for n in nodes if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Store)}
    decisions = sum(isinstance(n, BRANCHES) for n in nodes)
    decisions += sum(len(n.values) - 1 for n in nodes if isinstance(n, ast.BoolOp))
    return {
        "statements": sum(isinstance(n, ast.stmt) for n in nodes),
        "decisions": 1 + decisions,
        "variables": len(stored - parameters),
        "parameters": len(parameters - {"self", "cls"}),
        "nesting": depth(function),
    }


def long_lines(path: Path, text: str) -> Iterator[str]:
    for number, line in enumerate(text.split("\n"), 1):
        if len(line) > WIDTH:
            yield f"{path}:{number}: a line of {len(line)} characters (at most {WIDTH})"


def is_shell(path: Path) -> bool:
    if path.suffix == ".sh":
        return True
    with path.open("rb") as file:
        first = file.readline(80)
    return first.startswith(b"#!") and first.rstrip().endswith(b"sh")


def over_shell(repository: Path) -> Iterator[str]:
    for folder in ("rootfs", "image", "management"):
        for path in sorted((repository / folder).rglob("*")):
            if not path.is_file() or not is_shell(path):
                continue
            known = SHELL_EXCEPTIONS.get(path.relative_to(repository).as_posix(), ())
            text = path.read_text(encoding="utf-8")
            functions = len(re.findall(r"^[ \t]*(?:function )?\w+[ \t]*\(\)", text, re.MULTILINE))
            if functions > FUNCTIONS:
                yield f"{path}: {functions} functions (at most {FUNCTIONS})"
            lines = text.split("\n")
            yield from long_lines(path, "\n".join("" if line.startswith(known) else line for line in lines))


def lenient(product: Path) -> Iterator[str]:
    allowed = {name: int(number) for name, number in (item.split("=") for item in READS.split())}
    paths = sorted(product.rglob("*.py"))
    found = {p.relative_to(product).as_posix(): len(LENIENT.findall(p.read_text(encoding="utf-8"))) for p in paths}
    for name in sorted(found.keys() | allowed.keys()):
        now, most = found.get(name, 0), allowed.get(name, 0)
        if now > most:
            yield f"{name}: {now} lenient reads (at most {most}): use files.old, or shell.run and look at its exit code"
        elif now < most:
            yield f"{name}: {now} lenient reads, the table says {most}: lower its number in limits.py"


def over(path: Path, text: str) -> Iterator[str]:
    functions = [n for n in ast.walk(ast.parse(text)) if isinstance(n, Function)]
    if len(functions) > FUNCTIONS:
        yield f"{path}: {len(functions)} functions (at most {FUNCTIONS})"
    for function in functions:
        for what, found in measures(function).items():
            if found > LIMITS[what]:
                yield f"{path}:{function.lineno} {function.name}: {what} {found} (at most {LIMITS[what]})"


def main(repository: Path) -> int:
    found = []
    for path in sorted((repository / "rootfs/opt/openthinrdp").rglob("*.py")):
        text = path.read_text(encoding="utf-8")
        found += [*over(path, text), *long_lines(path, text)]
    for path in sorted((repository / "tests").rglob("*.py")):
        found += long_lines(path, path.read_text(encoding="utf-8"))
    found += over_shell(repository)
    found += lenient(repository / "rootfs/opt/openthinrdp")
    print("\n".join(found), end="\n" if found else "")
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(main(Path(sys.argv[1])))
