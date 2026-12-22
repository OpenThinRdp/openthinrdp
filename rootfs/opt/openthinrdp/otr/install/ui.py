"""The questions of the installer, on the text console: numbered answers, nothing to type that depends on the keyboard."""
import getpass

from ..texts import Texts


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
            answer = input("\n> ").strip() or ("0" if cancel else "1")
            if answer.isdigit() and (0 if cancel else 1) <= int(answer) <= len(options):
                return int(answer)

    def ask(self, key: str, value: str) -> str:
        """A value, VALUE when nothing is typed."""
        return input(f"\n{self.texts.show(key)} [{value}] ").strip() or value

    def secret(self, key: str) -> str:
        return getpass.getpass(f"\n{self.texts.show(key)} ")
