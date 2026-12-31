"""settings.schema, the one description of the settings: the manager reads the same file."""

import re
from collections.abc import Mapping
from dataclasses import dataclass, field

from .. import files, paths


class Missing(Exception):
    """No settings.schema: nothing is saved, a check left out would let anything in."""


@dataclass(frozen=True)
class Setting:
    key: str
    kind: str
    args: tuple[str, ...] = ()
    optional: bool = False  # KIND?: an empty value is fine
    names: Mapping[str, str] = field(default_factory=dict)  # of a choice: value -> the key of the text of its name

    def words(self) -> dict[str, str]:
        """Every word a choice takes -> the value stored; "-" stands for the empty one."""
        found: dict[str, str] = {}
        for option in self.args:
            name, _, aliases = option.partition("=")
            stored = "" if name == "-" else name
            found.update(dict.fromkeys([stored, *filter(None, aliases.split(","))], stored))
        return found


@dataclass
class Schema:
    patterns: dict[str, re.Pattern[str]] = field(default_factory=dict)
    lists: dict[str, list[str]] = field(default_factory=dict)
    settings: dict[str, Setting] = field(default_factory=dict)
    pages: dict[str, list[str]] = field(default_factory=dict)  # the settings page of the kiosk: section -> its fields

    def matches(self, pattern: str, value: str) -> bool:
        return self.patterns[pattern].search(value) is not None


def _setting(name: str, rest: str, macros: Mapping[str, str], names: Mapping[str, dict[str, str]]) -> Setting:
    """A "KEY KIND ARG ..." line; REST may be a %kind, whose names of the values are then the key's."""
    kind, *args = macros.get(rest, rest).split()
    named = names.get(name) or names.get(rest, {})
    return Setting(name, kind.rstrip("?"), tuple(args), kind.endswith("?"), named)


def parse(text: str) -> Schema:
    schema, macros = Schema(), {}
    names: dict[str, dict[str, str]] = {}  # of a key, or of a %kind
    for line in files.lines(text):
        if line.startswith("#page "):  # a comment for the manager, which shows its own pages
            section, *fields = line.split()[1:]
            schema.pages.setdefault(section, []).extend(fields)
        if not line or line[0] in "#[":
            continue
        name, _, rest = line.partition(" ")
        rest = rest.strip()
        if name[0] == "@":
            schema.patterns[name[1:]] = re.compile(rest)
        elif name[0] == "&":
            schema.lists.setdefault(name[1:], []).extend(rest.split())
        elif name[0] == "%":
            macros[name[1:]] = rest
        elif name[0] == "=":
            names[name[1:]] = dict(pair.split("=", 1) for pair in rest.split())
        else:
            schema.settings[name] = _setting(name, rest, macros, names)
    return schema


def load() -> Schema:
    text = files.read(paths.SCHEMA)
    if text is None:
        raise Missing(f"{paths.SCHEMA.name} missing")
    return parse(text)
