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
- **UDP itself** (the FreeRDP transport): the [FreeRDP#13608](https://github.com/FreeRDP/FreeRDP/pull/13608)
  thread is the right place, with a FreeRDP log if you can.
- **Security problems**: never in a public issue, see [SECURITY.md](SECURITY.md).

Remove from logs and screenshots what you do not want public: domain, server names, user names, addresses.

## Code

1. Fork, make a branch, keep the change focused (one fix or feature per pull request).
2. Follow the style of the file you touch: shell scripts in `rootfs/opt/openthinrdp` are plain bash for Debian 13,
   comments explain *why*; the Windows manager is PowerShell 5.1 (no newer syntax), every text in
   `lang\*.psd1` of the [manager](https://github.com/OpenThinRdp/openthinrdp-manager) (an issue there with the file).
3. A new setting goes into `defaults.conf` (with a comment), `save-config.sh` (validation), the manager
   (`New-Setting` and its texts), [docs/configuration.md](docs/configuration.md), and a test.
4. Run the tests: `docker run --rm -v "$PWD":/src:ro debian:trixie bash /src/tests/run-tests.sh`.
   For the image: `image/build.sh` and a try in a VM or on a device ([docs/building.md](docs/building.md)).
5. Describe in the pull request what you tested and on what.

Translations are welcome: one file in `rootfs/opt/openthinrdp/lang/` for the devices and one in `lang\` of the
[manager](https://github.com/OpenThinRdp/openthinrdp-manager), each a copy of the English one with the right sides
translated (see the comments at the top of the English files). You can try yours without building anything: in the
manager, *Settings > The site > Add a language for the devices* puts the device file in the management folder, and a
manager file in its own `lang\` folder appears in its language list, both marked *not signed*. The files are read
as text, never run, and checked: [the rules](docs/configuration.md#languages). To give it to everybody, open a
*Translation* issue and drag into it a `.zip` with the files (*Settings > The site > Send to the project* of the manager
makes it; GitHub takes no `.sh` or `.psd1` attachments), or send a pull request.

By contributing you agree that your contribution is licensed under the GNU GPL version 3 or later, like the project.
Please follow the [code of conduct](CODE_OF_CONDUCT.md).

## How the repository is laid out

| Folder | Content |
|---|---|
| `rootfs/` | everything installed on the thin client (`/opt/openthinrdp`, udev rules, systemd units) |
| `image/` | the ISO build (live-build in a container), the FreeRDP build and the example site folder |
| `management/publish/` | building and signing update packages |
| `tests/` | tests that run in a Debian container |
| `docs/` | the documentation, also published as the [website](https://openthinrdp.github.io/) |

The Windows manager is a separate project: [openthinrdp-manager](https://github.com/OpenThinRdp/openthinrdp-manager).

Your own image, with your logo, broker, settings and keys built in (Linux with Docker or Podman):

```
cp -r image/site.example image/site      # then edit image/site/site.conf and build.conf, add your logo
image/build.sh
```

The result is `out/openthinrdp-<version>.iso`. See [docs/building.md](docs/building.md).

## Who maintains it, and how releases are made

[MAINTAINERS.md](MAINTAINERS.md) says who maintains OpenThinRDP and what happens if they can no longer act; every release
goes through the [release checklist](docs/release-checklist.md).
