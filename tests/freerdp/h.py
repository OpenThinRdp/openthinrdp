"""Shared by the tests: Xvfb, the sample server, a client whose events are read."""

import glob
import json
import os
import select
import subprocess
import sys
import tempfile
import time
from collections.abc import Callable
from typing import Any

CLIENT = "/b/client/X11/xfreerdp"
SERVER = "/b/server/Sample/sfreerdp-server"
SANITIZERS = ("WARNING: ThreadSanitizer", "ERROR: AddressSanitizer")
T = tempfile.mkdtemp()
failed: list[str] = []

os.environ["DISPLAY"] = ":7"
os.environ["HOME"] = T


def check(name: str, good: object, said: object = "") -> None:
    print(("ok   " if good else "FAIL ") + name + ("" if good else f"  [{said}]"), flush=True)
    if not good:
        failed.append(name)


def done() -> None:
    print(f"{len(failed)} failed", flush=True)
    sys.exit(1 if failed else 0)


def run(*command: str) -> None:
    subprocess.run(command, check=True, capture_output=True)


def start_display() -> subprocess.Popen[bytes]:
    """Xvfb and the certificate of the sample server."""
    # a folder of the test, read by its other account
    # nosemgrep: python.lang.security.audit.insecure-file-permissions.insecure-file-permissions
    os.chmod(T, 0o755)
    # -noreset: the layout of setxkbmap stays when its last client leaves
    server = ["Xvfb", ":7", "-ac", "-noreset", "-screen", "0", "1280x800x24"]
    display = subprocess.Popen(server, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    time.sleep(1)
    certificate = ["-keyout", f"{T}/k.pem", "-out", f"{T}/c.pem"]
    run("openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "1", "-subj", "/CN=test", *certificate)
    return display


class Server:
    def __init__(self, port: int, *more: str, **env: str) -> None:
        self.log = f"{T}/server-{port}.log"
        fixed = [f"--port={port}", f"--cert={T}/c.pem", f"--key={T}/k.pem"]
        self.command = ["stdbuf", "-oL", "-eL", SERVER, *fixed, *more]
        self.env = {**os.environ, **env}
        self.start()

    def start(self) -> None:
        with open(self.log, "w") as out:
            self.process = subprocess.Popen(
                self.command, stdout=out, stderr=subprocess.STDOUT, cwd="/src/server/Sample", env=self.env
            )
        time.sleep(0.7)

    def restart(self) -> None:
        """For the next session, with an empty log: the channel threads of test-server.patch outlive their
        session and can bring the server down."""
        self.stop()
        self.start()

    def text(self) -> str:
        with open(self.log, errors="replace") as log:
            return log.read()

    def count(self, text: str) -> int:
        return self.text().count(text)

    def stop(self) -> None:
        self.process.kill()
        self.process.wait()


class Client:
    def __init__(self, server: str, *more: str, env: dict[str, str] | None = None, **how: Any) -> None:
        read, write = os.pipe()
        self.log = tempfile.mkstemp(dir=T, suffix=".log")[1]
        fixed = [f"/v:{server}", "/u:a", "/p:b", "/cert:ignore", "/size:800x600"]
        command = ["stdbuf", "-oL", "-eL", CLIENT, *fixed, *more]
        environment = {**os.environ, "FREERDP_EVENT_FD": str(write), **(env or {})}
        with open(self.log, "w") as out:
            self.process = subprocess.Popen(
                command, pass_fds=(write,), stdout=out, stderr=subprocess.STDOUT, env=environment, **how
            )
        os.close(write)
        self.events, self.buffer = read, b""
        self.said: list[dict[str, Any]] = []

    def wait(self, event: str, seconds: float = 20, **having: object) -> dict[str, Any] | None:
        end = time.time() + seconds
        while True:
            for said in self.said:
                if said["event"] == event and having.items() <= said.items():
                    return said
            left = end - time.time()
            if left <= 0 or not select.select([self.events], [], [], left)[0]:
                return None
            data = os.read(self.events, 65536)
            if not data:
                return None
            *lines, self.buffer = (self.buffer + data).split(b"\n")
            self.said += [json.loads(line) for line in lines]

    def code(self, seconds: float = 15) -> int | None:
        try:
            return int(self.process.wait(seconds))
        except subprocess.TimeoutExpired:
            return None

    def alive(self) -> bool:
        return self.process.poll() is None

    def text(self) -> str:
        with open(self.log, errors="replace") as log:
            return log.read()

    def opened(self) -> set[str]:
        """What the process has open."""
        found = set()
        for descriptor in glob.glob(f"/proc/{self.process.pid}/fd/*"):
            try:
                found.add(os.readlink(descriptor))
            except OSError:
                continue
        return found

    def stop(self) -> None:
        if self.alive():
            self.process.kill()
        self.process.wait()
        os.close(self.events)
        text = self.text()
        for report in SANITIZERS:
            if report in text:
                summaries = sorted({line for line in text.splitlines() if line.startswith("SUMMARY:")})
                first = text[text.index(report) :][:6000]
                check("no report of the sanitizer", False, "\n".join([*summaries, first]))

    def close(self) -> tuple[int | None, float]:
        """Ended as the kiosk does: the exit code and how long it took."""
        started = time.time()
        self.process.terminate()
        code = self.code(20)
        took = time.time() - started
        self.stop()
        return code, took


def move_pointer(step: list[int]) -> None:
    """The sample server looks at its channels only when something arrives."""
    step[0] = (step[0] + 1) % 50
    subprocess.run(["xdotool", "mousemove", str(200 + step[0]), "200"], check=False, capture_output=True)


def pump(seconds: float) -> None:
    end, step = time.time() + seconds, [0]
    while time.time() < end:
        move_pointer(step)
        time.sleep(min(0.2, max(0, end - time.time())))


def until(what: Callable[..., object], seconds: float = 15) -> bool:
    end = time.time() + seconds
    while time.time() < end:
        if what():
            return True
        pump(0.2)
    return False
