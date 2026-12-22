# Building the image

Needs a Linux machine (or VM) with Docker or Podman able to run privileged containers, and about 15 GB of
disk. The build runs live-build inside a `debian:trixie` container and takes 10-20 minutes.

```
cp -r image/site.example image/site
# edit image/site/build.conf and image/site/site.conf, add logo.png / splash.png and the rest
image/build.sh
```

Result: `out/openthinrdp-<version>.iso` and its `.sha256`. `image/site/` is ignored by git: it holds your
credentials and keys.

With `FREERDP_FROM=openthinrdp` the build first needs the FreeRDP packages of `image/freerdp/freerdp.conf`:
it downloads the prebuilt ones (checked against `image/freerdp/SHA256SUMS`) or, when they are not published,
builds them with `image/freerdp/build-debs.sh` (15-40 minutes, once: they stay in `out/freerdp/`).

Every build also makes `openthinrdp-x11-tools` with `image/x11-tools/build-deb.sh` (a minute, once: it stays in
`out/x11-tools/`): xrandr, xset and xhost from Debian's source of x11-xserver-utils, checked by its SHA-256, without the
eleven other programs of that package and the C preprocessor they need (37 MB). `make-update.sh` ships it too.

## A Chinese image

Every image has the Chinese screens (`LANGUAGE=zh` in the settings). For an image that starts in Chinese, set in
`image/site/build.conf` and `site.conf`: `LOCALE=zh_CN.UTF-8`, `TIMEZONE=Asia/Shanghai`, `KEYBOARD=cn`, `LANGUAGE=zh`
(and a `TITLE` of yours). What makes it work:

- `fonts-wqy-microhei` in `image/lb/packages.list` (5 MB installed, in every image): without it the screens show empty
  boxes, because DejaVu and Liberation have no ideographs;
- `translations/zh.txt`, the one file of the language (in the image `lang/zh.txt`); `tests/run-tests.sh` checks that
  every language passes the checks of a language file with no note: its format, its keys, its `%s` as in English;
- `LOCALE` also keeps the gettext folders of the language (`inside.sh`: `/usr/share/locale/zh_CN`), otherwise the
  system is Chinese but the programs still print English; with a `zh_*` locale the image also sets `LANG` after
  live-build's own hook (`image/lb/locale.hook.chroot`).

The installer is then in Chinese too (`language=zh`), but GRUB's menu stays English: GRUB has no CJK glyphs.

The Raspberry Pi 4 SD card image (arm64) is built by `image/build-rpi.sh` from the same site folder, package list and
image hook: see [arm.md](arm.md). Its FreeRDP is the arm64 build of the same commit (`ARCH=arm64
image/freerdp/build-debs.sh`, checked against `image/freerdp/SHA256SUMS.arm64`).

## The site folder

See [image/site.example/README.md](../image/site.example/README.md). In short:

- `build.conf`: `FIRMWARE` (`all`, the default: runs on any PC; `thinclient`: only the usual thin client firmware,
  about 600 MB less, a smaller ISO). Both are fine for small disks: an installed device keeps only the firmware of its
  own hardware ([hardware.md](hardware.md#drivers-all-of-debians)), so `all` no longer fills a 4 GB flash disk
  (#271). With `thinclient`, firmware the image does not have cannot be found again for hardware added later.
  `INCLUDE_BROWSER`, installer language (`LOCALE`), `TIMEZONE`, `KEYBOARD`, `ADMIN_PASSWORD_HASH` (password
  of `otradmin` for `su` in the Terminal of the settings dialog, from `mkpasswd -m yescrypt`; empty = SSH key only), `FREERDP_FROM` (`openthinrdp`, the
  default: FreeRDP with UDP, see [udp.md](udp.md); `backports`, `debian` or `site`), `AUTO_INSTALL`, and `MIRROR` /
  `MIRROR_SECURITY` (your own Debian mirror for a faster build, e.g. `https://mirrors.ustc.edu.cn/debian`; empty = the
  mirror live-build uses).
- `site.conf`: default settings of every device.
- `logo.png` (~200 px, dialogs), `splash.png` (~640 px, transparent, boot screen). Without them the image has
  OpenThinRDP's own: its boot picture is transparent on dark background colours and on its dark card on light ones
  (`BG_TOP`, `BG_BOTTOM`), chosen by itself; a `splash.png` of yours is always used as it is.
- `ca/*.crt`: certificate authorities for the web button.
- `smb.cred`, `update-key.asc`, `authorized_keys`: management (see [management.md](management.md)).
- `debs/*.deb`: your own packages, e.g. a FreeRDP build.

## Installing

Write the ISO to a USB stick with any raw image writer and boot from it (UEFI). The boot menu shows your splash
on the site colors; its first entry, **Try OpenThinRDP**, starts the live system by itself after 10 seconds and
never writes to the disk. **Install OpenThinRDP** runs the automatic installation on the **first internal disk**:
it shows that disk and asks before writing anything ("No" preselected); never the installation stick, a USB or
removable disk, or an SD card next to another disk (when no disk is sure, nothing is erased by itself and you choose
it in the partitioner; the boot loader goes to the disk you chose). **Unattended install** answers that question too, for rollouts on
known hardware: it **wipes the first internal disk without asking**,
and reboots. With `AUTO_INSTALL=no` the usual Debian installer questions are asked
(the commands that install the firmware of the hardware, and the boot loader of a BIOS PC, run all the same). The menu files are in
`image/lb/bootloaders/grub-pc` (over live-build's templates).

At the first boot of the installed system the device shrinks its initramfs to its own hardware and makes the
boot silent; the settings dialog opens if no broker is set.

## Accounts

| Account | Purpose |
|---|---|
| `kiosk` | runs the X session and the kiosk, logs in automatically on tty1, locked password, may only run `save-config.sh` as root |
| `otradmin` | administration: SSH with a key (`SSH=on`), or `su otradmin` in the Terminal of the settings dialog with `ADMIN_PASSWORD_HASH`, sudo |
| `root` | locked |
