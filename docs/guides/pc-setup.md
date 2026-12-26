# OpenThinRDP Assistant: your Windows PC ready, and the stick for the device

**OpenThinRDP Assistant** is a small free program for the Windows PC you want to reach from OpenThinRDP, at home or
in a small office. In two steps it gets the PC ready for Remote Desktop and writes the USB stick of the device, already
set to connect to this PC: nothing to install, nothing to know.

**[⬇ Download OpenThinRDP Assistant](https://github.com/OpenThinRdp/openthinrdp-manager/releases/download/assistant-v1.1.0/OpenThinRDP-Assistant.exe)**
(Windows 10 version 1903 or later, and Windows 11; one file)

In a company with a domain, the [manager](https://github.com/OpenThinRdp/openthinrdp-manager) does the same for all the
devices.

## Step 1: the PC

Press **Fix everything**: it fixes what it can and shows in large type what to type on the device.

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

At the end the window says, for example:

| On the device | Type |
|---|---|
| Environment | Workgroup (no domain) |
| Remote computer | `192.168.1.20` |
| User | `mario.rossi@outlook.com` |
| Password | the password of the Microsoft account, not the PIN |

With Tailscale on the PC it also shows the address to use away from home.

## Step 2: the stick

Plug in a USB stick. The first time press **Next** (from then on the button of the window is **Create the stick**),
then **Write the stick** in the window that opens. The Assistant downloads the official signed image of the newest
OpenThinRDP, checks it, and writes it with the settings of this PC after it: the address of this PC, its language,
keyboard and time zone. A device started from this stick connects to this PC by itself. **Everything on the stick is
erased.** It is the same code that writes the stick in the manager.

Windows asks for the administrator confirmation only when you press **Fix everything** or **Write the stick**.

## "Windows protected your PC"

The program is signed by the project, not by a company Windows already knows, so the first time Windows may show a
blue window *Windows protected your PC*: press **More info**, then **Run anyway**. It is published with the free
manager, in [its releases on GitHub](https://github.com/OpenThinRdp/openthinrdp-manager/releases). It changes only what
the window lists, and only when you press one of its buttons.

## Anonymous data

A box on the window, ticked, sends to the project which checks were not right and what was fixed, once, when the
window closes: never a name, an address or an account. Untick it to send nothing. See [Privacy](../privacy.md).

Still not connecting? [Can't connect?](cant-connect.md) goes through every case.
