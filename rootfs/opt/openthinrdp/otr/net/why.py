"""Why a computer cannot be reached, and which computers with Remote Desktop are here (lib/netif.sh):
    why diag HOST PORT    one word, in a few seconds, from what this device sees itself:
        name         its name is not found
        off          nothing answers at that address on this network: switched off, asleep, or a wrong address
        rdp-off      something answers there, not on that port: Remote Desktop off, Windows Home, a firewall
        far          on another network (through a router) and its port does not answer
        rdp-answers  its port answers: the cause is further on (security, the account, the VM)
    why scan ADDRESS      the computers with port 3389 open in the /24 of ADDRESS, names when the DNS leads back to them
"""
import shutil
import socket
import sys
import time
from concurrent.futures import ThreadPoolExecutor

from . import run

RDP = 3389


def knock(address: str, port: int, seconds: float) -> str:
    try:
        socket.create_connection((address, port), seconds).close()
    except ConnectionRefusedError:
        return "refused"
    except (OSError, UnicodeError):         # a name no DNS takes
        return "silent"
    return "open"


def _neighbour(address: str) -> str:
    return (run("ip", "neigh", "show", address).stdout.split() or [""])[-1]


def diag(host: str, port: int) -> str:
    try:
        address = str(socket.getaddrinfo(host, port, socket.AF_INET, socket.SOCK_STREAM)[0][4][0])
    except OSError:
        return "name"
    match knock(address, port, 3):
        case "open":
            return "rdp-answers"
        case "refused":                  # at once, by a device that is there
            return "rdp-off"
    if " via " in run("ip", "route", "get", address).stdout:
        pings = shutil.which("ping") and run("ping", "-c1", "-W2", address).returncode == 0
        return "rdp-off" if pings else "far"
    # On this network the answer to ARP tells whether a device is there, whatever its firewall does. The knock above asked
    # for it: the answer within 8 s (an entry left from earlier is probed again first)
    end = time.monotonic() + 8
    for attempt in range(1, 17):
        state = _neighbour(address)
        if state in ("REACHABLE", "PERMANENT"):
            return "rdp-off"
        if (state in ("FAILED", "") and attempt >= 3) or time.monotonic() >= end:
            break
        knock(address, port, 1)
        time.sleep(0.5)
    return "off"


def _named(address: str) -> str:
    try:
        name = socket.gethostbyaddr(address)[0].split(".")[0]
        back = {str(found[4][0]) for found in socket.getaddrinfo(name, None, socket.AF_INET)}
    except OSError:
        return address
    return name if address in back else address


def scan(own: str) -> list[str]:
    near = own.rsplit(".", 1)[0]
    addresses = [a for a in (f"{near}.{n}" for n in range(1, 255)) if a != own]
    with ThreadPoolExecutor(64) as pool:
        answers = pool.map(lambda a: knock(a, RDP, 1), addresses)
        return list(pool.map(_named, [a for a, answer in zip(addresses, answers) if answer == "open"]))


def main(arguments: list[str]) -> None:
    match arguments:
        case ["diag", host, port]:
            print(diag(host, int(port)))
        case ["scan", own]:
            print("|".join(scan(own)))


if __name__ == "__main__":
    main(sys.argv[1:])
