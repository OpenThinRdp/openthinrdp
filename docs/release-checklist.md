# Release checklist

A version is published only when every point below holds. A known defect is never published: it is fixed first.

The release suite (`tests/release/run.sh`) makes every check a machine can make and says yes or no; the project key
signs only what it said yes to (below). It runs on a Linux PC with KVM, Docker, `sudo` without password, QEMU, OVMF,
`swtpm`, ImageMagick, `tesseract` and `xorriso`, with the ISO of the release, the ISOs of the versions the updates
start from next to it (`openthinrdp-<version>.iso`) and the Raspberry Pi image of the release
(`image/build-rpi.sh`, `openthinrdp-<version>-rpi-arm64.img.gz`):

```
image/build.sh
image/offline-debs/build.sh                                              # the .deb of Debian the package carries
management/publish/make-update.sh -v <version> -f                         # not signed: the suite tests this package
tests/release/run.sh -p out/update-<version> -i out/openthinrdp-<version>.iso
management/publish/make-update.sh -v <version> -f -k <key> -q <ML-DSA key>   # the same bytes, signed
```

`run.sh -o <name>` runs one scenario while working on it (such a report does not allow signing). When a scenario of a
whole run failed because of the test itself, `run.sh ... -r <its log folder> -o <name>` repeats it alone on the same ISO
and package, and the report stays that of the whole suite. The report is
`out/report-<version>.json` (versions, hashes, every scenario with its result); logs, screens and journals are in
the folder it names. A check that could not run counts as failed.

| What must hold | Checked by |
|---|---|
| Installation from a USB stick, UEFI and Secure Boot; from a CD on a BIOS PC; on a 4 GB disk; then a healthy first start (sign-in screen, no failed unit, no unexpected error in the journal) | `install-uefi`, `install-secureboot`, `install-bios`, `install-4gb` |
| The installer takes the right disk and touches no other; with only a USB disk it asks | `disk-two-internal`, `disk-usb-and-internal`, `disk-usb-only` |
| An image with `AUTO_INSTALL=no` installs | `install-askmode` |
| The live system from a USB stick (emulated): it starts, asks what a new device asks, and keeps its settings after a restart | `live` |
| A session: wrong password, right password, network lost and back, end of the session, server off | `session` |
| Sign-in with a PIN (TPM) | `pin` |
| Updates from the old versions, without and with a management folder: settings and keyboard kept, FreeRDP starts, a session works | `update-<version>`, `update-share-<version>` |
| An update where no Debian mirror answers: the device stays on its old network and works | `update-nomirror` |
| Power cut during an update | `update-cut` |
| Wrong signature, package cut short, wrong version, disk full: refused | `update-bad` |
| Going back from the management folder | `rollback` |
| The beta channel without a management folder: taken, unchanged when the same version becomes the latest, back to 0.5.0 | `beta` |
| From the beta back to 0.5.0, the folder as the manager writes it | `rollback-beta` |
| The update on a Raspberry Pi (emulated) | `arm` |
| Behind a proxy, with the Internet closed otherwise: licence, update and a session through `RDP_PROXY`; without `PROXY` nothing goes out | `proxy` |
| A smart card reader plugged in for the first time: PC/SC is installed, the kiosk sees it, the next session redirects it | `smartcard` |
| The tests without hardware; 802.1X wired and Wi-Fi | `unit-tests` (`tests/run-tests.sh`), `dot1x-lab` |
| A newer release without its dated CHANGELOG entry, a translation behind, a migration without its version | `unit-tests` |

The signing: `make-update.sh -k` with the project key refuses a package without a report that is all green for
exactly its sha256. `-F "<reason>"` signs without it, and the reason is written into the report.

## Left for a person

- A physical USB device in a session (a disk, a printer, a smart card or badge reader) on a real thin client.
- The live system started from a real USB stick on a real PC: it keeps its settings after a restart.
- Sound, microphone and camera heard and seen; two real screens.
- A Windows server behind a broker or an RD Gateway, and a sign-in with a company certificate.
- The anonymous error counts of the version before ([privacy.md](privacy.md)): the new one must not bring back a
  problem that was gone.

## The release itself

1. **One pull request per change**, merged only with the CI green. The tests of the manager run in its repository
   (openthinrdp-manager-src).
2. **Security fixes in this release?** The file `management/publish/SECURITY_SINCE` set to its version (otherwise
   left as it is): every device older than that is told so, also after later releases.
   **A major update?** (a change to how a session connects or runs): the file `MAJOR` set to the version and the
   entry of the [CHANGELOG](../CHANGELOG.md) marked **Major update**. Devices with a management folder then install
   it only once the manager released it, with a second confirmation; devices without one install it by themselves
   (versions before 0.5.0 ask first: think twice, an unanswered question leaves them on the old version).
3. **The CHANGELOG** says what changed in words an administrator understands, with what to do when something must
   be done. The build of the manager (`build-release.ps1 -Changelog`) refuses a version without its dated entry at
   the top of the manager's changelog.
4. **Migrations** (what an older version left that this one no longer has) are in the update only
   (`management/publish/install.sh`, block "Migrations"), never at boot, each with the version that made it
   needed. The update refuses a device older than `FROM_MIN` and tells it which version to install first; when
   `FROM_MIN` is raised, the migrations older than it go, with their tests.
5. **Signed** with the project key on the build machine (`make-update.sh -k -q`: OpenPGP and ML-DSA-65), after the
   builds of both images (they make `openthinrdp-x11-tools` for amd64 and arm64, which the package carries: it says
   so when one is missing), and the release created on GitHub with the update package, `LATEST.txt` and its two
   signatures (the ISO, its `.sha256` and `openthinrdp-<version>.packages.txt` when there is one: the list of every
   package and version in the image, written by the build next to the ISO). The manager first, then the devices,
   when they go out together. Then the line "Current release" at the top of `README.md` and `README.it.md` set to the
   new versions: search engines and AI assistants read the README, and keep GitHub's page of the releases weeks old.
6. **After**: `management/publish/check-release.sh -v <version> [-m <manager version>] [-i] [-b]` checks from the outside
   that everything is there: the releases are the latest ones, their files and both signatures good, the hashes
   `LATEST.txt` signs the ones GitHub serves, the changelogs, `VERSION` and the READMEs on main, the site rebuilt
   with the new version (home page, changelog, manager page, `llms.txt`, `llms-full.txt`, sitemap) and the
   announcement in the Discussions. Then [known issues](known-issues.md) updated, and the issues it fixes answered.
   A **beta** of the devices is published on GitHub as a pre-release, so it is not the latest release and no device
   takes it by itself; `-b` checks it as such (the manager released with it is checked as always).
