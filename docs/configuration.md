# Configuration

Every setting is a `KEY=value` line. A device reads them in this order, the first file that has the key wins:

1. `/etc/openthinrdp/openthinrdp.conf`: this device (settings dialog ⚙, central settings)
2. `/etc/openthinrdp/site.conf`: your organization, built into the image from `image/site/site.conf`
3. `/opt/openthinrdp/defaults.conf`: project defaults

An empty value in a higher file clears a lower one on purpose (e.g. `TITLE=` in the device file).

The device file is written by the settings dialog **and** by the central settings, and the central settings
win: in practice the order is `config\<hostname>.conf` > `config\common.conf` > settings dialog > `site.conf` >
defaults. A key removed from the central files goes back to `site.conf`/defaults, so all devices stay alike
(see [management.md](management.md)).
Values are validated on the device (`otr/settings/`) with the same rules wherever they come from (dialog, central
settings, manager); invalid central settings are refused as a whole and the previous ones stay.

The reference with comments is [`rootfs/opt/openthinrdp/defaults.conf`](../rootfs/opt/openthinrdp/defaults.conf).

## Remote desktop

| Key | Default | Meaning |
|---|---|---|
| `BROKER` | | RD Connection Broker, or directly a session host or any Windows PC with Remote Desktop on: name or IP, optionally `name:port` (a PC behind port forwarding). Empty = the settings dialog opens at start |
| `BROKER_FALLBACK` | | other brokers, space separated (`name[:port]`), tried in turn from the 3rd attempt |
| `DOMAIN` | | Windows domain of the users |
| `LOAD_BALANCE_INFO` | | RDS collection, as `loadbalanceinfo` in the .rdp file, e.g. `tsv://VMResource.1.VDI` |
| `DEFAULT_USER` | | user name pre-filled in the sign-in form |
| `SETUP` | | `domain` = an Active Directory domain (brokers, collections, central management); `workgroup` = computers not in a domain (one PC or virtual machine): the settings show only what applies. Empty = guessed: `domain` when a domain, a collection, a fallback broker, 802.1X or a management folder is set, `workgroup` otherwise. Asked at the first start |
| `REMEMBER_PASSWORD` | `off` | `on` = the password of `DEFAULT_USER` is remembered, kept like the other secrets of the device (sealed in the TPM when there is one); at power on the session opens by itself. A password Windows refuses is forgotten, and asked again |
| `SIGNIN` | `password` | How people sign in: `password` (as always), `pin`, `badge` or `badge-pin` (the badge, then the PIN). The PIN or the badge opens a credential kept in the TPM 2.0 of the device for the Windows user it is meant for: a key made in the TPM with its certificate (a smart card sign-in; the company's certificate authority issues it, the key never leaves the TPM) or, without a certificate authority, the Windows password sealed in the TPM. The manager enrols the people on the devices where they may sign in (`signin-key.sh`). Whose PIN or badge it is comes from a fingerprint made in the TPM, which works only after the usual start of the device. 5 wrong in a row and the device waits a minute, twice as long after each new one; 20 and it takes no more until the manager unblocks it. A device without a TPM 2.0, or without anybody enrolled, signs in with the password. It needs the [licence of the site](management.md#licence-of-the-sign-in-with-a-pin-or-a-badge); without it the Windows password is asked. With `badge` alone the number of the badge is the only secret: a 125 kHz badge can be read or copied with a cheap reader, so use `badge-pin` with those readers. |
| `SIGNIN_PASSWORD` | `off` | With a PIN or a badge: `on` = the Windows password too, chosen with a link under the field of the sign-in screen, for one sign-in (a person not enrolled yet, a badge forgotten), and said in the access log. It goes around the limit of the wrong PINs. `off` = only the PIN or the badge (the password only on a device without a TPM 2.0 or without anybody enrolled) |
| `SIGNIN_DESKTOP` | `station` | `station` = the desktop of the station: its Windows user is `DEFAULT_USER`, shown and not changed, and every person allowed here opens it with their own PIN or badge (the manager knows who it was). `personal` = the person's own desktop: the user name is typed (a badge alone says it) |
| `SIGNIN_LOCK` | `0` | Minutes without keyboard and mouse after which a session signed in with a PIN or a badge leaves the device (it stays open on its server) and the sign-in screen asks again. A badge shown during a session does the same, and the person of that badge signs in. `0` = never |
| `SIGNIN_KDCS` | | Sign-in with a certificate: the domain controllers whose certificates the device accepts, DNS names separated by spaces. Empty = the ones that answer for the domain name |
| `SIGNIN_NETBIOS` | | Sign-in with a certificate: the short (NetBIOS) name of the domain, e.g. `CONTOSO` for contoso.com (the broker names the user with it). Empty = the first part of `DOMAIN` |
| `CLOCK` | `24` | The clock of the sign-in screen: `24` or `12` hours |
| `BADGE_READER` | | The badge readers, USB ids (`vendor:product`) separated by spaces. The device keeps them for itself (`otr/kiosk/badge.py`): a badge never types into Windows. Empty = the readers that call themselves so (RFID, ID card, IC reader in their name). A QR reader for the QR cards of the manager goes here by its USB id: a barcode reader is never taken by its name, so the one of a till keeps typing into Windows |
| `CONNECTIONS` | | other computers to connect to, in a workgroup (names or addresses, optionally `:port`, separated by spaces): the sign-in screen then offers `BROKER` and these |
| `WAKE_MAC` | | wake the PC before connecting: its MAC address, learned by the device at the first connection when the PC is on the same network (or written here). Empty = never woken |
| `WAKE_WAIT` | `180` | seconds to wait for the port of the PC after the magic packet, sent 3 times (10-600) |
| `TRANSPORT` | `auto` | `auto` = UDP, TCP when UDP is blocked or fails; `udp` = UDP only; `tcp` = TCP only. See [udp.md](udp.md) |
| `RDP_AUTH` | `negotiate` | `negotiate` = Kerberos, NTLM when Kerberos is not available (`DOMAIN` must be the full DNS name, e.g. `example.local`); `kerberos` = Kerberos only: the sign-in fails instead of falling back to NTLM (for domains that turned NTLM off, and to see a broken Kerberos setup at once); `ntlm` = NTLM only. Behind an alias shared by several brokers the device connects to one of them by its own name, so that the Kerberos ticket is for the server it talks to |
| `RDP_REMOTE_GUARD` | `off` | `on` = protected sign-in, Remote Credential Guard (beta): the password or the PIN does not reach the Windows computer, which asks the device for what it needs. Only straight to a PC or server of the domain: not through a Connection Broker nor an RD Gateway (a limit of Microsoft). Kerberos only: the device must reach a domain controller; there is no NTLM instead, the sign-in fails. The computer must have *Remote host allows delegation of non-exportable credentials* enabled (Group Policy: *Computer Configuration > Administrative Templates > System > Credentials Delegation*). It must also accept this kind of sign-in: the DWORD value `DisableRestrictedAdmin` = `0` in `HKLM\SYSTEM\CurrentControlSet\Control\Lsa` of that computer ([Microsoft: Remote Credential Guard](https://learn.microsoft.com/en-us/windows/security/identity-protection/remote-credential-guard)); without it Windows refuses the sign-in: *Account restrictions are preventing this user from signing in* |
| `RDP_CERT` | `tofu` | `ignore`, `tofu` (trust on first use) or `verify` |
| `RDP_GATEWAY` | | RD Gateway (Remote Desktop Gateway) for devices outside the office: `name[:port]`, 443 when no port. See [RD Gateway](#rd-gateway) |
| `RDP_GATEWAY_USE` | `always` | `always` = every connection through the gateway; `detect` = a server on the local network straight, the others through the gateway |
| `RDP_GFX` | `progressive,AVC420:off,AVC444:off` | `/gfx` options. Without a GPU on the server this keeps text pixel exact |
| `RDP_KEYBOARD` | | keyboard layout id for Windows, e.g. `0x00000409`. Empty = taken from the keyboard of the device (`KEYBOARD`), which is right in almost every case: leave it empty unless Windows must use a layout different from the device's own. Set to the same layout as `KEYBOARD` it can make things worse, not better (with `de` on both, `Z` typed `y` and `=` could not be typed, #270) |
| `MULTIMON` | `auto` | `auto` = every monitor when more than one is connected (`/multimon`), `off` = only the main one |
| `DISPLAY_RESOLUTION` | `native` | `native` = what each monitor prefers, or `WIDTHxHEIGHT` (e.g. `1920x1080`) on every monitor that offers it; the others keep their own |
| `DISPLAY_SCALE` | `auto` | size of text and buttons on the device, on the web page and in the remote desktop (Windows gets it as its display scale): `auto` = 200 on a monitor 3200 pixels wide or more (4K), 100 otherwise; or `100`, `125`, `150`, `175`, `200`. A `/scale` option in `RDP_EXTRA` wins for the remote desktop |
| `DISPLAY_MAX_BPC` | `auto` | most bits per colour on the cable of each monitor (the `max bpc` of the video driver, e.g. amdgpu, i915): `auto` = what the driver chooses, nothing changed at the start; `8` for a monitor or adapter that shows nothing with more (the remote desktop never sends more); or `10`, `12`, `16`. A change sets the mode again: the monitor loses the picture for a moment at every start. Back to `auto` from the next start. Since 0.4.5 (default `8` until 0.4.7) |
| `DISPLAY_PRIMARY` | `auto` | the main screen by its number (the place of its video output among the connected ones; the Screens button of the sign-in screen shows each number): Windows puts its taskbar there. `auto` = as the video driver chooses. Since 0.4.5 |
| `DISPLAY_ORDER` | | the screens from left to right by number, e.g. `2,1` or `2,1,3`; screens not listed follow on the right. Empty = in the order of the video outputs. Since 0.4.5 |
| `SCREENS_BUTTON` | `on` | with two monitors or more the sign-in screen has a Screens button: anyone chooses the main screen and the order there, without the PIN of the settings. Not shown when the management folder sets `DISPLAY_PRIMARY` or `DISPLAY_ORDER`. `off` = only from the settings. Since 0.4.5 |
| `RDP_EXTRA` | | extra xfreerdp3 options (letters, digits, `/:+,._=#-` and spaces only) |
| `SHUTDOWN_SECS` | `10` | after the user disconnects, switch off after these seconds (0 = never) |
| `SESSION_BAR` | `off` | `on` = FreeRDP's bar at the top of the session, with a button that closes it (as a disconnect from Windows: the session stays open on the computer). Off: the session is left from Windows (Start > user > Disconnect or Sign out) |
| `SESSION_CLOSE_KEY` | | a key combination that closes the session the same way, e.g. `Ctrl+Alt+Q`: Ctrl, Alt or Win (and Shift) with one key, not sent to Windows. Empty = none |
| `AUTO_RETRY` | `on` | `on` = the device connects again by itself, see [Automatic attempts](#automatic-attempts). `off` = one attempt per sign-in: no waiting for the machine, no other broker, no reconnection after a drop; the screen says what happened, with a button to try again |
| `RDP_LOG_ARCHIVE` | `off` | `on` = the FreeRDP log of every attempt and session is kept on the device, see [FreeRDP logs kept on the device](#freerdp-logs-kept-on-the-device) |
| `RDP_LOG_DAYS` | `30` | how many days the kept logs stay (1-365) |
| `RDP_LOG_MB` | `100` | most MiB the kept logs take in all, the oldest go first (10-1000) |

The device switches off only after a deliberate end (disconnect, sign out, Windows shut down from the session, VM
shut down by an administrator): a Windows that was shut down is not started again. Every other ending (network drop,
crash, server restart) reconnects by itself (see [Automatic attempts](#automatic-attempts)). A session taken over by another device shows "Session opened
elsewhere" with *Resume here* instead of reconnecting. When Windows restarts, or the broker answers but the virtual
machine is not ready (it is starting, restarting or installing a Windows update), the device shows *Waiting for
Windows* with a Cancel button and tries again, without counting attempts, for up to 5 minutes.

### Automatic attempts

**With a session collection of RDS** (`LOAD_BALANCE_INFO` starting with `tsv://MS Terminal Services Plugin`, case
ignored) many devices that insist do not help a server that cannot open sessions, so the attempts made by themselves are
few and come after growing pauses:

- **The computer does not finish opening the session** (`ERRCONNECT_ACTIVATION_TIMEOUT`), and the broker has not said
  that it is starting a virtual machine: tried again after about 30 s, 1, 2 and 5 minutes, then a message with a
  *Try again* button. When the broker says it loads, wakes or boots the machine, the device waits for it as said above.
- **A session drops**: one reconnection at once, then the same pauses; after them the device asks. A session that
  lasted 5 minutes starts the count again.

Each pause is up to 20% shorter or longer by chance, so that the devices of a site do not all come back at the same
moment. The screen counts it down, with a *Cancel* button. Since 0.5.1.

**Everywhere else** (a pool of virtual machines, `tsv://VMResource...`; no `LOAD_BALANCE_INFO`; one PC or no broker)
the device behaves as before: a time run out behind a broker is a virtual machine starting, tried again every few
seconds for up to 5 minutes, and a session that drops is reconnected at once (up to 20 drops in a row).

`AUTO_RETRY=off` turns every automatic attempt and reconnection off, in every case.

### FreeRDP logs kept on the device

With `RDP_LOG_ARCHIVE=on` every run of FreeRDP, failed attempts included, leaves a compressed file in
`/var/log/openthinrdp/freerdp` on the device (it stays over a restart). Its first line says when it started and ended,
how long it took, the exit code and the error, the number of the attempt, whether it was a reconnection, the broker and
the computer; the log of FreeRDP follows, without passwords. The files go after `RDP_LOG_DAYS` days, and the oldest
ones when all of them take more than `RDP_LOG_MB` MiB. The [diagnostics of the device](management.md#diagnostics-of-a-device)
take the newest ones. A session still open when the device is switched off is not archived: its log is in
`/var/log/openthinrdp/last-session.log`.

### What the device waits for, and what it says

The waits come from what is heard, not from a fixed time alone:

| What happens | What the device does |
|---|---|
| The VPN is not up yet at a sign-in | waits for its tunnel, up to 60 s |
| The broker says it is at work (status messages) and has not sent the device on | waits and asks again, without counting attempts, up to 5 minutes |
| The broker accepts the sign-in and then says nothing | goes to `BROKER_FALLBACK`; without one, says that the broker seems stuck |
| The broker says the virtual machine is waking, booting or being loaded | asks again every 12 s, without counting, within the 5 minutes above |
| The broker has no free computer, rejects the collection or cancels | says it at once |
| The broker does not find the computer | asks the fallback broker once, then says it |
| A PC woken with Wake-on-LAN answers on its port but not yet with a sign-in | tries again after 10, 20, 30 s without counting, for up to 2 minutes |
| A PC without `WAKE_MAC` does not answer | one connection check, then it says so |
| The RD Gateway cannot reach the computer | asks again every 15 s for up to 3 minutes; no Wake-on-LAN and no direct check of the computer through a gateway (unless `RDP_GATEWAY_USE=detect`) |
| The RD Gateway refuses the user or the computer | says it at once |
| The network cuts a session and the computer behind the broker stays silent for 30 s | asks with *Reconnect* before the broker starts it again |
| A refused user or password | never tried again |

The screen of a failure ends with the phase it stopped in and the name of the code, e.g. `Phase: broker
(CB_DESTINATION_POOL_NOT_FREE)`; the events of the device say the same, `[phase: broker, reason: ...]`.

### RD Gateway

A device in a branch office or at home reaches the RDS deployment through its **RD Gateway**, the role that
carries RDP over HTTPS (port 443), so that nothing but 443 is published on the Internet. Set `RDP_GATEWAY` to its
public name, e.g. in `config\<hostname>.conf` of the devices that are outside, or in `common.conf` with
`RDP_GATEWAY_USE=detect` for devices that move:

```
RDP_GATEWAY=rdgateway.example.com
```

- The broker and, after its redirect, the virtual machine are reached through the gateway with the **credentials of
  the session**: the user signs in once. Who may connect, and to which servers, is decided by the policies of the
  gateway (RD CAP and RD RAP).
- **UDP through the gateway** (since 0.5.0, FreeRDP 3.35.0): when the gateway offers it (its UDP transport, UDP port
  3391, to open in the firewall besides TCP 443), the session uses UDP through it; else TCP. `TRANSPORT` holds as
  without a gateway. `/network:auto` stays: the server adapts frame rate and image quality to the line.
- **Certificate.** The gateway presents its HTTPS certificate: with `RDP_CERT=verify` it must be trusted by the device
  (a public certificate, or your CA in the `ca/` folder of the site files).
- **Kerberos** needs the domain controllers: outside the office, with no KDC proxy, use `RDP_AUTH=negotiate` (NTLM
  when Kerberos cannot be reached) or `ntlm`.
- The diagnostics of the device (ℹ on the sign-in screen) test the gateway on its port instead of the brokers on
  3389. A session that the server closes with code 1 counts as ended: through a gateway the device cannot ask the
  virtual machine whether it still runs.

## USB

| Key | Default | Meaning |
|---|---|---|
| `USB_MODE` | `all` | `all` = every device except keyboard, mouse, touch screen, hub, Bluetooth adapter, network adapter, smart card reader, webcam and USB headset goes to Windows as a whole device (RemoteFX USB redirection). `disks` = USB sticks stay on the thin client, are mounted there and appear in Windows as redirected drives (`\\tsclient`), also when plugged in during a session (since 0.1.7). `auto` = device by device: a device that is only storage (every interface mass storage: a stick, a card reader, a disk) as a drive, as with `disks`; a device with storage and something else (an instrument with a serial port, a key with its own Windows driver) whole, as with `all`, so that its driver gets all of it. Plugged in during a session, `auto` works as `disks`: FreeRDP's filter sees a class on any interface, so a device with storage and something else stays here too. `list` (0.3.14) = only the devices listed in `USB_REDIRECT` go to Windows, whole, also when plugged in during a session; nothing else does, and no USB stick appears as a drive unless its `VID:PID` is in `USB_LOCAL`. For sites where USB storage must not reach the session: keyboard, mouse and touch screen keep working on the device, sound devices and webcams through their own channels |
| `USB_REDIRECT` | | `VID:PID` list always passed whole, in every mode (smart card readers excepted: they always go through the smart card channel) |
| `USB_LOCAL` | | `VID:PID` list never passed whole, in every mode, also plugged in during a session: their storage appears in Windows as a drive (a stick that should be a drive while `USB_MODE=all`). Wins over `USB_REDIRECT`. The manager sets it from the peripherals of a device |
| `CAMERA_H264` | `off` | `on` = the H.264 a webcam produces itself goes to Windows as it is (no work here, but no frame can be dropped: a late one holds the next); `off` = the webcam is read in MJPEG and encoded here, where a frame that comes late is dropped and the picture keeps up |
| `CAMERA_HWACCEL` | `on` | the webcam encoded on the video engine of the processor (Intel Quick Sync, VA-API); `off` = on the processor itself. Without a video engine it falls back to the processor |
| `CAMERA_MAX` | `auto` | the largest resolution of the webcam offered to Windows, which picks the largest it is offered: `auto` = 1080p when the video engine encodes H.264, else 720p; `720p`, `1080p`, `max` (the largest of the webcam, 2K and more) |

What stays here stays also when it is plugged in during a session (0.5.0): the devices of `USB_LOCAL`, smart card
readers, network adapters (also one the device had not seen before), the touch screens it has seen and the disk the
system runs from.
That disk is never mounted, ejected or written as a stick either, and while the device cannot read which disks it
runs from, no USB storage is touched.

A USB serial adapter is a COM port of the session (COM1, COM2..., the built-in port too) as long as it stays on the
thin client. One that goes to Windows whole (`USB_MODE=all` or `auto`, `USB_REDIRECT`) is not also a COM port: Windows
drives it with its own driver. To have it as a COM port instead, put its `VID:PID` in `USB_LOCAL`.

A USB stick passed whole (`USB_MODE=all`) gets its drive letter from Windows inside the session of the user it is
redirected to, as on a physical PC. That letter is not visible to services or to other sessions, so a tool running
as SYSTEM sees no letter: this is how Windows works, not something to fix by assigning letters.

Webcams and USB sound devices (headsets, speakerphones) stay on the thin client: the camera goes through the RDP
camera channel and appears in Windows as "*name* (redirected)", the microphone and the speaker through the RDP
audio channels ("Remote Audio"). Passed as whole USB devices they reach Windows as devices of the console session,
and the apps of the remote session see no microphone at all. When there is no USB microphone the thin client's
own input is used. A device listed in `USB_REDIRECT` is still passed whole.

Plugged in or out during a session (0.4.5): a headset or speakerphone becomes the speaker and the microphone of the
session at once, and the built-in ones are used again when it is unplugged, without reconnecting. A webcam plugged in
or out during a session reaches Windows by itself, without reconnecting.

## Network

| Key | Default | Meaning |
|---|---|---|
| `NETMODE` | `dhcp` | `dhcp` or `static` |
| `IPADDR`, `NETMASK`, `GATEWAY` | | static address (static mode only). On a device with two network ports it is given to the one with the cable, also after the cable moves |
| `DNS1`, `DNS2` | | DNS servers; empty = from DHCP. Required with a static address |
| `NTP` | | time servers; empty = Debian pool |
| `PROXY` | | proxy of the network, for what the device does on the Internet: `name:port`, or `user@name:port`. Empty = straight to the Internet. See [Proxy](#proxy) |
| `PROXY_PASSWORD` | | password of the user written in `PROXY`. Kept on the device like the 802.1X password; never shown |
| `PROXY_EXCEPT` | | names, addresses or networks reached without the proxy, space separated |
| `RDP_PROXY` | `off` | `on` = the remote desktop connection goes through `PROXY` too (TCP only) |
| `TIMEZONE` | | time zone of the device, as Linux names it (`Europe/Amsterdam`, `Europe/Rome`, `UTC`): the clock, the logs, the power schedule and the time zone of the session. Empty = the one of the image (`Etc/UTC` in the published ISO, so set it) |
| `REPORT_INTERVAL` | `5` | minutes between two reports of the status and readings of the central settings, 2 to 30; each report comes up to a minute later at random. The manager counts a device off after three intervals (15 minutes at least) |
| `HOSTNAME` | `thinclient-` + the last 6 digits of the MAC address | name of the device (the system host name, not stored in the settings file) |
| `WIFI` | `off` | `on` = use Wi-Fi when no cable is connected |
| `WIFI_SSID`, `WIFI_COUNTRY` | | network name, regulatory country (two letters) |
| `WIFI_PSK` | | password or 64-hex key. Only in central settings or the dialog; kept as a secret of the device |
| `WIFI_SSID_2`, `WIFI_SSID_3`, `WIFI_SSID_4`, `WIFI_PSK_2`, `WIFI_PSK_3`, `WIFI_PSK_4` | | up to three more networks (WPA2-Personal) for every device, e.g. two buildings: their keys kept as `WIFI_PSK`. The device joins whichever is around, the strongest when more are, as well as the networks a user adds from its Wi-Fi page (up to 10, *Forget* there) |
| `WIFI_SECURITY` | `psk` | `psk` = a password (WPA2-Personal, `WIFI_PSK`); `peap` or `tls` = WPA2/WPA3-Enterprise with the 802.1X settings below. See [802.1X and Wi-Fi Enterprise](#8021x-and-wi-fi-enterprise) |
| `DOT1X` | `off` | 802.1X on the cable: `peap` (an account and its password) or `tls` (a certificate of the device). See [802.1X and Wi-Fi Enterprise](#8021x-and-wi-fi-enterprise) |
| `EAP_IDENTITY` | | the identity: `DOMAIN\user`, `user@domain`, `host/name.domain`. With `tls`, empty = the common name of the certificate |
| `EAP_ANONYMOUS` | | outer identity, sent in clear before the tunnel, e.g. `anonymous@example.com`. Empty = the identity |
| `EAP_CA` | `system` | the authority that signed the certificate of the RADIUS server: `system` (the system trust store, with the CAs of the site) or the name of a `.crt` file in `/etc/openthinrdp/ca` |
| `EAP_SERVER_NAME` | | name(s) the certificate of the RADIUS server must be for (or a name under them), space separated. Always set it |
| `EAP_PASSWORD` | | the PEAP password. Only in the dialog, the central settings or sent by the manager; stored only as a secret of the device |
| `VPN` | `off` | `wireguard` or `openvpn`: the device's own VPN, for devices outside the office. See [VPN](#vpn) |
| `VPN_SERVER`, `VPN_SERVER_KEY` | | WireGuard: the server, `name[:port]` (51820 when no port), and its public key |
| `VPN_ADDRESS` | | WireGuard: the address of this device in the tunnel with its prefix, e.g. `10.8.0.15/24`. One per device: ignored in `common.conf` |
| `VPN_ROUTES` | | networks of the office through the tunnel (CIDR, space separated); empty = all the traffic (WireGuard). With OpenVPN, added to the routes the server pushes |
| `VPN_DNS` | | DNS servers of the office, in front of the others while the tunnel is up. Empty: WireGuard keeps the DNS it has, OpenVPN takes the ones the server pushes |

### Proxy

A device behind a proxy needs `PROXY` to check the licence, fetch updates and send the anonymous data. Set it like any
other setting: in the dialog of the device, in `common.conf`, for a group or for one device: in the coming manager 1.4.0, or written by hand in the configuration files.

```
PROXY=proxy.example.com:3128
PROXY_EXCEPT=.example.local 192.0.2.0/24
```

With a proxy that asks for a user name and a password:

```
PROXY=EXAMPLE\devices@proxy.example.com:3128
PROXY_PASSWORD=its-password
```

- In the user name write `@` as `%40` (`user%40example.com@proxy.example.com:3128`), `/` as `%2F`, `:` as `%3A`,
  `%` as `%25`, a space as `%20`. The password is written as it is, in `PROXY_PASSWORD`: `PROXY` takes none.
- **Through the proxy**: the updates, the licence list, the key of a repository, the anonymous data and the hardware
  report, the packages apt asks a Debian mirror for, Tailscale, and the browser of the device (kiosk page and web
  button).
- **Never through the proxy**: names without a dot, names ending in `.local` or `.localhost`, private and link-local
  addresses, and what `PROXY_EXCEPT` names (a name with its subdomains, `.suffix`, an address, a network, `*` for
  everything). The management folder, the domain and the remote desktop computers of the local network stay direct.
- **Not through a proxy at all**: the time servers (NTP), the VPNs (WireGuard and OpenVPN) and the remote desktop,
  unless `RDP_PROXY=on`.
- **Sign-in of the proxy**: "Basic" and NTLM (version 2), with a user name and a password; a proxy that offers
  "Negotiate" is answered with NTLM inside it. **Not Kerberos**: the device is not in the domain, so a proxy that
  accepts Kerberos only cannot be used; let the devices through it by their addresses. When `PROXY` names a user, the
  programs of the device take a relay of the device itself (`127.0.0.1:18128`, `openthinrdp-proxy.service`) as their
  proxy, and the relay signs in: the browser asks nothing. Every program on the device can use that relay, so give the
  devices an account of the proxy used for nothing else. A wrong password is tried at every connection: where the
  account locks after some failures, check it on one device before giving it to all.
- **The password**: on the device it is in the TPM, or in a file that root alone reads (like the 802.1X password). It
  is never written in the status, the event log or the diagnostics. Written in a file of the management folder it is in
  clear text, like every password written there: whoever reads the folder reads it.
- With `RDP_PROXY=on` the connection to the computer (or to the RD Gateway) is opened through the proxy with `CONNECT`,
  which the proxy must allow to that port; UDP is off, and there is no Wake-on-LAN check of the computer.

The device says when the proxy does not answer or refuses it: in the event log, in the diagnostics, in the self-test,
and in the status the manager reads (checked every hour). The sign-in screen says nothing about the licence.

### VPN

The other way for a device outside the office: its own tunnel to the office network, WireGuard or OpenVPN. Through
it go the broker, the management folder (status, central configuration, updates) and the DNS of the office, so the
device works as it does inside. Compared with the [RD Gateway](#rd-gateway): no gateway server to publish, and inside
WireGuard the session **keeps UDP**; a VPN server is needed instead, often the firewall of the office.

**WireGuard**, set in the manager or in the configuration files:

```
# config\common.conf
VPN=wireguard
VPN_SERVER=vpn.example.com
VPN_SERVER_KEY=<public key of the server>
VPN_ROUTES=192.168.0.0/23
VPN_DNS=192.168.1.10

# config\<hostname>.conf
VPN_ADDRESS=10.8.0.15/24
```

- The **private key is made on the device** at the first start with `VPN=wireguard` and never leaves it (a secret,
  in the TPM when there is one). Its public key is in the status report (`VPN_PUBLIC_KEY`); in the manager, the
  Summary of the device shows it, and a double click or Ctrl+C on that row copies the `[Peer]` block to add on the
  server (the public key and `AllowedIPs` = the address of the device /32). Until the server knows it, the state
  says *no answer from the server yet*.
- `VPN_ROUTES` empty sends **all the traffic** through the tunnel: the server itself stays on the local way, the
  default route of the local network stays and is used again as soon as the tunnel goes.
- A server name is resolved again when the tunnel stays silent for 3 minutes (a dynamic address). The tunnel sends a
  keepalive every 25 s, so that a NAT router at home keeps it open.

**OpenVPN**: `VPN=openvpn`, and the profile of the device (the `.ovpn` file the VPN provider or the firewall gives)
sent from the manager with **VPN profile...** (device header, shown when `VPN=openvpn`), with the user and password
when the profile asks for them (`auth-user-pass`).

- Profile and password go **over SSH** with the key of the vault (`SSH=on` on the device) and are secrets of the
  device: they never go through the management folder, which every device can read, and never on a command line.
  The profile is refused when it would run commands or write files (`script-security`, `up`/`down`, `plugin`,
  `management`, `log`...): the scripts that run are the device's own.
- The tunnel restarts by itself when it drops. A **password the server refuses** is tried again only after an hour
  (or as soon as the manager sends new credentials): retried every few seconds, it would lock a domain account.
- DNS servers pushed by the server (`dhcp-option DNS`) are used unless `VPN_DNS` names others.

The state of the VPN is in the report (`VPN=`), in the manager (Summary, Network) and in the diagnostics of the
device. Events: *VPN: ...* in the event log.

### 802.1X and Wi-Fi Enterprise

Corporate networks often admit nothing on a switch port that has not authenticated with **802.1X**, and enterprise
Wi-Fi uses **WPA2/WPA3-Enterprise**, the same protocol over the air. The device does both with `wpa_supplicant`:

- `DOT1X=peap` or `tls`: 802.1X on every wired adapter (one `openthinrdp-dot1x@<adapter>` service each,
  `wpa_supplicant -D wired`).
- `WIFI_SECURITY=peap` or `tls`: the Wi-Fi network of `WIFI_SSID` as WPA2- or WPA3-Enterprise.
- **One block of EAP settings serves both**: the same account (PEAP) or the same certificate (EAP-TLS) on the cable
  and on the Wi-Fi, as a Windows PC uses the same credentials for both. A network that wants a different identity on
  each is rare enough not to double every setting.

Two methods, the ones Windows NPS and FreeRADIUS offer for domain devices:

| | PEAP (`peap`) | EAP-TLS (`tls`) |
|---|---|---|
| Who authenticates | an account and its password (PEAP-MSCHAPv2) | a certificate of the device and its private key |
| Where the secret comes from | the settings dialog (*802.1X password*), `EAP_PASSWORD` in the central settings, or the manager (**802.1X...**, over SSH) | the manager (**802.1X...**, over SSH): a `.pfx` as Windows exports it, or a PEM certificate and its key |
| Identity | `EAP_IDENTITY`, e.g. `EXAMPLE\svc-thin-8021x` | `EAP_IDENTITY`, or empty = the common name of the certificate |

```
# config\common.conf: every device on 802.1X ports with one service account (PEAP)
DOT1X=peap
EAP_IDENTITY=EXAMPLE\svc-thin-8021x
EAP_ANONYMOUS=anonymous@example.com
EAP_CA=corp-root.crt
EAP_SERVER_NAME=nps.example.com
```

**The server is always checked.** The device sends nothing secret before the RADIUS server has shown a certificate
signed by `EAP_CA` and made out to `EAP_SERVER_NAME` (or a name under it, `domain_suffix_match`); a server that fails
either check is refused (*certificate of the server not accepted: ...*) and the password never leaves the device.
`EAP_CA=system` trusts the system store, which holds the public authorities **and** the authorities of your site
(`ca/*.crt` of the site files, `/etc/openthinrdp/ca`); a file name (e.g. `corp-root.crt`, from that folder) trusts that
authority only. **Set `EAP_SERVER_NAME` always**: without it any server with a certificate of `EAP_CA`, with `system`
any server with a public certificate, would get the password; the status of the device says so with a WARNING, and the
manager notes it when the settings are saved.

**On the cable**, in the order things happen:

1. The adapter comes up (boot, a USB adapter plugged in, settings changed): its supplicant starts. The address is
   asked at the same time (DHCP, or the static one): nothing waits for the authentication.
2. **Authenticated**: the port is open, and the address is asked again (`networkctl reconfigure`): a switch may put an
   authenticated device in another VLAN than before.
3. **Refused**: the device keeps the network the switch gives a refused device (a guest or restricted VLAN, or
   none); if the port was open before, the address is asked again. The reason is in the state: *password refused by the server*, *certificate of the server not accepted:
   Domain suffix mismatch (...)*, *refused by the server (certificate, account or network policy)*.
   A **PEAP password the server refuses is not tried again for an hour**, or until a new one arrives (dialog, central
   settings, manager): switches ask again every minute, and a domain account would be locked. A refusal that comes
   before the password was sent (a RADIUS server that does not answer) is tried again after 15 s, then 30 s, and so on
   up to an hour.
4. **No authenticator**: a port that does not answer 802.1X at all (a switch without it, a desk at home) has the
   network anyway, and after 15 s the state says *no authenticator: DHCP without 802.1X*. A device set up for
   802.1X works on any switch; the supplicant keeps listening, and a switch that starts 802.1X later is answered.
5. **Cable out and in**: authenticated again (an EAPOL-Start of its own after 2 and 8 s, when the switch does not ask
   first).

Missing pieces are no error of the settings (the password or the certificate come later, from the manager): the state
says *incomplete: no password* or *no client certificate*, and the network works without 802.1X meanwhile.

**Secrets.** The PEAP password and the private key of the certificate are secrets of the device, kept like the Wi-Fi
key: in the TPM when there is one (`TPM_SECRETS`), otherwise in root-only files; never in the settings files, never in
the status. The manager sends them with **802.1X...** in the header of a device (shown with `DOT1X` or an enterprise
Wi-Fi), over SSH with the key of the vault (`SSH=on`), on standard input: never through the management folder, which
every device can read. A certificate is checked twice, in the manager (the password of a `.pfx`, its private key, the
dates, the use for client authentication) and on the device with openssl (the key belongs to the certificate, not
expired); the key is kept **decrypted**, its password nowhere. `EAP_PASSWORD` in `common.conf` works too (compared by
its hash, applied once), but every device that reads the file can read it: per device, prefer the manager.

**Getting there the first time.** A device on a port that admits nothing without 802.1X has no network until it is set
up: type the PEAP settings in its settings dialog (section *802.1X*), or set it up first on a port without 802.1X, or
one with MAC authentication bypass or a guest VLAN that reaches the management folder. EAP-TLS needs the network once
anyway, for the manager to send the certificate.

**State and troubleshooting.** The report has `DOT1X=` (adapter by adapter: *authenticated (PEAP, server ...)*,
*failed: ...*, *no authenticator*, *incomplete: ...*, *no link*, or `off`), shown in the manager (Summary, Network) and
in the diagnostics of the device; `WIFI_STATUS` says *(802.1X PEAP)* or what is missing. Events: *802.1X: authenticated
on eth0 (...)*, *802.1X: failed on eth0: ...*, *802.1X: no authenticator on eth0 ...*. Everything the supplicant says:
`journalctl -u openthinrdp-dot1x@eth0` (SSH).

**Wi-Fi Enterprise** joins WPA2-Enterprise and WPA3-Enterprise networks (`WPA-EAP` and `WPA-EAP-SHA256`, protected
management frames when the access point offers or requires them), with the same EAP settings and the same checks of
the server. Not supported: WPA3-Enterprise 192-bit (Suite B), and WPA3-Personal (SAE) for `psk` networks. On Wi-Fi the
supplicant's own back-off applies to a refused password (10 s, then longer), not the hour of the cable.

#### Windows NPS: PEAP with domain accounts

1. Install the *Network Policy and Access Services* role and register the NPS server in Active Directory.
2. **Server certificate.** NPS needs a certificate for its name, e.g. `nps.example.com`, from your AD CS (the *RAS and
   IAS Server* template, autoenrollment for the NPS server), or any CA. Export the root CA as Base-64 (`.cer`), put it
   in the site files as `ca/corp-root.crt` (image or update package), and set `EAP_CA=corp-root.crt` (or `system`) and
   `EAP_SERVER_NAME=nps.example.com`.
3. **RADIUS clients**: the switches (and Wi-Fi controllers) with their address and shared secret.
4. **Network policy**: conditions *Windows Groups* = a group of the accounts the devices use, *NAS Port Type* =
   Ethernet (and Wireless - IEEE 802.11); constraints, *Authentication Methods*: **Microsoft: Protected EAP (PEAP)**,
   edited to use the server certificate above, with *Secured password (EAP-MSCHAP v2)* inside. Leave the other methods
   off. A refused device: the reason is in the NPS log (Event Viewer, *Network Policy Server*).
5. The device: `DOT1X=peap`, `EAP_IDENTITY=EXAMPLE\account` (a user account: a thin client has no domain computer
   password to use), its password with the manager or the dialog.

#### Windows NPS: EAP-TLS with certificates from AD CS

1. A **certificate template** for the devices: duplicate *Workstation Authentication* (or *User*), Enhanced Key Usage
   *Client Authentication*, *Allow private key to be exported*, subject from the request or built from Active Directory.
   Issue one certificate per device, e.g. for a computer account created for it, subject `CN=host/thin1.example.com`
   (and that name as DNS name in the subject alternative name), and export it with its private key as `.pfx`.
2. NPS maps the certificate to an account in Active Directory. With the *strong certificate mapping* that Windows
   enforces (KB5014754), give the certificate the security identifier of the account (issued by an enterprise CA for
   that account) or map it explicitly on the account (`altSecurityIdentities`), otherwise the mapping, and the
   authentication, may fail.
3. **Network policy** as for PEAP, with the authentication method **Microsoft: Smart Card or other certificate** (its
   server certificate as above).
4. The device: `DOT1X=tls`, `EAP_IDENTITY` empty (the common name of the certificate: `host/thin1.example.com`), and the
   `.pfx` with **802.1X...** in the manager.

#### FreeRADIUS

```
# clients.conf: each switch or Wi-Fi controller
client switches { ipaddr = 192.0.2.0/24  secret = <shared secret> }

# mods-available/eap, tls-config tls-common: the server certificate, and the CA of the device certificates (EAP-TLS)
private_key_file = ${certdir}/nps.example.com.key
certificate_file = ${certdir}/nps.example.com.crt
ca_file = ${cadir}/corp-root.crt

# mods-config/files/authorize: a local account for PEAP (or the mschap module with ntlm_auth for domain accounts)
svc-thin-8021x Cleartext-Password := "..."
```

PEAP-MSCHAPv2 and EAP-TLS are enabled in the default `eap` module; its first proposal (MD5) is declined by the device,
which asks for PEAP or TLS as set. The switch is a plain 802.1X authenticator with the FreeRADIUS server as its RADIUS
server.

Tested against hostapd (802.1X authenticator on a wired link, and a WPA2/WPA3-Enterprise access point on virtual
radios) with its own EAP server and with FreeRADIUS 3.2: PEAP and EAP-TLS, a wrong password (one try, then the hour),
a server of another CA or another name, no authenticator, the cable out and in.

### Desktops in the cloud

OpenThinRDP connects with RDP to any Windows it can reach, wherever it runs. An RDS deployment (broker, session
hosts or a VDI collection) or single Windows virtual machines in **Azure, AWS, Google Cloud** or with any other
provider are set up as on premises: `BROKER` is the broker or the machine, `LOAD_BALANCE_INFO` the collection.

- **How the devices reach it:** through the deployment's [RD Gateway](#rd-gateway) (HTTPS, the usual way to publish
  RDS in the cloud), through a [VPN](#vpn) to the cloud network (the device's own WireGuard or OpenVPN, or the
  site-to-site VPN of the office), or straight to a public address (not recommended: Remote Desktop open to the
  Internet).
- **UDP** works straight and through a VPN, as on premises: the firewall of the cloud network (security group, NSG)
  must let UDP 3389 in, besides TCP 3389. Through an RD Gateway: UDP 3391 on the gateway.
- **Sign-in** with the domain accounts of the deployment (Active Directory in the cloud, or a managed domain such as
  Microsoft Entra Domain Services), Kerberos or NTLM as on premises. Kerberos needs the domain controllers, so from
  outside with no VPN use `RDP_AUTH=negotiate` or `ntlm`.
- **Management folder:** an SMB share the devices can reach, usually on a file server through the VPN. Devices without
  a management folder work too, set up on the device (settings dialog) and updated from GitHub.
- **Azure Virtual Desktop and Windows 365** sign in with Microsoft Entra ID through Microsoft's own gateway and
  broker: they are on the list of what comes next. Services with their own protocol (Citrix, Omnissa Horizon, Amazon
  WorkSpaces) are not RDP.

It is the same RDP as on premises, where OpenThinRDP runs in production every day. Running it in the cloud? Tell us
how it goes in the [Discussions](https://github.com/OpenThinRdp/openthinrdp/discussions).

## Management

| Key | Default | Meaning |
|---|---|---|
| `MGMT_SHARE` | | management folder, e.g. `\\fileserver\thinclients`, see [management.md](management.md); empty with a domain account (`MGMT_USER`): the folder the manager names for that account in the domain ([manager.md](manager.md#signing-the-domain-name-and-moving-the-folder)) |
| `MGMT_USER` | | account of the management folder: `user`, `DOMAIN\user` or `user@domain`. Empty = `smb.cred` of the image; emptying it after it was set removes the account and its password from the device. Removing the line from the central files changes nothing |
| `MGMT_PASSWORD` | | its password. Only in central settings or the dialog; kept as a secret of the device (`/etc/openthinrdp/smb.cred`), never in a settings file |
| `DEVICE_GROUP` | | the group of a device whose file is not in a group folder (`config\groups\<name>\`); empty = the group named as the account of the management folder |
| `SITE_ID` | | the random id of the site, written once by the manager in `common.conf` (never by hand): the anonymous data of the manager and of the devices carry it, so that the project counts the sites and their devices, never which site ([privacy](privacy.md)) |
| `LIVE_PERSISTENCE` | `on` | the live system on a USB stick keeps its settings and updates: at the first start a partition "persistence" is made in the free space of the stick (1 GiB at least). `off` = every start as new. Installing from the stick brings them onto the disk (0.4.3): everything when installed on the machine that ran the stick, otherwise the settings, the site and the certificates without the name, passwords and keys of that machine |
| `SECURITY_UPDATES` | `on` | Debian security updates, never FreeRDP, never a reboot |
| `ANON_STATS` | `full` | anonymous data for the project: `full` = once a week what the device is, how it is set up and used and how fast it runs, and what went wrong as soon as it happens; `errors` = only what went wrong, as soon as it happens; `off` = nothing, except while a feature in beta is on (the sign-in with a PIN, a badge or a QR card, the protected sign-in): then `full`, whatever is set here ([privacy.md](privacy.md)). Another word is refused when saved and read as `off`. Never names, addresses, users, servers or log text. On from the first start, said in the corner of the screen (0.4.7). `on` (before 0.3.3) = `full`. See [privacy.md](privacy.md) |
| `TPM_SECRETS` | `on` | with a TPM 2.0: folder password, Wi-Fi key, SSH host keys, VPN and 802.1X secrets kept encrypted in it ([security.md](security.md)); `off` = root-only files, and back out of the TPM at the next start |
| `UPDATE_FROM` | `github` | OpenThinRDP software updates: `github` (signed releases, checked every 3 hours), `share` (`updates\` of the management folder) or `off`, see [management.md](management.md#signed-updates) |
| `UPDATE_GITHUB` | `OpenThinRdp/openthinrdp` | repository of the releases, `owner/repository` (for a fork) |
| `UPDATE_KEY` | `any` | signature an update from the management folder needs: `any` (project key or site key) or `site` (only the site key, once the device has it), see [management.md](management.md#a-fleet-on-its-own-key) |
| `SIGN_PQ` | `auto` | post-quantum signatures (ML-DSA-65) next to the OpenPGP ones of the updates and of the central configuration: `auto` = checked once the device has the post-quantum key of whoever signs, and required for good on a channel after its first good one; `required` = always required (a device without the key takes nothing). No `off`. See [management.md](management.md#post-quantum-signatures) |
| `CONFIG_SIGNED` | `off` | `required` = the device takes the files of the management folder (`config`, the group and its own file, `authorized_keys`) only with the signature of the site key the manager writes next to each; a file without it, or a missing one, leaves the last good settings. Set it in a signed `common.conf`: once set, it stays on the device until a signed file switches it off ([the signed manifest](#the-signed-manifest)). See [management.md](management.md#signed-configuration). With `off` the logo and the background picture of the folder are taken after the checks of a PNG file only (header, size, pixels), unsigned: `required` refuses an unsigned picture |
| `UPDATE_TO` | `latest` | `latest` = the newest version published; a version (e.g. `0.2.0`) = exactly that one, also an older one (going back, FreeRDP included), and nothing newer until it changes. A pilot group: the current version in `common.conf`, `latest` for the pilot devices. Going back works to 0.2.0 or later. See [management.md](management.md#signed-updates) |
| `UPDATE_CHANNEL` | `stable` | `beta` = a device without a management folder takes also the test releases (the newer of the beta and the stable one). With a management folder the manager gives a group the beta channel (Updates → Update to... → Beta) |
| `UPDATE_MAJOR` | | major updates (a change to how a session connects or runs) are installed only up to this version: the manager writes it after its second confirmation. Empty = none. A device without a management folder installs every update by itself, a major one too |
| `UPDATE_IGNORE` | | a version the site chose not to install for now: the manager writes it (Ignore this version). A device of a management folder shows a small band at its sign-in screen when a newer release of the project is out ("ask your IT"), not for this version; a device older than the last release with security fixes is told all the same |
| `UPDATE_HOURS` | | `from-to`, e.g. `02-05` (also across midnight: `22-06`): an update installs only in those hours, downloaded before; empty = any time. Devices with a management folder only; a scheduled update job of the manager installs at once |
| `SSH` | `off` | `on` = SSH for the `otradmin` account, key login only |
| `SSH_PQ_ONLY` | `off` | `on` = SSH only with a post-quantum key exchange (`mlkem768x25519`, `sntrup761x25519`); the `ssh.exe` of Windows (OpenSSH 9.5) has none: turn it on only when the manager uses OpenSSH 10 (Settings > Security shows it). Off, the device still agrees ML-KEM with every client that offers it |
| `REMOTE_SCREEN` | `on` | `off` = no remote screen from the manager ([management.md](management.md#remote-screen)); it needs `SSH=on` |
| `REMOTE_CONSENT` | `off` | `ask` = the device asks its user before the remote screen starts; without *Allow* within a minute it does not start |

### Secrets in the folder

With OpenThinRDP 0.5.1 and the manager 1.4.0 (not released yet), `MGMT_PASSWORD`, `EAP_PASSWORD`, `PROXY_PASSWORD` and the Wi-Fi keys
(`WIFI_PSK`, `WIFI_PSK_2` to `_4`) are encrypted in the files of the folder. Nothing to set: each device makes a key of
its own (kept in the TPM when there is one, as `TPM_SECRETS` says) and reports its public half in its status; the
manager encrypts each password for the devices that take it (the whole site, a group or one device).

```
MGMT_PASSWORD=otr1:9f2c4a1b8e7d6c50.kQ3v...,1a7e0d4c9b2f8e36.Zm9v...
```

- **You keep typing the password in clear**, in the manager: it encrypts it when it writes the file, with the vault open
  as administrator. Written by hand or by an older manager, it stays readable until **Fix** in the settings check.
- **It stays readable while a device that takes it cannot open it** (older than 0.5.1, or with no status yet); the
  settings check names those devices. With no device of 0.5.1 at all, nothing is encrypted.
- **A new device waits until you accept it.** It appears in **To look at** (Home) and in the Health Center, with its
  model, MAC and address, the start of the fingerprint of its key and when it appeared: **Accept** or **Refuse**, with
  the vault open as administrator. A refused one never gets the passwords; the Health Center keeps it, to accept it after
  all. Past five waiting, the manager says so. The devices already there the first time the manager 1.4.0 looks at the
  folder, before anything is encrypted, are accepted without asking (those still on an older version too, when they are
  updated).
- **Once accepted** it gets the passwords the next time the manager looks at the folder (it must be running, the vault
  open). Until then it keeps the password it has and says `(waiting for MGMT_PASSWORD)` in its state of the central
  settings; a setting that cannot work without it (e.g. `WIFI=on` with no key on the device) keeps all the central
  settings waiting. A device older than 0.5.1 added later, or gone back, cannot use an encrypted value: update it first.
- **A device that reports another key** under the same name (installed again, or someone writing in `status\`) is left
  out until you press **Accept** on it, and confirm.
- **What it protects**: who can read the folder, or a copy of it, no longer reads the passwords. **What it does not**: who
  has the vault of the manager and its code, or a device in hand without a TPM, can open them. Who can write in
  `status\` can make a device of his own appear, but it gets nothing unless you accept it (the fingerprint is not shown
  on the devices: accept what you know you added); he could still take the place of a device accepted the first time that
  has not yet reported a key. Copies made before (NAS snapshots, your own backups) still hold them in clear: change the
  passwords if that matters.
- The manager keeps the key that opens them in the vault: with another vault, or a vault made new, type the passwords
  again. A new vault accepts by itself the devices the files are already encrypted for, and asks about the others.

### The signed manifest

With `CONFIG_SIGNED=required` the manager 1.2.0 also writes `config\MANIFEST.conf`, signed with the key of the site
(`MANIFEST.conf.sig`): the list of the files of `config\` (settings, groups, jobs, SSH keys, CAs, languages,
pictures) with the SHA-256 of each, a `SERIAL` that only grows, and `CONFIG_SIGNED` itself.

- A device takes a file of `config\` only if the manifest lists it with that SHA-256 (its own `.sig` is not needed
  then). A file the manifest does not list is not taken; a file it lists that is missing from the folder keeps its
  last copy (a folder copied in part); a file it leaves out, gone from the folder too, is removed.
- A manifest with a `SERIAL` lower than the one the device already took is not taken.
- A device that took a manifest once and finds no valid one takes nothing new from `config\`: it keeps its last good
  settings, SSH keys, CAs, languages and pictures, and says so in its events.
- Signing required is kept on the device: it goes off only with a valid manifest saying `CONFIG_SIGNED=off`, or,
  where no manifest was ever taken, a `common.conf` signed with the key of the site that says `CONFIG_SIGNED=off`.
- The per-file `.sig` stay, for devices that do not read the manifest yet; a device that never took a manifest
  checks them as before.

## Scripts of the site

See [scripts.md](scripts.md): where the scripts are, how they run and what they are given.

| Key | Default | Meaning |
|---|---|---|
| `SCRIPT_START` | | name (without `.sh`) of the script run once a start, when the device is ready |
| `SCRIPT_SESSION` | | the one run when a session opens (not again at an automatic reconnection) |
| `SCRIPT_END` | | the one run when a session is over |

## Web button and kiosk page

| Key | Default | Meaning |
|---|---|---|
| `WEB_BUTTON` | `none` | `app` (only `WEB_URL` and `WEB_ALLOW`), `browser` (free browsing), `kiosk` (page full screen at power on) |
| `BROWSER` | `chromium` | the browser of the web button and the kiosk page: `chromium`, `firefox` (Firefox ESR), `brave`, `chrome` or `edge` (Chrome and Edge on PCs only, not on a Raspberry Pi). The ISO has no browser (`INCLUDE_BROWSER=yes` in `build.conf` puts Chromium in your image): the one chosen is downloaded the first time a web page needs it, on the devices that have one, and kept up to date with the security updates |
| `WEB_LABEL` | `Web` | button label |
| `WEB_URL` | | web address for `app` and `browser` |
| `WEB_ALLOW` | | other sites allowed in `app` mode (URL prefixes) |
| `KIOSK_URL` | | the kiosk page, with `WEB_BUTTON=kiosk`. The sign-in form shows for 5 s first: touching anything keeps it |
| `KIOSK_RELOAD_MIN` | `10` | reload the page every N minutes when idle (0 = never) |

## Power schedule

| Key | Default | Meaning |
|---|---|---|
| `SCREEN_OFF_MINUTES` | `0` | minutes without keyboard, mouse or touch, outside a session, before the screen is switched off (0 = never, max 1440): the monitors go to sleep (DPMS) where they can and are black where they cannot; the device stays on and reachable. The first key, click or tap only brings the screen back. Never during a session, nor while a web page is open or a software update installs; a badge shown and a question of the schedule bring the screen back |
| `POWER_ON_TIME` | | `hh:mm`, RTC wake alarm (firmware support needed, see [hardware.md](hardware.md)) |
| `POWER_OFF_TIME` | | `hh:mm`, with a 60 s warning that can be cancelled; waits for an open session to end. With both times set, a device that starts outside its hours (the power came back, see *AC Recovery* in [hardware.md](hardware.md)) gets the same warning and switches off |
| `POWER_ON_DAYS` | `1234567` | 1 = Monday ... 7 = Sunday |

## Look and language

| Key | Default | Meaning |
|---|---|---|
| `LANGUAGE` | `en` | `en`, `de`, `es`, `fr`, `it`, `nl`, `zh` (Simplified Chinese), or a language added in the management folder (see [Languages](#languages)). A translation that misses a string falls back to English; a language with no file on the device (not there yet, or refused) gives English, and the rest of the settings is still applied. The Chinese font is in every image (`fonts-wqy-microhei`). A new device without a management folder asks the language and the keyboard at its first start, unless its site file sets `LANGUAGE` (the site file of the downloadable ISO does not) |
| `KEYBOARD` | | keyboard layout of the device (X11 and console), e.g. `us`, `it`, `de`, `fr`, `ch`, `cn`. Empty = the usual one of `LANGUAGE`: `it`, `de`, `fr` and `es` their own, every other language `us`. Also in the settings of the device (Management section), applied as soon as they are saved. `cn` is a US keyboard with Chinese labels (the Chinese input method runs inside the Windows session). The keymap of the installer is the `KEYBOARD` of `build.conf` |
| `TITLE` | `Remote desktop` | window titles |
| `LOGO` | `/opt/openthinrdp/branding/logo.png` | logo in the dialogs. A logo in the management folder wins, see [management.md](management.md#logo-and-background-picture) |
| `BG_TOP`, `BG_BOTTOM` | `#1b2733`, `#000000` | background gradient (boot splash and behind the form) |
| `SUPPORT_TEXT` | | extra line in error messages, e.g. "Call the IT desk, ext. 123" |
| `SETTINGS_PIN_SHA256` | | protects the settings dialog. Set it from the manager, which stores `pbkdf2-sha256:<iterations>:<salt>:<key>` (salted PBKDF2-SHA256); by hand: `python3 -c 'import hashlib,os,sys; s=os.urandom(16); print("pbkdf2-sha256:600000:"+s.hex()+":"+hashlib.pbkdf2_hmac("sha256",sys.argv[1].encode(),s,600000).hex())' 123456`. The plain SHA-256 of 0.1.4 and earlier is not taken when saved; one already on a device works until the right PIN is typed, then root replaces it with the salted form. The hash lives in a file of root (`/etc/openthinrdp/settings-pin`, the site's in `settings-pin-site`), never in a settings file: the `kiosk` account cannot read it and asks root to check what is typed (`otr/settings/pin.py`). Never shown in the status files. The device checks the PIN again when the settings, a Wi-Fi network or a Bluetooth device are saved from its screen; after 5 wrong PINs it waits a minute. With central settings, the keys the management folder sets, and the keys about management, updates, remote access, the PIN and network security, are not changed from the device screen. A page of the settings left open without keyboard and mouse for 5 minutes closes by itself, as with Esc; the Terminal opened from there after 15 minutes |

`HOSTNAME`, `DEFAULT_USER`, `NETMODE` and `IPADDR` identify a device: in central settings they are accepted
only in `config\<hostname>.conf`, never in `config\common.conf`.

### Languages

Every text of OpenThinRDP is in **one file per language** ([translations/](../translations/), `<code>.txt`, `en.txt`
the base of all of them): the screens of the devices, the windows of the manager and of OpenThinRDP Assistant, each
text once. Every program reads the same file and takes the texts it needs; the image has the files as
`/opt/openthinrdp/lang/<code>.txt`. A line is `key = text`, a text on more lines goes on with the next lines starting
with `|`, `#` starts a comment; a key left out, or a text left empty, stays English.

A new language, or one you are translating, can be tried without building an image: put the file in
`config\lang\<code>.txt` of the management folder (in the manager: *Settings > Manager > Add a language...*, which
also gives it to the manager when at least half of the file is translated). Every device takes it at its next report,
lists it in its settings as *not signed* and can use it with `LANGUAGE=<code>`. A file deleted from the folder goes
from the devices too (not with `CONFIG_SIGNED=required`: there only a signed file changes the settings).

A language file is read as text and never run. A file from the folder is taken only when it is a language file;
otherwise it is refused whole, and the reason is in the events of the device (and in the manager):

| Rule | Refused with |
|---|---|
| The name: two lowercase letters, not `en` | `the name must be the two letters of the language, as pt.txt` |
| UTF-8, at most 2 MB, lines of at most 4096 bytes | `not UTF-8 text`, `larger than 2 MB`, `line N is longer than 4096 bytes` |
| Only `key = text` lines, lines starting with `\|` after one, comments (`#`) and empty lines | `line N is not key = text`, `line N goes on a text (\|) with no text before it` |
| No control characters (a tab is fine) | `line N: a control character` |
| `LANG_NAME = ...`, the name of the language in itself | `the line LANG_NAME = ... with the name of the language is missing` |

Not a reason to refuse it, said in the events: a key this version does not have is ignored (a translation made for
another version), and a text stays English when it would show something else: its `%s`/`%d` not as many as in
English (a missing `%s` would show the wrong value), any other `%` in a text that has a `%s` or `%d` (write a percent
sign there as `%%`), or a `<...>` that is not `<b>`, `<small>` or `<code>` where English has none. A language of the
image (`de`, `es`, `fr`, `it`, `nl`, `zh`) can be replaced from the folder only by a file signed with the key of the
site, or by the same text: whoever can write in the folder must not change the words of the device's own languages.

To give a translation to everybody: open a *Translation* issue in this repository and drag the `.txt` into it
(*Settings > Manager > Send to the project* of the manager gives the languages added by hand), or send a pull request
with the changed file.
