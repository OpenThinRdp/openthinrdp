"""A port knocked at, and which computers with Remote Desktop are here (lib/netif.sh):
why scan ADDRESS      the computers with port 3389 open in the /24 of ADDRESS, names when the DNS leads back to them
"""

import socket
import sys
from concurrent.futures import ThreadPoolExecutor

RDP = 3389


def knock(address: str, port: int, seconds: float) -> str:
    try:
        socket.create_connection((address, port), seconds).close()
    except ConnectionRefusedError:
        return "refused"
    except (OSError, UnicodeError):  # a name no DNS takes
        return "silent"
    return "open"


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
        case ["scan", own]:
            print("|".join(scan(own)))


if __name__ == "__main__":
    main(sys.argv[1:])
