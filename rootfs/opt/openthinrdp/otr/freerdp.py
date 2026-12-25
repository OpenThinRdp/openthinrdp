"""FreeRDP for one connection: its arguments, its process, what it says. Ours is 3.34 with the events; an older one
(Debian's own, or one pinned) still connects: the program is never asked, only the version of its package."""

import asyncio
import os
import re
import signal
from collections.abc import AsyncIterator, Callable, Mapping, Sequence
from contextlib import AbstractContextManager, nullcontext, suppress
from dataclasses import dataclass, field, replace
from pathlib import Path

from . import conf, device, events, files, paths, shell, texts
from .redirect import Devices
from .session.progress import End, Progress
from .signin import people, tpm

# NTLM or Kerberos alone: from FreeRDP 3.17 on "ntlm,!kerberos" does not leave Kerberos out, "none,ntlm" does
ONLY = {"ntlm": "none,ntlm", "kerberos": "none,kerberos"}
GONE = 60  # seconds for a FreeRDP that has finished its session to leave: a deadlock on the way out
NOT_GIVEN = 134  # a value FreeRDP cannot be given ends as a password refused: only a password could have one


@dataclass(frozen=True)
class Who:
    """The person signing in."""

    user: str
    secret: str  # the password, or the PIN of the key
    host: str = ""  # the computer chosen on the sign-in screen, when there are several
    kind: str = ""  # signed in with a PIN or a badge: "cert" (the key in the TPM) or "password" (kept here)
    person: str = ""  # their id in the manager

    def computer(self, settings: conf.Layers) -> str:
        """The one to connect to: chosen, or of the settings."""
        return self.host or settings.get("BROKER")


@dataclass(frozen=True)
class Desk:
    """The device around the session, as the kiosk set it up."""

    texts: texts.Texts
    run: Path  # the kiosk's own folder
    scale: int = 100  # of the screens, percent
    monitors: int = 1
    apart: bool = True  # each monitor shows its own picture (else X started them as a clone)
    h264: bool = False  # the video engine of the processor encodes H.264 (video_engine)
    tcp_only: bool = False  # UDP broke down since the device started
    badges: asyncio.Queue[str] = field(default_factory=asyncio.Queue)  # badges read while it runs
    window: Callable[[], AbstractContextManager[None]] = nullcontext  # what the kiosk does beside the open session


async def video_engine() -> bool:
    """For Desk.h264: asked once, it takes a fraction of a second."""
    return any(
        "H264" in line and "EncSlice" in line
        for line in (await shell.answer("vainfo", "--display", "drm")).splitlines()
    )


def _sign_in(settings: conf.Layers, who: Who, run: Path) -> list[str]:
    auth = "kerberos" if who.kind == "cert" else settings.get("RDP_AUTH")
    only = [f"/auth-pkg-list:{ONLY[auth]}"] if auth in ONLY else []
    if who.kind != "cert":
        return only
    # the certificate and the key in the TPM as an emulated smart card, its PIN checked by the TPM at every use;
    # Kerberos only
    card = people.PEOPLE / who.person
    return [
        f"/smartcard-logon:cert:{card}/cert.pem,key:{card}/key.tss",
        "/sec:nla",
        f"/kerberos:pkinit-anchors:FILE:{run}/{paths.SIGNIN_CA}",
        *only,
    ]


def card_environment(run: Path) -> dict[str, str]:
    """For a sign-in with a certificate, and no other program: the Kerberos of the image (kerberos.card_kerberos wrote
    its file), OpenSSL with the provider of the TPM."""
    env = {
        "KRB5_CONFIG": str(run / paths.SIGNIN_KRB5),
        **tpm.OPENSSL,
    }
    library = Path("/usr/lib/openthinrdp/krb5/lib")
    if library.is_dir():
        env["LD_LIBRARY_PATH"] = str(library)
    return env


def _target(settings: conf.Layers, who: Who, server: str, run: Path) -> list[str]:
    options = [f"/v:{server}", f"/u:{who.user}", f"/p:{who.secret}"]
    if domain := settings.get("DOMAIN"):
        options.append(f"/d:{domain}")
    if balance := settings.get("LOAD_BALANCE_INFO"):
        options.append(f"/load-balance-info:{balance}")
    options += _sign_in(settings, who, run)
    options.append("/cert:" + {"ignore": "ignore", "verify": "deny"}.get(settings.get("RDP_CERT"), "tofu"))
    if gfx := settings.get("RDP_GFX"):
        options.append(f"/gfx:{gfx}")
    return options


