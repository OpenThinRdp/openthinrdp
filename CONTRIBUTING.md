# Contributing

Thank you for trying OpenThinRDP. The most useful contribution right now is simple: **run it on your hardware
and tell us what happened**, good or bad.

## Reports

- **Something does not work**: open a [bug report](https://github.com/OpenThinRdp/openthinrdp/issues/new/choose).
  Say which device (model, CPU, network card), which version (`SOFTWARE=` in the status file or the ℹ button of
  the sign-in form), and the Windows side (broker or PC, Windows version, VDI or session host).
  The ℹ diagnostics and `/var/log/openthinrdp/events.log` usually say a lot.
- **It works on your device**: a line in
  [Discussions](https://github.com/OpenThinRdp/openthinrdp/discussions) with the model helps others, and goes
  into [docs/hardware.md](docs/hardware.md).
- **UDP itself** (the FreeRDP transport): the [issues of FreeRDP](https://github.com/FreeRDP/FreeRDP/issues) are
  the right place, with a FreeRDP log if you can.
- **Security problems**: never in a public issue, see [SECURITY.md](SECURITY.md).

Remove from logs and screenshots what you do not want public: domain, server names, user names, addresses.

## Code

1. Fork, make a branch, keep the change focused (one fix or feature per pull request).
2. Follow the style of the file you touch: the client is Python (`rootfs/opt/openthinrdp/otr`, formatted and checked
   by ruff, `ruff.toml`; `tests/python/limits.py` for the size of its functions), the shell scripts are plain bash for
   Debian 13; comments explain *why*. Every text on a screen is in [translations/](translations/), never in the code.
3. A new setting goes into `defaults.conf` (with a comment), `settings.schema` and `otr/settings` (validation),
   [docs/configuration.md](docs/configuration.md), and a test. The
   [manager](https://github.com/OpenThinRdp/openthinrdp-manager) is a separate program whose code is not public: put
   its texts for the setting in `translations/` and say in the pull request that it needs the setting too.
4. Run the tests: `docker run --rm --cap-add NET_ADMIN -v "$PWD":/src:ro debian:trixie bash /src/tests/run-tests.sh`.
   For the image: `image/build.sh` and a try in a VM or on a device ([docs/building.md](docs/building.md)).
5. Describe in the pull request what you tested and on what.

Translations are welcome, and they are **one file per language**: [translations/](translations/) holds every text of
the devices and of the manager in each language (`es.txt`, `fr.txt`...). Download yours, or `en.txt` for a new
language, translate what comes after `=` (as much as you like: a line left in English stays English), and send the
file: open a *Translation* issue and drag the `.txt` into it, or send a pull request. You can try it without building
anything: in the manager, *Settings > Manager > Add a language...* takes the `.txt` as it is; the devices get it at their
next report, and the manager offers it in its language list once half of the file is translated, both marked *not
signed*. The files are
read as text, never run, and checked: [the rules](docs/configuration.md#languages). *Settings > Manager > Send to the
project...* of the manager gathers the files of the languages you added by hand.

By contributing you agree that your contribution is licensed under the GNU GPL version 3 or later, like the project.
Please follow the [code of conduct](CODE_OF_CONDUCT.md).

## How the repository is laid out

| Folder | Content |
|---|---|
| `rootfs/` | everything installed on the thin client (`/opt/openthinrdp`, udev rules, systemd units) |
| `image/` | the ISO build (mmdebstrap in a container), the FreeRDP build and the example site folder |
| `management/publish/` | building and signing update packages |
| `translations/` | every text of the devices and of the manager, a file per language |
| `tests/` | tests that run in a Debian container |
| `docs/` | the documentation, also published as the [website](https://openthinrdp.com/) |

The Windows manager is a separate program: [openthinrdp-manager](https://github.com/OpenThinRdp/openthinrdp-manager)
holds its releases and issues; its code is not public. `management/windows/` here only says where it went.

Your own image, with your logo, broker, settings and keys built in (Linux with Docker or Podman):

```
cp -r image/site.example image/site      # then edit image/site/site.conf and build.conf, add your logo
image/build.sh
```

The result is `out/openthinrdp-<version>.iso`. See [docs/building.md](docs/building.md).

## Who maintains it, and how releases are made

[MAINTAINERS.md](MAINTAINERS.md) says who maintains OpenThinRDP and what happens if they can no longer act; every release
goes through the [release checklist](docs/release-checklist.md).
