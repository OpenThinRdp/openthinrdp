"""A port knocked at, and which computers with Remote Desktop are here."""

import asyncio
import socket
from concurrent.futures import ThreadPoolExecutor

from ..settings import values


def knock(address: str, port: int, seconds: float) -> str:
    """open, refused (a device is there) or silent."""
    try:
        socket.create_connection((address, port), seconds).close()
    except ConnectionRefusedError:
        return "refused"
    except (OSError, UnicodeError):  # a name no DNS takes
        return "silent"
    return "open"


async def state(host: str, port: int, seconds: float) -> str:
    """knock, for who has other things to do meanwhile; the DNS is within the SECONDS too."""
    try:
        return await asyncio.wait_for(asyncio.to_thread(knock, host, port, seconds), seconds)
    except TimeoutError:
        return "silent"


def _named(address: str) -> str:
    try:
        name = socket.gethostbyaddr(address)[0].split(".")[0]
        back = {str(found[4][0]) for found in socket.getaddrinfo(name, None, socket.AF_INET)}
    except OSError:
        return address
    return name if address in back else address


def scan(own: str) -> list[str]:
    """Those with its port open in the /24 of OWN, the address of this device; by name when the DNS leads back to it."""
    near = own.rsplit(".", 1)[0]
    addresses = [a for a in (f"{near}.{n}" for n in range(1, 255)) if a != own]
    with ThreadPoolExecutor(64) as pool:
        answers = pool.map(lambda a: knock(a, values.RDP_PORT, 1), addresses)
        return list(pool.map(_named, [a for a, answer in zip(addresses, answers) if answer == "open"]))