def _knows_udp_option() -> bool:
    """/multitransport:udp is of FreeRDP 3.34: an older one prints its help and ends, no session at all."""
    version = re.match(r"(\d+)\.(\d+)", device.freerdp())
    return bool(version) and (int(version[1]), int(version[2])) >= (3, 34)


def _network(settings: conf.Layers, *, tcp_only: bool) -> list[str]:
    # /timeout (TcpAckTimeout, 9 s by default) bounds how long the connection may take to become active (a broker
    # preparing a machine took 15 s) and how long the TCP connection beside the UDP tunnel may go unacknowledged (lines
    # losing 60% of the packets). No more than 20 s: a broker that accepts and hangs costs this much at every attempt.
    # No /auto-reconnect: when it fails FreeRDP exits with the code of an administrator's disconnect; the session is
    # opened again here.
    options = ["/timeout:20000"]
    gateway, always = settings.get("RDP_GATEWAY"), settings.get("RDP_GATEWAY_USE") != "detect"
    if gateway:
        options.append(f"/gateway:g:{gateway},type:auto,usage-method:{'direct' if always else 'detect'}")
    if gateway and always:
        # no UDP through a gateway; /network:auto stays: the server adapts to the line, which matters most from outside
        return [*options, "/network:auto", "-multitransport"]
    # UDP only asks for it even after a breakdown
    transport = settings.get("TRANSPORT")
    if transport == "tcp" or (tcp_only and transport != "udp"):
        return [*options, "/network:lan", "-multitransport"]
    return [*options, "/network:auto", *(["/multitransport:udp"] if _knows_udp_option() else [])]


def _display(settings: conf.Layers, desk: Desk) -> list[str]:
    options = []
    if layout := settings.get("RDP_KEYBOARD"):
        options.append(f"/kbd:layout:{layout}")
    # two ways to close the session from the device, both off by default: FreeRDP's bar and a key of the site
    # (rdp-action.sh)
    if settings.get("SESSION_BAR") == "on":
        options.append("/floatbar:sticky:off,default:visible,show:fullscreen")
    if settings.get("SESSION_CLOSE_KEY"):
        options.append(f"/action-script:{paths.HOME}/rdp-action.sh")
    # not on a clone: Windows would get one desktop per monitor, drawn on top of each other
    if settings.get("MULTIMON") != "off" and desk.monitors > 1 and desk.apart:
        options.append("/multimon")
    if desk.scale != 100 and "/scale" not in settings.get("RDP_EXTRA"):
        coarse = 180 if desk.scale >= 180 else 140 if desk.scale >= 140 else 100
        options += [f"/scale-desktop:{desk.scale}", f"/scale-device:{coarse}"]
    return options


def _camera(settings: conf.Layers, *, h264: bool) -> str:
    # auto = 1080p when the video engine encodes: an app picks the largest offered, more than a small processor manages
    # in time
    most, engine = settings.get("CAMERA_MAX"), settings.get("CAMERA_HWACCEL")
    big = most == "1080p" or (most != "720p" and engine == "on" and h264)
    size = "0" if most == "max" else "1920x1080" if big else "1280x720"
    return f"/dvc:rdpecam,h264:{settings.get('CAMERA_H264')},hwaccel:{engine},maxres:{size}"


def arguments(settings: conf.Layers, who: Who, server: str, desk: Desk, devices: Devices) -> list[str]:
    """One argument each; a later one wins, so RDP_EXTRA is last."""
    serial = [f"/serial:COM{number},{port}" for number, port in enumerate(devices.serial, 1)]
    attached = [option for option in (devices.usb, "+multitouch" if devices.touch else "") if option]
    # with USB_MODE=list only the sticks of USB_LOCAL are drives: none without it
    drives = [] if settings.get("USB_MODE") == "list" and not settings.get("USB_LOCAL") else ["/drive:hotplug,*"]
    return [
        *_target(settings, who, server, desk.run),
        *_network(settings, tcp_only=desk.tcp_only),
        *_display(settings, desk),
        *serial,
        *attached,
        # the default of ALSA is PipeWire: a headset plugged in later is followed without a new connection
        "/microphone:sys:alsa",
        _camera(settings, h264=desk.h264),
        # -toggle-fullscreen: out of full screen the window has a title bar that closes or hides the session
        "/gdi:hw",
        "/bpp:32",
        "/dynamic-resolution",
        "/f",
        "-toggle-fullscreen",
        "/smartcard",
        *drives,
        "/sound:sys:alsa",
        "/clipboard",
        *settings.get("RDP_EXTRA").split(),
    ]


