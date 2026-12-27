"""run updates.main check <management folder> | check-github | check-notice [<management folder>] | install <version>
[downgrade] | installed <version> <folder of its package>"""

import sys
from pathlib import Path

from . import check, install, notice, work


def main(args: list[str]) -> int:
    work.DIR.mkdir(parents=True, exist_ok=True)
    work.DIR.chmod(0o700)
    match args:
        case ["check", folder]:
            check.check(Path(folder))
        case ["check-github"]:
            check.check()
        case ["check-notice", *folder] if len(folder) < 2:
            notice.check(Path(folder[0]) if folder else None)
        case ["install", version, *back] if work.VERSION.fullmatch(version) and back in ([], ["downgrade"]):
            return install.install(version, back=bool(back))
        case ["installed", version, folder] if work.VERSION.fullmatch(version):
            install.installed(version, Path(folder))
        case _:
            print(f"usage: {__doc__}", file=sys.stderr)
            return 2
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
