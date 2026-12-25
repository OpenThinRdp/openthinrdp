"""run browser [policy]: the rules of the browsers, then the one chosen installed in the background (policy: the rules
only)."""

import sys

from .. import conf
from . import install, policy


def main(arguments: list[str]) -> int:
    if arguments not in ([], ["policy"]):
        print("usage: run browser [policy]", file=sys.stderr)
        return 2
    settings = conf.Layers()
    policy.write(settings)
    if not arguments:
        install.start(settings)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