def _listed(args: Sequence[str]) -> int:
    """The arguments in memory, one a line: not on the command line, which every account reads, nor on a disk."""
    listed = os.memfd_create("otr")
    os.write(listed, files.to_bytes("".join(f"{a}\n" for a in args)))
    os.lseek(listed, 0, os.SEEK_SET)
    return listed


class Client:
    """One run of xfreerdp3, in a session of its own (it can never ask on a console), killed with the kiosk."""

    def __init__(self, log: Path) -> None:
        self.log = log
        self.progress = Progress(asyncio.get_running_loop().time())
        self.process: asyncio.subprocess.Process | None = None
        self._said = asyncio.StreamReader()
        self._code = -1  # when it never started

    async def start(self, args: Sequence[str], env: Mapping[str, str]) -> None:
        # one argument a line, an empty line ends them: neither can be given (FreeRDP's args_from_fp)
        if any(not a or "\n" in a or "\r" in a for a in args):
            events.event(
                "connection: a value with a line break cannot be given to FreeRDP (the password?): not connected"
            )
            self._code = NOT_GIVEN
            return
        self._new_log()
        listed, (read, write) = _listed(args), os.pipe()
        try:
            with self.log.open("ab") as log:
                self.process = await asyncio.create_subprocess_exec(
                    "setpriv",
                    "--pdeathsig",
                    "KILL",
                    "--",
                    "xfreerdp3",
                    f"/args-from:fd:{listed}",
                    pass_fds=(listed, write),
                    stdin=asyncio.subprocess.DEVNULL,
                    stdout=log,
                    stderr=log,
                    env={**os.environ, **env, **self._outputs(write)},
                    start_new_session=True,
                )
            await asyncio.get_running_loop().connect_read_pipe(
                lambda: asyncio.StreamReaderProtocol(self._said), os.fdopen(os.dup(read), "rb", 0)
            )
        finally:
            for fd in (listed, write, read):
                os.close(fd)

    def _new_log(self) -> None:
        """The log of the attempt before stays: after a drop the next one starts at once."""
        with suppress(OSError):
            if self.log.stat().st_size:
                self.log.replace(f"{self.log}.prev")
        self.log.write_bytes(b"")

    def _outputs(self, events_to: int) -> dict[str, str]:
        """Where it writes. Its log through the file appender, line by line: the console one writes in blocks, lost when
        it is killed."""
        return {
            "FREERDP_EVENT_FD": str(events_to),
            "WLOG_APPENDER": "FILE",
            "WLOG_FILEAPPENDER_OUTPUT_FILE_PATH": str(self.log.parent),
            "WLOG_FILEAPPENDER_OUTPUT_FILE_NAME": self.log.name,
        }

    async def events(self) -> AsyncIterator[Progress]:
        """The session after each line FreeRDP says, until it ends."""
        while self.process and (line := await self._said.readline()):
            self.progress.line(line.decode(errors="replace"), asyncio.get_running_loop().time())
            yield self.progress

    async def stop(self, how: signal.Signals = signal.SIGKILL) -> None:
        if self.process and self.process.returncode is None:
            with suppress(ProcessLookupError):
                os.killpg(self.process.pid, how)
            try:
                await asyncio.wait_for(self.process.wait(), 5)
            except TimeoutError:
                self.process.kill()

    async def wait(self) -> End:
        if not self.process:
            return End(self._code)
        try:
            code = await asyncio.wait_for(self.process.wait(), GONE)
        except TimeoutError:
            self.process.kill()
            code = await self.process.wait()
        with suppress(TimeoutError):  # the last lines; a program it left behind may hold the pipe
            async with asyncio.timeout(1):
                async for _ in self.events():
                    pass
        said = self.progress.end
        if said and code < 0:  # killed on its way out: what it had said stands
            return said
        return replace(said or End(0), code=code if code >= 0 else 128 - code)

    def udp_broke(self) -> bool:
        """It ended because its UDP tunnel went silent (FreeRDP's own limit, 16.5 s): only its log tells."""
        try:
            return b"the UDP tunnel broke down" in self.log.read_bytes()
        except OSError:
            return False
