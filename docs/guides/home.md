# OpenThinRDP at home: any computer as a terminal for your Windows PC

**Take any computer, old or new, and make it the screen and keyboard of the PC you already have, set up by itself with the free [OpenThinRDP Manager in Home](pc-setup.md).**

OpenThinRDP runs on any PC, old or new: a laptop, a desktop, a mini PC or a thin client, and on a Raspberry Pi 4. It turns it into a terminal for the Windows computer you already
have: a desktop PC in the study, a virtual machine on Hyper-V or Proxmox, the PC at the office. You sign in and get
your Windows desktop with sound, microphone, webcam and USB keys; nothing is kept on the terminal.

No domain, no server, no subscription. At the first start choose your language and keyboard, then **Workgroup**, and
fill in two fields.

- [Set up in two minutes](#set-up-in-two-minutes)
- [It feels like a computer of your own](#it-feels-like-a-computer-of-your-own)
- [From outside, with Tailscale](#from-outside-with-tailscale)
- [Try it without touching the disk, keep it if you like it](#try-it-without-touching-the-disk-keep-it-if-you-like-it)
- [What you need to know](#what-you-need-to-know)

## Set up in two minutes

1. On the Windows PC you want to reach, download the **[OpenThinRDP Manager](pc-setup.md)**, start it (nothing to
   install) and choose **Home**. In **This PC**, **Fix everything** turns on Remote Desktop and what it needs (Windows
   Pro, Enterprise or Education).
2. Plug in a USB stick, press **Create the stick for this PC** and then **Write the stick**: it is written already set
   to connect to this PC.
3. Start the computer that will be your terminal from the stick.
4. Sign in with your Windows user. With a Microsoft account: its email address and password (the Windows Hello PIN
   is not accepted by Remote Desktop).

> Were you using OpenThinRDP Assistant? It is now the manager in **Home**: the same checks, the same stick.

**Without the manager** (for example the desktop is a virtual machine): turn on Remote Desktop in Windows
(*Settings > System > Remote Desktop*), write the [ISO](https://github.com/OpenThinRdp/openthinrdp/releases/latest) to a USB stick (Rufus,
balenaEtcher or `dd`), start your terminal computer from it, choose **Workgroup (no domain)** and pick your PC from the
list: OpenThinRDP finds the computers of your network with Remote Desktop on.

Not connecting? [Can't connect?](cant-connect.md) goes through every case.

## It feels like a computer of your own

- **Password remembered**: at power on your desktop opens by itself. Kept in the TPM when the computer has one.
- **Your PC switched off? It is switched on**: OpenThinRDP learns its network card at the first sign-in and wakes it
  up with Wake-on-LAN, then connects as soon as Windows answers.
- **More than one computer**: the PC in the study and a virtual machine, chosen at sign-in.
- **Bluetooth**: headsets, keyboards and mice paired from the settings.
- **A browser only if you want one**: none is installed until you turn on a web page, then only the one you choose
  (Chromium, Firefox, Brave, Chrome or Edge), kept up to date.

## From outside, with Tailscale

Turn on Tailscale in the settings: the terminal shows a link, open it on your phone and sign in with your Tailscale
account. From then on the terminal reaches your PC at home from anywhere, without opening ports on the router.
Tailscale is free for personal use, and it is installed on the terminal only when you turn it on.

## Try it without touching the disk, keep it if you like it

- **The USB stick keeps your settings**: started from a stick, OpenThinRDP makes room for them on the stick itself,
  as other live systems do. Updates, Wi-Fi and your settings stay from one start to the next.
- **Install it alongside Windows**: on a laptop that still has Windows, shrink the Windows partition (*Disk
  Management > Shrink Volume*) and choose *Install alongside Windows*: the boot menu offers both, nothing is erased.
- **Or install it on the whole disk**: the computer starts in a few seconds and keeps itself up to date.

## What you need to know

- **The computer**: 64-bit (x86) with 2 GB of RAM, or a Raspberry Pi 4; and a USB stick (an SD card for the Raspberry Pi). 32-bit computers do not run it. Installing needs 4 GB of storage, running from the stick none.
- The Windows you connect to must accept Remote Desktop: Windows Home does not (Pro, Enterprise, Education and
  Windows Server do). A virtual machine usually already does.
- Wake-on-LAN works when the PC's network card and BIOS allow it, over a cable. A PC on Wi-Fi can rarely be woken.
- Your remembered password is sealed in the TPM when the terminal has one; on a computer without a TPM, or on a USB
  stick, it is kept on the device, readable by its administrator only. If someone else can take your stick, leave
  *Remember password* off.
- What only some people use (the browser, Tailscale, Bluetooth) is installed the first time you turn it on, so the
  terminal needs the Internet that first time.
- Chrome and Edge exist for PCs only; on a Raspberry Pi choose Chromium, Firefox or Brave.

Your phone or tablet as a terminal too: [OpenThinRDP for Android](https://openthinrdp.com/android.html).

More: [Remote Desktop from Linux, and Windows Home](linux-thin-client.md#from-a-linux-desktop-freerdp-or-remmina),
[a Raspberry Pi as the terminal](raspberry-pi-thin-client.md).

Questions and ideas: [Discussions](https://github.com/OpenThinRdp/openthinrdp/discussions).
