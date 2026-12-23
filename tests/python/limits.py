"""limits.py <repository>: fails naming what of the thin client is over a limit of its style. Python: in a function
statements, decisions, local variables, parameters and nesting; functions in a file; characters in a line. Shell
scripts of rootfs, image and management: functions in a file, characters in a line."""

import ast
import re
import sys
from collections.abc import Iterator
from pathlib import Path

LIMITS = {"statements": 30, "decisions": 15, "variables": 10, "parameters": 5, "nesting": 3}
FUNCTIONS = 25  # in a file
WIDTH = 120  # of a line, in strings and comments too
# the functions that stay over a limit, and why
EXCEPTIONS = {
    "session/person.py:ask": "the signature of a dialog: what it can show, all but four by name and with a default",
    "kiosk/screens/message.py:ask": "the screens' side of the same signature",
}
# the lines of shell that stay over the width: the file, and how each of them starts
SHELL_EXCEPTIONS = {
    # the table of the browsers: one browser a line, its fields addresses and fingerprints
    "rootfs/opt/openthinrdp/lib/browsers.sh": ("brave|", "chrome|", "edge|"),
}

Function = ast.FunctionDef | ast.AsyncFunctionDef
NESTING = (ast.If, ast.For, ast.AsyncFor, ast.While, ast.Try, ast.With, ast.AsyncWith, ast.Match)
BRANCHES = (ast.If, ast.For, ast.AsyncFor, ast.While, ast.ExceptHandler, ast.IfExp, ast.comprehension, ast.match_case)


def own(node: ast.AST) -> Iterator[ast.AST]:
    """What is written in NODE itself, not in the functions and classes inside it."""
    for child in ast.iter_child_nodes(node):
        if not isinstance(child, (Function, ast.ClassDef, ast.Lambda)):
            yield child
            yield from own(child)


def depth(node: ast.AST, level: int = 0) -> int:
    deepest = level
    for child in ast.iter_child_nodes(node):
        if isinstance(child, (Function, ast.ClassDef)):
            continue
        elif_ = isinstance(node, ast.If) and node.orelse == [child] and isinstance(child, ast.If)
        deepest = max(deepest, depth(child, level + (isinstance(child, NESTING) and not elif_)))
    return deepest


def measures(function: Function) -> dict[str, int]:
    nodes = list(own(function))
    given = function.args
    parameters = {a.arg for a in given.posonlyargs + given.args + given.kwonlyargs}
    stored = {n.id for n in nodes if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Store)}
    decisions = sum(isinstance(n, BRANCHES) for n in nodes)
    decisions += sum(len(n.values) - 1 for n in nodes if isinstance(n, ast.BoolOp))
    return {
        "statements": sum(isinstance(n, ast.stmt) for n in nodes),
        "decisions": 1 + decisions,
        "variables": len(stored - parameters),
        "parameters": len(parameters - {"self", "cls"}),
        "nesting": depth(function),
    }


def long_lines(path: Path, text: str) -> Iterator[str]:
    for number, line in enumerate(text.split("\n"), 1):
        if len(line) > WIDTH:
            yield f"{path}:{number}: a line of {len(line)} characters (at most {WIDTH})"


def is_shell(path: Path) -> bool:
    if path.suffix == ".sh":
        return True
    with path.open("rb") as file:
        first = file.readline(80)
    return first.startswith(b"#!") and first.rstrip().endswith(b"sh")


def over_shell(repository: Path) -> Iterator[str]:
    for folder in ("rootfs", "image", "management"):
        for path in sorted((repository / folder).rglob("*")):
            if not path.is_file() or not is_shell(path):
                continue
            known = SHELL_EXCEPTIONS.get(path.relative_to(repository).as_posix(), ())
            text = path.read_text(encoding="utf-8")
            functions = len(re.findall(r"^[ \t]*(?:function )?\w+[ \t]*\(\)", text, re.MULTILINE))
            if functions > FUNCTIONS:
                yield f"{path}: {functions} functions (at most {FUNCTIONS})"
            lines = text.split("\n")
            yield from long_lines(path, "\n".join("" if line.startswith(known) else line for line in lines))


def over(path: Path, text: str) -> Iterator[str]:
    functions = [n for n in ast.walk(ast.parse(text)) if isinstance(n, Function)]
    if len(functions) > FUNCTIONS:
        yield f"{path}: {len(functions)} functions (at most {FUNCTIONS})"
    for function in functions:
        if any(f"{path.as_posix()}:{function.name}".endswith(known) for known in EXCEPTIONS):
            continue
        for what, found in measures(function).items():
            if found > LIMITS[what]:
                yield f"{path}:{function.lineno} {function.name}: {what} {found} (at most {LIMITS[what]})"


def main(repository: Path) -> int:
    found = []
    for path in sorted((repository / "rootfs/opt/openthinrdp").rglob("*.py")):
        text = path.read_text(encoding="utf-8")
        found += [*over(path, text), *long_lines(path, text)]
    for path in sorted((repository / "tests").rglob("*.py")):
        found += long_lines(path, path.read_text(encoding="utf-8"))
    found += over_shell(repository)
    print("\n".join(found), end="\n" if found else "")
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(main(Path(sys.argv[1])))
