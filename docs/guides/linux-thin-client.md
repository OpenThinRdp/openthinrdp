# Linux thin client OS: the free and open source options compared

**A Linux thin client OS turns a PC or a thin client into a terminal for remote desktops.** It boots fast, runs no
local applications and updates as one piece. OpenThinRDP is one, built on Debian 13 for Windows Remote Desktop: free,
open source, and the first open source thin client with RDP over UDP. This page compares it with the other Linux
options as they stand in December 2026.

- [The Linux thin client options](#the-linux-thin-client-options)
- [What to look for](#what-to-look-for)
- [Why OpenThinRDP is built on Debian](#why-openthinrdp-is-built-on-debian)
- [From a Linux desktop: FreeRDP or Remmina?](#from-a-linux-desktop-freerdp-or-remmina)
- [Why is Remote Desktop slow from Linux?](#why-is-remote-desktop-slow-from-linux)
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

## From a Linux desktop: FreeRDP or Remmina?

To open Windows from a Linux computer you also use for other things, the engine is the same, FreeRDP; what changes
is how much is done for you.

| | FreeRDP (`xfreerdp3`, `sdl-freerdp3`) | Remmina | OpenThinRDP |
|---|---|---|---|
| What it is | the RDP client, from the command line | a desktop application with saved connections | a whole system that starts straight into the Windows sign-in |
| For | one Linux user who wants control | a Linux desktop that sometimes opens Windows | computers whose only job is Windows |
| RDP over UDP | built switched off in the released versions | as its FreeRDP | on, falls back to TCP |
| RD Connection Broker, RDS, VDI | by hand, with options | partly | built in: broker, collections, Kerberos, RD Gateway |
| Locked down for users | no | no | kiosk: no desktop, no terminal |
| Many computers | one by one | one by one | a shared folder, signed updates with pilot devices |

On a Linux PC used for other things too, **Remmina** is the simple choice. On a computer that should only open
Windows, see [the FreeRDP kiosk, ready](freerdp-kiosk.md).

## Why is Remote Desktop slow from Linux?

1. **TCP on a line that loses packets** (Wi-Fi, VPN, a busy link). Windows' own client switches to UDP; Linux clients
   on a released FreeRDP stay on TCP, which stops at every lost packet. With UDP, at 50% loss we measured 19-21 frames
   per second, where TCP was down to 0.6 at 20% ([measurements](../udp.md#on-a-lossy-line)).
2. **Graphics mode**: without the GFX pipeline (`/gfx`) the screen goes as plain bitmaps. OpenThinRDP uses it, with
   the progressive codec that keeps text sharp on servers without a GPU (`RDP_GFX`).
3. **The packaging**: a Flatpak or Snap of Remmina can be slower than the native package.
4. **The server**: a busy session host or VM is slow from any client; the [manager's health check](https://openthinrdp.com/manager.html)
   shows it.

## Questions

### Which Linux thin client OS is free for a company?

OpenThinRDP is free for any number of devices, with no account. ThinStation is free too, as a toolkit you build
yourself. openthinclient's Community edition is free up to 24 devices.

### Can I just use Ubuntu with Remmina?

For one or two PCs whose users also need local programs, yes. For a fleet of Remote Desktop clients it means locking
down a desktop by hand, no RDP over UDP and no central management
([OpenThinRDP compared](../alternatives.md#linux-mint-ubuntu-or-debian-with-remmina)).

### Can I connect to Windows Home?

No: Windows Home cannot be connected to with Remote Desktop, from any client. Windows Pro, Enterprise, Education and
Windows Server can (*Settings > System > Remote Desktop*); Home becomes Pro from *Settings > System > Activation*.

### Which hardware should I buy?

A used thin client such as the Dell Wyse 5070 or an HP t630: little money, a few watts, no fan
([which one](used-thin-client.md)).

*Facts about other projects and products from the public pages linked above, checked on 19 December 2026;
corrections are welcome in the [discussions](https://github.com/OpenThinRdp/openthinrdp/discussions).*
