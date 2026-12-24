# Derived from Openbox 3.6.1 (stacking.c, focus.c, client.c: calc_layer), Copyright (c) 2003-2007 Dana Jansens, 2006
# Mikael Magnusson and the Openbox authors; GPL version 2 or later. Here under GPL version 3 or later, rewritten in
# Python.
"""Which window is above which, and which one the keyboard goes to."""

from .window import Window


class Stack:
    def __init__(self, windows: dict[int, Window]) -> None:
        self.windows = windows
        self.order: list[int] = []  # from the bottom
        self.recent: list[int] = []  # the keyboard goes to the first that takes it

    def layer(self, number: int) -> int:
        """Below, normal or above; a dialog never lower than its window."""
        layer, seen = 0, set()
        while number in self.windows and number not in seen:
            seen.add(number)
            window = self.windows[number]
            own = 0 if "BELOW" in window.states else 2 if "ABOVE" in window.states else 1
            layer, number = max(layer, own), window.parent
        return layer

    def _family(self, number: int, seen: set[int]) -> list[int]:
        """It and its dialogs, each above its own window."""
        seen.add(number)
        children = [n for n in self.order if self.windows[n].parent == number and n not in seen]
        return [number, *(member for child in children for member in self._family(child, seen))]

    def _owner(self, number: int) -> int:
        """A modal dialog comes up together with its window."""
        seen = set()
        while number not in seen and self._blocks(number, self.windows[number].parent):
            seen.add(number)
            number = self.windows[number].parent
        return number

    def lift(self, number: int) -> None:
        """To the top of its layer, its dialogs above it."""
        moved = self._family(self._owner(number), set())
        rest = [n for n in self.order if n not in moved]
        self.order = sorted([*rest, *moved], key=self.layer)

    def arrive(self, number: int) -> None:
        """A new window, or one that asks for it: the keyboard is its own unless it comes under the one that has it."""
        self.remove(number)
        at = next((i for i, n in enumerate(self.recent) if self.layer(n) <= self.layer(number)), len(self.recent))
        self.recent.insert(at, number)
        self.order.append(number)
        self.lift(number)

    def used(self, number: int) -> None:
        """It has the keyboard: the first to have it again."""
        self.recent.remove(number)
        self.recent.insert(0, number)

    def pick(self, number: int) -> None:
        """The person clicked it."""
        self.used(number)
        self.lift(number)

    def remove(self, number: int) -> None:
        for numbers in (self.order, self.recent):
            if number in numbers:
                numbers.remove(number)

    def keyboard(self) -> int:
        """The most recent window that takes it, or the modal dialog that window waits for; 0 = none."""
        number = next((n for n in self.recent if self.windows[n].takes_keys), 0)
        seen = set()
        while number and number not in seen:
            seen.add(number)
            dialog = next((n for n in self.recent if self._blocks(n, number)), 0)
            if not dialog:
                break
            number = dialog
        return number

    def _blocks(self, dialog: int, number: int) -> bool:
        window = self.windows[dialog]
        return number in self.windows and window.parent == number and "MODAL" in window.states
