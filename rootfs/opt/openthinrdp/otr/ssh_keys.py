"""The public keys of an authorized_keys file somebody else wrote: only the lines that are one."""

import re

KEY = re.compile(
    r"(ssh-ed25519|ssh-rsa|ecdsa-sha2-nistp(256|384|521)|sk-ssh-ed25519@openssh\.com"
    r"|sk-ecdsa-sha2-nistp256@openssh\.com) [A-Za-z0-9+/=]+( .*)?"
)


def well_formed(data: bytes) -> list[str]:
    """Also of a file saved as UTF-16 (Windows PowerShell 5.1 Out-File)."""
    wide = data[:2] in (b"\xff\xfe", b"\xfe\xff")
    try:
        text = data.decode("utf-16") if wide else data.decode("utf-8-sig", "replace")
    except UnicodeDecodeError:
        return []
    return [line for line in text.replace("\r", "").split("\n") if KEY.fullmatch(line)]
