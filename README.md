<p align="center"><img src="docs/logo.png" alt="OpenThinRDP" width="480"></p>

<p align="center"><b>The first open source thin client with RDP over UDP.<br>
Light, made for Windows Remote Desktop, and your desktop keeps moving when the network doesn't. Free: no licence, no server, no account.</b></p>

<p align="center"><i>Your users just want to sign in. Your budget just wants to stop bleeding.<br>
OpenThinRDP is the free thin client that sets itself up.</i></p>

<p align="center">
<a href="https://openthinrdp.com/?from=readme#download"><b>⬇ Download</b></a> (the free manager writes the stick for you)
&nbsp;·&nbsp; <a href="#try-it-in-five-minutes">Try it live, nothing installed</a>
&nbsp;·&nbsp; <a href="#the-free-manager-know-what-is-broken-before-your-users-call">The free manager</a>
&nbsp;·&nbsp; <a href="docs/guides.md">Guides</a>
&nbsp;·&nbsp; <a href="https://openthinrdp.com/?from=readme">Website</a>
&nbsp;·&nbsp; <a href="docs/faq.md">FAQ</a>
&nbsp;·&nbsp; <a href="README.it.md">Italiano</a>
</p>

<p align="center"><sub>Current release: <a href="https://github.com/OpenThinRdp/openthinrdp/releases/tag/v0.5.1">OpenThinRDP 0.5.1</a> (2026-12-31) and <a href="https://github.com/OpenThinRdp/openthinrdp-manager/releases/tag/v1.4.0">OpenThinRDP Manager 1.4.0</a> &nbsp;·&nbsp; <a href="CHANGELOG.md">What changed</a></sub></p>

<p align="center">
<img src="docs/screenshots/boot.png" alt="Boot menu: try it live or install" width="32%">
<img src="docs/screenshots/sign-in.png" alt="Sign-in form" width="32%">
<img src="docs/screenshots/settings.png" alt="Settings of the device" width="32%">
</p>

**Remote Desktop that keeps moving, on any network.** OpenThinRDP is the first open source thin client with RDP
over UDP: with half the packets lost the desktop still runs at 19-21 frames per second, where TCP
has frozen. Webcams up to 1080p at 30 fps in Teams and Zoom, headsets, signature keys and USB devices, as if they were
plugged into Windows. It boots in seconds into a sign-in form and opens your Windows desktop in full screen, on a thin
client, a mini PC or any PC from 2 GB of RAM. The first start asks your language and keyboard, then one question:

- **At home, or one computer** (*Workgroup*): your Windows PC or virtual machine, found on the network, signed in by
  itself at power on and woken up if it is off; from anywhere with Tailscale. Try it from a USB stick that keeps your
  settings, or install it next to Windows; the [manager in **Home**](docs/guides/pc-setup.md) turns on Remote Desktop in one
  click. **[OpenThinRDP at home](docs/guides/home.md)**
- **In the office, on a domain**: RD Connection Brokers, session collections and VDI, devices that set themselves up
  from the domain, a whole fleet managed from a shared folder. **[For companies](docs/guides/business.md)** · **[Getting started](docs/guides/getting-started.md)**

## Why OpenThinRDP

