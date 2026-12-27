"""The documents against the sources: every link leads to a file and a heading that are there, and the settings, the
units, the programs and the files they name exist."""

import re
import unittest
from collections.abc import Callable
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
FOLDERS = ("*.md", "docs/**/*.md", "image/**/*.md", "tests/**/*.md")
PAGES = sorted(page for pattern in FOLDERS for page in ROOT.glob(pattern))
# the changelog tells of names that are gone: only its links are checked
NOW = [page for page in PAGES if page.name != "CHANGELOG.md"]
# names of other programs (FreeRDP's build options, the hooks of the manager, WirePlumber's), and the examples' own
OTHERS = ("WITH_", "OTR_MANAGER_", "EXAMPLE_", "DEFAULT_AUDIO_")
# the variables of the tests, named where the documents say how to run them
OF_TESTS = {"NET_ADMIN", "RDP_DOMAIN", "RDP_HOST", "RDP_PASSWORD", "RDP_USER", "VM_IP"}
PRODUCT = ("rootfs/opt/openthinrdp", "rootfs/etc", "image", "management")
LINK = re.compile(r"\]\(([^)\s]+)\)|<a [^>]*href=\"([^\"]+)\"")
FENCE = re.compile(r"^```.*?^```", re.MULTILINE | re.DOTALL)
CODE = re.compile(r"```.*?```|`[^`\n]+`", re.DOTALL)


def text(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def anchors(page: Path) -> set[str]:
    """As GitHub makes them of the headings, and the ones written by hand."""
    body = text(page)
    found = set(re.findall(r"<a (?:id|name)=\"([^\"]+)\"", body))
    for heading in re.findall(r"^#{1,6} +(.+?) *$", FENCE.sub("", body), re.MULTILINE):
        plain = re.sub(r"<[^>]+>|\[([^\]]*)\]\([^)]*\)", r"\1", heading)
        slug = re.sub(r"[^\w\- ]", "", plain.lower()).replace(" ", "-")
        number = 0
        while (name := f"{slug}-{number}" if number else slug) in found:
            number += 1
        found.add(name)
    return found


def sources(folders: tuple[str, ...] = PRODUCT) -> str:
    """Everything of FOLDERS that is not a document, in one text."""
    found = []
    for folder in folders:
        for path in (ROOT / folder).rglob("*"):
            if path.is_file() and path.suffix not in (".md", ".png", ".pyc") and "novnc" not in path.parts:
                found.append(path.read_text(encoding="utf-8", errors="ignore"))
    return "\n".join(found)


def quoted(page: Path) -> str:
    """What the page writes as code."""
    return "\n".join(CODE.findall(text(page)))


class Documents(unittest.TestCase):
    def missing(self, pages: list[Path], find: re.Pattern[str], there: Callable[[str], bool]) -> None:
        gone = sorted(
            {
                f"{page.relative_to(ROOT).as_posix()}: {name}"
                for page in pages
                for name in find.findall(quoted(page))
                if not there(name)
            }
        )
        self.assertEqual(gone, [])

    def test_links(self) -> None:
        broken = []
        for page in PAGES:
            for groups in LINK.findall(FENCE.sub("", text(page))):
                link = groups[0] or groups[1]
                if re.match(r"[a-z]+:|//", link):
                    continue
                file, _, anchor = link.partition("#")
                target = (page.parent / file).resolve() if file else page
                if not target.exists() or (anchor and target.suffix == ".md" and anchor not in anchors(target)):
                    broken.append(f"{page.relative_to(ROOT).as_posix()}: {link}")
        self.assertEqual(broken, [])

    def test_settings(self) -> None:
        code = sources()
        name = re.compile(r"(?<![\w$-])([A-Z][A-Z0-9]*_[A-Z0-9_]*[A-Z0-9])(?![\w])")
        self.missing(NOW, name, lambda found: found.startswith(OTHERS) or found in OF_TESTS or found in code)

    def test_units(self) -> None:
        units = {path.name for path in (ROOT / "rootfs/etc/systemd/system").iterdir()}
        units |= {path.name for path in (ROOT / "image").rglob("*.service")}
        code = sources()
        self.missing(
            NOW,
            re.compile(r"\b(openthinrdp-[a-z0-9@-]+\.(?:service|timer|socket|path|target))\b"),
            lambda name: name in units or re.sub(r"@[^.]+", "@", name) in units or name in code,
        )

    def test_programs(self) -> None:
        package = ROOT / "rootfs/opt/openthinrdp/otr"

        def module(name: str) -> bool:
            path = package.joinpath(*name.split("."))
            return path.with_suffix(".py").is_file() or (path / "__main__.py").is_file()

        self.missing(NOW, re.compile(r"/opt/openthinrdp/run ([a-z_][a-z_.]*[a-z_])"), module)

    def test_files(self) -> None:
        code = sources((*PRODUCT, "tests"))
        self.missing(
            NOW,
            re.compile(r"(?<![\w/.-])((?:image|management|tests|rootfs)/[\w./-]*\w)"),
            lambda name: (ROOT / name).exists() or name.startswith("image/site/") or name in code,
        )
        self.missing(
            NOW,
            re.compile(r"/(?:opt|etc|var/lib|var/log|run)/openthinrdp/([\w./-]*\w)"),
            lambda name: name.split("/")[-1] in code or (ROOT / "rootfs/opt/openthinrdp" / name).exists(),
        )


if __name__ == "__main__":
    unittest.main()
