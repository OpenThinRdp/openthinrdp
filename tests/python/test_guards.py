"""The guards that keep the same mistakes from coming back: each rule over the whole program, or over the tests."""

import ast
import os
import unittest
from collections.abc import Callable
from pathlib import Path

from otr import files, shell

OTR = Path(os.path.dirname(files.__file__))
# what a rule below forbids, and where it is allowed all the same, with the reason
ALLOWED = {
    "splitlines": {
        "events.py": "every separator of an event becomes a space: one event, one line",
    },
    "isdigit": {
        "files.py": "the rule itself",
    },
    "clock": {
        "files.py": "the age of a file; one of the future is not young",
        "licensing.py": "a list counts from its moment; the day this version was built",
        "health/bundle.py": "the date of the entries of an archive",
        "net/dot1x_port.py": "an hour of the clock, said to a person",
        "net/openvpn.py": "an hour of the clock, said to a person",
        "proxy_relay.py": "the time of an NTLM answer is of the clock",
        "net/wg.py": "the time of the handshake is of the clock",
        "report/summary.py": "compared with the times other devices wrote",
        "schedule.py": "hours of the day are of the clock",
        "settings/pin.py": "a wait kept over a restart; a time of the future is now",
        "signin/attempts.py": "a wait kept over a restart; a time of the future is now",
        "stats.py": "a time kept over a restart, read by Stamps.time; the date of an event sent",
        "stats_data.py": "times kept over a restart; one of the future is old",
        "session/log_archive.py": "the start and end of a run of FreeRDP, said in the file kept",
    },
    "write": {
        "files.py": "write() itself, and a file something is mounted on",
        "authorities.py": "a folder aside, done again until it is whole",
        "events.py": "a line added to a log, and the log shortened in place under the lock of its writers",
        "kiosk/browser.py": "a file of the profile, made at every start",
        "licensing.py": "a folder of its own, only to check signatures",
        "kiosk/keyboard.py": "in memory (/run)",
        "kiosk/main.py": "in memory (/run)",
        "kiosk/notice.py": "in memory (/run)",
        "kiosk/xserver.py": "in memory (/run)",
        "net/dot1x.py": "a folder of its own while the certificate is looked at",
        "redirect.py": "a device node, opened to be taken from its driver: nothing is written",
        "report/share.py": "lines added to a log; a copy under another name on the folder, then one rename",
        "report/summary.py": "a copy sent to the folder, then removed",
        "schedule.py": "the clock chip",
        "session/hang.py": "a ring of the last lines, added to",
        "session/shell_seen.py": "a line added",
        "updates/install.py": "written in place: its lock is on this very file",
        "updates/source.py": "a download in the folder of the update, taken only if its hash is right",
        "usb/stick.py": "a block device",
        "freerdp.py": "in memory (/run), and emptied: nothing of it can be half",
        "install/stick.py": "in memory (/run)",
        "install/system.py": "the installer writes in the new system, used only when the installation ended well",
        "session/run.py": "in memory (/run)",
        "session/watch.py": "in memory (/run)",
        "stats_data.py": "a stamp of one word, its time is what counts: a cut one is sent again",
        "usb/eject.py": "a file of the kernel (sysfs)",
    },
    "no limit": {
        "apt.py": "an install is never stopped half way; apt gives up by itself on a lock or a mirror",
        "daemon/script.py": "its output is read under a deadline, then it is stopped",
        "kiosk/browser.py": "the browser, as long as the person has it open",
        "kiosk/pointer.py": "runs while no session; ended by the kiosk",
        "kiosk/screens/settings.py": "the terminal, closed when left alone",
        "kiosk/work.py": "the X server: the kiosk ends when it does",
        "kiosk/xserver.py": "the X server, as long as the kiosk; its start has a deadline",
        "net/dot1x_port.py": "the supplicant, as long as the adapter",
        "net/openvpn.py": "the tunnel, as long as its service",
        "remote_screen/serve.py": "the unit ends after RuntimeMaxSec",
        "report/share.py": "coreutils timeout, 20 s",
        "scripts.py": "read under a deadline, then stopped",
        "session/run.py": "a session",
        "freerdp.py": "a session",
        "install/stick.py": "a copy of the whole system on a stick",
    },
}
WRITES = ("write_text", "write_bytes", "copyfile")
LAUNCHES = (
    "subprocess.run",
    "subprocess.Popen",
    "subprocess.call",
    "subprocess.check_call",
    "subprocess.check_output",
    "asyncio.create_subprocess_exec",
    "asyncio.create_subprocess_shell",
)
NEVER_ENDING = ("os.system", "os.popen", "subprocess.getoutput")  # they take no limit at all
PROGRAMS = ("process", "server", "freerdp", "child")  # what .wait() and .communicate() are asked of
CLOCK: tuple[str, ...] = (
    "time.time",
    "time.time_ns",
    "datetime.datetime.now",
    "datetime.datetime.today",
    "datetime.datetime.utcnow",
)
CLOCK += ("datetime.date.today",)


