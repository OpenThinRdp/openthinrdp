"""/usb: the wait (delay:), what stays here (not:, network adapters), devices that come and go. USB gadgets of
dummy_hcd stand for the devices; test-server.patch tells what the client announces. No gadget makes a
network interface: register_netdevice on dummy_hcd has hung the kernel."""

import glob
import os
import struct
import time
from pathlib import Path

from h import Client, Server, T, check, done, pump, run, start_display, until

PORT = 3392
GADGETS = "/sys/kernel/config/usb_gadget"
SERIAL, STORAGE = "acm.0", "mass_storage.0"  # a serial port; a memory stick
NETWORK = "ffs"  # the class of CDC Ethernet with a vendor protocol, which no driver of the kernel takes
EMPTY = "ffs-empty"  # a configuration with no interface at all
made: dict[str, str] = {}  # pid -> the function of its gadget
held_open: dict[str, int] = {}  # pid -> ep0 of its FunctionFS
server: Server


def write(path: str, text: str) -> None:
    with open(path, "w") as out:
        out.write(text)


def _identity(directory: str) -> tuple[str, str] | None:
    """Vendor and product of a directory of /sys; None for what has none."""
    try:
        with open(f"{directory}/idVendor") as vendor, open(f"{directory}/idProduct") as product:
            return vendor.read().strip(), product.read().strip()
    except OSError:
        return None


def devices(pid: str) -> list[str]:
    """The directories in /sys of the gadget with this product id."""
    wanted = ("1d6b", pid)
    return [directory for directory in glob.glob("/sys/bus/usb/devices/*") if _identity(directory) == wanted]


def node(pid: str) -> str:
    for directory in devices(pid):
        with open(f"{directory}/busnum") as bus, open(f"{directory}/devnum") as number:
            return f"/dev/bus/usb/{int(bus.read()):03}/{int(number.read()):03}"
    return ""


def drivers(pid: str) -> set[str]:
    interfaces = [i for directory in devices(pid) for i in glob.glob(f"{directory}/*:*/driver")]
    return {os.path.basename(os.path.realpath(driver)) for driver in interfaces}


def describe(name: str, function: str) -> None:
    """A FunctionFS: one interface of class 02/06 and no endpoint, or (EMPTY) no interface."""
    directory = f"{T}/{name}"
    os.mkdir(directory)
    run("mount", "-t", "functionfs", name, directory)
    held_open[name] = os.open(f"{directory}/ep0", os.O_RDWR)
    interface = struct.pack("<9B", 9, 4, 0, 0, 0, 0x02, 0x06, 0xFF, 0)
    if function == EMPTY:  # a descriptor is needed: an association of no interfaces
        interface = struct.pack("<8B", 8, 11, 0, 0, 0x02, 0x06, 0xFF, 0)
    head = struct.pack("<5I", 3, 20 + 2 * len(interface), 3, 1, 1)  # full and high speed
    os.write(held_open[name], head + 2 * interface)
    os.write(held_open[name], struct.pack("<4I", 2, 16, 0, 0))  # no strings


def plug(pid: str, function: str = SERIAL) -> str:
    gadget = f"{GADGETS}/otrtest{pid}"
    # one unplugged just before is still listed for a moment: not to be taken for the new one
    for _ in range(150):
        if not devices(pid):
            break
        time.sleep(0.1)
    os.mkdir(gadget)
    kind = function
    function = f"ffs.{pid}" if kind in (NETWORK, EMPTY) else function
    made[pid] = function
    write(f"{gadget}/idVendor", "0x1d6b")
    write(f"{gadget}/idProduct", f"0x{pid}")
    os.mkdir(f"{gadget}/functions/{function}")
    if function == STORAGE:
        with open(f"{T}/stick{pid}", "wb") as image:
            image.truncate(1 << 20)
        write(f"{gadget}/functions/{function}/lun.0/file", f"{T}/stick{pid}")
    elif function.startswith("ffs."):
        describe(pid, kind)
    os.mkdir(f"{gadget}/configs/c.1")
    os.symlink(f"{gadget}/functions/{function}", f"{gadget}/configs/c.1/{function}")
    taken = {Path(used).read_text().strip() for used in glob.glob(f"{GADGETS}/*/UDC")}
    free = [udc for udc in sorted(os.listdir("/sys/class/udc")) if udc not in taken]
    write(f"{gadget}/UDC", free[0])
    # no driver takes the FunctionFS: it is there once it has its node
    there = node if function.startswith("ffs.") else drivers
    for _ in range(150):
        if there(pid):
            break
        time.sleep(0.1)
    assert there(pid), f"the gadget {pid} did not appear"
    return node(pid)


