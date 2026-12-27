"""The check of the code written twice finds a copy, and only a copy."""

import unittest

import copies

BODY = """
    for name in sorted(names):
        if name.startswith("x") and name not in known:
            known[name] = len(name) + shift
"""


HEAD = """import os
import sys


def main(
    first: str, second: str, third: dict[str, int], fourth: list[str]
) -> int:
"""

START = """

if __name__ == "__main__":
    sys.exit(main(sys.argv[1], sys.argv[2], {}, sys.argv[3:]))
"""


class Copies(unittest.TestCase):
    def found(self, first: str, second: str) -> list[str]:
        return list(copies.copies({"a.py": first, "b.py": second}))

    def test_a_copy_in_another_file_is_named_once_with_both_places(self) -> None:
        first, second = f"def one(names, known, shift):{BODY}", f"import os\n\n\ndef two(names, known, shift):{BODY}"
        self.assertEqual(self.found(first, second), ["b.py:5: the same code as a.py:2"])

    def test_the_same_shape_with_other_names_is_not_a_copy(self) -> None:
        other = BODY.replace("known", "seen").replace("name", "host")
        self.assertEqual(self.found(f"def one(names, known, shift):{BODY}", f"def two(hosts, seen, shift):{other}"), [])

    def test_imports_heads_and_the_start_of_a_program_are_not_copies(self) -> None:
        self.assertEqual(self.found(f"{HEAD}    return 1{START}", f"{HEAD}    return 2{START}"), [])


if __name__ == "__main__":
    unittest.main()
