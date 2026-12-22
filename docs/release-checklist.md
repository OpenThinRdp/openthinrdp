# Release checklist

A version is published only when every point below holds. A known defect is never published: it is fixed first.

1. **One pull request per change**, merged only with the CI green (system tests in a Debian 13 container, manager
   tests on Windows PowerShell 5.1).
2. **The tests on the build machine** again, on the commit to release: `tests/run-tests.sh` in a clean
   `debian:trixie` container (`--cap-add NET_ADMIN`, for the firewall tests), the tests of the manager in its repository (openthinrdp-manager-src).
3. **On real hardware**, for what the release touches: a thin client of the production fleet for the kiosk,
   sessions, USB and updates; the manager on the real management folder, every page drawn.
4. **The anonymous error counts** of the version before ([privacy.md](privacy.md)): the new one must not bring back
   a problem that was gone.
5. **Security fixes in this release?** The file `management/publish/SECURITY_SINCE` set to its version (otherwise
   left as it is): every device older than that is told so, also after later releases.
   **A major update?** (a change to how a session connects or runs): the file `MAJOR` set to the version and the
   entry of the [CHANGELOG](../CHANGELOG.md) marked **Major update**. Devices with a management folder then install
   it only once the manager released it, with a second confirmation; devices without one install it by themselves
   (versions before 0.5.0 ask first: think twice, an unanswered question leaves them on the old version).
6. **The CHANGELOG** says what changed in words an administrator understands, with what to do when something must
   be done. The tests refuse a `VERSION` without its dated entry, an older release left without its date, and a
   [translations/](../translations/) behind the texts of the devices; the build of the manager
   (`build-release.ps1 -Changelog`) refuses a version without its dated entry at the top of the manager's changelog.
7. **Migrations** (what an older version left that this one no longer has) are in the update only
   (`management/publish/install.sh`, block "Migrations"), never at boot, each with the version that made it
   needed. The update refuses a device older than `FROM_MIN` and tells it which version to install first; when
   `FROM_MIN` is raised, the migrations older than it go, with their tests. The tests refuse a migration without
   its version or older than `FROM_MIN`.
8. **A new ISO** is installed for real in a virtual machine, UEFI with Secure Boot and legacy BIOS, before it goes
   out: the first start, the firmware on the disk, an update from the release before.
9. **Signed** with the project key on the build machine (`make-update.sh -k -q`: OpenPGP and ML-DSA-65), after the
   builds of both images (they make `openthinrdp-x11-tools` for amd64 and arm64, which the package carries: it says
   so when one is missing), and the
   release created on GitHub with the update package, `LATEST.txt` and its two signatures (the ISO, its `.sha256`
   and `openthinrdp-<version>.packages.txt` when there is one: the list of every package and version in the image,
   written by the build next to the ISO, so whoever checks an ISO or a security notice knows what is inside). The manager first, then the devices, when they go out together. Then the line
   "Current release" at the top of `README.md` and `README.it.md` set to the new versions: search engines and AI
   assistants read the README, and keep GitHub's page of the releases weeks old.
10. **After**: `management/publish/check-release.sh -v <version> [-m <manager version>] [-i]` checks from the outside
   that everything is there: the releases are the latest ones, their files and both signatures good, the hashes
   `LATEST.txt` signs the ones GitHub serves, the changelogs, `VERSION` and the READMEs on main, the site rebuilt
   with the new version (home page, changelog, manager page, `llms.txt`, `llms-full.txt`, sitemap) and the
   announcement in the Discussions. Then [known issues](known-issues.md) updated, and the issues it fixes answered.
