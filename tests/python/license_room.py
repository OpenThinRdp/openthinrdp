"""For the tests of the licences: a licence key and the key of a site, made here and thrown away."""

import os
import subprocess
from pathlib import Path

from otr import signed

PUBLISH = Path(__file__).parents[2] / "management/publish"


def run(*command: object, **env: str) -> str:
    done = subprocess.run([str(c) for c in command], check=True, capture_output=True, text=True, env=os.environ | env)
    return done.stdout


def licence_keys(folder: Path) -> signed.Key:
    """A licence key of both kinds, laid out as the scripts want them."""
    home = folder / "gnupg"
    home.mkdir(mode=0o700, parents=True)
    gpg = ("gpg", "--homedir", home, "-q", "--batch", "--passphrase", "")
    run(*gpg, "--quick-gen-key", "<licences@example.invalid>", "ed25519", "sign", "never")
    key = signed.Key("the licences", folder / "openthinrdp-license.asc", folder / "openthinrdp-license-mldsa.pem")
    run(*gpg, "--armor", "--export", "-o", key.openpgp)
    run("openssl", "genpkey", "-algorithm", "ML-DSA-65", "-out", folder / "license-mldsa.key")
    run("openssl", "pkey", "-in", folder / "license-mldsa.key", "-pubout", "-out", key.mldsa)
    return key
