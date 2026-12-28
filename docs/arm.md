# Raspberry Pi (arm64)

OpenThinRDP also builds as an SD card image for the **Raspberry Pi 4** (Model B, 2 GB or more; the Pi 400 and the
CM4 use the same chip). It is the same system as on a PC (the kiosk, the settings dialog, the management folder,
signed updates, FreeRDP with UDP), on Debian 13 arm64 with the kernel and boot firmware of Raspberry Pi (from
[their archive](https://archive.raspberrypi.com/debian/); everything else is Debian's). There is no installer: the
image is written to an SD card (or a USB disk) and boots as an installed system.

**Status: built and tested in emulation (QEMU), not yet on a real board.** What still needs a board is listed at the
end ([First test on a board](#first-test-on-a-board)).

## Building

On a Linux PC (or VM) with Docker or Podman able to run privileged containers, the arm64 emulation of `qemu-user`
and about 10 GB of disk:

```
sudo apt install qemu-user-binfmt        # Debian 13 / Ubuntu; check: grep flags /proc/sys/fs/binfmt_misc/qemu-aarch64 (F)
image/build-rpi.sh [site folder]          # the same site folder as the ISO (image/site, else image/site.example)
```

Result: `out/openthinrdp-<version>-rpi-arm64.img.gz`, its `.sha256`, and `.packages.txt` (the package list of the
image). The build takes about 35 minutes on a 4-core VM (most of it the packages' maintainer scripts under
emulation); an arm64 machine (an arm64 server, a Pi 5) runs it natively. The image is about 540 MB compressed,
2.8 GB written, and holds a 1.7 GB system.

If a build fails with "Exec format error" halfway, the arm64 emulation disappeared under it: a privileged container
that boots systemd (`docker run --privileged ... /sbin/init`) re-registers the binfmt entries of the whole host when
it starts, and arm64 programs no longer start (the labs of `tests/` mask that unit). `sudo systemctl restart systemd-binfmt` (or reinstalling
`qemu-user-binfmt`) brings the entry back if it is gone; then build again.

The image needs the arm64 build of the FreeRDP of
`image/freerdp/freerdp.conf`. `build-rpi.sh` downloads it when `image/freerdp/SHA256SUMS.arm64` names an archive of the release, otherwise it builds it first:

```
ARCH=arm64 image/freerdp/build-debs.sh    # out/freerdp/<commit>-arm64/, archive out/freerdp/openthinrdp-freerdp-<commit>-arm64.tar
```

The same Debian packaging and pinned commit as amd64, built in an arm64 `debian:trixie` container
(`arm64v8/debian:trixie`, so the local `debian:trixie` image stays amd64). Under emulation it takes about 1.5 hours
on 4 cores (`JOBS=3`) instead of 15-40 minutes; a compile step that could not start because the emulation was
briefly missing (see above) is taken up again where it stopped, up to 3 times. At the end the packages are checked
where they will run: all arm64, installed on a plain Debian 13 arm64 (with trixie-backports, for `libsso-mib0`), and
`xfreerdp3 --buildconfig` shows `WITH_RDPEUDP=ON`. A build whose check failed is kept (`SHA256SUMS.unchecked`, taken
by nothing) and only checked again at the next run. To publish it, attach the archive to the FreeRDP release named in
`freerdp.conf` and put its line in `image/freerdp/SHA256SUMS.arm64`.

The build options of `build.conf` apply as for the ISO (`LOCALE`, `TIMEZONE`, `KEYBOARD`, `ADMIN_PASSWORD_HASH`,
`INCLUDE_BROWSER`, `EXTRA_FIRMWARE`), with two differences: `FIRMWARE` is about PCs and is ignored
(the Pi's own firmware is always there), `AUTO_INSTALL` has nothing to do (no installer).

### How the image is made

`image/build-rpi.sh` runs `image/rpi/inside.sh` in a privileged `debian:trixie` (amd64) container:

1. **mmdebstrap** installs Debian 13 arm64 into a folder with the packages of `image/base.list` and
   `image/packages.list` as they read on arm64, no recommended packages, the same dpkg filter as the ISO (no
   documentation or translations): `otr_rootfs` of `image/common.sh`, the very steps of the ISO. Only the maintainer
   scripts of the packages run emulated; downloads, unpacking and compression run at full speed.
   The kernel and the boot firmware come from Raspberry Pi's archive, with their key (checked by its fingerprint) and
   apt preferences that take nothing else from there (`rootfs/opt/openthinrdp/rpi/`). Their kernel, not Debian's,
   because its `vc4` driver has a correction Debian's lacks ("drm/vc4: hvs: Defer dlist slots deallocation"): without
   it the hardware pointer of the screen fills part of it with noise for a moment.
2. `image/customize.sh` adds OpenThinRDP (rootfs, site folder, branding, boot splash, FreeRDP) and runs
   `image/chroot.sh` (accounts, services, language, security updates, boot splash, initramfs), and for a Raspberry Pi
   `image/rpi/customize.sh`: partitions by label, `config.txt` and `cmdline.txt` (`otr/rpi.py`), the first-boot growth
   of the root partition.
3. The two partitions are made **from the folder**, without loop devices or mounts: `mkfs.vfat` + `mcopy` for the
   firmware partition, `mke2fs -d` for the root file system, written into an MBR disk image with `sfdisk` and
   `dd`, then `pigz` (gzip, which Windows reads by itself).

Why this and not vmdb2 or debos: one shell script, the steps and the package
list of the ISO; mmdebstrap is the tool Debian's own Raspberry Pi images
([image-specs](https://salsa.debian.org/raspi-team/image-specs)) use under vmdb2, without vmdb2's YAML and its loop
devices and mounts (which need care inside containers); debos needs KVM (fakemachine) or its own workarounds in a
container. Everything here is in Debian 13 (`mmdebstrap`, `dosfstools`, `mtools`, `e2fsprogs`, `fdisk`).

### The package list

`image/packages.list` is one list for both architectures: packages of one architecture only are between
`#if ARCHITECTURES <arch>` and `#endif` (beside it, `image/base.list` holds what only a new image needs said). PC-only: GRUB, shim, the Intel video driver and `vainfo`, the Intel/AMD graphics and sound
firmware, Intel Wi-Fi firmware. Raspberry Pi only: `linux-image-rpi-v8` (Pi 4), `linux-image-rpi-2712` (Pi 5),
`raspi-firmware`, `firmware-brcm80211` (the board's Wi-Fi). Everything else (X, the kiosk, PipeWire, smart cards, network, VPN, TPM libraries, Realtek
USB network firmware) is the same; Chromium is in Debian for arm64 too.

## Writing and first boot

The simple way is **OpenThinRDP Manager** (Devices > the site > Add devices) or **OpenThinRDP Assistant**: choose
Raspberry Pi 4 and the card, and it is written with the settings of the site, or of your PC, on it. An SD card of 8 GB or
more, or a USB disk.

By hand, with any raw image writer: Raspberry Pi Imager ("Use custom"), balenaEtcher, or
`gzip -dc openthinrdp-*.img.gz | sudo dd of=/dev/sdX bs=4M conv=fsync`; the device then asks for its settings. Put the
card in the Pi, connect the monitor (the HDMI port next to the USB-C power, HDMI 0), keyboard, mouse and network, power on.

- The firmware partition (`RASPIFIRM`, FAT32, 512 MB) holds what the Pi's boot firmware reads: `start4.elf`,
  `config.txt`, `cmdline.txt`, the device trees and overlays, the kernels and their initramfs (`kernel8.img` for the
  Pi 4, `kernel_2712.img` for the Pi 5). `raspi-firmware` copies kernels, initramfs and device trees there again at
  every kernel update; `config.txt` and `cmdline.txt` stay as they are (a line added by hand is kept).
- A partition of 16 MB of type `da`, first on the card and third in the table, holds the settings the manager or the
  Assistant wrote (`otr/install/site.py`, the same files as on the stick of a PC). The first start takes them, and takes them
  again only when they change.
- The root partition (`RASPIROOT`, ext4) is just larger than the system in the image; at the first boot
  `openthinrdp-growroot` grows it to the whole card (online, a few seconds) and turns itself off.
- Then it is a new device as on a PC: its name becomes `thinclient-<end of the MAC address>`, and it asks what it
  needs at its first start (or shows the sign-in form, with a `site.conf` that sets the broker).
- Network names are `eth0` / `wlan0` (`net.ifnames=0` in `cmdline.txt`), which the kiosk handles like the
  `en*` / `wl*` names of a PC.

## Updates

Signed update packages work the same way and are the same packages for PCs and Pis:

- `make-update.sh -f` ships the FreeRDP of every architecture that is built: `debs/amd64/` (needed) and
  `debs/arm64/` when `out/freerdp/<commit>-arm64/` exists (otherwise it says so, and arm64 devices keep the FreeRDP
  they have). Packages given with `-d` go in `debs/`.
- `install.sh` (it travels with the package, so devices of any older version run the new one) takes from
  `debs/` and `debs/<architecture>/` only the `.deb` files built for the device's architecture
  (`dpkg --print-architecture`) or for `all`, and installs only the packages of `packages.<architecture>`,
  which `make-update.sh` writes from `image/packages.list`. A Pi never tries an amd64 package, a PC never tries `raspi-firmware`.
- Going back to an older version (`UPDATE_TO`, `run updates.main install <version> downgrade`) puts back the FreeRDP of
  that package by the same rule.
- Kernel and boot firmware come from Raspberry Pi and follow with the security updates (`SECURITY_UPDATES=on`);
  nothing else is ever installed from their archive.
- A device with Debian's kernel (versions up to 0.5.0) moves to Raspberry Pi's with the update (`otr/rpi.py`). It
  needs to reach `archive.raspberrypi.com`. The firmware partition is touched only once the packages are installed, and
  `config.txt` is written last: should something fail, the device starts as before, the update is noted as missing
  packages and the move is tried again every hour. Once the device has started with the new kernel, the next security
  updates remove Debian's. A new kernel that does not start needs the card written again.

## What is different from a PC

Read and checked for x86 assumptions: every script of `rootfs/`, the image hook, `install.sh`.

| Area | PC | Raspberry Pi |
|---|---|---|
| Boot | UEFI, shim, GRUB; `otr/boot_menu.py` makes the GRUB menu silent and the initramfs smaller (`MODULES=dep`) once | Pi firmware, no GRUB: that part of the start is skipped; the silent command line is built into the image; the initramfs stays Debian's (`MODULES=most` with every DRM driver for the splash), so the same card boots from SD or USB |
| Secure Boot | signed shim/GRUB/kernel | none (the firmware of the Pi 4 boots whatever is on the card) |
| TPM | secrets of the device sealed in the TPM | no TPM: `SECRETS=file (no TPM)`, root-only files, readable by anyone who takes the SD card out (see below). Nothing waits for a TPM at boot: the device waits for the TPM driver only when the firmware declares a TPM in its ACPI table `TPM2`, and a Pi has no ACPI. A TPM 2.0 add-on board (SPI, a `dtoverlay` line in `config.txt`) is not covered: its driver may load after the device has looked (`otr/vault.py`); untested |
| Boot splash | Plymouth in the initramfs, rebuilt when the site's splash changes | the same; the Pi image counts as installed (it has its own initramfs) |
| Scheduled power on (`POWER_ON_TIME`) | RTC wake alarm | the Pi 4 has no RTC: the device logs once "no RTC alarm" and only the scheduled power off works. The clock starts from the last saved time until NTP answers |
| Wake-on-LAN | `99-default.link.d/openthinrdp.conf` (systemd) | the Pi 4 cannot be woken from power off: the setting does nothing harmful (only what the driver offers) |
| Video decoding | VA-API on Intel (`intel-media-va-driver`) | none (see [Performance](#performance)) |
| USB disk of the system | — | a Pi often boots from a USB disk: the kiosk never passes the disk the system runs from to Windows (also with `USB_MODE=all` or in `USB_REDIRECT`), and after a change of the settings only storage mounted in `/media` is unmounted (`otr/usb/mount.py`), never `/boot/firmware` of a Pi booting from USB. The same protects the live system of the ISO running from a stick |
| Display | the driver of the GPU | `vc4` (display) and `v3d` (3D) are two DRM devices: `30-openthinrdp-vc4.conf` makes X use `vc4` (as Raspberry Pi OS does). CMA 256 MB for the display buffers (`cma-256`: the default is short for 4K or two monitors) |
| 802.1X (`DOT1X`), enterprise Wi-Fi | `wpa_supplicant -D wired` on each wired adapter, `nl80211` for Wi-Fi | the same: the Pi's Ethernet is `eth0` (a wired adapter for the settings and 802.1X) and its Wi-Fi `wlan0` (`brcmfmac`, firmware in `firmware-brcm80211`); `openssl` and `wpasupplicant` are in the arm64 list too. Untested on a board |
| `/dev/ttyS0` as COM1 | the PC's serial port | on the Pi `ttyS0` is the serial console (pins 8/10): the console of the device is never given to the session |

**Physical security.** On a PC the TPM keeps the management folder password, the Wi-Fi key and the SSH host keys
away from whoever takes the disk out. A Pi has no TPM and its SD card comes out in a second: anyone holding the card
reads those secrets. Give the management folder account the least rights (as for any image: it can only write the
folder), prefer an 802.1X/WPA2-Enterprise or a separate Wi-Fi for the Pis, and keep them where the card cannot be
taken unseen (a case with the slot covered).

## Performance

A Pi 4 has four Cortex-A72 cores at 1.5-1.8 GHz. RDP graphics are decoded **on the CPU**:

- OpenThinRDP's default graphics (`RDP_GFX=progressive,AVC420:off,AVC444:off`: RemoteFX progressive, no H.264) are
  decoded by FreeRDP's own codecs; the arm64 build has `WITH_SIMD=ON` (FreeRDP's NEON code paths for colour
  conversion and the RemoteFX transforms). Office work on one 1080p monitor is the expected use.
- **No hardware H.264 decoding with FreeRDP on a Pi.** The Pi 4 has an H.264 decoder (1080p60), which Raspberry Pi's
  kernel drives (`bcm2835-codec`, V4L2 memory-to-memory), but FreeRDP cannot use it: the arm64 build has
  `WITH_VIDEO_FFMPEG=ON`, `WITH_OPENH264=OFF`, `WITH_FFMPEG_HWACCEL=OFF`, `WITH_VAAPI=OFF`, so H.264 is decoded by
  FFmpeg in software, and FreeRDP's FFmpeg hardware path (experimental, off in Debian's build and ours) knows VAAPI,
  VDPAU, CUDA, DRM and the like, not V4L2 memory-to-memory decoders. The Pi 5 has no H.264 decoder at all (only HEVC,
  which RDP does not use). So keep H.264 (AVC420/AVC444) off on Pis, as it is by default; AVC444 is two H.264 streams
  per frame.
- Video in the session (a video call, a YouTube page) is decoded on the server and re-encoded for RDP: the Pi pays
  for the RDP codec, not for the video. Expect fewer frames per second than on an x86 thin client with full-screen
  video, and check `/network:auto`'s adaptation on the first test (see the checklist).
- Two 4K monitors are beyond what a Pi 4 does comfortably; one 1080p or 1440p monitor is the safe target.

## Raspberry Pi 5

The image carries Raspberry Pi's kernel for the Pi 5 too (`linux-image-rpi-2712`: the RP1 chip with its Ethernet and
USB), and the Pi 5's boot loader picks it by itself. **No Pi 5 has run it yet**: a report is welcome. The Pi 5 also has
an RTC (with its battery), so `POWER_ON_TIME` might work there.

## Tested in emulation

`tests/rpi-qemu.sh` boots the image without a board: the same SD card image, kernel, initramfs and command line
(`cmdline.txt` of its firmware partition), on QEMU's arm64 `virt` machine with a virtio disk, network and screen:

```
tests/rpi-qemu.sh start out/openthinrdp-<version>-rpi-arm64.img.gz /tmp/rpi 4    # a "card" 4 GB larger than the image
tests/rpi-qemu.sh shot /tmp/rpi /tmp/rpi/screen.png
tests/rpi-qemu.sh ssh /tmp/rpi <key> systemctl --failed                           # with SSH=on and the key in the site
tests/rpi-qemu.sh stop /tmp/rpi
```

What emulation cannot show: the Pi's firmware and its reading of `config.txt`, the SD card controller, HDMI (`vc4`),
the Pi's USB and Ethernet controllers, the Wi-Fi chip, audio, and the speed (TCG emulation is far slower than the
board). QEMU's `raspi4b` machine emulates the SoC but not its PCIe (no USB), Ethernet or a display that Debian's
kernel can drive, so it adds little.

## First test on a board

1. Write the image to an SD card, boot with the monitor on HDMI 0, a USB keyboard and mouse, Ethernet.
2. The boot splash (not systemd's messages), then the first questions without a black screen in between: note the
   time from power on to the first one. A black screen at the first boot is a bug to report.
3. `SSH=on` + your key (or the Terminal of the dialog and `su otradmin`), then:
   `df -h /` (the root partition grew to the card), `systemctl --failed` (nothing),
   `journalctl -b -p err`, `cat /boot/firmware/cmdline.txt`, `ls /dev/dri` (card0/card1 and renderD128),
   `grep -i -E "vc4|v3d|glamor" /var/log/Xorg.0.log` (X on vc4 with glamor), `cat /run/openthinrdp-status.txt`.
4. A session: sign in through the broker with UDP (`TRANSPORT=auto`), check `TRANSPORT=... (in use: udp)` in the
   status, move windows, scroll a long document, play a video in the session; watch `top` (FreeRDP's CPU) on SSH.
5. Two monitors (both HDMI ports), a 4K monitor if there is one.
6. USB: a stick (drive in Windows), a smart card reader, a headset (audio both ways), a webcam (`/dev/video*`, shown in Windows).
7. Sound out of HDMI and of the 3.5 mm jack (`snd-bcm2835`): check that PipeWire shows both.
8. Wi-Fi (`WIFI=on`), and a boot from a USB disk instead of the SD card (the same image).
9. An update package made with `make-update.sh -f` (with the arm64 FreeRDP built): it installs, FreeRDP is updated
   to the arm64 build, and the device keeps working after a reboot. A kernel update: the new kernel lands on
   the firmware partition and boots. A device with 0.5.0 updated: it starts with Raspberry Pi's kernel (`uname -r` ends
   in `+rpt-rpi-v8`).
10. Power: a clean shutdown from the kiosk, and the scheduled power off.
