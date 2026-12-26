# Getting started: from a USB stick to a managed fleet

Step by step, in the order that works: the management folder, then the free manager, which writes the USB stick for
the devices; try one, install it, and from then on every new device is ready from the stick, or needs only a domain
account. About an hour for the whole path, most of it on the Windows side.

**One computer at home?** You do not need this path: [OpenThinRDP at home](home.md) takes two minutes and no domain.

**What you need**: a Windows Remote Desktop target (an RD Connection Broker with session hosts or a Hyper-V VDI
collection, or a single Windows PC or server), a domain account to sign in with, one 64-bit x86 PC or thin client
with 2 GB of RAM, and a USB stick.

## 1. The management folder (once)

1. Create a share on any file server, e.g. `\\fileserver\thinclients`.
2. Create a **domain account only for the devices**, e.g. `svc-thinclient`, never a person's account: every device
   keeps its password.
3. Permissions: the account reads the folder and writes only in `status\`; administrators have full control. The
   manager checks this and, after asking, sets it (step 2). The rules and why: [management.md](../management.md#account).

## 2. The manager and the stick (on your Windows PC)

1. Download `openthinrdp-manager-<version>.zip` from the
   [latest release of the manager](https://github.com/OpenThinRdp/openthinrdp-manager/releases/latest) and unpack it where only
   administrators can write (a share works: everybody starts the same copy). It updates itself from then on.
2. Start `OpenThinRDP-Manager.exe` and follow the three steps of its welcome: the **management folder**, the **site**
   (at least the broker or Windows PC and the domain, with its full DNS name) and the **installation stick**.
   `OpenThinRDP-Manager.exe -Install` on each PC puts a shortcut with the icon on its desktop.
3. The **stick** is written by the manager (page **Tools**, *Installation stick of the site*): it downloads the official
   signed image, checks it and writes it with the settings of your site. A device started from it needs nothing
   typed: it knows its broker and reaches the management folder by itself.
4. **Check permissions** (top bar): it lists what is wrong for the devices' account and offers to correct it.
5. **Settings > Manager > Management folder > Name it in the domain**: as a domain administrator, this writes the
   folder for the devices' account in `\\<domain>\NETLOGON\OpenThinRDP\folders.conf`.
6. Optional: the **vault** (the key for the remote screen and for signing updates with your own key), logo and
   background, the **Health Center** for the servers behind the desktops ([manager.md](../manager.md)).

## 3. Try it on one device, then install

1. Start the device from the stick. The menu starts the live system after 10 seconds; it never writes to the disk.
2. The **hardware test** runs by itself: processor, memory, disk, graphics, firmware, network, sound, USB, TPM.
   Read it, and if you like, *Send to the OpenThinRDP project* opens a ready-made hardware report on GitHub that you
   send with your own account (nothing in it identifies the device or the network).
3. Sign in with your own account: your Windows desktop opens.
4. Happy with it? Restart from the stick and choose **Install**: it shows the disk it will erase and asks before
   writing. It installs on the first internal disk, never on a USB disk. For many devices, *Unattended install* skips
   the question.

Not working? *Diagnostics* (the ℹ button on the sign-in screen) shows what the device sees; the
[FAQ](../faq.md) has the common cases.

**Only trying, with no folder and no manager yet?** Write the [ISO](https://github.com/OpenThinRdp/openthinrdp/releases/latest) to a stick yourself
(Rufus in DD mode, balenaEtcher or `dd`), start the device from it and set the **broker** (or the Windows PC) and the
**domain** in the settings that open. If your DHCP does not hand out the DNS servers of the domain, put your domain
controllers in **Primary DNS** and **Secondary DNS**.

## 4. The Windows side (once)

- **UDP**: nothing to install. The session hosts accept RDP over UDP by default; keep the Group Policy *Select RDP
  transport protocols* not configured or on "Use both UDP and TCP", and UDP port 3389 open towards the session hosts
  ([details](../udp.md#server-side)).
- **Outside the office**: an RD Gateway or a VPN ([configuration](../configuration.md#rd-gateway)).

## 5. Every new device from now on

With the stick of the site: start the device from it and install. Without it (the plain ISO), install and, in the
settings at the first start, leave the **management folder empty** and fill in only the **domain**, the **devices'
account** and its **password** (and the DNS servers if your DHCP does not hand them out): within five minutes the
device finds its folder in the domain. In both cases it takes the broker and every other setting from `common.conf`
and appears in the manager.

## 6. Run it

- **Updates**: *Release from GitHub* in the manager, first on **pilot devices**, then *Release to all devices*;
  something broke, *go back* to the previous version in one click ([manager.md](../manager.md#updates-a-few-devices-first-then-all-and-back-when-something-breaks)).
- **Power and commands**: power on with Wake-on-LAN, restart, switch off or run a command on a device.
- **Moving the folder later**: *Settings > Manager > Move the folder...* moves the whole fleet in one step.

What runs in production today and what comes next, area by area: [production readiness](../maturity.md).
