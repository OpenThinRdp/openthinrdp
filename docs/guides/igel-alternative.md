# Free IGEL OS alternative for Windows Remote Desktop

**Keep your thin clients, drop the subscription.** OpenThinRDP is a free, open source thin client OS for Windows
Remote Desktop: no licence per device, no management server, and the first open source thin client with RDP over UDP.
It runs on the x86-64 hardware IGEL OS runs on, and a company is moving its factory floor from IGEL to it right now.

- [What changed at IGEL](#what-changed-at-igel)
- [A real switch: 20 devices from IGEL to OpenThinRDP](#a-real-switch-20-devices-from-igel-to-openthinrdp)
- [IGEL OS and OpenThinRDP side by side](#igel-os-and-openthinrdp-side-by-side)
- [Switching, one group at a time](#switching-one-group-at-a-time)
- [When IGEL is the better choice](#when-igel-is-the-better-choice)
- [Questions](#questions)

## What changed at IGEL

From IGEL's own knowledge base (checked December 2026):
- **Subscription only.** Perpetual licences stopped being sold at the end of November 2022. Since 1 January 2026 new
  device licences are the IGEL Subscription License (ISL), which needs IGEL OS 12.7.2 or later
  ([ISL FAQ](https://kb.igel.com/en/igel-subscription-and-more/current/igel-subscription-license-isl-faq)).
- **IGEL OS 11 is out of maintenance** since 30 June 2026: no more updates or security fixes
  ([product lifecycle](https://kb.igel.com/en/igel-subscription-and-more/current/igel-product-lifecycle)).
  Devices still on OS 11 must move to OS 12 with a subscription, or to another OS.
- **Stratodesk is now part of IGEL** (acquisition completed in May 2025,
  [press release](https://www.igel.com/about-us/press-releases/igel-acquires-stratodesk-expanding-its-customer-base-and-strengthening-its-team-in-secure-endpoint-computing/)).

IGEL does not publish a price per device; resellers list IGEL OS Enterprise with support at about $155 per device
per year ([CDW](https://www.cdw.com/product/igel-os-enterprise-subscription-license-1-license/8193796)). OpenThinRDP
costs nothing, for any number of devices.

## A real switch: 20 devices from IGEL to OpenThinRDP

In December 2026 a company started moving its factory devices from IGEL to OpenThinRDP, step by step: about 20 of
them (HP t620, t630 and t730, Lenovo ThinkCentre M700 and M900), connecting to a Windows RDS broker with two servers.
Its administrator, after more than six years on IGEL, explained why
([discussion](https://github.com/OpenThinRdp/openthinrdp/discussions/4)):

> OTR is far more easier to configure than IGEL (and more intuitive to use through manager than IGEL UMS) [...]
> ORT is efficient and reliable (no connection troubles up to now) [...] IGEL licence cost is getting more and more
> expensive every year

Each of those models has a public test report: UDP in use, two monitors, Jabra speakerphones and headsets, webcams,
a French keyboard, the remote screen ([test reports](https://github.com/OpenThinRdp/openthinrdp/discussions/3)).

## IGEL OS and OpenThinRDP side by side

| | IGEL OS 12 | OpenThinRDP |
|---|---|---|
| Price | subscription per device (ISL) | free, any number of devices |
| Source | closed | open source (GPLv3) |
| Management | IGEL UMS server | a shared folder and a free Windows manager, no server |
| Protocols | Citrix, Omnissa Horizon, AVD, Windows 365, RDP and more | RDP: Windows PCs, RDS, VDI |
| RDP over UDP | | yes, on by default |
| Hardware | x86-64 devices, a tested list | any 64-bit x86 PC or thin client, Raspberry Pi 4 (new) |
| Updates | through UMS | signed, pilot devices first, one-click rollback |
| Base | IGEL's Linux | Debian 13 |

## Switching, one group at a time

1. **Write down the RDP settings** of an IGEL profile: broker, collection (`loadbalanceinfo`), domain, gateway.
   They become `BROKER`, `LOAD_BALANCE_INFO`, `DOMAIN` and `RDP_GATEWAY` ([every setting](../configuration.md)).
2. **Try one device live** from a USB stick: nothing is written to its disk, so it goes back to IGEL by removing the
   stick. A hardware test checks it first.
3. **Set up the shared folder and the manager** in place of UMS: settings for all devices, a group or one device,
   your logo, the remote screen ([getting started](getting-started.md)).
4. **Install group by group.** New devices set themselves up from the domain with one account.

## When IGEL is the better choice

Citrix, Omnissa Horizon, Azure Virtual Desktop or Windows 365; a support contract with the vendor; hardware certified
by the vendor. OpenThinRDP is built for networks that run on Windows Remote Desktop.

## Questions

### Does it run on IGEL hardware?

On IGEL's x86-64 devices, such as the UD3, yes: they meet the requirements (64-bit CPU, 2 GB of RAM, 4 GB of
storage). Running one? A line in the [test reports](https://github.com/OpenThinRdp/openthinrdp/discussions/3) adds it
to the [hardware list](../hardware.md).

### What do we lose?

Protocols other than RDP, and the vendor's support contract. Support here is the project's GitHub, where reports get
answers and fixes ship in the next release.

### Is it really free for a company?

Yes. No licence, subscription or account, for any number of devices. The Windows manager is free for any use too.

*The facts about IGEL are from the public pages linked above, checked on 19 December 2026; corrections are welcome
in the [discussions](https://github.com/OpenThinRdp/openthinrdp/discussions).*
