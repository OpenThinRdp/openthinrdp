# OpenThinRDP stories: who runs it, and how it went

The words of people who run OpenThinRDP, each with a link to where they said it. Run it too?
[Tell your story](#tell-your-story): a few lines, no account.

## A factory leaves IGEL: about 20 devices on a Windows RDS farm

> I'm switching step by step my factory devices from IGEL to OpenThinRDP 0.4.4 and OTR manager 1.2.3. There'll be
> about 20 devices, all connecting to windows RDS broker (with 2 servers).
>
> I was using IGEL for more than 6 years and I decide to switch to openThinRDP because of :
>
> - OTR is far more easier to configure than IGEL (and more intuitive to use through manager than IGEL UMS)
> - @Ceschi-ops is attentive and promptly incorporates suggested corrections and/or improvements.
> - ORT is efficient and reliable (no connection troubles up to now)
> - IGEL licence cost is getting more and more expensive every year

arnlav-dev, 13 December 2026, in the [discussions](https://github.com/OpenThinRdp/openthinrdp/discussions/4#discussioncomment-20367284).
His vote for the manager, from the manager itself: **5/5**, "easy to configure and efficient"
([#286](https://github.com/OpenThinRdp/openthinrdp/discussions/286)).

What runs there, from his reports:

| | |
|---|---|
| Devices | HP [t620](https://github.com/OpenThinRdp/openthinrdp/discussions/3#discussioncomment-20023449), [t630](https://github.com/OpenThinRdp/openthinrdp/discussions/3#discussioncomment-20311390), [t730](https://github.com/OpenThinRdp/openthinrdp/discussions/3#discussioncomment-20056345), Lenovo ThinkCentre [M900](https://github.com/OpenThinRdp/openthinrdp/discussions/3#discussioncomment-20388002) and [M700](https://github.com/OpenThinRdp/openthinrdp/discussions/3#discussioncomment-20452603), Dell [Wyse 5070](https://github.com/OpenThinRdp/openthinrdp/discussions/3#discussioncomment-20540787) |
| Windows side | a Windows Server 2022 RDS broker, two servers; RDP over UDP |
| Sound and video | Jabra Speak 510 speakerphone, Jabra Evolve2 30 headset, Logitech and UGREEN webcams |
| Other USB | a Symbol LS2208 barcode reader ([report](https://github.com/OpenThinRdp/openthinrdp/discussions/3#discussioncomment-20415627)); a SafeNet eToken 5100 for a bank application, passed whole, plugged and unplugged during the session ([report](https://github.com/OpenThinRdp/openthinrdp/discussions/3#discussioncomment-20422785)) |
| Screens, keyboard | two monitors; French keyboard |

## Where it started: 12 Dell OptiPlex 3000 thin clients on Hyper-V VDI

OpenThinRDP was written for a real fleet first, and still runs it every day: 12 Dell OptiPlex 3000 Thin Clients
signing in to Windows 11 virtual desktops on a Hyper-V cluster, through an RDS broker, over UDP. The sign-in form is
up about 6 seconds after the firmware, every release goes to these devices from the [manager](manager.md), and what
breaks there is fixed in the next release, not in a ticket queue.

## Tell your story

A few lines are enough: what you run it on, what for, how it went, what you would change. No account and no e-mail:
the story reaches us, we read every one, and only with your yes is it published here, with the name and company you
write (or none). Nothing is published by itself. Rather write in public? The
[discussions](https://github.com/OpenThinRdp/openthinrdp/discussions) are open, and the manager has its own
feedback button. What the form sends: [privacy](privacy.md#this-website).
