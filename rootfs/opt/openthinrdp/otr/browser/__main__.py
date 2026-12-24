"""run browser [policy]: the rules of the browsers, then the one chosen installed in the background (policy: the rules
only)."""

import sys

from .. import conf
from . import install, policy

settings = conf.Layers()
policy.write(settings)
if sys.argv[1:] != ["policy"]:
    install.start(settings)
