# Zero client or thin client? What to use now that zero clients are ending

**A zero client is a box with almost no local operating system:** it decodes one remote display protocol in
hardware and nothing else. The best known were the PCoIP zero clients for VMware and HP Anyware. A thin client runs a
small OS and a remote desktop client. OpenThinRDP is a thin client OS that behaves like a zero client for the user,
on hardware you can still buy, for free.

- [Zero clients are ending](#zero-clients-are-ending)
- [Zero client and thin client compared](#zero-client-and-thin-client-compared)
- [A zero client experience on a thin client](#a-zero-client-experience-on-a-thin-client)
- [Questions](#questions)

## Zero clients are ending

HP stopped selling HP Anyware and its Trusted Zero Clients on 7 May 2026, with support until 31 October 2029
([The Register](https://www.theregister.com/2026/04/20/hp_anyware_eol)). The firmware of a zero client is made for its
one protocol, so it cannot become anything else: the way forward is new endpoints, and the remote desktops behind
them.

For desktops on Windows (RDS session hosts, VDI on Hyper-V, Proxmox or VMware, Windows PCs), Microsoft's own protocol
is RDP, and an RDP thin client is the natural replacement.

## Zero client and thin client compared

| | Zero client (PCoIP) | Thin client with OpenThinRDP |
|---|---|---|
| Local OS | firmware only | Debian 13, locked kiosk |
| Protocol | one (PCoIP) | RDP, with UDP |
| What the user sees | the sign-in, then the remote desktop | the sign-in with your logo, then the remote desktop |
| Local applications | none | none (a web page screen if you want one) |
| Hardware | the vendor's box | any 64-bit x86 PC or thin client, Raspberry Pi 4 (new) |
| Cost | the box, plus the protocol's licences | free OS on hardware you may already own |
| Updates | vendor firmware | signed, pilot devices first, one-click rollback |
| Status | HP: end of sale May 2026 | active |

## A zero client experience on a thin client

What made zero clients popular is what OpenThinRDP does on a thin client:
- **Nothing to manage on the device.** No desktop, no menus, no text consoles; it boots in seconds to the sign-in
  form, then the remote desktop full screen.
- **Nothing stored that matters.** Settings come from a shared folder; secrets are sealed in the TPM.
- **Smooth on a bad line.** RDP over UDP keeps the screen moving on lossy Wi-Fi and VPNs, as PCoIP did over UDP
  ([measurements](../udp.md)).
- **Peripherals for real work:** webcams up to 1080p at 30 fps, headsets, smart card readers, signature keys and
  instruments passed whole ([features](../features.md)).
- **Updated as one piece**, signed, tried on a few devices first.

A used thin client such as a Dell Wyse 5070 or an HP t630 costs little, uses a few watts and has no fan
([which one](used-thin-client.md)).

## Questions

### Can I install OpenThinRDP on my zero client?

No: a PCoIP zero client has no PC inside to run another OS. Thin clients and PCs can, from a USB stick.

### Do I need a server for it?

Not for the thin clients: a shared folder is enough to manage them, with a free Windows manager. The desktops run
where they run today, on Windows behind RDP.

### What about VMware Horizon or HP Anyware desktops?

OpenThinRDP speaks RDP. Desktops on Windows can be reached over RDP; Horizon's Blast and PCoIP are other protocols.

*Facts about zero clients from the public sources linked above, checked on 19 December 2026.*
