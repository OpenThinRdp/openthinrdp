"""Cameras plugged in and removed while the session is open, and the options of /dvc:rdpecam. Real V4L2 devices of
vivid (loaded on the host: n_devs=3, capture only). /dev of the container is its own, so rm and mknod of a video node
are what udev does on unplug and plug; the Disconnect control of vivid is the unplug of a camera in use."""

import fcntl
import os
import stat
import struct
import time

from h import Client, Server, T, check, done, pump, start_display, until

PORT = 3394
ID = "platform:vivid-00%d"
server: Server
minor: dict[int, int] = {}


def plug(n: int) -> None:
    os.mknod(f"/dev/video{n}", stat.S_IFCHR | 0o660, minor[n])


def unplug(n: int) -> None:
    if os.path.exists(f"/dev/video{n}"):
        os.unlink(f"/dev/video{n}")


def disconnect(n: int) -> int:
    fd = os.open(f"/dev/video{n}", os.O_RDWR)
    control = 0x80000000
    while True:
        query = bytearray(struct.pack("I", control) + bytes(64))
        fcntl.ioctl(fd, 0xC0445624, query)  # VIDIOC_QUERYCTRL
        (control,) = struct.unpack_from("I", query)
        if bytes(query[8:40]).split(b"\0")[0] == b"Disconnect":
            break
        control |= 0x80000000
    fcntl.ioctl(fd, 0xC008561C, struct.pack("Ii", control, 0))  # VIDIOC_S_CTRL
    return fd  # kept open: vivid connects itself again when its last user closes


def holds(client: Client, n: int) -> bool:
    return any(path == f"/dev/video{n}" or path == f"/dev/video{n} (deleted)" for path in client.opened())


def seen(text: str) -> int:
    return server.count("CAMTEST " + text)


def flows(n: int) -> bool:
    before = seen("sample " + ID % n)
    pump(2)
    return seen("sample " + ID % n) > before


def session(dvc: str = "/dvc:rdpecam", home: str = "", **how: object) -> Client:
    server.restart()
    env = {"WLOG_LEVEL": "INFO", **({"HOME": home} if home else {})}
    client = Client(f"127.0.0.1:{PORT}", dvc, env=env, **how)
    assert client.wait("window"), (client.text()[-1500:], server.process.poll(), server.text()[-6000:])
    return client


def close(client: Client, name: str) -> None:
    code, took = client.close()
    check(name, code is not None and 0 <= code and code not in (134, 139) and took < 5, (code, took))


def come_and_go(client: Client) -> None:
    print("== an identical one plugged in")
    plug(1)
    check("it is announced", until(lambda: seen("added " + ID % 1), 5), client.text()[-800:])
    check("the one in use goes on", flows(0) and not seen("removed"), seen("removed"))
    check("the new one streams too", until(lambda: seen("sample " + ID % 1) > 3, 20), server.text()[-1500:])
    print("== it is removed")
    unplug(1)
    check("its removal is announced", until(lambda: seen("removed " + ID % 1), 5), client.text()[-800:])
    check("the other goes on", flows(0) and not seen("removed " + ID % 0), seen("removed " + ID % 0))
    gone = until(lambda: seen("closed " + ID % 1), 8) and until(lambda: not holds(client, 1), 5)
    check("its channel closes and the client lets go of it", gone, client.opened())
    print("== plugged in again")
    added, samples = seen("added " + ID % 1), seen("sample " + ID % 1)
    plug(1)
    check("announced again", until(lambda: seen("added " + ID % 1) > added, 5), seen("added " + ID % 1))
    check("and streams again", until(lambda: seen("sample " + ID % 1) > samples + 3, 20), server.text()[-1500:])


def pulled_while_in_use(client: Client) -> None:
    print("== the camera in use is pulled")
    check("it streams before", flows(0))
    errors = seen("sample_error " + ID % 0)
    keep = disconnect(0)
    check("capture ends by itself", until(lambda: "was removed, capture ends" in client.text(), 6))
    check("the device is released", until(lambda: not holds(client, 0), 5), client.opened())
    check("requests are answered with an error", until(lambda: seen("sample_error " + ID % 0) > errors, 6))
    unplug(0)
    check("its removal is announced", until(lambda: seen("removed " + ID % 0), 5))
    pump(3)
    check("no request stays unanswered", not seen("unanswered " + ID % 0), server.text()[-1500:])
    check("the other camera goes on", flows(1))
    check("the session is still there", client.alive())
    os.close(keep)


