# Free HP ThinPro alternative for HP t620, t630, t730 and t640 thin clients

**Your HP t-series still has years in it.** OpenThinRDP is a free, open source thin client OS for Windows Remote
Desktop that runs on HP thin clients as on any 64-bit PC: RDP over UDP, a sign-in with your logo, signed updates and a
free Windows manager, with no licence per device. Three HP models have full public test reports.

- [Tested on HP thin clients](#tested-on-hp-thin-clients)
- [HP ThinPro and OpenThinRDP side by side](#hp-thinpro-and-openthinrdp-side-by-side)
- [Install it on an HP t-series](#install-it-on-an-hp-t-series)
- [Questions](#questions)

## Tested on HP thin clients

An administrator moving about 20 factory devices to OpenThinRDP runs it on the **HP t620, t630 and t730**, to a
Windows Server 2022 RDS broker over UDP: two monitors, webcams, Jabra headsets with their microphones, Intel Wi-Fi,
the remote screen, a barcode scanner and a SafeNet eToken passed whole
([the reports](https://github.com/OpenThinRdp/openthinrdp/discussions/3)). The Realtek network card of these models
needs no manual step: its firmware is in the system. Every HP model seen so far, with what works:
[hardware](../hardware.md#hp). Older 32-bit HP models do not run it.

## HP ThinPro and OpenThinRDP side by side

HP ThinPro is still sold (version 8.1), and HP thin clients also ship with Windows IoT or IGEL OS depending on the
model ([HP](https://www.hp.com/us-en/tech-takes/business/glossary/thin-clients.html), checked December 2026).

| | HP ThinPro | OpenThinRDP |
|---|---|---|
| Price | comes with HP thin clients | free, any device, any number |
| Source | closed | open source |
| Hardware | HP thin clients | HP, Dell, Fujitsu, Lenovo, any 64-bit x86 PC, Raspberry Pi 4 (new) |
| Protocols | Citrix, Omnissa Horizon, RDP and others | RDP: Windows PCs, RDS, VDI |
| Management | HP Device Manager | a shared folder and a free Windows manager, no server |
| Updates | HP's images | signed, pilot devices first, one-click rollback |
| Base | HP's Linux | Debian 13 with its security updates |

**ThinPro is the better choice** for Citrix or Horizon, and for devices under an HP support contract.
**OpenThinRDP is for** networks on Windows Remote Desktop, and for mixed fleets: HP next to Dell, Fujitsu and old PCs,
managed together.

## Install it on an HP t-series

1. **Firmware:** with F10 at power on, allow booting from USB and set UEFI boot; Secure Boot can stay on.
2. **Try it live:** boot the device from a USB stick (F9 for the boot menu) written by the
   [manager](https://openthinrdp.com/manager.html) with your site's settings, or with the
   [ISO](https://github.com/OpenThinRdp/openthinrdp/releases/latest) written by hand. Nothing is written to the device, and a hardware
   test checks it first.
3. **Install** from the live system. Storage of 4 GB or more is needed: the smallest modules of some models are
   smaller, so run those live or fit a bigger M.2 or mSATA module.
4. **Many devices:** a shared folder with the settings and the free Windows manager
   ([getting started](getting-started.md)).

## Questions

### Does it replace HP Device Manager?

For RDP fleets, yes: settings for all devices, a group or one, signed updates and the screen of any device, from a
shared folder and a Windows app ([the manager](../manager.md)).

*The facts about HP ThinPro are from HP's public pages, checked on 19 December 2026; corrections are welcome in the
[discussions](https://github.com/OpenThinRdp/openthinrdp/discussions).*
