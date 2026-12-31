# OpenThinRDP Manager at home: your Windows PC ready, and the stick for the device

The free [OpenThinRDP Manager](https://openthinrdp.com/manager.html), in its **Home** choice, gets the Windows PC you
want to reach from OpenThinRDP ready for Remote Desktop and writes the USB stick of the device, already set to connect
to this PC: nothing to install, nothing to know.

> **Were you using OpenThinRDP Assistant?** From Manager 1.4.0 it is no longer a program of its own: use the Manager
> in **Home**, you find the same things (the checks, **Fix everything**, the stick).

**[⬇ Download the manager](https://github.com/OpenThinRdp/openthinrdp-manager/releases/latest)**
(Windows 10 and 11: unzip it and start `OpenThinRDP-Manager.exe`)

In a company with a domain, the same program in its **Business** choice does it for all the devices.

## Step 1: choose Home

At the first start the manager asks **What would you like to do?** Choose **Home**: it downloads the two parts it
needs, *This PC* and *USB stick* (the Internet is needed once). Later you can add more from **Settings > Modules**.

## Step 2: the PC

Open **This PC** and press **Fix everything**: it shows what it will change, fixes what it can and tells you what to
type on the device.

| Check | Fixed by the button |
|---|---|
| The edition of Windows: Home cannot receive Remote Desktop | No: it tells you that Windows Pro is needed |
| Remote Desktop on, and its service waiting for connections | Yes |
| The Windows firewall allows Remote Desktop on this network | Yes |
| Your account: a Microsoft account (sign in with its email), a local account without a password | It tells you |
| Windows 11 allows only Windows Hello for Microsoft accounts: Remote Desktop needs the password | Yes |
| Your account may connect remotely (administrator, or in *Remote Desktop Users*) | Yes |
| The PC goes to sleep on mains power, and the device can no longer reach it | Yes, never on mains power |
| The address of the PC, and whether the router may change it | It tells you |

At the end the page says, for example:

| On the device | Type |
|---|---|
| Environment | Workgroup (no domain) |
| Remote computer | `192.168.1.20` |
| User | `mario.rossi@outlook.com` |
| Password | the password of the Microsoft account, not the PIN |

With Tailscale on the PC it also shows the address to use away from home.

## Step 3: the stick

Plug in a USB stick and press **Create the stick for this PC**, then **Write the stick**. The manager downloads the
official signed image of the newest OpenThinRDP, checks it, and writes it with the settings of this PC after it: the
address of this PC, its language, keyboard and time zone. A device started from this stick connects to this PC by
itself. **Everything on the stick is erased.**

Windows asks for the administrator confirmation when the manager changes something on the PC or writes the stick.

## Your phone or tablet too

Add **Phones and tablets** from **Settings > Modules** (a paid module): one QR code sets up
[OpenThinRDP for Android](https://openthinrdp.com/android.html) to reach your PC.

## "Windows protected your PC"

The program is signed by the project, not by a company Windows already knows, so the first time Windows may show a
blue window *Windows protected your PC*: press **More info**, then **Run anyway**. It is published in
[its releases on GitHub](https://github.com/OpenThinRdp/openthinrdp-manager/releases).

## Anonymous data

The manager sends anonymous counts, never a name, an address or an account. Choose what it sends, or nothing, in
**Settings > General > Anonymous data for the project**. See [Privacy](../privacy.md).

Still not connecting? [Can't connect?](cant-connect.md) goes through every case.
