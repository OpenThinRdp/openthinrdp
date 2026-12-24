"""One report's work on config\\ of a management folder that is a directory, with its own state: report-drive.py <dir>
(the folder in <dir>/share, the device in <dir>/lib and <dir>/etc, its events in <dir>/ev). For the tests of
updates-tests.sh: the signatures are checked by the real code."""

import sys
import tempfile
from pathlib import Path

sys.path.insert(0, "/opt/openthinrdp")
from otr import conf, paths
from otr.report import parts
from otr.report.share import Share
from otr.report.trust import Trust

here = Path(sys.argv[1])
paths.STATE, paths.ETC, paths.CONF, paths.EVENTS = here / "lib", here / "etc", here / "etc/conf", here / "ev"
parts.FILE = paths.STATE / "jobs.conf"  # (made from the path at import)
share = Share("", "", here / "log")
share.root, share.private = here / "share", tempfile.TemporaryDirectory()
layers = conf.Layers((paths.CONF, paths.SITE, paths.DEFAULTS))
trust = Trust(share, layers)
parts.languages(trust)
parts.settings(trust, "thin1", "", layers)
parts.certificates(trust)
parts.ssh_keys(trust)
