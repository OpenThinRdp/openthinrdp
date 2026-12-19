# Which PCs and thin clients run OpenThinRDP?

Any 64-bit x86 PC or thin client with 2 GB of RAM: an old office PC or laptop, a mini PC, a used Dell Wyse 5070,
HP t630 or t640, Fujitsu Futro S740. Model by model: [which OS for a used thin client](guides/used-thin-client.md).

## Drivers: all of Debian's

OpenThinRDP is light because it runs no desktop, not because drivers were left out. The downloadable ISO carries
the **complete Debian 13 kernel (Linux 6.12) with every driver module, and every firmware package Debian has**
(`firmware-linux-nonfree`, `firmware-realtek`, `firmware-iwlwifi`, `firmware-atheros`, `firmware-brcm80211`,
`firmware-mediatek`, `firmware-amd-graphics`, `firmware-intel-graphics`, `firmware-sof-signed` and the others: the
`FIRMWARE=all` build of [building.md](building.md)). A network card, Wi-Fi adapter or graphics chip that works with
Debian 13, or with the Ubuntu and Linux Mint releases of the same period, works the same here. Only an image you
build yourself with `FIRMWARE=thinclient` keeps just the usual thin client firmware, to save about 600 MB.

An installed device keeps only the firmware **its own** hardware uses (0.4.3). The ISO holds the firmware in a
file of its own (`live/firmware.squashfs`, about half of the system): the live system uses all of it, the installer
copies the rest of the system to the disk and then, from that file, only the firmware of the devices it finds, plus
that of USB network and Wi-Fi adapters (Realtek, MediaTek, the older Atheros sticks) and the small odds and ends of
`firmware-misc-nonfree` (USB serial adapters, card readers). That is a few hundred MB instead of 1.1 GB, which
matters on a 4 GB flash disk (#271). A device installed before 0.4.3 removes the firmware of hardware it does not
have once, about 5 minutes after the first start with 0.4.3. Hardware added later (a PCIe card, a disk moved to another PC) is
covered: when the kernel asks for firmware the disk does not have, its package comes from the Debian mirror (with a
network and room on the disk; the event log says so, and the hardware works from the next start). Firmware an
administrator removed by hand is never installed again by itself. The live system keeps everything.

The quickest way to know: start the ISO **live** from a USB stick. Nothing is written to the disk, and the
diagnostics (ℹ on the sign-in screen) show the network card, the address and whether the brokers answer.

## Requirements

| | |
|---|---|
| CPU | 64-bit x86 (x86-64): Intel, AMD, VIA |
| Firmware | UEFI, with or without Secure Boot, or a legacy BIOS |
| Memory | 2 GB |
| Storage | 4 GB to install (0.4.3: a 300 MB EFI partition and the system, no swap partition: swap is in compressed memory); none to run it live from a USB stick |

## Models by brand

OpenThinRDP already runs on 69 different models of PCs and thin clients, and in every common hypervisor. The status
says what was seen: a **report** is a written test by a user, with what was tried; **works** means a device of that
model reached a Windows desktop, as its [anonymous counts](privacy.md) say, with Wi-Fi and more monitors when they
were in use; **starts** means it started and got a network, without a session yet. Yours is missing? A line in the
[discussions](https://github.com/OpenThinRdp/openthinrdp/discussions/3) (model, how it went) adds it.

The tables below hold the reports; [on the website](https://openthinrdp.com/hardware.html#models-by-brand) they also
hold every model of the anonymous counts with its status, with a search box, and grow by themselves.

### Dell

| Model | Kind | Status |
|---|---|---|
| Dell OptiPlex 3000 Thin Client | thin client | our production fleet: 12 devices, UEFI with Secure Boot, sign-in form about 6 s after the firmware |
| Dell Wyse 5070 Thin Client | thin client | [report](https://github.com/OpenThinRdp/openthinrdp/discussions/3#discussioncomment-20540787) |

### HP

| Model | Kind | Status |
|---|---|---|
| HP t620 | thin client | [report](https://github.com/OpenThinRdp/openthinrdp/discussions/3#discussioncomment-20023449) |
| HP t630 | thin client | [report](https://github.com/OpenThinRdp/openthinrdp/discussions/3#discussioncomment-20311390) |
| HP t730 | thin client | [report](https://github.com/OpenThinRdp/openthinrdp/discussions/3#discussioncomment-20056345) |

### Lenovo

| Model | Kind | Status |
|---|---|---|
| Lenovo ThinkCentre M900 | desktop | [report](https://github.com/OpenThinRdp/openthinrdp/discussions/3#discussioncomment-20388002): two monitors, Jabra speakerphone and headset, Logitech webcam |
| Lenovo ThinkCentre M700 | desktop | [report](https://github.com/OpenThinRdp/openthinrdp/discussions/3#discussioncomment-20452603) |
| Lenovo ThinkPad T460s (type 20F9) | laptop | [report](https://github.com/OpenThinRdp/openthinrdp/issues/264) |

### Virtual machines

| Platform | Kind | Status |
|---|---|---|
| QEMU/KVM, Proxmox (UEFI with Secure Boot) | virtual machine | every release: live system, installation, first update |
| QEMU/KVM, Proxmox (legacy BIOS) | virtual machine | live system and installation |
| Hyper-V | virtual machine | anonymous count |
| VMware | virtual machine | anonymous count |
| VirtualBox | virtual machine | anonymous count |
| Parallels | virtual machine | anonymous count |

## Ready for it: models that meet the requirements

These common used thin clients have a 64-bit CPU, 2 GB of RAM or more and 4 GB of storage or more: everything
OpenThinRDP needs. Running one? A line in the [discussions](https://github.com/OpenThinRdp/openthinrdp/discussions/3)
(model, how it went) moves it to the tables above.

| Family | Examples |
|---|---|
| Dell Wyse | 5060, 5470 |
| HP | t640, t540 |
| Fujitsu Futro | S740, S940, S920 |
| Lenovo, IGEL and others | ThinkCentre M625q, IGEL UD3 (x86-64 models), any office mini PC |

Some of them ship with less storage than 4 GB in their smallest version: run them live from a USB stick or put in a
bigger module.

## Raspberry Pi and other processors

**Raspberry Pi 4** (arm64), new: an SD card image built by `image/build-rpi.sh`
([pre-release](https://github.com/OpenThinRdp/openthinrdp/releases/tag/rpi-test-1)), tested in QEMU arm64 emulation
and ready for its first real boards. What is different from a PC and what to check on the first board: [arm.md](arm.md).

The Raspberry Pi 5 and ARM thin clients come after the Pi 4. Debian 13 runs on 64-bit processors, so the oldest
32-bit only Atom and VIA models stay out.

## Firmware settings (Dell)

- **Wake-on-LAN**: enable "Wake on LAN" and **disable "Deep Sleep Control"**. With deep sleep in S4/S5 the
  network card is off and the magic packet never arrives. The same setting blocks the RTC alarm used by
  `POWER_ON_TIME`.
- **AC Recovery** (Power Management): **On** for a device with `POWER_ON_TIME`. With Off (the default) a device
  that loses power stays off when it comes back, and the alarm of `POWER_ON_TIME` goes with the power: it does not
  wake the next morning. With On it starts when the power comes back; outside its hours OpenThinRDP warns for 60 s
  (with Cancel) and switches off, with the alarm set again. The report of the device says it (`FW_AC_RECOVERY`).
- **USB boot** must be enabled to install from a stick (Integrated Devices).
- On Linux the settings can be changed without entering the setup screen, through `dell-wmi-sysman`
  (`/sys/class/firmware-attributes/dell-wmi-sysman/`), with the BIOS admin password if one is set.

## Monitors

- A monitor switched on after the thin client (or a slow HDMI/DisplayPort link) leaves X without an output:
  the kiosk checks every 2 s and enables it.
- Monitors with a built-in USB hub may expose a "Hub Controller" device: it is kept local.
- Touch monitors stay local and their touches go to Windows as real touch input (`+multitouch`).

## USB devices seen in the field

- Webcams with microphone (UVC + audio): camera through the RDP camera channel, microphone through the RDP audio
  channel (tested with an eMeet Nova and an HD Web Camera 05a3:9331 against Windows 11 and Zoom).
- Signature keys with smart card reader + storage: the reader goes through the smart card channel, the
  storage as a whole device.
- Composite devices that restart in another mode once they see a PC (e.g. tachograph download keys): passed
  with `/usb:auto`, so they are passed again after re-enumeration. Devices plugged in during the session are
  passed only with a FreeRDP that has the `filter:` option of the USB channel (merged upstream after 3.32.1);
  with older versions plug them in before signing in, or list them in `USB_REDIRECT`.
- USB network adapters are never passed (the device would lose its own network).
