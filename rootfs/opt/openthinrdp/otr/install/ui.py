"""The questions of the installer, on the text console: numbered answers, nothing to type that depends on the
keyboard."""

import getpass

from .. import files
from ..texts import Texts


def typed(prompt: str) -> str:
    """input() alone writes its prompt on stderr when both ends are a terminal: in the service that is the journal."""
    print(prompt, end="", flush=True)
    return input().strip()


class Console:
    def __init__(self, texts: Texts) -> None:
        self.texts = texts

    def say(self, key: str, *values: str) -> None:
        print(self.texts.show(key, *values), flush=True)

    def choose(self, heading: str, options: list[str], cancel: bool = True) -> int:
        """The number of the option chosen, from 1. With CANCEL, 0 is Cancel and so is nothing typed; without, nothing
        typed is the first."""
        print(f"\n{heading}\n")
        for number, option in enumerate(options, 1):
            print(f"  {number}) {option}")
        if cancel:
            print(f"  0) {self.texts.show('CANCEL')}")
        while True:
            answer = typed("\n> ") or ("0" if cancel else "1")
            if files.digits(answer) and (0 if cancel else 1) <= int(answer) <= len(options):
                return int(answer)

    def ask(self, key: str, value: str) -> str:
        """A value, VALUE when nothing is typed."""
        return typed(f"\n{self.texts.show(key)} [{value}] ") or value

    def secret(self, key: str) -> str:
        return getpass.getpass(f"\n{self.texts.show(key)} ")
