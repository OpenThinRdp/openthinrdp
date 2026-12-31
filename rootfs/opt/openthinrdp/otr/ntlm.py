"""NTLMv2 with a user name and a password (MS-NLMP), for a proxy of a Windows network (otr/proxy_relay.py): the three
messages, nothing else. MD4 is written here: OpenSSL 3 no longer gives it to Python."""

import hashlib
import hmac
import struct

SIGNATURE = b"NTLMSSP\0"
UNICODE, VERSION = 0x00000001, 0x02000000
# unicode, OEM, the name of the target, NTLM, always sign, extended session security, 128 and 56 bits
FLAGS = 0xA0088207
TIMESTAMP = 7  # the id of the time of the server in its target information
EPOCH = 116444736000000000  # 1970 in the 100 ns since 1601 of Windows
_WORDS = 0xFFFFFFFF
# of each of the three rounds of MD4: the order of the words, the shifts, the constant
_ROUNDS = (
    (range(16), (3, 7, 11, 19), 0),
    ((0, 4, 8, 12, 1, 5, 9, 13, 2, 6, 10, 14, 3, 7, 11, 15), (3, 5, 9, 13), 0x5A827999),
    ((0, 8, 4, 12, 2, 10, 6, 14, 1, 9, 5, 13, 3, 11, 7, 15), (3, 9, 11, 15), 0x6ED9EBA1),
)


def _mix(turn: int, b: int, c: int, d: int) -> int:
    if turn == 0:
        return (b & c) | (~b & d)
    return (b & c) | (b & d) | (c & d) if turn == 1 else b ^ c ^ d


def _round(state: list[int], words: tuple[int, ...], turn: int) -> list[int]:
    order, shifts = _ROUNDS[turn][:2]
    a, b, c, d = state
    for step, at in enumerate(order):
        total = (a + _mix(turn, b, c, d) + words[at] + _ROUNDS[turn][2]) & _WORDS
        shift = shifts[step % 4]
        a, b, c, d = d, ((total << shift) | (total >> (32 - shift))) & _WORDS, b, c
    return [a, b, c, d]


def _block(state: list[int], words: tuple[int, ...]) -> list[int]:
    mixed = state
    for turn in range(len(_ROUNDS)):
        mixed = _round(mixed, words, turn)
    return [(was + now) & _WORDS for was, now in zip(state, mixed, strict=True)]


def md4(data: bytes) -> bytes:
    padded = data + b"\x80" + bytes((55 - len(data)) % 64) + struct.pack("<Q", len(data) * 8)
    state = [0x67452301, 0xEFCDAB89, 0x98BADCFE, 0x10325476]
    for at in range(0, len(padded), 64):
        state = _block(state, struct.unpack("<16I", padded[at : at + 64]))
    return struct.pack("<4I", *state)


def _wide(text: str) -> bytes:
    return text.encode("utf-16-le", "surrogateescape")


def _hmac(key: bytes, data: bytes) -> bytes:
    return hmac.new(key, data, hashlib.md5).digest()


def account(login: str) -> tuple[str, str]:
    r"""(domain, user) of "DOMAIN\user"; user@domain stays whole, with no domain."""
    domain, _, user = login.rpartition("\\")
    return domain, user


def negotiate() -> bytes:
    """The first message."""
    return SIGNATURE + struct.pack("<II", 1, FLAGS) + bytes(16)


def _field(message: bytes, at: int) -> bytes:
    length, _, offset = struct.unpack_from("<HHI", message, at)
    return message[offset : offset + length]


def _server_time(target: bytes) -> bytes | None:
    at = 0
    while at + 4 <= len(target):
        kind, length = struct.unpack_from("<HH", target, at)
        if kind == TIMESTAMP and length == 8:
            return target[at + 4 : at + 12]
        at += 4 + length
    return None


def responses(login: str, password: str, challenge: bytes, ours: bytes, now: float) -> tuple[bytes, bytes]:
    """The LM and the NT response to the second message CHALLENGE, with our 8 random bytes OURS. ValueError: it is no
    such message."""
    if challenge[:12] != SIGNATURE + struct.pack("<I", 2) or len(challenge) < 48:
        raise ValueError("not an NTLM challenge")
    domain, user = account(login)
    key = _hmac(md4(_wide(password)), _wide(user.upper() + domain))
    theirs, target = challenge[24:32], _field(challenge, 40)
    stamp = _server_time(target)
    when = stamp or struct.pack("<Q", int(now * 10_000_000) + EPOCH)
    blob = b"\x01\x01" + bytes(6) + when + ours + bytes(4) + target + bytes(4)
    # with the time of the server the LM response is left empty
    lm = bytes(24) if stamp else _hmac(key, theirs + ours) + ours
    return lm, _hmac(key, theirs + blob) + blob


def authenticate(login: str, password: str, challenge: bytes, ours: bytes, now: float) -> bytes:
    """The third message."""
    lm, nt = responses(login, password, challenge, ours, now)
    domain, user = account(login)
    fields = (lm, nt, _wide(domain), _wide(user), b"", b"")  # no workstation, no session key
    header, payload = b"", b""
    for value in fields:
        header += struct.pack("<HHI", len(value), len(value), 64 + len(payload))
        payload += value
    theirs = struct.unpack_from("<I", challenge, 20)[0]
    flags = (theirs & FLAGS & ~VERSION) | UNICODE
    return SIGNATURE + struct.pack("<I", 3) + header + struct.pack("<I", flags) + payload