class Call:
    """A call of the program: its file, itself, what is called by its full name, and whether a time limit is around."""

    def __init__(self, file: str, node: ast.Call, what: str, bounded: bool) -> None:
        self.file, self.node, self.what, self.bounded = file, node, what, bounded
        self.last = what.rpartition(".")[2]


def imported(tree: ast.Module) -> dict[str, str]:
    """The full name of each name an import gives this file."""
    names: dict[str, str] = {}
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            names |= {alias.asname: alias.name for alias in node.names if alias.asname}
        elif isinstance(node, ast.ImportFrom) and not node.level:
            names |= {alias.asname or alias.name: f"{node.module}.{alias.name}" for alias in node.names}
    return names


def calls_of(file: str, source: str) -> list[Call]:
    tree = ast.parse(source)
    names = imported(tree)
    bounded = {
        id(inner)
        for node in ast.walk(tree)
        if isinstance(node, ast.AsyncWith) and "asyncio.timeout" in ast.unparse(node.items[0].context_expr)
        for inner in ast.walk(node)
    }
    found = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Call):
            head, dot, rest = ast.unparse(node.func).partition(".")
            found.append(Call(file, node, names.get(head, head) + dot + rest, id(node) in bounded))
    return found


def writes(call: Call) -> bool:
    modes = [*call.node.args[:2], *(k.value for k in call.node.keywords if k.arg == "mode")]
    opens = call.last == "open" and any(
        isinstance(m, ast.Constant) and isinstance(m.value, str) and set(m.value) <= set("rwaxbt+")
        for m in modes
        if set(str(getattr(m, "value", ""))) & set("wax+")
    )
    return call.last in WRITES or opens


def unbounded(call: Call) -> bool:
    given = {k.arg: ast.unparse(k.value) for k in call.node.keywords}
    if given.get("timeout") == "None" or call.what in NEVER_ENDING:
        return True
    if call.what in LAUNCHES:
        return "timeout" not in given
    asked_of = call.what.rpartition(".")[0].rpartition(".")[2]
    waits = call.last == "communicate" or (call.last == "wait" and asked_of in PROGRAMS)
    return waits and not call.bounded and "timeout" not in given and not call.node.args


RULES: dict[str, Callable[[Call], bool]] = {
    "splitlines": lambda call: call.last == "splitlines",
    "isdigit": lambda call: call.last in ("isdigit", "isdecimal") and call.what != "value.isdecimal",
    "clock": lambda call: call.what in CLOCK,
    "write": writes,
    "no limit": unbounded,
}


class Guards(unittest.TestCase):
    """The same mistake does not come back: each rule, over the whole program."""

    def test_over_the_whole_program(self) -> None:
        calls = [
            call
            for file in sorted(OTR.rglob("*.py"))
            for call in calls_of(file.relative_to(OTR).as_posix(), file.read_text(encoding="utf-8"))
        ]
        for rule, found in RULES.items():
            with self.subTest(rule):
                hits = [call for call in calls if found(call)]
                allowed = ALLOWED[rule]
                self.assertEqual([f"{c.file}:{c.node.lineno}" for c in hits if c.file not in allowed], [], rule)
                # an exception nothing needs any more (a file gone, a line cured) leaves the list
                self.assertEqual(sorted(set(allowed) - {c.file for c in hits}), [], f"{rule}: not needed")

    def test_every_form_a_rule_forbids_is_seen(self) -> None:
        source = """
import asyncio, os, subprocess
import time as clock
from datetime import datetime
from time import time
def f(path, process):
    open(path, "w"); path.open(mode="ab")
    subprocess.call(["x"]); subprocess.check_call(["x"]); os.system("x"); asyncio.create_subprocess_shell("x")
    process.wait(); process.communicate()
    time(); clock.time(); datetime.now()
    path.open("rb"); process.wait(5); subprocess.run(["x"], timeout=1)
async def g(process):
    async with asyncio.timeout(1):
        await process.wait()
"""
        calls = calls_of("x.py", source)
        seen = {rule: sum(map(found, calls)) for rule, found in RULES.items()}
        self.assertEqual(seen, {"splitlines": 0, "isdigit": 0, "clock": 3, "write": 2, "no limit": 6})

    def test_the_programs_of_the_shell_have_a_limit_of_their_own(self) -> None:
        for function in (shell.output, shell.code, shell.run, shell.succeeds):
            with self.subTest(function.__name__):
                self.assertGreater((function.__kwdefaults__ or {})["timeout"], 0)

    def test_no_patch_makes_the_name_it_patches(self) -> None:
        """create=True hides the day the name is renamed: the test goes on with the real one."""
        tests = Path(__file__).parent
        hits = [
            f"{file.name}:{call.node.lineno}"
            for file in sorted(tests.glob("*.py"))
            for call in calls_of(file.name, file.read_text(encoding="utf-8"))
            if "patch" in call.what and any(k.arg == "create" for k in call.node.keywords)
        ]
        self.assertEqual(hits, [])


if __name__ == "__main__":
    unittest.main()
