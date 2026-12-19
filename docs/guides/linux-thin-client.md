# Linux thin client OS: the free and open source options compared

**A Linux thin client OS turns a PC or a thin client into a terminal for remote desktops.** It boots fast, runs no
local applications and updates as one piece. OpenThinRDP is one, built on Debian 13 for Windows Remote Desktop: free,
open source, and the first open source thin client with RDP over UDP. This page compares it with the other Linux
options as they stand in December 2026.

- [The Linux thin client options](#the-linux-thin-client-options)
- [What to look for](#what-to-look-for)
- [Why OpenThinRDP is built on Debian](#why-openthinrdp-is-built-on-debian)
- [Questions](#questions)

## The Linux thin client options

| | Kind | Cost | Protocols | Status (December 2026) |
|---|---|---|---|---|
| **OpenThinRDP** | ready OS, installed or live, Debian 13 | free, open source | RDP, with UDP on by default | active, releases every few weeks |
| **openthinclient** | network boot from an openthinclient server, Debian 13 | Community edition free up to 24 devices | many | active ([2603](https://www.channelpartner.de/article/4148532/openthinclient-2603-mehr-kontrolle-mehr-sicherheit-mehr-leistung.html)) |
| **IGEL OS** | commercial OS, IGEL UMS server | subscription per device | many | active ([IGEL OS alternative](igel-alternative.md)) |
| **Stratodesk NoTouch** | commercial OS | licence per device | many | part of IGEL since May 2025 |
| **eLux** | commercial OS | licence | many | part of Citrix since January 2025 ([Citrix](https://www.citrix.com/news/announcements/jan-2025/citrix-announces-acquisition-of-unicon.html)) |
| **ThinStation** | a toolkit: you build your own image, often network boot | free, open source | many | last release 6.3.2, October 2024 ([releases](https://github.com/Thinstation/thinstation/releases)) |
| **Porteus Kiosk** | kiosk OS, browser first, a ThinClient edition | see its site | RDP among others in the ThinClient edition | weekly updates, last numbered release 2023 ([news](https://porteus-kiosk.org/news.html)) |
| **A desktop Linux with Remmina** | Mint, Ubuntu or Debian, set up by hand | free | many | as the distribution |

The commercial ones fit fleets on Citrix or Omnissa Horizon with a support contract. For a network built on Windows
Remote Desktop, a free OS that does RDP well is usually enough, and it costs nothing per device.

## What to look for

- **RDP over UDP.** The FreeRDP of the distributions is built with the UDP transport switched off, so Remmina and
  most Linux clients run Remote Desktop over TCP, which freezes on lossy Wi-Fi and VPNs. OpenThinRDP ships FreeRDP with
  UDP on ([measurements](../udp.md)).
- **A kiosk that is really locked.** No desktop, no menus, no text consoles; a sign-in form that never retries a
  wrong password (accounts stay unlocked); reconnection after a network drop but not after a sign out.
- **Management without a server.** openthinclient and IGEL need their own server. OpenThinRDP reads its settings
  from a shared folder that every Windows network already has, and a free Windows manager shows the whole fleet.
- **Updates you control.** One signed package, tried on a few devices first, and a way back in one click.
- **Hardware.** Any 64-bit x86 PC or thin client with 2 GB of RAM, UEFI or BIOS, with every driver and firmware of
  Debian 13 ([hardware](../hardware.md)), and a new Raspberry Pi 4 image.
- **Network boot or local install.** Network boot (openthinclient, ThinStation) keeps devices diskless but needs a
  boot server; OpenThinRDP installs on the device or runs live from a USB stick, and network boot is on its list of
  what comes next.

## Why OpenThinRDP is built on Debian

Debian is stable, has security updates for years and every driver and firmware package. On top of it the kiosk is
a few shell scripts you can read in `rootfs/opt/openthinrdp`. Debian security updates install by themselves; FreeRDP
comes with OpenThinRDP releases, tested on real devices first, so a new FreeRDP version never changes a fleet behind
its back ([why it is built this way](../features.md#why-it-is-built-this-way)).

## Questions

### Which Linux thin client OS is free for a company?

OpenThinRDP is free for any number of devices, with no account. ThinStation is free too, as a toolkit you build
yourself. openthinclient's Community edition is free up to 24 devices.

### Can I just use Ubuntu with Remmina?

For one or two PCs whose users also need local programs, yes. For a fleet of Remote Desktop clients it means locking
down a desktop by hand, no RDP over UDP and no central management
([OpenThinRDP compared](../alternatives.md#linux-mint-ubuntu-or-debian-with-remmina)).

### Which hardware should I buy?

A used thin client such as the Dell Wyse 5070 or an HP t630: little money, a few watts, no fan
([which one](used-thin-client.md)).

*Facts about other projects and products from the public pages linked above, checked on 19 December 2026;
corrections are welcome in the [discussions](https://github.com/OpenThinRdp/openthinrdp/discussions).*
