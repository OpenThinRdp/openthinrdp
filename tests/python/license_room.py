"""For the tests of the licences: a licence key and the key of a site, made here and thrown away."""

import importlib.util
import os
import subprocess
from pathlib import Path
from typing import Any

from otr import signed

PUBLISH = Path(__file__).parents[2] / "management/publish"
HEADER = "OTR-ACTIVE 4"


def loader(name: str) -> Any:
    """A program of management/publish as a module."""
    spec = importlib.util.spec_from_file_location(name, PUBLISH / f"{name}.py")
    assert spec
    assert spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


server, seal = loader("licenze"), loader("seal")


def run(*command: object, **env: str) -> str:
    done = subprocess.run([str(c) for c in command], check=True, capture_output=True, text=True, env=os.environ | env)
    return done.stdout


def licence_keys(folder: Path) -> signed.Key:
    """A licence key of both kinds and the second pair, laid out as the scripts want them."""
    home = folder / "gnupg"
    home.mkdir(mode=0o700, parents=True)
    gpg = ("gpg", "--homedir", home, "-q", "--batch", "--passphrase", "")
    run(*gpg, "--quick-gen-key", "<licences@example.invalid>", "ed25519", "sign", "never")
    key = signed.Key("the licences", folder / "openthinrdp-license.asc", folder / "openthinrdp-license-mldsa.pem")
    run(*gpg, "--armor", "--export", "-o", key.openpgp)
    run("openssl", "genpkey", "-algorithm", "ML-DSA-65", "-out", folder / "license-mldsa.key")
    run("openssl", "pkey", "-in", folder / "license-mldsa.key", "-pubout", "-out", key.mldsa)
    run(PUBLISH / "make-license-key2.sh", LICENSE_HOME=str(folder))
    return key


def second_key(folder: Path) -> tuple[Path, Path]:
    return folder / "openthinrdp-license-2.pem", folder / "openthinrdp-license-2-mldsa.pem"


def signed_list(folder: Path, home: Path, lines: list[str]) -> Path:
    """active.txt in FOLDER with these LINES, signed with the licence key of HOME as sign-active.sh does."""
    file = folder / "active.txt"
    file.write_bytes("".join(f"{line}\n" for line in (HEADER, *lines)).encode())
    gpg = ("gpg", "--homedir", home / "gnupg", "--batch", "--yes", "--armor", "--detach-sign")
    run(*gpg, "-o", f"{file}.sig", file)
    run(PUBLISH / "sign-mldsa.sh", home / "license-mldsa.key", file)
    return file