def unplug(pid: str) -> None:
    gadget, function = f"{GADGETS}/otrtest{pid}", made.pop(pid)
    write(f"{gadget}/UDC", "\n")
    os.unlink(f"{gadget}/configs/c.1/{function}")
    if pid in held_open:
        os.close(held_open.pop(pid))
        run("umount", f"{T}/{pid}")
        os.rmdir(f"{T}/{pid}")
    for directory in (f"{gadget}/configs/c.1", f"{gadget}/functions/{function}", gadget):
        os.rmdir(directory)


def session(usb: str) -> Client:
    server.restart()
    client = Client(f"127.0.0.1:{PORT}", usb)
    assert client.wait("window"), client.text()[-1500:]
    return client


def announced() -> int:
    return server.count("URBTEST add_virtual_channel")


def close(client: Client, *pids: str) -> None:
    client.close()
    for pid in pids:
        unplug(pid)


def taken(client: Client, *nodes: str) -> bool:
    return set(nodes) <= client.opened()


def held(client: Client) -> set[str]:
    """The USB devices the client holds."""
    return {path for path in client.opened() if path.startswith("/dev/bus/usb/")}


def delay() -> None:
    print("== the wait")
    listed = plug("a001")
    client = session("/usb:auto,id:1d6b:a001,delay:8")
    start = time.time()
    pump(2)
    later, gone = plug("a002"), plug("a003")
    pump(2)
    unplug("a003")
    pump(start + 6 - time.time())
    check("before the delay is over nothing is taken", not held(client) and not announced(), held(client))
    pump(start + 12 - time.time())
    check("after it, the listed one and the one plugged in meanwhile are taken", taken(client, listed, later))
    check("the one removed meanwhile is not", gone not in held(client), held(client))
    check("two devices announced, once each", announced() == 2, announced())
    before = announced()
    newest = plug("a004")
    pump(1)
    check("one plugged in afterwards is given 2 s", newest not in held(client), held(client))
    check("... and then taken", until(lambda: taken(client, newest) and announced() > before, 4), held(client))
    unplug("a004")
    check("one removed when already taken is let go", until(lambda: newest not in held(client), 5), held(client))
    close(client, "a001", "a002")


def delay_and_close() -> None:
    print("== the session closed during the wait")
    plug("a001")
    client = session("/usb:auto,id:1d6b:a001,delay:8")
    pump(2)
    plug("a002")
    seen, before = held(client), announced()
    code, took = client.close()
    check("it leaves at once", code is not None and took < 4, (code, took))
    check("nothing was taken or announced", not seen and announced() == before, (seen, announced() - before))
    check("the kernel driver is still on the device", "cdc_acm" in drivers("a001"), drivers("a001"))
    unplug("a001")
    unplug("a002")


def list_mode() -> None:
    print("== without delay, the list alone, a wrong value")
    listed = plug("a001")
    client = session("/usb:auto,id:1d6b:a001")
    check("without delay a listed device is taken at once", until(lambda: taken(client, listed), 1.5))
    close(client)
    client = session("/usb:id:1d6b:a001,delay:3")
    pump(1.5)
    check("list mode: not before", not held(client), held(client))
    check("list mode: after", until(lambda: taken(client, listed), 5), held(client))
    close(client, "a001")
    for wrong in ("/usb:auto,delay:soon", "/usb:auto,not:1d6b", "/usb:auto,not:1d6b:a001#x"):
        server.restart()
        client = Client(f"127.0.0.1:{PORT}", wrong)
        check(f"{wrong} is refused", until(lambda c=client: "Invalid " in c.text(), 8), client.text()[-600:])
        client.stop()