def open_fails() -> None:
    """A camera that cannot be opened now, but is in /dev, is still there."""
    print("== a camera that cannot be opened for a while")
    video = os.stat("/dev/video2").st_gid
    home = f"{T}/nobody"
    os.mkdir(home)
    # a folder of the test, in its container, written by its other account
    # nosemgrep: python.lang.security.audit.insecure-file-permissions.insecure-file-permissions
    os.chmod(home, 0o777)
    client = session(home=home, user=65534, group=65534, extra_groups=[video])
    check("the camera is announced", until(lambda: seen("added " + ID % 2), 8), client.text()[-800:])
    os.chmod("/dev/video2", 0)
    pump(2)
    check("it is not said to be removed", not seen("removed " + ID % 2), client.text()[-800:])
    # the mode udev gives a camera: its owner and group only
    # nosemgrep: python.lang.security.audit.insecure-file-permissions.insecure-file-permissions
    os.chmod("/dev/video2", 0o660)
    pump(2)
    check("nor announced again", seen("added " + ID % 2) == 1, seen("added " + ID % 2))
    unplug(2)
    check("unplugged it is removed", until(lambda: seen("removed " + ID % 2), 5), client.text()[-800:])
    plug(2)
    close(client, "closed cleanly")


def options() -> None:
    print("== values the options do not take")
    for option, wrong in (("h264", "no"), ("hwaccel", "yes"), ("maxres", "640x480abc"), ("maxres", "-1x-1")):
        client = session(f"/dvc:rdpecam,{option}:{wrong}")
        warned = f'invalid value "{wrong}" for {option}'
        check(
            f"{option}:{wrong} is warned about",
            until(lambda c=client, w=warned: w in c.text(), 8),
            client.text()[-600:],
        )
        client.stop()
    client = session("/dvc:rdpecam,h264:off,hwaccel:1,maxres:640x480")
    # the plugin reads its options before it announces
    until(lambda: seen("added " + ID % 0), 8)
    check("the right values are taken silently", "invalid value" not in client.text(), client.text()[-600:])
    client.stop()


def selected_only() -> None:
    print("== a camera excluded by the options stays excluded")
    client = session("/dvc:rdpecam,device:" + ID % 1)
    pump(3)
    unplug(1)
    pump(1)
    plug(2)
    pump(1)
    plug(1)
    announced = until(lambda: seen("added " + ID % 1), 5) and not seen("added " + ID % 2)
    check("only the selected one is announced", announced, server.text()[-800:])
    close(client, "closed")


def closing_while_they_move() -> None:
    print("== closing while cameras come and go")
    for i in range(10):
        client = session()
        pump(0.4 + i * 0.07)
        for _ in range(3):
            unplug(1)
            unplug(2)
            time.sleep(0.01 * (i % 4))
            plug(1)
            plug(2)
        unplug(2)
        close(client, f"session {i} closed in the middle of it")
        plug(2)


def one_at_the_start() -> None:
    print("== one camera at the start")
    unplug(1)
    unplug(2)
    client = session()
    check("the camera of the start is announced", until(lambda: seen("added " + ID % 0)), client.text()[-1500:])
    check("... and streams", until(lambda: seen("sample " + ID % 0) > 3, 30), server.text()[-1500:])
    come_and_go(client)
    pulled_while_in_use(client)
    close(client, "closing with a stream open is quick and clean")


def main() -> None:
    global server
    minor.update({n: os.stat(f"/dev/video{n}").st_rdev for n in range(3)})
    display = start_display()
    # a folder of the test, read by its other account
    # nosemgrep: python.lang.security.audit.insecure-file-permissions.insecure-file-permissions
    os.chmod(T, 0o755)
    for part, streaming in (
        (open_fails, "1"),
        (options, "1"),
        (one_at_the_start, "2"),
        (selected_only, "1"),
        (closing_while_they_move, "2"),
    ):
        server = Server(PORT, "--udp", CAMTEST=streaming)
        part()
        server.stop()
        if part is one_at_the_start:
            plug(0)
    display.kill()
    done()


if __name__ == "__main__":
    main()