| | |
|---|---|
| **Keeps moving on bad lines** | RDP over UDP on from the first start, with the fixes from our tests merged in FreeRDP itself ([#13608](https://github.com/FreeRDP/FreeRDP/pull/13608)): on a line losing half of its packets the desktop still runs at 19-21 frames per second, where TCP has frozen ([the numbers](docs/udp.md)) |
| **Meetings that work** | webcams up to 1080p at 30 fps through the RDP camera channel, encoded in hardware where the device can; headsets on the RDP audio channel, in Teams, Zoom and the browser |
| **Secure and locked down** | no desktop, no terminal, signed updates, secrets in the TPM, Kerberos, 802.1X, RD Gateway and VPN ([security](docs/security.md)) |
| **Ready for quantum computers** | post-quantum key exchange (ML-KEM) on the session and the management, every update signed twice (ML-DSA next to the classic signature), a pre-shared key for the WireGuard VPN, all turned on from the manager: the first open source thin client to protect all three, to our knowledge ([see how](docs/post-quantum.md)) |
| **Managed from one place** | settings, signed updates with pilot devices and a way back, remote screen, zero-touch from the domain: from a shared folder, no management server ([the manager](docs/manager.md)) |
| **Everything Windows needs** | signature keys, tachographs and instruments passed whole, also mid-session; smart cards, several monitors, touch screens |
| **Any hypervisor, any cloud** | Hyper-V, Proxmox VE, VMware vSphere, Nutanix AHV, XCP-ng, KVM, Azure, AWS, a physical PC; Linux desktops through xrdp ([Proxmox and VMware](docs/guides/proxmox-vmware-thin-client.md)) |
| **Light, on what you have** | boots in seconds from 2 GB of RAM on any 64-bit PC or thin client: a used Dell Wyse 5070, HP t630 or Fujitsu Futro ([which ones](docs/guides/used-thin-client.md)), a mini PC, a laptop that cannot run Windows 11 ([after Windows 10](docs/guides/old-pc-thin-client.md#windows-10-end-of-support)) |
| **Free** | no cost per device, no subscription, no account: the client is open source, the [Windows manager](https://github.com/OpenThinRdp/openthinrdp-manager) free for any use |

> **In production every day.** OpenThinRDP runs the whole thin client fleet of the company it was built for:
> Dell OptiPlex 3000 Thin Clients at desks, tills, a laboratory, weighing stations and a wall screen on Wi-Fi,
> on a Windows 11 VDI on Hyper-V behind two RD Connection Brokers. Every release reaches them and installs while
> people work. FreeRDP security releases reach OpenThinRDP [within 7 days](SECURITY.md#freerdp-security-fixes); the
> system tests run on every commit ([CI](https://github.com/OpenThinRdp/openthinrdp/actions/workflows/tests.yml)).
> What runs in production today and what comes next: **[production readiness](docs/maturity.md)**.

## The free manager: know what is broken before your users call

The [OpenThinRDP Manager](https://openthinrdp.com/manager.html?from=readme) is a free Windows application that checks
**your whole infrastructure in 30 seconds**: Hyper-V hosts and failover clusters, Storage Spaces Direct, Proxmox,
vSphere, Remote Desktop brokers and session hosts, Citrix, domain controllers and DNS, SQL Server Always On, Veeam
and VM backups, Dell iDRAC and every certificate. Each problem in a plain sentence, the worst first, with a repair
you confirm. It is useful also without any OpenThinRDP device.

- *"Nobody can sign in."* **Who cannot sign in right now, and why**: the broker, the VM, the desktop.
- *"The cluster went down when we patched one host."* It tells you **before**: the witness is offline, one host
  cannot carry the VMs of the other.
- *"The backup failed last week and nobody noticed."* Failed Veeam jobs and Proxmox backups on the first page,
  every morning.
- *"The certificate expired on Saturday."* **Every certificate of every server**, and when it expires.

And it **runs the whole fleet**: the state of each device, central settings, signed updates on pilot devices first
and a way back, Wake-on-LAN, the screen of any device from your desk. No agent, no server, no database, and it
updates itself. It is small and made of **modules**: it downloads only the parts you use (**Home**, **Business** or the
Health centre alone), and **Ctrl+K** finds any page or setting.

**On phones and tablets too**: [OpenThinRDP for Android](https://openthinrdp.com/android.html) takes your Windows
desktop to Android phones, tablets and Chromebooks, set up by one QR code of the manager (a paid module).

<p align="center">
<img src="docs/screenshots/manager-health.png" alt="Health Center: hosts, cluster, VMs, domain controllers, SQL and backups in one tree" width="49%">
<img src="docs/screenshots/manager-devices.png" alt="Manager: every device, its state, user and version, and its settings" width="49%">
</p>

**[⬇ Download the free manager](https://github.com/OpenThinRdp/openthinrdp-manager/releases/latest)** ·
[its page](https://openthinrdp.com/manager.html?from=readme) · [page by page](docs/manager.md)

## Try it in five minutes

1. Make the USB stick: the [manager](https://github.com/OpenThinRdp/openthinrdp-manager/releases/latest) writes it
   already set for your broker (**Business**) or for your own PC (**[Home](docs/guides/pc-setup.md)**, which replaces
   OpenThinRDP Assistant). Or [download the ISO](https://github.com/OpenThinRdp/openthinrdp/releases/latest) and write
   it yourself (Rufus in DD mode, balenaEtcher, `dd`).
2. Start the PC from the stick. The **live system** runs from the stick and **never writes to the disk**; with a
   network it offers the newest version, so the ISO does not need downloading again for every release.
3. Choose *Workgroup* or *Domain*, set your Windows PC or your broker, and sign in. Not connecting? The device tells
   you why, and [Can't connect?](docs/guides/cant-connect.md) goes through every case.
4. Like it? Restart and choose **Install** (it shows the disk it will erase and asks first), or *Install alongside
   Windows* on a laptop that keeps Windows. For rollouts, *Unattended install* skips the question.

| You need | |
|---|---|
| The device | any 64-bit x86 PC or thin client, UEFI (Secure Boot or not) or legacy BIOS, 2 GB of RAM, 4 GB of storage (none to run it live). TPM 2.0 optional ([hardware](docs/hardware.md)) |
| The Windows side | an RD Connection Broker (RDS session hosts or VDI), or any Windows PC, server or VM with Remote Desktop on (Pro, Enterprise, Education or Server): the [manager in **Home**](docs/guides/pc-setup.md) checks and turns it on |

## How it compares

| | **OpenThinRDP** | Dell ThinOS | IGEL OS | Stratodesk NoTouch | ThinStation |
|---|---|---|---|---|---|
| Cost | free | comes with Dell thin clients | subscription per device | licence per device | free |
| Source | client open source, manager free | closed | closed | closed | open |
| Runs on | x86-64 PCs and thin clients, UEFI or BIOS; [Raspberry Pi 4](docs/guides/raspberry-pi-thin-client.md) (new) | Dell thin clients | many x86-64 devices | x86-64 PCs, Raspberry Pi | x86 PCs |
| Protocols | RDP with UDP on by default, to Windows on any hypervisor or cloud, and xrdp; SPICE and VNC next | Citrix, Omnissa/VMware, Microsoft and more | Citrix, Omnissa/VMware, Microsoft and more | many | many (you build the image) |
| Management | shared folder + Windows tool, no server | Wyse Management Suite | UMS server | NoTouch Center | configuration files on a network server |
| Home use | [yes](docs/guides/home.md): workgroup, Wake-on-LAN, Tailscale | business only | business only | business only | possible, by hand |

Need Citrix or Horizon? [Tell us](https://github.com/OpenThinRdp/openthinrdp/issues): what users ask for comes
first. The comparison reflects
public information and our understanding; product names are trademarks of their owners. In detail, with Linux Mint
or Ubuntu with Remmina: [the alternatives](docs/alternatives.md) and [Remote Desktop from Linux](docs/guides/linux-thin-client.md#from-a-linux-desktop-freerdp-or-remmina).

> **Not openthinclient.** OpenThinRDP is a new, independent project, not affiliated with openthinclient: the names
> sound alike, nothing else is shared.

## Guides

Every guide by what you want to do, step by step: **[the guides](docs/guides.md)**, also on the website with a menu:
**[openthinrdp.com/guides](https://openthinrdp.com/guides.html?from=readme)**.

**At home and for one PC**
- [OpenThinRDP at home](docs/guides/home.md): an old laptop as a terminal for your Windows PC
- [Windows 10 end of support](docs/guides/old-pc-thin-client.md#windows-10-end-of-support): old PCs as terminals for an up-to-date Windows
- [Linux thin client OS and Remote Desktop from Linux](docs/guides/linux-thin-client.md): FreeRDP, Remmina or a thin client OS; slow RDP; Windows Home
- [Raspberry Pi as a thin client](docs/guides/raspberry-pi-thin-client.md) (new)
- [Can't connect?](docs/guides/cant-connect.md): every case, step by step, and what the device says
- [The manager at home](docs/guides/pc-setup.md): Remote Desktop on your Windows PC in one click, and the stick of the device
- [OpenThinRDP for Android](https://openthinrdp.com/android.html): your Windows desktop on phone, tablet and Chromebook

**In the office**
- [OpenThinRDP for companies](docs/guides/business.md): RDS and VDI, zero-touch, updates you control, security, costs
- [Getting started](docs/guides/getting-started.md): from a USB stick to a managed fleet
- [Which OS for a used thin client](docs/guides/used-thin-client.md): Wyse 5070, HP t630, t640, Futro S740
- [Turning an old PC into a thin client](docs/guides/old-pc-thin-client.md)
- [Replacing Dell ThinOS](docs/guides/replace-dell-thinos.md)
- [Proxmox, VMware and Nutanix](docs/guides/proxmox-vmware-thin-client.md)
- [A free health check for Hyper-V and Remote Desktop](https://openthinrdp.com/manager.html): the manager alone

**Reference**
- [Every feature in detail](docs/features.md), [every setting](docs/configuration.md), [RDP over UDP](docs/udp.md),
  [hardware](docs/hardware.md), [FAQ](docs/faq.md)
- [The manager](docs/manager.md), [the management folder and signed updates](docs/management.md),
  [building your own image](docs/building.md)
- [Security](docs/security.md), [privacy](docs/privacy.md), [status](docs/status.md), [production readiness](docs/maturity.md),
  [known issues](docs/known-issues.md), [changelog](CHANGELOG.md)

## What comes next

**New: the manager in modules, and an app for Android.** OpenThinRDP 0.5.1 switches the screen off when nobody uses
the device and updates from the management folder without Internet; the sign-in with a PIN or a badge stays free until
28 February 2027 ([what changed](CHANGELOG.md)).

**New in 0.5.0, in beta: sign in with a PIN, a badge or a QR card.** Shared workstations without shared passwords:
everyone signs in on any thin client they are allowed on, and walking to another one takes the session along. With
your certificate authority it is the smart card sign-in Windows already knows, its key made in the TPM of the device;
without one, the Windows password is sealed in the TPM. Who may sign in where is set in the manager, with an access log
and your choice of what happens when someone walks away. Working in our tests; users not enrolled keep their password
([`SIGNIN`](docs/configuration.md#remote-desktop)).

**Next: Microsoft Entra ID and Microsoft 365** sign-in, then Windows 365 and Azure Virtual Desktop: the cloud PC from
the computers you already have.

Then network installation (PXE) for many devices at once, native Proxmox sessions over SPICE and VNC, more tested
hardware and more languages. Running Citrix or Omnissa Horizon, or a model we should add?
[Tell us](https://github.com/OpenThinRdp/openthinrdp/issues): what users ask for comes first.

## Contributing

The most useful contribution is simple: run it on your hardware and tell us what happened, in the
[discussions](https://github.com/OpenThinRdp/openthinrdp/discussions) or an issue. Code, translations and how the
repository is laid out: [CONTRIBUTING.md](CONTRIBUTING.md). Security problems: privately, see [SECURITY.md](SECURITY.md).

## Support the project

OpenThinRDP is free and stays free. If it saves you licences, a donation helps it grow: it buys used thin clients to
test more models, and pays for the subscriptions and services that make every release better.

- [Support it on Liberapay](https://liberapay.com/Ceschi-Ops), once or every month
- [Donate with PayPal](https://paypal.me/openthinrdp)
- Used thin clients or mini PCs you no longer need? Each model we can test becomes one more on the
  [hardware list](docs/hardware.md). Write to [info@openthinrdp.com](mailto:info@openthinrdp.com) and we will tell
  you where to send it.

## Contact

- Questions, ideas and test reports: the [discussions](https://github.com/OpenThinRdp/openthinrdp/discussions).
- Something that does not work: an [issue](https://github.com/OpenThinRdp/openthinrdp/issues).
- Anything else, or what you would rather not write in public: [info@openthinrdp.com](mailto:info@openthinrdp.com).
  Security problems: see [SECURITY.md](SECURITY.md).

## License

The thin client: GNU General Public License version 3 or later, see [LICENSE](LICENSE) and [NOTICE](NOTICE): anyone
may use, study, change and share it, and every copy or modified version that is distributed must stay under the same
licence, with its source. The manager for Windows: from 0.2.23 a separate project,
[openthinrdp-manager](https://github.com/OpenThinRdp/openthinrdp-manager), free for any use
([its license](https://github.com/OpenThinRdp/openthinrdp-manager/blob/main/LICENSE.md)); the commands it runs on your
servers can be read in it before they run. Included software under other licences: FreeRDP (Apache 2.0), the noVNC viewer for the remote
screen (unmodified, MPL 2.0 and BSD) and the Debian packages, each under its own licence. Windows and Remote Desktop
are trademarks of Microsoft; this project is not affiliated with Microsoft or with any vendor named above.