def never_leaves(client: Client, name: str, pid: str, driver: str = "") -> None:
    pump(4)
    check(f"{name} is not taken", client.alive() and node(pid) not in held(client), (client.code(0), held(client)))
    if driver:
        check(f"{name} keeps its driver {driver}", driver in drivers(pid), drivers(pid))


def kept() -> None:
    print("== not: and network adapters")
    plug("b001")
    plug("b002", NETWORK)
    client = session("/usb:auto,id:1d6b:b001#1d6b:b002,not:1d6b:b001#1d6b:b009")
    pump(3)
    check("listed with id: and not: it stays", node("b001") not in held(client), held(client))
    never_leaves(client, "a listed CDC Ethernet device", "b002")
    check("nothing is announced", not announced(), announced())
    unplug("b001")
    unplug("b002")
    plug("b009")
    plug("b002", NETWORK)
    never_leaves(client, "one of not: plugged in later", "b009", "cdc_acm")
    never_leaves(client, "a CDC Ethernet device plugged in later", "b002")
    unplug("b009")
    plug("b009")
    never_leaves(client, "one of not: plugged in again", "b009", "cdc_acm")
    check("still nothing announced", not announced(), announced())
    close(client, "b002", "b009")


def around_the_end() -> None:
    print("== many times, closing around the end of the wait")
    plug("a001")
    crashed = []
    for i in range(12):
        client = session("/usb:auto,id:1d6b:a001,delay:1")
        pump(0.85 + i * 0.03)
        code, _ = client.close()
        if code is None or code < 0 or code in (134, 139):
            crashed.append((i, code, client.text()[-3000:]))
    check("12 sessions closed around the end of the wait", not crashed, crashed[:1])
    unplug("a001")


def unplugged_while_closing() -> None:
    """The thread of the libusb events hears of the removal while the closing one gives the devices back."""
    print("== memory sticks unplugged while the session closes")
    pids = ("c001", "c002", "c003")
    stuck: list[tuple[int, object, str]] = []
    for i in range(30):
        for pid in pids:
            plug(pid, STORAGE)
        client = session("/usb:auto,id:1d6b:c001#1d6b:c002#1d6b:c003")
        if not until(lambda c=client: taken(c, *(node(pid) for pid in pids)) and announced() == 3):
            stuck.append((i, "not taken", client.text()[-1500:]))
        client.process.terminate()
        time.sleep(i % 10 * 0.03)
        for pid in pids:
            unplug(pid)
        code = client.code(15)
        if code is None or code < 0 or code in (134, 139):
            stuck.append((i, code, client.text()[-3000:]))
        client.stop()
        if stuck:
            break
    check("30 sessions closed while the sticks leave", not stuck, stuck[:1])


def no_interfaces() -> None:
    """A hostile device: the first interface of its configuration is not there to be read."""
    print("== a device with no interface")
    plug("d001", EMPTY)
    client = session("/usb:id:1d6b:d001")
    pump(3)
    check("a device with no interface is refused", client.alive() and node("d001") not in held(client), held(client))
    check("nothing of it is announced", not announced(), announced())
    close(client, "d001")


PARTS = (delay, delay_and_close, list_mode, kept, around_the_end, unplugged_while_closing, no_interfaces)


def main() -> None:
    global server
    display = start_display()
    try:
        for part in PARTS:
            server = Server(PORT, "--udp", URBTEST="1")
            part()
            server.stop()
    finally:
        for pid in list(made):
            unplug(pid)
        server.stop()
        display.kill()
    done()


if __name__ == "__main__":
    main()
