"""copies.py <repository>: fails naming the code of the thin client written twice: the same words, in the same order, in
two places. What two places need is a function they share."""

import ast
import io
import sys
import tokenize
from collections.abc import Iterator
from pathlib import Path

LENGTH = 25  # words in a row, about three lines: shorter ones are alike without being a copy

Word = tuple[str, int]  # the word and its line


class Alike(ast.NodeVisitor):
    """The lines that are alike by their nature: the imports, the head of a function, the start of a program."""

    def __init__(self) -> None:
        self.lines: set[int] = set()

    def _whole(self, node: ast.stmt) -> None:
        self.lines.update(range(node.lineno, (node.end_lineno or node.lineno) + 1))

    visit_Import = visit_ImportFrom = _whole

    def _head(self, node: ast.FunctionDef | ast.AsyncFunctionDef) -> None:
        self.lines.update(range(node.lineno, node.body[0].lineno))
        self.generic_visit(node)

    visit_FunctionDef = visit_AsyncFunctionDef = _head

    def visit_If(self, node: ast.If) -> None:
        if ast.unparse(node.test) == "__name__ == '__main__'":
            self._whole(node)
        self.generic_visit(node)


def words(text: str) -> list[Word]:
    """The code of TEXT without its layout and its comments."""
    alike = Alike()
    alike.visit(ast.parse(text))
    tokens = tokenize.generate_tokens(io.StringIO(text).readline)
    return [
        (token.string, token.start[0])
        for token in tokens
        if token.type != tokenize.COMMENT and token.string.strip() and token.start[0] not in alike.lines
    ]


def copies(files: dict[str, str]) -> Iterator[str]:
    """Each copy once, where it starts."""
    seen: dict[tuple[str, ...], tuple[str, int]] = {}
    for name, text in files.items():
        yield from _copies_in(name, words(text), seen)


def _copies_in(name: str, code: list[tuple[str, int]], seen: dict[tuple[str, ...], tuple[str, int]]) -> Iterator[str]:
    inside = 0  # up to here the copy already said
    for at in range(len(code) - LENGTH + 1):
        row = tuple(word for word, _ in code[at : at + LENGTH])
        first, line = seen.setdefault(row, (name, code[at][1]))
        if (first, line) == (name, code[at][1]) or at < inside:
            continue
        inside = at + LENGTH
        yield f"{name}:{code[at][1]}: the same code as {first}:{line}"


def main(repository: Path) -> int:
    root = repository / "rootfs/opt/openthinrdp"
    files = {path.relative_to(root).as_posix(): path.read_text(encoding="utf-8") for path in sorted(root.rglob("*.py"))}
    found = list(copies(files))
    print("\n".join(found), end="\n" if found else "")
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(main(Path(sys.argv[1])))
