"""What the tests of test_vault*.py share."""

import base64
import unittest
from pathlib import Path
from unittest import mock

import fakes
import places
from otr import conf, events, paths, secret, vault


class Device(unittest.TestCase):
    def setUp(self) -> None:
        self.dir = places.folder_of(self)
        self.has_tpm, self.answers, self.broken = True, True, False
        self.said: list[str] = []
        self.settings: dict[str, str] = {}
        plain = {name: self.dir / "plain" / name for name in secret.PLAIN}
        fakes.patch_all(
            self,
            (
                (secret, "PLAIN", plain),
                (secret, "SEALED", self.dir / "sealed"),
                (secret, "MEMORY", self.dir / "memory"),
                (vault, "SSHD", self.dir / "sshd.conf"),
                (secret, "SSH", self.dir / "plain"),
                (paths, "STATE", self.dir),
                (paths, "LOG", self.dir / "log"),
                (secret, "tpm", lambda: self.has_tpm),
                (secret, "creds", self.creds),
                (secret.time, "sleep", lambda _: None),
                (events, "event", self.said.append),
                (conf, "Layers", self.layers),
            ),
        )
        self.tries = 0

    def layers(self) -> mock.Mock:
        return mock.Mock(get=lambda key: self.settings.get(key, ""))

    def creds(self, what: str, *arguments: str, data: bytes = b"") -> bytes | None:
        source, target = arguments[-2:]
        if what == "encrypt":
            Path(target).write_bytes(b"SEALED" + base64.b64encode(data))
            return b""
        self.tries += 1
        if not self.answers:
            return None
        return b"wrong" if self.broken else base64.b64decode(Path(source).read_bytes()[6:])
