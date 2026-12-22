"""The functions of the shell libraries (lib/*.sh) not yet in Python, called one by one."""
import subprocess

from . import files, paths


def call(libraries: str, code: str, *args: str, stdin: str = "", name: str = "otr") -> subprocess.CompletedProcess[bytes]:
    """CODE after sourcing LIBRARIES (names in lib/, with spaces). Secrets go in through stdin, never in the arguments."""
    source = "".join(f'. "{paths.HOME}/lib/{lib}.sh"; ' for lib in libraries.split())
    return subprocess.run(["bash", "-c", source + code, name, *args], input=files.to_bytes(stdin), stdout=subprocess.PIPE, check=False)


def fields(libraries: str, code: str, *args: str) -> list[str]:
    """What CODE prints, cut at each NUL."""
    out = call(libraries, code, *args).stdout.decode(files.ENCODING, files.ERRORS)
    return out.split("\0")[:-1]
