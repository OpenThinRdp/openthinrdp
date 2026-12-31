# Building the image

Needs a Linux machine (or VM) with Docker or Podman able to run privileged containers, and about 15 GB of
disk. The build runs inside a `debian:trixie` container: mmdebstrap makes the one system of the image, which the live
stick runs and the installer copies.

```
cp -r image/site.example image/site
# edit image/site/build.conf and image/site/site.conf, add logo.png / splash.png and the rest
image/build.sh
```

Result: `out/openthinrdp-<version>.iso` and its `.sha256`. `image/site/` is ignored by git: it holds your
credentials and keys.

The build first needs the FreeRDP packages of `image/freerdp/freerdp.conf`:
it downloads the prebuilt ones (checked against `image/freerdp/SHA256SUMS`) or, when they are not published,
builds them with `image/freerdp/build-debs.sh` (15-40 minutes, once: they stay in `out/freerdp/`).

Every build also makes `openthinrdp-x11-tools` with `image/x11-tools/build-deb.sh` (a minute, once: it stays in
`out/x11-tools/`): xrandr, xset and xhost from Debian's source of x11-xserver-utils, checked by its SHA-256, without the
eleven other programs of that package and the C preprocessor they need (37 MB). `make-update.sh` ships it too.

An update package made with `-f` also carries the `.deb` files of Debian that a device of an earlier release may lack,
so that devices without Internet update from a management folder: `image/offline-debs/build.sh` makes them in
`out/offline-debs/` (run it before `make-update.sh`). It works out what apt would download on each release listed in
`image/offline-debs/baseline/` (the dpkg status of its image; add the one of every new release).

## A Chinese image

Every image has the Chinese screens (`LANGUAGE=zh` in the settings). For an image that starts in Chinese, set in
`image/site/build.conf` and `site.conf`: `LOCALE=zh_CN.UTF-8`, `TIMEZONE=Asia/Shanghai`, `KEYBOARD=cn`, `LANGUAGE=zh`
(and a `TITLE` of yours). What makes it work:

- `fonts-wqy-microhei` in `image/packages.list` (5 MB installed, in every image): without it the screens show empty
  boxes, because DejaVu and Liberation have no ideographs;
- `translations/zh.txt`, the one file of the language (in the image `lang/zh.txt`); `tests/run-tests.sh` checks that
  every language passes the checks of a language file with no note: its format, its keys, its `%s` as in English;
- `LOCALE` also keeps the gettext folders of the language (`/usr/share/locale/zh_CN`), otherwise the system is Chinese
  but the programs still print English.

The installer asks in English there (the text console has no Chinese characters), and GRUB's menu stays English.

The Raspberry Pi 4 SD card image (arm64) is built by `image/build-rpi.sh` from the same site folder, package list and
steps: see [arm.md](arm.md). Its FreeRDP is the arm64 build of the same commit (`ARCH=arm64
image/freerdp/build-debs.sh`, checked against `image/freerdp/SHA256SUMS.arm64`).

## The site folder

See [image/site.example/README.md](../image/site.example/README.md). In short:

- `build.conf`: `FIRMWARE` (`all`, the default: runs on any PC; `thinclient`: only the usual thin client firmware,
  about 600 MB less, a smaller ISO). Both are fine for small disks: an installed device keeps only the firmware of its
  own hardware ([hardware.md](hardware.md#drivers-all-of-debians)), so `all` no longer fills a 4 GB flash disk
  (#271). With `thinclient`, firmware the image does not have cannot be found again for hardware added later.
  `INCLUDE_BROWSER`, language (`LOCALE`), `TIMEZONE`, `KEYBOARD`, `ADMIN_PASSWORD_HASH` (password
  of `otradmin` for `su` in the Terminal of the settings dialog, from `mkpasswd -m yescrypt`; empty = SSH key only), `AUTO_INSTALL`, `INSTALL_DISK`, and `MIRROR` /
  `MIRROR_SECURITY` (your own Debian mirror for a faster build, e.g. `https://mirrors.ustc.edu.cn/debian`; empty =
  Debian's own).
- `site.conf`: default settings of every device.
- `logo.png` (~200 px, dialogs), `splash.png` (~640 px, transparent, boot screen). Without them the image has
  OpenThinRDP's own: its boot picture is transparent on dark background colours and on its dark card on light ones
  (`BG_TOP`, `BG_BOTTOM`), chosen by itself; a `splash.png` of yours is always used as it is.
- `ca/*.crt`: certificate authorities trusted by the whole device (web page, `RDP_CERT=verify`, updates, 802.1X).
- `smb.cred`, `update-key.asc`, `update-key-mldsa.pem`, `authorized_keys`: management (see
  [management.md](management.md)).
- `debs/*.deb`: your own packages, e.g. a FreeRDP build.

## Installing

Write the ISO to a USB stick with any raw image writer and boot from it (UEFI with or without Secure Boot, or a
classic BIOS). The boot menu shows your splash on the site colors; its first entry, **Try OpenThinRDP**, starts the live
system by itself after 10 seconds and never writes to the disk. The other three start the installer (`otr/install`, on
the text console):

- **Install OpenThinRDP** shows the disk and asks before erasing it ("Cancel" is what an empty answer means);
- **Install alongside Windows** uses the largest free space of the disk only (shrink Windows first), and leaves what is
  on it as it is. It does not install beside a disk whose EFI partition already holds the start of another Debian
  system (`EFI/debian`): there is one such folder, and it would be overwritten;
  An installation cut half way gives its space back at the next try. On an old MBR disk a cut in the moment between the
  new partition and its file system leaves it there, empty: such a partition has no name, and one that may not be ours
  is never removed. When the installer then finds no room, delete the empty partition in *Disk Management*.
- **Unattended install** erases the internal disk without asking, then restarts.

Only a disk that is surely inside the PC is a target: never the stick the installer started from, a USB, removable or
read-only disk, or one in use. With more than one internal disk the installer asks which one, also unattended, unless
`INSTALL_DISK` in `build.conf` (or `otr.disk=/dev/...` on the kernel line) names it; a memory card (SD) is never taken
without being chosen. With more than one disk, name it by its link in `/dev/disk/by-id/`: `/dev/nvme0n1` may be
another disk at the next start. With `AUTO_INSTALL=no` it asks keyboard, time zone and the password of `otradmin` too. An
installation cut short (power, an error) is repeated from the stick: nothing of it is in the way. What it did is in
`/var/log/openthinrdp/install.log` of the live system.

The installer already makes the boot silent. At the first boot of the installed system the device shrinks its
initramfs to its own hardware; with no broker set it asks what it needs.

## Accounts

| Account | Purpose |
|---|---|
| `kiosk` | runs the X session and the kiosk (a service on tty1), locked password, no sudo |
| `otradmin` | administration: SSH with a key (`SSH=on`), or `su otradmin` in the Terminal of the settings dialog with `ADMIN_PASSWORD_HASH`, sudo |
| `root` | locked |
