"""Real packets to the device from a neighbour: PROBE.py FROM PROTOCOL PORT [HOW_MANY] prints how many got in.

The neighbour is the other end of a veth pair, written and read frame by frame (no second network namespace, so
NET_ADMIN is enough): otrfw0 is the device's, otrfw1 the neighbour's (tests/firewall-tests.sh). A TCP packet that gets
in is answered (SYN-ACK or reset), a UDP one reaches a socket here. No waiting for what does not come: a ping sent
after the packets is answered after them.
"""

import socket
import struct
import sys
from pathlib import Path

DEVICE = {4: "10.77.0.1", 6: "fd77::1"}
ECHO = {4: (socket.IPPROTO_ICMP, 8, 0), 6: (socket.IPPROTO_ICMPV6, 128, 129)}  # protocol, request, reply


def mac(name: str) -> bytes:
    return bytes.fromhex(Path(f"/sys/class/net/{name}/address").read_text().strip().replace(":", ""))


def checksum(data: bytes) -> bytes:
    data += b"\0" * (len(data) % 2)
    total = sum(struct.unpack(f"!{len(data) // 2}H", data))
    while total >> 16:
        total = (total & 0xFFFF) + (total >> 16)
    return struct.pack("!H", ~total & 0xFFFF)


class Neighbour:
    def __init__(self, source: str) -> None:
        self.version = 6 if ":" in source else 4
        family = socket.AF_INET6 if self.version == 6 else socket.AF_INET
        self.source = socket.inet_pton(family, source)
        self.device = socket.inet_pton(family, DEVICE[self.version])
        self.wire = socket.socket(socket.AF_PACKET, socket.SOCK_RAW, socket.htons(3))
        self.wire.bind(("otrfw1", 0))
        self.wire.settimeout(5)

    def send(self, protocol: int, segment: bytes, sum_at: int) -> None:
        """SEGMENT with its checksum put at SUM_AT, in an IP packet, in a frame."""
        length = len(segment)
        if self.version == 6:
            pseudo = self.source + self.device + struct.pack("!I3xB", length, protocol)
        else:
            pseudo = self.source + self.device + struct.pack("!xBH", protocol, length)
        if protocol == socket.IPPROTO_ICMP:
            pseudo = b""
        segment = segment[:sum_at] + checksum(pseudo + segment) + segment[sum_at + 2 :]
        if self.version == 6:
            header = struct.pack("!IHBB", 6 << 28, length, protocol, 64) + self.source + self.device
            kind = 0x86DD
        else:
            header = struct.pack("!BBHHHBBH", 0x45, 0, 20 + length, 1, 0, 64, protocol, 0) + self.source + self.device
            header = header[:10] + checksum(header) + header[12:]
            kind = 0x0800
        self.wire.send(mac("otrfw0") + mac("otrfw1") + struct.pack("!H", kind) + header + segment)

    def answers(self) -> list[int]:
        """The TCP ports of ours the device answered, up to the answer to a ping sent now."""
        protocol, request, reply = ECHO[self.version]
        self.send(protocol, struct.pack("!BBHHH", request, 0, 0, 7, 1), 2)
        answered = []
        while True:
            frame = self.wire.recv(2048)
            if frame[:6] != mac("otrfw1"):
                continue
            start = 54 if self.version == 6 else 14 + (frame[14] & 15) * 4
            said = frame[20] if self.version == 6 else frame[23]
            if said == socket.IPPROTO_TCP:
                answered.append(struct.unpack("!H", frame[start + 2 : start + 4])[0])
            if said == protocol and frame[start] == reply:
                return answered

    def tcp(self, port: int, count: int) -> int:
        for n in range(count):
            syn = struct.pack("!HHIIBBHHH", 40000 + n, port, 1000, 0, 5 << 4, 2, 64240, 0, 0)
            self.send(socket.IPPROTO_TCP, syn, 16)
        return len(set(self.answers()))

    def udp(self, port: int, count: int) -> int:
        family = socket.AF_INET6 if self.version == 6 else socket.AF_INET
        with socket.socket(family, socket.SOCK_DGRAM) as listening:
            listening.bind((DEVICE[self.version], port))
            listening.setblocking(False)
            for n in range(count):
                self.send(socket.IPPROTO_UDP, struct.pack("!HHHH", 40000 + n, port, 9, 0) + b"x", 6)
            self.answers()
            got = 0
            try:
                while listening.recv(16):
                    got += 1
            except BlockingIOError:
                return got
        return got


def main(source: str, protocol: str, port: str, count: str = "1") -> None:
    neighbour = Neighbour(source)
    ask = neighbour.tcp if protocol == "tcp" else neighbour.udp
    print(ask(int(port), int(count)))


if __name__ == "__main__":
    main(*sys.argv[1:])
