# Which OS for a used thin client? Dell Wyse 5070, HP t630, t640, Fujitsu Futro S740

**Bought a thin client for little, and its licence stayed with the old owner? Give it an OS that never expires.**

Used thin clients sell for little once companies replace them, and they are quiet, small and frugal: good
Remote Desktop terminals for an office or for home. Often they come without their operating system, or with a
licence that ended with the old owner (ThinOS, IGEL OS, HP ThinPro). OpenThinRDP is a free thin client OS for
them: install it from a USB stick and the device starts straight into a Windows Remote Desktop sign-in, with no
licence per device.

- [Will my thin client run it?](#will-my-thin-client-run-it)
- [Model by model](#model-by-model)
- [How to install it](#how-to-install-it)
- [Which one to buy](#which-one-to-buy)

## Will my thin client run it?

Yes if it has a **64-bit x86 CPU** (Intel or AMD), **2 GB of RAM** and **4 GB of storage** (none to run it live from a
USB stick). That covers nearly every x86 thin client sold since about 2014. Drivers are not a worry: the system has
the complete Debian 13 kernel and every Debian firmware package ([hardware](../hardware.md)).

Not supported: ARM thin clients, and older ones with a 32-bit only CPU, which Debian 13 no longer runs on.

The quickest test is to start it **live** from a USB stick: nothing is written to the disk, and the hardware test
shows the network card, the address and whether your Windows server answers.

## Model by model

What each common model is like to buy and to use. Which ones have already been seen running it, and how far, is in
the [hardware list](../hardware.md#models-by-brand), kept up to date from the anonymous counts; tried one? A line in
the [discussions](https://github.com/OpenThinRdp/openthinrdp/discussions/3) adds it.

| Model | CPU | Notes |
|---|---|---|
| **Dell OptiPlex 3000 Thin Client** | Intel Pentium Silver / Celeron | the newest of the list (2022), the model our own fleet runs |
| **Dell Wyse 5070** | Intel Celeron J4105 / Pentium J5005 | the most common used thin client; RAM and M.2 SATA storage can be upgraded |
| **Dell Wyse 5060** | AMD GX-424CC | older and slower, fine for office work |
| **Dell Wyse 5470** | Intel Celeron | the mobile and all-in-one Wyse: a thin client with its own screen |
| **Dell Wyse 3040** | Intel Atom x5-Z8350, 2 GB soldered | at the minimum for memory (2 GB, soldered); its 8 GB eMMC is enough to install since 0.4.3 |
| **HP t630** | AMD GX-420GI | two RAM slots and M.2 storage, quiet, no fan |
| **HP t640** | AMD Ryzen R1505G | the fastest of this list, the one for video calls and several monitors |
| **HP t540** | AMD Ryzen R1305G | the smaller sister of the t640 |
| **HP t620 / t520** | AMD GX series | older, fine for office applications |
| **Fujitsu Futro S740** | Intel Celeron J4105 | popular in Europe, one RAM slot, M.2 SATA |
| **Fujitsu Futro S920 / S940** | AMD GX / Intel Celeron | as above |
| **Lenovo ThinkCentre M625q, IGEL UD3** | 64-bit x86 | the x86-64 models; IGEL hardware loses its IGEL licence, not its use |
| **Any office mini PC** | 64-bit x86 | Lenovo ThinkCentre Tiny, HP EliteDesk Mini, Dell OptiPlex Micro: more than enough |

Some of them ship with less storage than 4 GB in their smallest version: run them live from a USB stick or put in a
bigger module.

## How to install it

1. **Make the USB stick.** At home: the [manager in **Home**](pc-setup.md) on the Windows PC you want to reach writes
   it, set to connect to that PC. A company: the [manager](https://openthinrdp.com/manager.html) writes it with the settings of your
   site. By hand: write the [ISO](https://github.com/OpenThinRdp/openthinrdp/releases/latest) with Rufus (DD mode), balenaEtcher or `dd`.
2. **Start from the stick.** Usual keys at power on: Dell Wyse F12 (setup F2), HP F9 (setup F10), Fujitsu F12
   (setup F2). Enable USB boot in the setup if the stick is not listed. A Wyse that ran ThinOS often has a BIOS
   password set by its old owner; Dell's support documents the factory one.
3. Try it **live**, then choose **Install**: it shows the disk it will erase and asks first.
4. Sign in (with a stick written by hand, first set your Windows PC or your RD Connection Broker).

Coming from Dell ThinOS with many devices: [replacing Dell ThinOS](replace-dell-thinos.md). Coming from an old
PC rather than a thin client: [turning an old PC into a thin client](old-pc-thin-client.md).

## Which one to buy

- **For office work and Remote Desktop**: any of the list. RDP draws the screen on the server; the terminal only
  shows it, so a Celeron is enough.
- **For video calls, video and two large monitors**: a newer CPU helps (HP t640, Wyse 5070 Pentium, OptiPlex 3000).
- **Wi-Fi**: many used thin clients come without the Wi-Fi card. A USB Wi-Fi adapter that works on Debian works here.
- **Storage**: 4 GB is enough to install (since 0.4.3); 8 GB or more leaves room for updates and the way back.
