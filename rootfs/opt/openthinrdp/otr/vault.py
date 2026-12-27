"""run vault boot | host-keys [create]: the secrets of the device at a start, and the SSH host keys, as root.

boot (openthinrdp-secrets.service, before the network and SSH): the secrets of the TPM out into memory, the plain files
of a device set up before into the TPM, or back out of it with TPM_SECRETS=off (secret.py). host-keys: sshd told where
its keys are (exit 0: told anew); with "create", keys made first when there is none."""

import sys
from pathlib import Path

from . import events, files, paths, secret, shell
from .secret import Secret
from .signin import people, tpm

SSHD = secret.SSH / "sshd_config.d/00-openthinrdp-hostkeys.conf"


def sshd_told() -> bool:
    """sshd reads the host keys of the TPM from memory, through a file of its own. True: that file changed."""
    keys = [Secret(name) for name in secret.HOST_KEYS]
    lines = "".join(f"HostKey {key.path()}\n" for key in keys if key.sealed())
    if not lines:
        if not SSHD.exists():
            return False
        SSHD.unlink()
        return True
    text = f"# OpenThinRDP (otr/vault.py): the host keys are kept in the TPM and read from memory\n{lines}"
    return files.update(SSHD, text)


def new_host_keys() -> None:
    shell.done("ssh-keygen", "-A")
    for key in map(Secret, secret.HOST_KEYS):
        if text := files.read(key.plain):
            key.keep(text)


def host_keys(create: bool) -> bool:
    """The image has none (every device its own): CREATEd at first use. True: sshd was told anew."""
    if create and not any(secret.SSH.glob("ssh_host_*_key")) and not any(secret.SEALED.glob("ssh_host_*_key.cred")):
        new_host_keys()
    return sshd_told()


def at_boot() -> None:
    paths.LOG.mkdir(parents=True, exist_ok=True)
    secret.MEMORY.mkdir(mode=0o700, parents=True, exist_ok=True)
    # The driver may still be loading. Waited for only when the firmware declares a TPM 2.0: most old thin clients have
    # none
    if Path("/sys/firmware/acpi/tables/TPM2").exists() and not Path("/dev/tpmrm0").exists():
        shell.succeeds("udevadm", "wait", "--timeout=10", "/dev/tpmrm0")
    move, back = secret.enabled(), secret.setting() == "off"
    found: dict[str, list[str]] = {}
    for name in secret.PLAIN:
        try:
            found.setdefault(Secret(name).start(move, back), []).append(name)
        except OSError as e:  # one that cannot be written or removed stops no other
            events.event(f"secret {name}: not handled at this start: {e}")
    said = {
        "moved": "secrets moved into the TPM: {} (plain files deleted; on flash memory old blocks may survive until "
        "overwritten)",
        "back": "secrets back to root-only files (TPM_SECRETS=off): {}",
        "retry": "secrets not readable from the TPM at this start: {} (kept, tried again at the next start; given up "
        "after {given_up} starts in a row)",
        "lost": "secrets NOT readable from the TPM: {} (TPM cleared or replaced, or the disk moved to another device): "
        "set them again",
    }
    for outcome, text in said.items():
        if names := found.get(outcome):
            events.event(text.format(" ".join(names), given_up=secret.GIVEN_UP))
    sshd_told()  # sshd starts after this: it must already know where its keys are
    if people.with_key():  # before the screen of the kiosk, after the driver
        tpm.for_the_kiosk(True)


def main(arguments: list[str]) -> int:
    match arguments:
        case ["boot"]:
            at_boot()
        case ["host-keys"]:
            return 0 if host_keys(False) else 1
        case ["host-keys", "create"]:
            return 0 if host_keys(True) else 1
        case _:
            print("usage: vault boot | host-keys [create]", file=sys.stderr)
            return 2
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
