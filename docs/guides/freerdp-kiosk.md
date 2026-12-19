# FreeRDP kiosk: a Linux RDP kiosk, ready instead of hand-built

**You want a Linux box that boots straight into a Windows Remote Desktop session, and nothing else.** The usual
recipe is a minimal Linux, automatic sign-in and FreeRDP started in a loop. It works for a demo. OpenThinRDP is
the same idea finished for daily use: Debian 13, FreeRDP with RDP over UDP switched on, a sign-in form,
reconnection and signed updates. It is free and open source, and it is a USB stick away.

- [The do-it-yourself FreeRDP kiosk](#the-do-it-yourself-freerdp-kiosk)
- [What the loop does not handle](#what-the-loop-does-not-handle)
- [The same kiosk, ready: OpenThinRDP](#the-same-kiosk-ready-openthinrdp)
- [Try it in ten minutes](#try-it-in-ten-minutes)
- [Questions](#questions)

## The do-it-yourself FreeRDP kiosk

On Debian 13 the pieces are a user that signs in by itself, a minimal X session and `xfreerdp3` (package
`freerdp3-x11`) started again whenever it ends:

```sh
# /etc/systemd/system/getty@tty1.service.d/autologin.conf
[Service]
ExecStart=
ExecStart=-/sbin/agetty --autologin kiosk --noclear %I $TERM

# ~kiosk/.bash_profile: start X on the first console
[ "$(tty)" = /dev/tty1 ] && exec startx

# ~kiosk/.xinitrc: the remote desktop, again and again
while true; do
  xfreerdp3 /v:rdsh.example.com /d:EXAMPLE /f /cert:tofu /network:auto +auto-reconnect
  sleep 2
done
```

That is a kiosk in three files, and for one PC on a desk it may be all you need.

## What the loop does not handle

Every line below is something a real office runs into within weeks. Each was built and tested in OpenThinRDP.

- **The password.** With `/u:` and `/p:` in a file, anyone with the box has the account. Without them, FreeRDP asks
  in a plain dialog, and a wrong password typed again and again **locks the Windows account**. OpenThinRDP has a
  sign-in form that never retries a wrong password, and keeps a remembered one sealed in the TPM.
- **Sign out means sign out.** The loop reconnects after the user signed out, after an administrator disconnected
  the session and after the VM was shut down. OpenThinRDP reconnects only after a network drop, and shows the end of
  the session otherwise.
- **The broker.** An RD Connection Broker with a collection needs its `loadbalanceinfo`, fallback brokers and
  Kerberos behind a shared name. A VM that is restarting needs *Waiting for Windows*, not an error every 2 seconds.
- **RDP over UDP.** The FreeRDP of the distributions is built with the UDP transport switched off, so the session
  runs over TCP and freezes on a lossy Wi-Fi or a VPN. OpenThinRDP ships FreeRDP with UDP on
  ([measurements](../udp.md)).
- **USB.** Which devices go to Windows whole (signature keys, instruments) and which as drives, also when plugged in
  during the session; webcams at 1080p through the RDP camera channel, so Teams sees them; smart card readers.
- **Locking it down.** The other text consoles (Ctrl+Alt+F2) and whatever runs when the loop breaks are ways out of
  the kiosk. OpenThinRDP has no desktop, no menus and no text consoles.
- **Updates.** A distribution upgrade can change FreeRDP under every box at once. OpenThinRDP updates are one signed
  package: try it on a few devices first, and go back in one click if something breaks.
- **More than one box.** Each one is set up by hand, and nobody sees which ones are off. OpenThinRDP boxes read their
  settings from a shared folder, and a free Windows manager shows the whole fleet and the screen of any device.

## The same kiosk, ready: OpenThinRDP

| | Do-it-yourself loop | OpenThinRDP |
|---|---|---|
| Boots into the remote desktop | yes | yes, a sign-in form with your logo first |
| RDP over UDP | no (FreeRDP built without it) | yes, on by default, TCP when UDP is blocked |
| Wrong password | retried until the account locks | never retried |
| Reconnect | always, even after a sign out | after a network drop only |
| RD Connection Broker, collections, fallback | by hand | settings: `BROKER`, `LOAD_BALANCE_INFO`, `BROKER_FALLBACK` |
| RD Gateway, VPN, 802.1X, Wi-Fi | by hand | settings |
| USB, webcams, smart cards | partly | device by device, 1080p webcam channel |
| Updates | the distribution's | signed, pilot devices, rollback |
| Many devices | one by one | shared folder and a Windows manager |

The kiosk is still Linux you can read: Debian 13 underneath, and the whole client side a few shell scripts in
`rootfs/opt/openthinrdp`. A setting it does not have yet can go through `RDP_EXTRA`, extra `xfreerdp3` options
([every setting](../configuration.md)).

## Try it in ten minutes

1. Write the ISO to a USB stick and boot the box from it: it runs live, nothing is installed, and a hardware test
   checks it first.
2. Fill in the broker or the PC, and sign in.
3. Happy with it: install it from the live system, or keep running it live.

The whole path, up to a managed fleet: [getting started](getting-started.md).

## Questions

### Is it really free?

Yes, for any number of devices, with no account and nothing to register. The thin client is open source; the Windows
manager is free for any use.

### Can I use my own FreeRDP options?

Yes: `RDP_EXTRA` adds `xfreerdp3` options to every session, and a device can keep its FreeRDP as it is with
`/etc/openthinrdp/freerdp-pinned`.

### Does it run on a Raspberry Pi?

On a Raspberry Pi 4, with a new SD card image ([Raspberry Pi thin client](raspberry-pi-thin-client.md)). On x86 it
runs on any 64-bit PC or thin client with 2 GB of RAM ([hardware](../hardware.md)).

### Does it do Citrix or Horizon?

It is built for RDP: Windows Remote Desktop, RDS, VDI and single PCs. Citrix and Omnissa Horizon have their own
protocols and clients.
