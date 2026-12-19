# RDP thin client: a free OS that turns any PC into a Remote Desktop terminal

**An RDP thin client is a small device that only opens a Windows Remote Desktop session.** The applications run on
a Windows PC, a session host or a virtual machine, and the device shows them. OpenThinRDP is a free, open source
operating system that makes an RDP thin client of any 64-bit PC or used thin client, and the first open source thin
client with RDP over UDP.

- [Where an RDP thin client connects](#where-an-rdp-thin-client-connects)
- [What makes a good RDP thin client](#what-makes-a-good-rdp-thin-client)
- [The hardware](#the-hardware)
- [Three ways to set it up](#three-ways-to-set-it-up)
- [Questions](#questions)

## Where an RDP thin client connects

| Where the desktop runs | What the thin client needs | OpenThinRDP setting |
|---|---|---|
| **One Windows PC** (Pro or Enterprise) | its name or address | `BROKER` = the PC, or `CONNECTIONS` for several |
| **Session hosts** (RDS, many users on one Windows Server) | the RD Connection Broker and its collection | `BROKER`, `LOAD_BALANCE_INFO` |
| **Virtual desktops** (VDI on Hyper-V, Proxmox, VMware) | the broker, a personal or pooled desktop | `BROKER`, `LOAD_BALANCE_INFO` |
| **From outside the office** | an RD Gateway or a VPN | `RDP_GATEWAY`, or the device's own WireGuard or OpenVPN |
| **In the cloud** (RDS on Azure, AWS, any cloud) | a gateway or a VPN, as above | the same settings ([cloud desktops](../configuration.md)) |

## What makes a good RDP thin client

- **RDP over UDP.** Over TCP every lost packet stops the screen until it is sent again: a busy Wi-Fi or a VPN is
  enough to freeze it. Over UDP Windows lowers the quality instead and the desktop keeps moving. On a line losing 20%
  of its packets TCP gave 0.6 frames per second; OpenThinRDP over UDP kept 19-21 at 50% loss
  ([the measurements](../udp.md)).
- **A sign-in that cannot lock accounts.** A wrong password is never retried by itself.
- **Reconnection that knows the difference** between a network drop (reconnect) and a sign out (stop).
- **USB for real work**: signature keys and instruments whole, sticks as drives, webcams up to 1080p at 30 fps
  through the RDP camera channel (Teams, Zoom and the browser in the session see them), smart card readers, headsets.
- **Several monitors** as one desktop, 4K with scaling.
- **Locked down**: no desktop, no menus, no consoles. The user sees the sign-in form, then Windows.
- **Managed together**: settings for all devices or one from a shared folder, the screen of any device from a
  Windows manager, and signed updates that try a version on a few devices first and go back in one click.

## The hardware

Any 64-bit x86 PC or thin client with 2 GB of RAM and 4 GB of storage, UEFI or legacy BIOS: an old office PC or
laptop, a mini PC, a used Dell Wyse 5070, HP t630 or t640, a Fujitsu Futro S740, a Dell OptiPlex Thin Client, and a
Raspberry Pi 4 with a new SD card image. A used thin client costs little, uses a few watts and has no fan
([which one to buy](used-thin-client.md), [every model already running it](../hardware.md)).

## Three ways to set it up

1. **At home, one PC:** choose Workgroup, write the name of your PC, sign in. The free OpenThinRDP Assistant turns
   on Remote Desktop on the PC and writes the USB stick already pointed at it ([at home](home.md)).
2. **An office:** a shared folder with the settings and the free Windows manager; every new device sets itself up
   from the domain with one domain account ([getting started](getting-started.md)).
3. **Replacing a commercial thin client OS:** the same devices, the same broker, no licence per device
   ([from Dell ThinOS](replace-dell-thinos.md), [compared with the others](../alternatives.md)).

## Questions

### Do I still need Windows Remote Desktop licences?

Yes, as with any other thin client: Microsoft licenses the access, not the client. Session hosts and desktops behind
an RD Connection Broker need RDS CALs (per user or per device), and Windows 10/11 virtual desktops also need the
Windows virtual desktop rights (VDA, or Enterprise E3/E5 per user). A single Windows Pro PC reached by its own user
needs nothing more.

### Can a Windows Home PC be reached?

Windows Home cannot accept Remote Desktop connections; Pro, Enterprise and Windows Server can
([can't connect?](cant-connect.md)).

### Is it free for a company?

Yes, for any number of devices: no licence, no subscription, no account. The thin client is open source and the manager
free for any use.

### What about Citrix, Horizon, Azure Virtual Desktop?

OpenThinRDP is built for RDP. Citrix and Omnissa Horizon have their own protocols. Azure Virtual Desktop and Windows
365 sign in through Microsoft's own gateway and broker, and they are on the list of what comes next.
