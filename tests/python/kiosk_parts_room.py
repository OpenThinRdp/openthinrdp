"""What the tests of test_kiosk_parts*.py share."""

import ast
from pathlib import Path

from otr import paths
from otr.kiosk import badge


def keys(*codes: int) -> bytes:
    return b"".join(badge.EVENT.pack(0, 0, badge.KEY, code, value) for code in codes for value in (1, 0))


def calls(name: str) -> list[tuple[Path, ast.Module, ast.Call]]:
    """Every call of NAME in the code of the kiosk, with the file and its tree."""
    found = []
    for file in sorted((paths.HOME / "otr/kiosk").rglob("*.py")):
        tree = ast.parse(file.read_text(encoding="utf-8"))
        found += [
            (file, tree, node)
            for node in ast.walk(tree)
            if isinstance(node, ast.Call) and ast.unparse(node.func) == name
        ]
    return found
