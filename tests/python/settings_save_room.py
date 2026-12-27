"""What the tests of test_settings_save*.py share."""

from unittest import mock

from otr import conf, files, paths, texts
from otr.settings import save
from room import Room
from settings_room import SettingsDevice

HASH = f"pbkdf2-sha256:600000:{'a' * 32}:{'b' * 64}"


class Saving(Room):
    """A device with its own settings file, the organization's and the project's."""

    def setUp(self) -> None:
        super().setUp()
        self.failed: list[str] = []
        (self.dir / "central-common.conf").unlink()
        words = mock.patch.object(texts.Texts, "say", lambda _, key, *values: " ".join((key, *values)))
        words.start()
        self.addCleanup(words.stop)
        self.say = texts.Texts("en")

    def saved(self, given: dict[str, str], **facts: object) -> tuple[bool, list[str]]:
        return save.save(given, SettingsDevice(**facts))

    def own(self) -> dict[str, str]:
        return conf.parse(files.read(paths.CONF))
