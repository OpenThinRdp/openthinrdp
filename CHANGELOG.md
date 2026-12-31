# Changelog

Every release, newest first. **Security** marks what every device should get at once. A *Major update* (in bold at
the start of an entry, and in the file MAJOR of the repository) changes how a session connects or runs: a device
with a management folder installs it only once the manager released it, one without installs it by itself
(versions before 0.5.0 ask on their screen).
Downloads and signed update packages: [releases](https://github.com/OpenThinRdp/openthinrdp/releases).

## 0.5.1 (2026-12-XX)

The screen can switch off at the sign-in screen, the Raspberry Pi takes the kernel of Raspberry Pi, and updates from
the management folder need no Internet. The sign-in with a PIN or a badge stays free until 28 February 2027. Goes with
OpenThinRDP Manager 1.4.0.

### What to do

- **Nothing to do to keep what you have.** By default only the automatic attempts change (see *Changed*).
- **If you sign in with a PIN, a badge or a QR card: it stays free for everybody until 28 February 2027 included**, as
  announced with 0.5.0. Until then, with or without a licence, the devices keep asking for the PIN or the badge and the
  manager removes nothing. **From 1 March 2027 it needs a licence**: without one the devices ask for the Windows password,
  the manager 1.4.0 removes the PIN and badge set up on them and revokes their certificates; the people stay in the vault
  and are enrolled again once the licence is active. The licence activation code is in the manager, **Settings > Security
  and keys > Licence**. [The licence](docs/management.md#licence-of-the-sign-in-with-a-pin-or-a-badge).
- **A PIN alone at a shared workstation may now have 4 digits** (0.5.0 asked 6): 4 is the minimum everywhere.

### New

- **The screen switches off when nobody uses the device** (`SCREEN_OFF_MINUTES`, 0 = never, the default): after
  those minutes without keyboard, mouse or touch outside a session the monitors go to sleep (black where they
  cannot), and the device stays on and reachable. The key or click that brings the screen back reaches no field and
  presses no button. Never during a session.
- **Proxy**: `PROXY`, `PROXY_EXCEPT` and `RDP_PROXY` for devices that reach the Internet through a proxy, with or
  without user and password, "Basic" or NTLM (not Kerberos) (licence, updates, packages, anonymous data, Tailscale, browser; optionally the remote
  desktop). The device and the manager say when it does not get out. The manager 1.4.0 signs in to the proxy of Windows
  with your account and has a proxy of its own in Settings. [Proxy](docs/configuration.md#proxy).
- **The passwords in the management folder are encrypted** (account of the folder, 802.1X, proxy, Wi-Fi), each for the
  devices that take it, by the manager 1.4.0: nothing to set. They stay readable while a device that takes them is older
  than 0.5.1; the settings check says which. A device that appears later gets them once you press **Accept** on it
  (the ones already there are accepted by themselves). [Secrets in the folder](docs/configuration.md#secrets-in-the-folder).
- **Raspberry Pi 4 and 5** ([#61](https://github.com/OpenThinRdp/openthinrdp/issues/61)): the image takes the kernel
  and the boot firmware from Raspberry Pi, and a device that has Debian's moves to them with the update. The pointer is drawn by the display controller again, and the serial console
  is no longer offered to Windows as a COM port.

### Changed

- **Fewer automatic attempts, after growing pauses**
  ([#300](https://github.com/OpenThinRdp/openthinrdp/issues/300)). After a session drops the device reconnects once at
  once, then after about 30 s, 1, 2 and 5 minutes, a little more or less on each device, and then asks. `AUTO_RETRY=off`
  turns every automatic attempt and reconnection off: one attempt per sign-in, then a screen with *Try again*.
  [Automatic attempts](docs/configuration.md#automatic-attempts).
- **The FreeRDP logs can be kept on the device** (`RDP_LOG_ARCHIVE`, off by default): one compressed file for every
  attempt and session, without passwords, for `RDP_LOG_DAYS` days (30) and at most `RDP_LOG_MB` MiB (100); the
  diagnostics of the device take the newest ones.
  [FreeRDP logs kept on the device](docs/configuration.md#freerdp-logs-kept-on-the-device).

### Fixed

- **A session host that cannot open sessions is no longer asked every few seconds**
  ([#300](https://github.com/OpenThinRdp/openthinrdp/issues/300)). `ERRCONNECT_ACTIVATION_TIMEOUT` was taken for a
  virtual machine still starting and tried again at a steady pace for minutes. Now the device waits for a machine only
  when the broker said it is starting one; otherwise it tries again after about 30 s, 1, 2 and 5 minutes and then says
  so, with *Try again*.
- **An update from the management folder needs no Internet** ([#298](https://github.com/OpenThinRdp/openthinrdp/issues/298)).
  Installing the packages of the release, apt asked a Debian mirror for what the device did not have (`tpm2-tools` and
  the libraries of the new FreeRDP among others), and a device without Internet, or behind a proxy that answers with a
  sign-in page, stayed on the old version. The update package now carries those `.deb` files of Debian and installs
  them from there; a mirror is asked only when they are not enough. A package the device can start and sign in
  without (those of the PIN and badge sign-in) no longer keeps the others off: it is reported as missing and tried
  again later.
- **Force update** in the manager tries again also a version given up after 3 failed attempts (manager 1.4.0; an
  "update now" job of the schedule does it from this version of the thin client).

- Going back to a version from before the new network (`UPDATE_TO`, or 0.4.x chosen in the manager) keeps the old
  network also after the next starts: it was moved to the new one again.
- The settings page of the device shows every choice by its name, not by the value kept in the file.

### With it: OpenThinRDP Manager 1.4.0 (2026-12-XX)

**Beta**, as a precaution: the manager is now made of modules.

- **A small program that downloads only the parts you use**: **Home** (*This PC* and *USB stick*), **Business**
  (devices, desktops and users, Health centre, updates, vault), **PIN and badge**, **Phones and tablets**. Each module is
  signed by the project.
- **A simpler menu, with search** (**Ctrl+K**).
- **OpenThinRDP Assistant is now the manager in Home**: the same checks of the PC and the same stick, no longer a
  program of its own.
- **Phones and tablets**: one QR code sets up OpenThinRDP for Android.
- **Paid modules** (PIN and badge, phones and tablets) are activated with the licence activation code; PIN and badge
  stay free until 28 February 2027 included.
- **News of the project** can show on top of the window.
- Coming from 1.3.x everything you used is there; *This PC* and *Phones and tablets* are added from
  **Settings > Modules**.

The whole list: [the release of the manager](https://github.com/OpenThinRdp/openthinrdp-manager/releases/latest).

### With it: OpenThinRDP for Android 0.2.1 (2026-12-XX)

The first release of the app, for phones, tablets and Chromebooks with Android 10 or later:

- one QR code of the manager sets up the connections, the VPN and the settings of the site;
- WireGuard inside the app, only for its own connections;
- the Windows password at every connection, never kept;
- copy and paste both ways, a keyboard that moves the desktop out of the way, two fingers to scroll, reconnection;
- updates from inside the app.

It needs a licence of the *Phones and tablets* module for your site. [The app](https://openthinrdp.com/android.html).

## 0.5.0 (2026-12-24)

**Beta.** With this many changes we mark it as a beta, so that you know something may not work as it should.

OpenThinRDP 0.5.0 brings sign-in with PIN, badge or QR card and protected sign-in (both beta), UDP through an RD
Gateway, FreeRDP 3.35.0, one program for the screen of the device, our own installer, scripts of the site and the card
of the Raspberry Pi 4.

### What to do

- **A Raspberry Pi card with the first test image (0.2.1)** is written again, not updated.
- **Managers up to 0.2.27 no longer update themselves from here**: download the current one by hand from the releases
  of the manager. Devices are not concerned.
- **The management folder is no longer looked for in the domain** (`folders.conf` in NETLOGON). A device that had
  found its folder that way keeps it as its own setting. For a new device, set the folder in the settings of the
  device, in the image, or on a stick written by the manager.
- **If you set `SESSION_CLOSE_KEY`**: the key has the name X gives it (`escape`, not `esc`).

### New

- **Sign in with a PIN, a badge or a QR card** instead of the Windows password (`SIGNIN`, `SIGNIN_DESKTOP`,
  `SIGNIN_PASSWORD`, `BADGE_READER`; beta). The credentials open in the TPM 2.0 of that device only, which judges
  the PIN and counts the wrong ones, on a stolen device too; with the certificate authority of the site each person's
  key is made in the TPM and never leaves it, otherwise the Windows password is sealed there. Wrong PINs make
  the device wait, then block it until the manager unblocks it: getting in with a good one does not clear the count,
  one is forgiven every hour. People are enrolled from the manager.
  - A badge is 4 to 64 digits and lower case letters, a PIN 4 to 12 digits (with `badge-pin`, the badge then the
    PIN); a badge alone, or a PIN alone at a station, 6 at least, since it also says who the person is. One rule on
    the device and in the manager.
  - With a badge on a personal desktop the badge says who signs in, never the name left in the field, so another
    person's badge is not refused. With `badge-pin` the PIN field appears after the badge.
  - A TPM that was cleared, or a new one after a repair, is said by the report (`SIGNIN_FP=lost`), and the manager
    enrols everybody again. A change of Secure Boot asks for nothing.
  - Unblocking a device without a lockout password of the manager does not lock the TPM for a day.
  - A badge reader another program holds does not leave a file open behind it; it is tried again later.
- **Protected sign-in (beta)**: with `RDP_REMOTE_GUARD=on` the password or the PIN does not reach the Windows computer
  (Remote Credential Guard). Only straight to a PC or server of the domain, Kerberos only. That computer must allow it:
  `DisableRestrictedAdmin` = `0` among the rest ([configuration.md](docs/configuration.md)).
- **UDP through an RD Gateway** too, when the gateway offers it (UDP port 3391).
- **FreeRDP 3.35.0** with our changes.
- **Keyboard and mouse can go over UDP**: with `TRANSPORT` `auto` or `udp`, FreeRDP loads the new channels of 3.35.0
  for input and for the pointer (RDPECI and RDPEMSC), which can travel in UDP when the Windows computer offers them.
- **Kerberos of MIT for the sign-in with a certificate**: MIT Kerberos 1.22.5, built from MIT's signed release, comes
  with our FreeRDP in place of Debian's for this only. A sign-in with a certificate of your site (PIN, badge or QR
  card), protected or not, needs it with domain controllers on Windows Server 2025. The system keeps Debian's.
- **The screen of the device is one program**: the sign-in, the settings, the Wi-Fi, the messages and the session were
  many scripts that passed files to one another. It is told by FreeRDP itself (3.35.0) when the desktop is up and why
  a session ended, instead of guessing it from its log.
- **No separate window manager**: the kiosk looks after the windows itself, with what it needs of Openbox's
  behaviour, and Openbox with the libraries only it used (about 75 MB) is no longer installed.
- **New installations: the installer is our own** and asks only what it needs. It erases only a disk that is surely
  inside the PC and asks which one when there are more. Devices already installed do not change.
- **Scripts of the site** (#295): a script of yours when the device is ready, when a session opens, when it is over
  (`SCRIPT_START`, `SCRIPT_SESSION`, `SCRIPT_END`) or when a job says so. From the management folder only with signed
  configuration; run as the kiosk account unless the script asks for root ([scripts](docs/scripts.md)).
- **Raspberry Pi 4: the card is written by the manager or by OpenThinRDP Assistant**, with the settings on it (#61). The
  image is now a `.img.gz`.
- **A clock of 12 or 24 hours** on the sign-in screen (`CLOCK`, 24 as before), asked by @DKirk-ADS.
- **A page left open goes back by itself**: after 5 minutes without keyboard and mouse the settings, their PIN, the
  diagnostics, the Wi-Fi, Bluetooth and screens pages answer as Esc, and so does a message with one button; what was
  typed and not saved is lost. Never while something is at work, during an update or at the first start of a new
  device. A settings page left open no longer keeps the kiosk page and a new version away for ever. The Terminal of
  the settings closes after 15 minutes without keyboard and mouse (the events say so).
- **Said while it happens, and when it fails**: the wait for the network before the kiosk page (with a Cancel button),
  the collection of the diagnostics and the check of a new address show what they are doing; a switch off the device
  refuses and a management folder that could not be tried are said.
- **What fails is said**: a service or a unit that could not be changed, a VPN that did not go down, a Bluetooth
  device that could not be trusted, a remote screen that could not be stopped are in the events; a file that cannot be
  read at that moment is no longer written over, and a program of the TPM that does not answer is given up.
- **The report says the Deep Sleep Control of a Dell** (`FW_DEEP_SLEEP`), which keeps `POWER_ON_TIME` from waking it.

### Fixed

Sessions, sound and USB:

- **A virtual machine that the broker starts is waited for** from the first attempt: *Waiting for Windows* instead of
  attempts tried again. The events say that it is starting, once, and after how long it was ready; no failed attempt
  is written or counted. One still not ready after 5 minutes counts as a failed connection. The screens of the waits
  (this one, the VPN, Wake-on-LAN, the RD Gateway, a broker at work) count the time in minutes and seconds. While the broker works on the
  computer the screen also says what it is doing (looking for it, preparing, loading, waking or starting the virtual
  machine).
- **The waits of a sign-in come from what is heard.** A broker that says it is at work is waited for (up to 5
  minutes), one that accepts the sign-in and then stays silent is left for the fallback broker, and what a broker says
  is wrong (no free computer, unknown collection, virtual machine waking) is told or waited for, no longer counted as
  generic failed attempts. Through an RD Gateway no Wake-on-LAN and no direct check of the computer is tried (they
  cost two minutes); a computer the gateway cannot reach is asked again for 3 minutes. A PC woken with Wake-on-LAN gets
  its packet 3 times, up to 3 minutes (`WAKE_WAIT` is 180 by default) and time for Windows to take the sign-in. A PC
  without a MAC that does not answer is checked once. The VPN tunnel is waited for before the first attempt.
- **After a network drop a computer that stays silent is not started again by the broker on its own**: the device asks
  with *Reconnect*.
- **A failure names the phase it stopped in and why**, on the screen and in the events, never only "connection
  failed". A locked or disabled account that Kerberos refuses is no longer tried again.
- **Windows shut down by the person is no longer started again**: the session is over, as after a sign out. A restart
  of Windows is waited for and is not a drop.
- **The average traffic of a session is no longer above its peak**: what arrived before the first measure was counted
  in the average.
- **A webcam plugged in or out during a session reaches Windows by itself**: the session is no longer reconnected.
- **A cable out for a moment no longer turns UDP off.** The session came back over TCP and stayed there until the
  device restarted; now UDP is given up only when the desktop still answers without it.
- **A session opened again on purpose is not a drop** (the clock changed): its event no longer says `DROPPED` with
  code 137, and it does not count towards the 20 drops in a row.
- **A user who signed out while FreeRDP got stuck closing** is no longer signed in again; an older FreeRDP is no longer
  given an option it does not know.
- `USB_REDIRECT` and `USB_LOCAL` may be written with commas too.
- **The microphone of a USB headset is the one recorded** (#291, reported by @arnlav-dev with a Jabra SPEAK 510 on a
  ThinkCentre M900). Speaker and microphone had the same priority, and WirePlumber counts a speaker among the
  microphones too: when the speaker came up first, the session recorded what it played instead of the voice.
- **A stick that could not be removed is no longer said safe to take out**, and a hardware test or diagnostics that did
  not run are no longer shown as done.

Screens, pages and start:

- **Screens: bits per colour left to the driver** (`DISPLAY_MAX_BPC=auto`, the new default): 0.4.5 asked 8 of every
  monitor, the drivers start at 12, so every start set the mode again and the monitor went dark until the sign-in
  screen. 8 stays for the adapters and monitors that need it (#278).
- **Broadcom Wi-Fi survives the security updates.** Debian's kernel updates bring a new kernel, and Broadcom's driver
  (`wl`) stayed built for the old one: after the next restart the Wi-Fi was gone. A device whose card runs with `wl`
  now builds it for each new kernel right after the updates (a few minutes, the compiler removed again); a start on
  a kernel without it says so in the events. A PC without a Broadcom card no longer waits for the hardware at start.
- **A TPM or a program that does not answer no longer holds up a start**, and with it the network and SSH; a secret
  sealed in the TPM is on the disk before its plain file goes, and `TPM_SECRETS` is read as the settings read it, the
  group's file of the management folder included.
- **A TPM that does not answer for once loses nothing**: the WireGuard key is kept, not made again, and the Wi-Fi
  networks of the device are not written over.
- **The journal no longer fills with "No such file" errors** of files that are simply not there yet (#294, found and
  explained by @arnlav-dev).
- **A full disk** no longer stops the scheduled jobs and power off, or ends a session in error; the events are written
  also while another account holds their log.
- **Ctrl+Alt+Del on the text console** no longer restarts the device.
- A Wi-Fi name that is not ASCII is shown as it is; a Bluetooth name cannot turn the line around and a mute Bluetooth
  service no longer freezes its page; the keyboard tried at the first start is taken off when the settings are refused;
  `KIOSK_URL` without `WEB_BUTTON=kiosk` no longer installs a browser.
- **"Send to the project" of the hardware test opens a browser that stays** until it is closed (it closed at once). Not
  offered with `WEB_BUTTON=app`, where only the sites of the company open.
- The download of Tailscale gives up after two minutes instead of holding the VPN page.
- The sign-in screen and the Wi-Fi page set their exit code again (a typo of the sign-in work).

Installation, live stick and power cuts:

- **A power cut in the middle of an installation or of a stick**: the partition of the settings of a live stick left
  without a file system is formatted at the next start, and a first copy cut short is never used; an installation beside
  Windows formats its EFI partition only when it is surely empty, and stops when a new file system cannot be read back.
  A broken log of apt, a full disk during the build of the Wi-Fi driver or a clock that was wrong no longer stop what
  comes after; four steps of the start have a time limit. A damaged file on a live stick no longer stops the rest of
  what an installation takes from it, an installation beside Windows cut at the start frees its partition at the next
  try, and an old device still steps through 0.4.4 when its clock was wrong.
- The installer says when the two passwords typed are not the same, and takes a time zone only by its name.
- A power cut no longer leaves behind the build tools of the Broadcom driver (the next round removes them), nor,
  after an update that waited for a restart, the leftovers of the step through 0.4.4.

Updates:

- **An update cut off by a power cut is finished at the next start**, before the screen of the kiosk; files are
  replaced whole, never half written.
- **A failed copy ends an update with an error.** The files of a package were copied unchecked and `VERSION` written
  after them: a full or read-only disk still recorded the release as installed. `VERSION` is now the last file written.
- A package that waits (its hours, a major update, an answer on the screen) is unpacked once, when it installs, no
  longer at every check every 5 minutes (flash wear); an install systemd could not start uses up no attempt; a download
  stuck for 30 minutes gives up; the version installed is read from one place.
- A try cut while it unpacks keeps the package that the next start finishes with; a failed install from GitHub is tried
  again after ten minutes, not hours; where the TPM provider of this project could not be installed, Debian's (without
  the change PIN and badge need) is never installed in its place; the new kiosk of an update never closes a session
  opened meanwhile.
- An update removes the kernel pin of the builds between 0.4.6 and 0.4.7.

Settings and management folder:

- **A file of the management folder that is refused takes nothing away.** The keys the folder no longer set went back
  to their defaults before the new files were checked: a mistake in a file could leave a device without its broker.
- **Nothing put in the management folder stops a report or the updates**: what is read there has a size limit, and a
  part of the report that breaks no longer stops the ones after it. A huge status file of one device stopped the
  reports of all, and with them their updates.
- **Central settings**: a group that has only its own file of settings is applied (it waited for a common file);
  a secret that changed is said `(hidden)` by its name only, also `WIFI_PSK_2` and the like.
- **Saving with the PIN after a repair of the settings** keeps the changes waiting for the manager.
- A key the management folder sets is never healed back to its default by the settings dialog; a password with a tab at
  either end is remembered as typed.
- **Files written whole**: the DNS servers, the status file and the copies in the management folder are written
  aside and moved in place; no line of the events is lost while the report shortens the log.
- An answer of the network cut short is a failed try, not a crash; a management folder left mounted is mounted
  again at the next report.

Network:

- A WireGuard server with an IPv6 address only; a Wi-Fi name with accents is preferred like any other; while 802.1X of
  the main Wi-Fi is not complete the other networks are written; a Wi-Fi page ended by its time limit starts the Wi-Fi
  of before again; an OpenVPN profile too big is refused instead of cut; a site key file with more than one public key
  is refused; `sk-ecdsa` SSH keys are taken; a full disk leaves `/etc/hosts` as it was.
- **IPv6 addresses** in `BROKER`, Wake-on-LAN and the WireGuard server: `[fd00::1]:3389` and a bare address no
  longer lose their last part as if it were a port.
- **Addresses written with zeros in front** (`192.000.002.010`) are saved without them, and a network setting that
  fails no longer stops 802.1X and the VPN. The manager is answered `OK` for a password, a key or a profile only
  once it is written.
- **Wi-Fi names and passphrases are measured in bytes** (32, and 8 to 63), not characters: 17 accented letters passed as
  a name. The try of the Wi-Fi page no longer leaves its lock to the supplicant it starts.

### Changed

- **Only the FreeRDP of OpenThinRDP**: the key that closes a session, the breakdown of UDP, the address of the computer
  and the wait of the USB devices until the desktop are now in FreeRDP itself; the hub ports are no longer switched off.
  An update whose FreeRDP cannot be installed is not installed at all.
- **Less running at rest, less left on the disk**: no accessibility service behind the screen, Debian's shutdown
  helper runs only while its updates are installed (a shutdown waits for them as before), and what old kernels
  left behind is removed.
- **A release with security fixes stays one**: devices without the fix are told so also after later releases
  (`security_since=`, in place of the `-S` option of `make-update.sh`).
- **Going back below 0.5.0 keeps the PIN of the settings.**
- Inside: one function each for reading `KEY=value` files, checking a signature, trusting the authorities of the
  site, mounting a folder of the site, the account of the folder, Secure Boot, forgetting a secret, the USB id of a
  device; the scheduled power off asks through the same window as the jobs.

### Removed

- `FREERDP_FROM` in `build.conf` and `/etc/openthinrdp/freerdp-pinned` are no longer read.
- The search of the management folder in the domain (see *What to do*).
- Code nobody called.

### Security

- **A badge signs in only while the sign-in screen that asks for it is up.** A badge read before, during a session with
  the Windows password or while another screen was shown, stayed on the device and opened its person's desktop when
  the screen came back. With a badge and a PIN, another badge takes the place of the one read, and after 30 seconds
  without the PIN it is forgotten.
- **The remote screen** takes its viewer page only from itself, starts only when its two ports are its own, and a web
  page open on the administrator's PC can no longer end it. What it says stays in the journal.
- **The PIN of the settings cannot be guessed offline.** Its hash was in a settings file every account of the device
  reads, so whoever sat at the kiosk could try a 4 to 6 digit PIN against it at leisure. It now lives in a file of
  root; the dialog asks root to check what is typed (with the lockout of five wrong PINs). The plain SHA-256 of the
  oldest settings is no longer taken on a save; one already on a device is replaced by the salted form the first time
  the right PIN is typed. A clock put back no longer keeps the PIN locked until it gets there again.
- **The test of the management folder asks the PIN of the settings**, as saving does. It could be run without the
  settings screen and sent the saved password of the folder, as NTLM, to any server named.
- **The kiosk account cannot hold up root.** It could open the lock files of the settings and keep them.
- **The limit of new SSH connections is for each address.** One device of the network opening them over and over no
  longer keeps the manager out. The UDP port of Tailscale is open only while Tailscale is used.

### Anonymous data

- **Each access is told** (`otr_access`): the way (broker, direct, gateway, VPN), the phase reached and the seconds
  in each, how it ended and why, by the name of the code; never a name or an address. With *Errors only*, only the
  failed ones. It replaces the `connect-failed` counts ([privacy](docs/privacy.md)).
- **The site and the country.** A device managed from a folder sends the random id of its site (`SITE_ID`, written once
  by the manager in the common settings; never which site), so the project can tell which devices belong together; the
  country and city are kept, worked out by the analytics service from the connection, never the address itself
  ([privacy](docs/privacy.md)).
- **While a beta is on, the anonymous data are sent in full**: sign-in with a PIN, a badge or a QR card, and the
  protected sign-in, send *Full* whatever is chosen, so that the project sees how they behave.

## 0.4.7 (2026-12-16)

- **The live USB stick starts like an installed device, and faster.** On a PC with enough memory (4 GB or more) the
  system is copied into memory at start: after that it runs as fast as one installed, and the stick can even be pulled
  out. The end of a session, the hardware test and the updates now behave as on an installed device.
- **The network first.** A new device without a cable opens the Wi-Fi page before any question. A stick written by
  the manager or by OpenThinRDP Assistant with a management folder reads the settings of its site at once (up to a
  minute, on a screen that says so): a device set up by its site starts as one, without the setup asking again what
  the site already says.
- **A Wi-Fi card without a driver is named.** When the PC has a Wi-Fi card no driver took, the first start says which
  card it is and asks for the cable, instead of showing an empty list.
- **Broadcom Wi-Fi.** Broadcom's own driver (`wl`) is in the image, for the Broadcom cards no free driver runs (many
  laptops of the Windows 7 and 8 years); it is loaded only for those. With Secure Boot on, which blocks it, the first
  start says so. The Wi-Fi firmware of Texas Instruments is in the image too.
- **The hardware test reaches the project.** Every device runs the hardware test once, by itself in the background
  (no window, nothing on the screen), and sends its result with the anonymous data as soon as there is a network:
  each check by name with OK, warning or error, and the network, Wi-Fi, graphics and sound cards with the driver that
  took them. Never names, addresses, MAC or serial numbers ([privacy.md](docs/privacy.md)). A device with the
  anonymous data off sends nothing.
- **Anonymous data on by default, said instead of asked.** A new device no longer asks at its first start (almost
  everyone said no to a question they knew nothing of yet): a notice in the corner says for 12 seconds that they are
  on and where to switch them off. A choice already made stays as it is, also after this update, and so does one set
  by the manager for a group or a site.
- **Updates without a management folder install by themselves**, in the background, as on the devices with one: the
  new version is there from the next session. Only a major update is still asked on the screen.
- **Beta channel.** `UPDATE_CHANNEL=beta` gives a device the test releases as they come out, and the stable one again
  when it is newer; never across a major update by itself. From the manager: a group set to "Beta"
  ([manager 1.3.3](https://github.com/OpenThinRdp/openthinrdp-manager/releases)).
- **The ISO builds in under 20 minutes** instead of 45: three steps of the build waited 9 minutes each for nothing.
- Works with [manager 1.3.3](https://github.com/OpenThinRdp/openthinrdp-manager/releases): its service installs with
  its own account and its rights on the servers, and is taken away completely when removed.

## 0.4.6 (2026-12-15)

- **USB devices during a session, discreet and in the colours of OpenThinRDP.** A device plugged in or out is said for
  a few seconds in a small blue card just above the Windows clock: what happened in bold, the device under it. While a
  stick is mounted, a thin blue tab on the edge of the screen opens on *Remove stick* when the pointer reaches it, and
  closes again when it leaves: nothing big over your work any more.
- **A stick still in use says which files to close**, on its own line under the notice.
- Works with [manager 1.3.2](https://github.com/OpenThinRdp/openthinrdp-manager/releases), which also no longer stops
  a slow USB stick halfway with a wrong error (#287).

## 0.4.5 (2026-12-14)

**Major update**: a firewall on every device, the screens at 8 bits per colour, and updates only from 0.4.3 or later.
Devices with a management folder install it once the manager released it
([manager 1.3.0](https://github.com/OpenThinRdp/openthinrdp-manager/releases)); devices without one ask on their screen.
Update the manager first.

- **OpenThinRDP Assistant 1.1.0: a device for your PC, automatic in two clicks.** The free program for the Windows PC
  you connect to, at home or in a small office, in place of Prepare the PC. *Fix everything* gets the PC ready for
  Remote Desktop (Remote Desktop, firewall, account, Windows Hello, sleep); *Create the stick* downloads the signed image
  of this release, checks it and writes it already set to connect to this PC: boot the device from it and just sign in.
  It writes the stick with the same code as the manager. [Download](docs/guides/pc-setup.md)
- **Black screen with some DisplayPort to HDMI adapters** (#278, found and solved by @arnlav-dev on an HP t630): the
  video driver drove the cable at up to 16 bits per colour, more than the adapter or the monitor takes. Every monitor
  now gets at most 8 bits per colour, which is all a remote desktop ever sends: nothing is lost, the cable needs less
  bandwidth and such adapters work without touching anything. `DISPLAY_MAX_BPC` (in the settings of the device and in
  the manager) changes it: `auto` leaves it to the driver as before, or `10`, `12`, `16`. Applied when the screen
  starts and when a monitor is plugged in; drivers without the setting are left as they are.
- **Headsets and webcams plugged in during a session** (#282, reported by @arnlav-dev with a Jabra SPEAK 510): a
  headset, a speakerphone or the microphone of a webcam becomes the speaker and the microphone of the session as soon
  as it is plugged in, and the built-in ones are used again when it is unplugged, without reconnecting (the sound of
  the session now follows PipeWire). A webcam plugged in or out makes the session reconnect after a short notice, so
  that Windows sees it: a few seconds, the programs stay open.
- **USB devices said, and sticks removed safely**: during a session every USB device plugged in or out is named for a
  few seconds in the bottom right corner, just above the clock of Windows. While a USB stick is there as a drive, a
  **Remove stick** button stays in that corner: every write finished, the stick unmounted and switched off, then
  "You can take the stick out"; a stick with a file still open in Windows is said and left as it is.
- **The main screen and the order of the screens** (#281, asked by @arnlav-dev): with two monitors or more the sign-in
  screen has a Screens button. Each monitor shows its number, and anyone chooses there the main screen (where Windows
  puts its taskbar) and the order from left to right, without the PIN; `SCREENS_BUTTON=off` takes the button away.
  The same as settings, in the device and in the manager: `DISPLAY_PRIMARY`, `DISPLAY_ORDER`.
- **Settings changed on a device with its PIN stay** (#280, asked by @arnlav-dev): on a device that follows a
  management folder, who knows the PIN can change in its settings what the folder sets; the manager then writes it
  into the file of that device, never into the settings of the site or of a group. The keys that decide who controls
  the device (management folder, signatures, updates, SSH, the PIN) still change only in the manager. A **Test**
  button checks the management folder with the folder, user and password typed, before saving.
- **The password can be shown** on the sign-in screen, with the eye in its field (#279, asked by @arnlav-dev).
- **No more false "missing firmware"** in the hardware test and the anonymous statistics: the files a driver only tries
  before the one it loads (the newer firmware of an Intel Wi-Fi card, its debug file, the per-side files of the Cirrus
  amplifier of HP laptops) are not listed when the file it falls back to is there.
- **No more false "kernel errors" in the self test**: systemd's SSH generator (SSH over vsock for virtual machines,
  not used here: the device has its own SSH) wrote "Failed to query local AF_VSOCK CID" at every reload, counted as
  errors of the kernel. It is switched off on the image and by the update.
- **The server of the session in the status** (`SESSION_SERVER`, manager #13, asked by @arnlav-dev): the session
  host or the VM the device is on, by its name in the DNS. The manager shows it on the Users page also without reading
  the brokers.
- **A firewall on the device**: what comes in is only SSH (the manager), ping, the messages of the network itself
  (DHCP, IPv6) and the answers to what the device opened: the session, the management folder, the VPN, the updates.
  Everything else is dropped and nothing is forwarded; what goes out is not filtered. The update turns it on at once,
  without closing the SSH connection of the manager, and the self test says when it is off.
- **The site stick written on a USB stick of a device** (with manager 1.3.0): the manager can write the installation
  stick of a site on a stick plugged into a thin client, from a remote session or from its web page, when the stick is
  not on the computer of the manager. The image passes through the network and is written as it arrives, then read
  back and compared: nothing is kept on the device. Only removable USB sticks are offered, never the disk the device
  starts from; a stick passed to the remote session is not seen until it is taken back.
- **The settings of a site taken from the stick**: the files the manager writes after the image (site file, network
  folder account, certificates, update keys, SSH keys of the administrators) are on a small partition of their own; the
  live system and the installation take them from there.
- **Less on the disk**:
  - the background of the screen is drawn by OpenThinRDP itself: hsetroot is gone, and with it Ghostscript, Poppler
    and their fonts (about 60 MB);
  - xrandr, xset and xhost come from a package of their own built from Debian's source: the eleven other programs of
    `x11-xserver-utils` and the C preprocessor they need are gone (37 MB);
  - `fuse3` and the eight Plymouth themes nobody sees are gone too.
  The update takes them off the devices as well, with what only they had brought, and never a package something else
  still needs.
- **Updates only from 0.4.3 or later**: what older versions needed on the way stays in the 0.4.4 update. An older
  device says so and installs nothing: install 0.4.4 first (`UPDATE_TO=0.4.4`), then this one.
- **One file per language** for the devices, the manager and OpenThinRDP Assistant: every text once. A translation
  added by hand is used by the manager when it covers at least half of its texts.
- **Debian side, put in order**: every installation and removal of packages goes through one place that first checks
  the room on the disk; the services of the image and of an update are one list; the journal is kept under 64 MB;
  Debian's security updates are set by files of the image.
- **The image is built with one fixed version of live-build**, checked by its SHA-256, and OpenThinRDP's few changes to
  it are one patch that refuses any other version: the same source builds the same image.

## 0.4.4 (2026-12-11)

A fix for 0.4.3: update every device that runs it. Not a major update: devices with a management folder install it by
themselves, nothing to do in the manager.

- **0.4.3 no longer saw an open session** ([manager #12](https://github.com/OpenThinRdp/openthinrdp-manager/issues/12),
  found by @arnlav-dev). Since the password reaches FreeRDP through a pipe, the user does too, and two parts of the
  device still looked for the user on FreeRDP's command line:
  - the status said `SESSION=none` and `in use: no session` during a session, so the manager showed no user next to
    the device;
  - **the power off hours (`POWER_OFF_TIME`) and the scheduled restarts and power offs no longer waited for a session
    to end**: after the 60-second warning, with nobody pressing *Cancel*, the device switched off with the user
    signed in.

  The kiosk now writes who the session is for (the user only, never the password) while FreeRDP runs, and the status
  and the schedule ask one and the same check. The tests now start a session the way the kiosk does: those of 0.4.3
  still used the old command line, which is why they passed.
- **Show next to the passwords of the settings** (#275, by @arnlav-dev): the password of the management folder, of the
  Wi-Fi and of 802.1X can be read before *Save*, at the first start and later. The fields still start empty: a
  password saved is never shown.

## 0.4.3 (2026-12-10)

**Major update**: the screen starts in a new way (a systemd service instead of an automatic login), the password
reaches FreeRDP through a pipe, the keyboard follows the language, and only the firmware of the device's own
hardware stays on its disk. Devices with a management folder install it once the manager released it (manager 1.2.3,
best to a group of pilot devices first); devices without one ask on their screen. Update the manager first.

- **The keyboard of 0.4.0 to 0.4.2 was always American** (#270, found with @Mario-Geissler and @arnlav-dev): the start
  of X read the setting with the wrong shell and fell back to `us`, whatever `KEYBOARD` said. Fixed, with a test that
  runs that line as X does. The sign-in screen also sets the layout itself: one changed in the settings or by the
  management folder applies at once, without a restart.
- **The keyboard follows the language** (#269, by @arnlav-dev): `KEYBOARD` is empty by default and the layout is the
  usual one of `LANGUAGE` (it, de, fr and es their own, every other us). A layout chosen in the settings (the new
  *Keyboard* field) or in the manager still wins. The downloadable ISO no longer fixes `us`.
- **Language and keyboard first**: a new device asks them before anything else, with a field to try the keyboard. The
  screens change language at once, and the network folder, the computer and the passwords that follow are typed with
  the keyboard that is really there. An image whose site file sets `LANGUAGE`, and a device with a management folder,
  are not asked.
- **Windows restarting right after the sign-in** (updates waiting on the computer): the session ended before the
  desktop showed and the device asked for the password again. It now waits for the computer and signs in again by
  itself (three times at most), and keeps to the broker that answered instead of trying another one for nothing.
- The status of each device says the keyboard X really uses: the manager shows a device whose keys are not the ones
  set ([manager 1.2.3](https://github.com/OpenThinRdp/openthinrdp-manager/blob/main/CHANGELOG.md#123-2026-12-10)).
- **A shorter, closed start of the screen**: X, Openbox and the sign-in screen are now one systemd service
  (`openthinrdp-session.service`) instead of an automatic login on tty1 that went through the shell profile,
  `startx`, `.xinitrc` and Openbox's autostart. No shell of the kiosk account opens on tty1 any more, nothing of the
  start lives in the home folder of the kiosk account (where the account itself could change it), Python ignores the
  user's own packages, and systemd starts the screen again if it ever stops. The update moves a device to it by itself.
- **The password of a session no longer passes on FreeRDP's command line**, which every process of the device can read
  until FreeRDP blanks it: the arguments now reach FreeRDP through a pipe. The kiosk keeps no file in `/tmp` any more,
  and the network test no longer builds a shell command out of a server name.
- **A lighter kiosk**: the settings are read by the shell itself instead of five programs per value, and a session is
  watched once a second instead of two and a half times: fewer processes before the sign-in screen and less CPU taken
  from the session. The latency the manager shows (*Experience*) is the real round trip now, and data waiting on a UDP
  connection counts too.
- `USB_MODE=list`: the devices passed whole now wait for the Windows desktop before they go (a device that hangs while
  Windows starts it no longer holds up the session's screen), and are kept out of the choice of the USB sound device, as with
  `auto`; their list was not read before.
- The kiosk script, 2100 lines in one file, is split by what each part does (`lib/kiosk-*.sh`: screen, FreeRDP,
  session, settings, updates), the code moved unchanged.
- **The update never changes the keys of a device in use**: one set up before 0.4.3 whose keyboard came from the old
  default (`us`) keeps it, written in its own settings, even when its language would give another layout (passwords
  are typed the same way the day after). Only a new device follows the language.
- The settings dialog saves the keyboard it shows: the usual layout of the language as "follows the language", any
  other as chosen, so changing only the language never changes the keys under the fingers.
- *Shut down* pressed while an update installs: a device on 0.4.x started its screen again instead of switching off.
  It switches off again.
- After a Windows computer that restarted (above), a session that drops once its desktop was ready reconnects at
  once, without waiting for the computer again.
- With a settings PIN, the questions of the first start (kind of setup, usage counts) can be answered without it only
  while the device really asks them: never on a device that already has a broker, or whose site chose them.
- When the settings must be signed, a picture of the management folder without its signature is refused (with the
  reason in the log), as a settings file is.
- A device without a management folder no longer offers, after an update installed another way, the older
  version it had found before it: the offer goes with the install.
- **Only the firmware of its own hardware on the disk** (#271, found by @Mario-Geissler on a 4 GB IGEL): the ISO
  keeps the firmware (1.1 GB, half of the system) in a file of its own, which the live system uses whole and the
  installer does not copy to the disk: at the end of the installation it takes from it only the firmware of the
  devices it finds and of USB network and Wi-Fi adapters. A device installed before removes, once, the firmware of
  hardware it does not have. Firmware
  the kernel asks for later (new hardware, a disk moved to another PC) comes from the Debian mirror by itself, with
  an event; firmware an administrator removed by hand never comes back by itself. This replaces the repair of 0.4.2
  (#266), which brought back every firmware package of the image, also those removed by hand.
- **Updates check the room on the disk first**: the software updates, the packages they bring, the firmware and
  Debian's security updates install only when they fit with 150 MB left free; otherwise they wait, and the status
  and the event log say how much room is missing, instead of filling the disk. A disk nearly full is reported at every
  start, and the packages downloaded by apt are deleted once installed.
- **Installing from a live stick keeps what was set on it**: the settings the live system saved on the stick
  (`LIVE_PERSISTENCE`) now come onto the disk, so the installed device starts as it was tried, with no question of the
  first start again. Installed on the same machine that ran the stick: everything, its Wi-Fi, VPN, certificates,
  pairings and its name included. A stick prepared once to install many machines brings the settings, the site and
  the certificates only, never the name, passwords or keys of the machine it was set up on.
- **Partitions made for a thin client**: an EFI partition of 300 MB and the system on the rest of the disk. Debian's
  recipe, made for desktops, gave the EFI partition up to 1 GB and a swap partition as large as the memory: close to
  half of a 4 GB eMMC. A kiosk never hibernates, so there is no swap partition any more; swap is now in compressed
  memory (zram), on every device, also the ones updated, and nothing is written to the flash disk for it. A 4 GB disk
  is enough. Installing alongside Windows still uses Windows' own EFI partition.
- **A shorter end of the installation**: the startup image (initramfs) is made once instead of again for every live
  package the installer removed, and it is compressed with zstd again (the tool was missing, so it fell back to gzip:
  larger, slower to unpack at every start).
- **The first start after the installation is silent too**: the boot menu (hidden, or with Windows when installed
  alongside it) is set by the installation instead of at the first start, which showed the messages of the system
  instead of the startup picture.
- A virtual machine, whose devices need no firmware at all, keeps only the firmware of USB network adapters: it was
  taken for hardware that could not be told and got all of it (1.1 GB).
- The address under the name of the device on the sign-in screen follows the network: shown as soon as the network
  gives it, not only from the next sign-in screen.
- A live stick no longer shows the hardware test again at its second start, and keeps the Bluetooth pairings made at
  its first one.
- An update no longer puts the Secure Boot chain (`shim-signed`, `grub-efi-amd64-signed`) back on a PC started with a
  legacy BIOS, whose installation removes it; and the restart of the screen during an update no longer counts as the
  time from power on to the sign-in screen (a device updated from 0.3.x reported almost two minutes).
- The installer no longer copies firmware files of its own onto the disk outside the packages, the microcode of the
  other CPU maker is removed, and the line the installer wrote in `/etc/fstab` for a CD drive is gone (it let the kiosk
  account mount a disc past the USB rules). The installer's file on the ISO no longer contains the hash of the
  administrator password (the image has it already), and a line the installer ignored is fixed.
- `RDP_KEYBOARD`: the documentation says to leave it empty unless Windows must use another layout than the device
  (#270, by @Mario-Geissler).
- The log of an update on a device whose system files were owned by the kiosk account (fixed since 0.3.11) no longer
  shows `tr: write error: Broken pipe`: harmless, the files were given back to root all the same.

## 0.4.2 (2026-12-08)

- **Disks installed from the 0.4.1 ISO had no firmware** (#266): no Wi-Fi, and no firmware for Intel and AMD
  graphics, sound, Bluetooth or Realtek network cards. The image build mistook the firmware taken from trixie-backports
  for packages of the live system only, and the installer removed it from the disk. The ISO no longer has such
  a list and the build checks it. The update puts the firmware back by itself on the devices installed from 0.4.1
  (it needs the Debian mirror, as the security updates do). The live system and the devices installed earlier were
  not affected.
- **The hardware report lists the kernel errors** (once each, MAC and IP addresses taken out). It names the graphics
  card and counts the USB controllers again: `lspci` and `lsusb` are back in the image, for the diagnostics too.
- A hardware report with nothing to fix goes to *Show and tell* of the Discussions; one with a problem or missing
  firmware stays an issue.
- French: the validation messages and the texts of the usage counts, by @arnlav-dev (#252).
- The HP t730 and the Lenovo ThinkPad T460s (#264) among the devices already running OpenThinRDP.

## 0.4.1 (2026-12-06)

- **Spanish interface** (`LANGUAGE=es`): every screen, message and setting, with the date of the sign-in screen in
  Spanish. Seven languages now, and the manager speaks Spanish, French and Chinese too ([manager 1.2.1](https://github.com/OpenThinRdp/openthinrdp-manager/blob/main/CHANGELOG.md#121-2026-12-06)).
- **One file per language** ([translations/](translations/)): every text of the devices and of the manager in one
  `.txt`, to translate and send in one go (a *Translation* issue takes it as it is). The manager adds it with
  *Settings > The site > Add a language...*.
- The PIN and central settings messages of 0.4.0 in German, French, Dutch and Chinese.
- **Recent hardware**: the firmware of the Intel Wi-Fi 7 cards (BE200/BE201) and of the Intel NPU of Core Ultra
  laptops, from the newer linux-firmware of trixie-backports, in new images and ISOs.
- The anonymous counts of a live stick say why it keeps no settings (`live_persistence`: no room, turned off, a stick
  of Ventoy...), to make the live stick keep its updates where it can ([privacy](docs/privacy.md)).

## 0.4.0 (2026-12-06)

**Major update**: post-quantum security for the session, the management and the updates, turned on across your
Windows desktops from the manager, and a firmer way for the session to run. Devices with a
management folder install it once the manager released it (manager 1.2.0, best to a group of pilot devices first);
devices without one ask on their screen. What is post-quantum and how to turn it on everywhere:
[docs/post-quantum.md](docs/post-quantum.md).

- **Post-quantum SSH only** (`SSH_PQ_ONLY=on`): the SSH server of the device accepts only the hybrid ML-KEM and
  Streamlined NTRU Prime key exchanges. Off by default; the manager 1.2.0 refuses to turn it on while its own SSH
  could not connect any more.
- **WireGuard with a pre-shared key**: `vpn.sh psk` takes a pre-shared key (the manager 1.2.0 makes one per device and
  shows the lines for the server), mixed into every handshake: what WireGuard has against a quantum computer. The
  VPN status says whether the tunnel has one.
- **One description of the settings** (`settings.schema`): the device and the manager check every setting from the
  same file, so the manager can no longer accept a value the device refuses.
- **The signed manifest of the central configuration**: with `CONFIG_SIGNED=required` a device takes only the files
  listed in `config\MANIFEST.conf`, as they are, and never an older version of them.
- **Languages from the management folder** (#258): a translation can be tried, or used, without building an image.
  Put `xx.sh` in `config\lang` of the management folder (or, with manager 1.2.0, *Settings > The site > Add a
  language for the devices*): every device takes it at its next report and lists it in its settings as *not
  signed*. The language list of the settings is now built from the files, each with the name it gives itself.
- Language files are read as text and **never run**, and a file from the folder is taken only when it holds nothing
  but texts: one with a command, a `$` or a backtick, markup other than `<b>` `<small>` `<code>`, or no name is
  refused whole, with the reason in the events. A text whose `%s` are not those of English stays English. A
  language of the image is replaced from the folder only by a file signed with the key of the site. The rules:
  [docs/configuration.md](docs/configuration.md#languages). A *Translation* issue form to send one to the project.
- A language with no file on the device gives English instead of rejecting all the central settings.
- The hardware test of a new device no longer says "Broker or PC: FAIL" before anything is set.
- Dutch: a broken bold mark in the "virtual machine not available" message.
- **Post-quantum signatures** (ML-DSA-65, FIPS 204) next to the OpenPGP ones: the updates of the project, the signed
  central configuration and its manifest carry a `.mldsa` signature too. A device with an ML-DSA public key checks it
  (`SIGN_PQ=auto`: once it has seen a good one it requires it from then on; `SIGN_PQ=required`: always); a device
  without one works as before. Keys and tools: `make-mldsa-key.sh`, `sign-mldsa.sh`, `make-update.sh -q`,
  `site-key.sh install-pq`; the manager signs with Windows (CNG). The rules:
  [docs/management.md](docs/management.md#post-quantum-signatures).
- **Security**: several hardening fixes (details after devices are updated).

## 0.3.16 (2026-12-04)

- **German and French interface** (`LANGUAGE=de`, `LANGUAGE=fr`), the first translations from people outside the
  project: German by [@Mario-Geissler](https://github.com/Mario-Geissler)
  ([#253](https://github.com/OpenThinRdp/openthinrdp/pull/253)), French by
  [@arnlav-dev](https://github.com/arnlav-dev), tested on an HP t620 and t730
  ([#252](https://github.com/OpenThinRdp/openthinrdp/pull/252)). Thank you both. Every screen, message and setting,
  with the day and month of the sign-in screen in the language ("Freitag, 4. Dezember", "Vendredi 4 décembre"). Both
  are in the language list of the settings and, with manager 1.1.16, of the manager.
- A language added later can no longer be left out of that list: a test checks that every language file is in it.

## 0.3.15 (2026-12-03)

**Major update**: a new base of FreeRDP. Devices with a management folder install it once the manager releases it
(Updates, *Release from GitHub*, best to a group of pilot devices first); devices without one ask on their screen.
Worth trying first where USB devices go to Windows whole (instruments, label printers), through a gateway, and
with a webcam.

- **FreeRDP 3.34.1.** The FreeRDP of the devices moves from a base of October to 3.34.1, released on 1 December.
  Almost everything OpenThinRDP carried on its own (UDP transport, gateway, USB and audio fixes) is part of FreeRDP
  by now, and 3.34.1 adds the later UDP fixes, about twenty security fixes that concern the client, and fixes to smart
  cards, USB and sound. The two fixes of the last days (no pauses at the start of a sound, no lost digits from barcode
  scanners) are kept: both have been accepted into FreeRDP since. New packages
  ([freerdp-9ca816c13](https://github.com/OpenThinRdp/openthinrdp/releases/tag/freerdp-9ca816c13)), installed with
  this update.
- **UDP as before.** FreeRDP 3.34.1 changed the option for UDP: without asking, it no longer offers the server
  Soft-Sync, the part of UDP that carries the dynamic channels. The kiosk now asks for it with this FreeRDP, so the
  session uses UDP as it did.
- **Webcam settings unchanged.** `CAMERA_H264`, `CAMERA_HWACCEL` and the resolution limit work as before; inside
  FreeRDP they now sit next to the camera options of FreeRDP itself.

## 0.3.14 (2026-12-02)

- **USB: only the devices you list** ([#245](https://github.com/OpenThinRdp/openthinrdp/issues/245)). New
  `USB_MODE=list`: only the devices in `USB_REDIRECT` go to Windows, at sign-in and when plugged in during a session;
  nothing else does, and no USB stick appears in the session as a drive unless it is in `USB_LOCAL`. For sites where
  USB storage must not reach Windows. Keyboard, mouse and touch screen keep working on the device, headsets and
  webcams through their own channels. In the manager (1.1.12) the devices plugged into a device are listed on its
  *Peripherals* tab: *whole* adds one to the list, *default* takes it off, nothing to type.
- **Sound: no more pauses and crackles at the start of a sound** (Discussions #3). FreeRDP started playing with
  almost nothing queued and, for the first seconds of every sound, kept running dry. It now queues 100 ms of
  silence first. New FreeRDP packages ([freerdp-02f4a29e9](https://github.com/OpenThinRdp/openthinrdp/releases/tag/freerdp-02f4a29e9)),
  installed with this update.
- **The installer no longer asks for network firmware.** On the HP t620 and t730 (Realtek network) it asked for the
  firmware of the network card on a removable medium, although the installation does not use the network. The
  installed system has that firmware and loads it at the first boot. Takes effect with the next ISO.

## 0.3.13 (2026-12-01)

- **Shut down and Restart on the screen work** ([#239](https://github.com/OpenThinRdp/openthinrdp/issues/239)).
  The image has no polkit, and without it the system lets only root switch off: the request of the kiosk was refused
  ("Access denied", now written in `events.log` since 0.3.9) and the device stayed on with the logo. The kiosk now
  asks through sudo, allowed for exactly these two commands. The fix of 0.3.9 (a polkit rule) did nothing here.

## 0.3.12 (2026-11-30)

- **No more crackling from USB speakers.** Since 0.3.10 the sound of the session went to a USB speaker through the
  mixing layer of ALSA (dmix), which on these devices crackled every second or two. It now goes straight to the
  card, with the format converted as needed and the volume control FreeRDP needs.

## 0.3.11 (2026-11-30)

- **Security: system files owned by the kiosk account** ([#239](https://github.com/OpenThinRdp/openthinrdp/issues/239)).
  Recent ISOs (0.3.7 certainly) were built from a cache of the Debian base system that had been copied by a normal
  user: about 8700 files of `/etc`, `/usr` and `/var` (`/etc/crontab`, `/etc/nsswitch.conf`, programs in `/usr/bin`...)
  belonged to uid 1000, which on the device is the kiosk account. Someone who got a shell as the kiosk could have
  changed what root runs. The update gives every such file back to root, sets again the special owners and modes
  of the base system (`su`, `passwd`, `mount`, `unix_chkpwd`...) and writes how many it fixed in `events.log`; cron
  works again (it ignored `/etc/crontab`). The build now remakes such a cache and refuses an image with files of a
  user account outside `/home`. **Devices installed from an ISO should update now.**
- **Remote assistance: a blue frame around the screen, and the notice can be hidden** ([Discussions #4](https://github.com/OpenThinRdp/openthinrdp/discussions/4)).
  While an administrator can see the screen, a thin blue frame now runs around every monitor, above the session,
  without catching any click. The notice in the corner has a *Hide* button, so it no longer covers what the user
  needs: the frame stays until the remote screen ends, so the user always knows someone can see it. If the screen
  of the device restarts during the assistance, notice and frame come back.

## 0.3.10 (2026-11-30)

- **USB speakers play again** (headsets, speakerphones like the Jabra SPEAK 510). The session sent its sound to the
  USB device under a name FreeRDP could not open the volume control of, and then gave up the sound entirely: the
  microphone worked, the speaker stayed silent. Nothing to do: the device uses the new name with this update.

## 0.3.9 (2026-11-30)

- **Security: Connect after a session asks the password again** ([#240](https://github.com/OpenThinRdp/openthinrdp/issues/240)).
  When someone signed out of Windows or disconnected, *Connect* on the end-of-session screen opened the session again
  with the password still in memory: the next person at the device could get into it without knowing the password.
  Now *Connect* goes back to the sign-in screen with the name filled in, and the password is typed again. A session
  that drops because of the network still comes back by itself, and a device with `REMEMBER_PASSWORD=on` still
  connects its default user without asking, as at power on.
- **Shut down works also while the manager is connected** ([#239](https://github.com/OpenThinRdp/openthinrdp/issues/239)).
  With an SSH session open (remote screen, a command from the manager), Shut down and Restart on the screen were
  refused by the system and the device stayed on with the logo. The kiosk may now always switch the device off or
  restart it, and a refusal of any kind is written in `events.log`.
- `events.log` names the USB speaker used by the session (`speaker: USB (...)`), as it already did for the microphone.

## 0.3.8 (2026-11-28)

- **Barcode scanners no longer lose one of two equal digits** ([#233](https://github.com/OpenThinRdp/openthinrdp/issues/233)).
  A scanner that types like a keyboard sometimes sent `2000000023700` as `200000023700`: the check digit no longer
  matched and the article was not found. FreeRDP took two presses of the same key within one millisecond for a key
  held down and dropped the release between them. Now held keys are recognized the way the X server reports them,
  and every keystroke reaches Windows. Nothing to do: the device installs the new FreeRDP with this update. A key
  held down still repeats as before.

## 0.3.7 (2026-11-24)

- **Can't connect? The device tells you why, and what to do** ([#222](https://github.com/OpenThinRdp/openthinrdp/issues/222)).
  After a connection that fails it checks, in a few seconds, what is wrong: the name of the PC is not found, nothing
  answers at that address, the PC answers but Remote Desktop does not (off, Windows Home, a firewall), the PC is on
  another network. With one PC, at home or live from the USB stick, a help screen gives the steps for that case, a QR
  code to the same help on the site ([Can't connect?](docs/guides/cant-connect.md)), and *Try again* or *Change the
  address*. With a domain the message says the same, for your IT. The address of the PC is checked as soon as it is
  saved in the settings, and a refused password at home names the Windows 11 option that allows only Windows Hello.
- **Prepare the PC**: a small free program for the Windows PC ([download](docs/guides/pc-setup.md)). It checks Remote
  Desktop, the firewall, the account, sleep and the address, fixes what it can with one button and shows in large
  type what to type on the device. The help screens of the device point to it first.
- **A slow failed connection is no longer taken for a dropped session.** A PC with Remote Desktop off does not
  answer at all, and FreeRDP waits for its timeout: past `SESSION_THRESHOLD` (10 s) that attempt counted as a session
  that dropped, and the device "reconnected" silently up to 20 times, then went back to the sign-in screen without a
  word. Now a session is open when its desktop appeared on the screen, whatever the time; `SESSION_THRESHOLD` is no
  longer used.
- Anonymous counts ([privacy](docs/privacy.md)): a dropped session only after its desktop appeared; why connections
  fail, the check after saving, a refused sign-in, a connection that worked after the help; and once in the life of a
  device its first desktop, with the minutes and the failed attempts it took.

## 0.3.6 (2026-11-16)

- **The new logo** ([#206](https://github.com/OpenThinRdp/openthinrdp/issues/206)), everywhere: boot, sign-in screen,
  dialogs, the boot menu of the ISO, the manager, the site. On the devices it is transparent on the dark background
  colours (the default) and on its own dark card when a site chooses light ones (`BG_TOP`, `BG_BOTTOM`); with light
  colours the clock, the date, the buttons and the icons on the background turn dark as well, by the same rule. A
  device still showing the previous project picture gets the new one with the update; the pictures of a site stay.
- **One saved value no longer valid blocked every save** ([#201](https://github.com/OpenThinRdp/openthinrdp/issues/201)).
  A save checks again the values it does not change. One of them no longer valid made every save fail, and nothing in
  the settings could clear it. The typical case is Wi-Fi on with its password no longer readable on the device (the
  copy kept in the TPM): *Wi-Fi password missing for the network* at every save, a restart did not help. Now, from
  the settings and the Wi-Fi page, such a value goes back to its default and the rest is saved, and a message says
  which one. With the Wi-Fi password lost, the other settings are saved, the Wi-Fi is left as it is (the connection
  still running is not cut) and the message says to connect again from the Wi-Fi page. A value typed now and not valid
  is still refused, and the central settings stay strict: one not valid is refused and reported to the manager.
- The Wi-Fi page checks the settings it will save **before** it stops the Wi-Fi of now: a save refused after the try
  left the device without Wi-Fi at every attempt (#201).
- **A secret the TPM does not give back at one start is no longer thrown away** (#201). It was set aside for good at
  the first start where the TPM did not answer in time (a firmware TPM still busy at power on): the Wi-Fi key was lost,
  and from then on every save was refused. Now three tries at each start, and a secret is given up only after three
  starts in a row.
- **Simplified Chinese**, and a set of fixes, by @soso192 (zhouqi) (#201). Thank you!
  - The screens in Simplified Chinese (`LANGUAGE=zh`, `lang/zh.sh`), with a Chinese font in every image
    (`fonts-wqy-microhei`, 5 MB). The language list of the settings knew only English and Italian: a device set to
    Dutch (or Chinese) was turned back to English at the first *Save*.
  - The device file holds only what differs from `site.conf` and the defaults: the first *Save* froze them all on the
    device for good, and an old copy is now dropped. A value a choice list does not know stays as it is (it was
    replaced by the first item of the list).
  - The settings already stored are read without a process substitution (where `/dev/fd` is missing the device file
    was rewritten with only the keys of that save), and a write that fails says so instead of "settings saved".
  - `/etc/network/interfaces` is written atomically, `apply.sh` always brings an adapter up again after a restart, and
    a power off waits for `apply.sh` and syncs: a device that switches off after a session came back with a
    half-written file. After *Save* the Wi-Fi page no longer restarts the adapter while `apply.sh` does.
  - A computer or broker may be an IPv6 address (`fd00::1`, `[fd00::1]:3390`) or a name with the trailing dot; the
    message of a value refused names it; a backslash or `-n` in a value no longer cuts or empties the messages; spaces
    around a value in `site.conf` no longer turn a setting off. The Wi-Fi page accepts a 64-digit key, and a 32-byte
    network name whose halves are equal.
  - Building the image: `MIRROR` and `MIRROR_SECURITY` in `build.conf`; the two Broadcom firmware installers, which
    download from the internet during the build, are left out; an image built in Chinese has its locale (`docs/building.md`).
- **More Wi-Fi networks** ([#208](https://github.com/OpenThinRdp/openthinrdp/issues/208)). The Wi-Fi page adds a
  network to the networks of the device (up to 10) instead of replacing the main one, marks the saved ones in the list
  (also when they are not around) and forgets the device's own ones (*Forget*). Up to three more networks for every
  device from the settings and the manager (`WIFI_SSID_2..4`, `WIFI_PSK_2..4`), e.g. two buildings. The device joins
  whichever is around, the strongest when more are, and the one chosen on the page at once. The keys stay in the TPM;
  the status file names the networks, never a key; the anonymous data only counts them.
- **Closing the session from the device** ([#209](https://github.com/OpenThinRdp/openthinrdp/issues/209)), both off
  by default: FreeRDP's bar at the top of the session (`SESSION_BAR`) and a key combination of your choice
  (`SESSION_CLOSE_KEY`, e.g. Ctrl+Alt+Q). Either ends like *Disconnect* in Windows: the session stays open on the
  computer. Ctrl+Alt+Enter no longer takes the session out of full screen (out of it, the X of the window closed the
  session and an installed device switched off; `RDP_EXTRA=+toggle-fullscreen` gives it back), and a minimized session
  comes back by itself.
- The error after the last attempt names the computer of this connection (the one chosen in the list, not always the
  first), with words that fit a broker and a single PC.
- **The Wi-Fi page said *busy* at every try after the first one**, until a restart: the `wpa_supplicant` it started
  kept its lock. The status line of the settings said *Wi-Fi: not connected* on a connected Wi-Fi (`iw` is outside the
  path of the kiosk user) ([#202](https://github.com/OpenThinRdp/openthinrdp/issues/202)).
- **The first start installs the newest version first** ([#203](https://github.com/OpenThinRdp/openthinrdp/issues/203)).
  At the first start of a device without a management folder (nothing set up yet: the ISO someone is trying, a new
  install), with a network, OpenThinRDP looks for a newer version and installs it before the hardware test and the
  setup, without a question (on the test bench 7 s, from the check to the setup on the new version). On Wi-Fi, as soon
  as the Wi-Fi page connects. Every other start stays as fast as in 0.3.5.
- **Anonymous data: what went wrong, as soon as it happens** ([#204](https://github.com/OpenThinRdp/openthinrdp/issues/204)).
  Errors are sent at the next report (at most one send every 10 minutes), the week every 7 days and at once after an
  update. Before, everything once a week: an error reached the project up to 7 days late, and a device updated from
  0.3.2 or earlier sent nothing for a week. What is sent does not change ([privacy](docs/privacy.md)).
- **The live system on a USB stick** ([#205](https://github.com/OpenThinRdp/openthinrdp/issues/205)). No countdown at
  the end of a session: *Shut down*, *Back to sign-in* or *Connect*, as the person chooses. Power off shows *Saving the
  settings on the USB stick* and writes them before the screen goes dark (the first time, the settings partition made
  at this start is filled then). A stick that cannot keep the settings (Ventoy or another boot manager, a CD, no room)
  is said on the sign-in screen, with how to write the ISO so that it does. Installed devices and devices with a
  management folder do as before.

## 0.3.5 (2026-11-13)

- **Waiting for the network, not "check the cable"** ([#197](https://github.com/OpenThinRdp/openthinrdp/issues/197)).
  When the cable is in (or Wi-Fi is on) and the address has not come yet, the sign-in waits on one screen:
  *Waiting for the network*, with the seconds and *Cancel*. It waits up to 2 minutes, without spending the attempts,
  and goes on as soon as the address comes. This is the case of a slow DHCP, or of a switch port that passes traffic
  only some 30 s after the link. *Check the network cable* now shows only when no cable is in and Wi-Fi is off. If
  there is still no address after 2 minutes, the message says the cable is fine and the network gives no address. The
  status line of the settings says *waiting for an address*.
- A default route on an adapter whose link is down (kept by dhcpcd, marked `linkdown`) no longer counts as a network:
  with the cable pulled, the sign-in says so instead of trying to connect, or waking the PC, through it.
- **The sign-in screen right after power on** ([#199](https://github.com/OpenThinRdp/openthinrdp/issues/199)). On a
  device without a management folder it came up to a minute late: the kiosk first waited for a network (20 s) and for
  the answer of the update source (45 s, *Checking for updates*). It now shows at once and the check runs in the
  background (on the test bench: 20 s from power on instead of 42-67 s). A new version found meanwhile is asked as
  soon as the sign-in screen is idle, or at the next one.
- The sign-in screen is no longer closed under somebody typing: when a new version is offered, or the settings or the
  pictures change, it is drawn again only after 10 s without input (before, at once, with the password half typed).
- The *sign-in screen ready* time in the anonymous data only within 10 minutes of power on: a kiosk restarted by an
  update from an older version measured how long the device had been on.

## 0.3.4 (2026-11-10)

- **Back after a power cut** ([#194](https://github.com/OpenThinRdp/openthinrdp/issues/194)). A device with
  `POWER_ON_TIME` and `POWER_OFF_TIME` that starts outside its hours (the power came back at night, or someone
  pressed the button) shows the 60 s warning with *Cancel* of the scheduled power off, then switches off with the
  alarm set again, so it wakes at `POWER_ON_TIME`. The report says what a Dell does when the power comes back
  (`FW_AC_RECOVERY`): with *AC Recovery* = Off it stays off, and the alarm goes with the power.
- The questions at the top of the screen (this warning, the scheduled jobs, the remote screen) are as high as their
  text: before, a white space was left under the buttons.

## 0.3.3 (2026-11-09)

- **Anonymous data: Full, Errors only or Off** ([#190](https://github.com/OpenThinRdp/openthinrdp/issues/190)). A
  new device asks at its first start, with every level explained on the screen and *Full* ready, and sends nothing
  before the answer. Devices that sent the anonymous counts before send *Full*.
  - **Full**, once a week:
    - what the device is;
    - how it is set up: domain or workgroup, broker or one PC, VPN, screens, kinds of USB devices;
    - how it is used: sessions, days, hours, UDP or TCP;
    - how fast it runs: start to sign-in screen, sign-in by step, latency;
    - what went wrong.
  - **Errors only**: only in a week when something went wrong.
  - **Off**: nothing.
  - **Never** names, addresses, users, servers, settings or anything typed.
  - **Where it goes:** to PostHog in the EU, with a random id per send, no person profile, no place, no IP address
    kept. [privacy.md](docs/privacy.md) lists every item.
  - **Stays on the device:** the event log now notes whether a session ran over UDP or TCP, and how long the device
    took from power on to the sign-in screen.
- **Hardware test in the anonymous data**: which check failed, a missing graphics driver or sound card, and the
  firmware files the computer asked for and the system lacks. They tell us what to add to the image.
- The manager 1.1.7 has the same three levels for itself, and sets them for the devices.

## 0.3.2 (2026-11-08)

- **A computer on another port** ([#182](https://github.com/OpenThinRdp/openthinrdp/issues/182)): the remote
  computer (or broker) takes `name:port`, as its help text said, for a PC or VM reached through port forwarding.
  Before, Save refused it with "Invalid broker", also in Workgroup mode where there is no broker. The fallback
  brokers and the other computers of the sign-in screen take the same form. Diagnostics and the hardware test try
  each computer on its own port, and after a drop the VM is asked on the port of the session.
- **4K and other large screens** ([#183](https://github.com/OpenThinRdp/openthinrdp/issues/183)): a *Screen*
  section in the settings.
  - **Resolution**: native, or one of the modes the monitor offers (`DISPLAY_RESOLUTION`).
  - **Scale**: automatic (200% on a 4K monitor, 100% otherwise) or 100-200% (`DISPLAY_SCALE`), for the screens of
    the device, the web page and the remote desktop, which Windows gets as its own display scale.
  - **Monitors** (`MULTIMON`), until now only in the manager.
  - Applied when saved, no restart. 125-175% are drawn sharp, not blown up.
- The manager 1.1.6 sets both for the whole site, a group or one device, and takes `name:port` too.

## 0.3.1 (2026-11-01)

- **A lighter image: what only some devices use is installed where it is used, the first time** (Internet needed
  then; on a live stick with its settings partition it stays on the stick). About 430 MB less on every device that
  does not use it:
  - **No browser** in the image. A device gets one only when its settings have a web page (web button or kiosk
    page), and only the one chosen: Chromium, or Firefox ESR, Brave, Chrome, Edge (Chromium is then removed). No web
    page: no browser at all, also on the devices that had one.
  - **Tailscale**: installed when turned on, kept up to date with the security updates, removed with its repository
    when turned off (signing in again is then needed). In 0.3.0 a device updated from an older version had none.
  - **Bluetooth**: the first time the Bluetooth page is opened. **Smart cards** (pcscd and its drivers): when a reader
    is first plugged in; sessions open as before without them. **WireGuard, OpenVPN**: when that VPN is chosen.
  - Devices already installed keep what they have (but the browsers, as above).
  - `INCLUDE_BROWSER=yes` in `build.conf` keeps Chromium in an image of your own, for devices that never reach the
    Internet.

## 0.3.0 (2026-11-01)

- **Domain or workgroup** ([#174](https://github.com/OpenThinRdp/openthinrdp/issues/174)): the first start asks for
  the environment of the device, *Active Directory domain* (brokers, collections, central management) or *Workgroup*
  (one computer or virtual machine, a local or Microsoft account), and the settings show only what applies
  (`SETUP`). Devices already set up keep what they have: the environment is inferred from their settings.
- **Password remembered** (`REMEMBER_PASSWORD`): the password of the default user stays on the device, sealed in the
  TPM when there is one; at power on the desktop opens by itself. Removed as soon as Windows rejects it.
- **Wake-on-LAN of the remote computer**: its MAC address is learnt after the first connection (or set in
  `WAKE_MAC`); a computer that does not answer is woken up, with a wait screen (`WAKE_WAIT`).
- **Computers found on the network**: in a workgroup, the computer field offers the computers of the network with
  Remote Desktop on. **Several computers** (`CONNECTIONS`): the sign-in screen offers the choice.
- **Tailscale** (`VPN=tailscale`): the computer at home reached from outside, no server to set up; the device shows a
  sign-in link to open on a phone.
- **Bluetooth**: headsets, keyboards and mice paired from the settings of the device; audio through PipeWire.
- **The browser of your choice** (`BROWSER`, [#133](https://github.com/OpenThinRdp/openthinrdp/issues/133)):
  Chromium, Firefox ESR, Brave, Google Chrome or Microsoft Edge, installed only on the devices that choose it, from its
  maker's signed repository, kept up to date with the security updates, with the same rules for all of them.
- **The live system keeps its settings** (`LIVE_PERSISTENCE`): started from a USB stick with free space, it makes a
  partition there at the first start; from the next start settings, updates and Wi-Fi stay, as on other live
  distributions. A stick written with an older image gets there with this update, without writing it again: the
  update changes its partition table (nothing of the image moves, BIOS and UEFI start as before), the settings
  partition is made at the next start and used from the one after. The image is now laid out as Debian's own (an
  MBR, the image mountable from partition 1, the EFI partition after it): the old layout let live-boot mount only
  the whole stick, and then no partition of it could be used.
- **Install alongside Windows**: a new entry of the installer uses the free space of the disk (shrink Windows first)
  and leaves Windows and its partitions as they are; the boot menu offers both (OpenThinRDP first, 5 seconds).
  The installer asks which way to partition with "the largest continuous free space" already chosen, then shows
  the partitions it is going to make and asks before writing, as before.
- Help for Microsoft accounts: in a workgroup a refused password says that the account's email address and password
  are needed, the Windows Hello PIN is not accepted by Remote Desktop.
- The hardware test of the live system shows once per stick that keeps its settings, not at every start.
- The ISO of this release is needed only for a new stick or an install: a stick in use gets everything with the
  update, the settings partition included.

## 0.2.28 (2026-10-28)

- **The manager has releases of its own, from 1.0.0**: numbered apart from the devices, on
  [its repository](https://github.com/OpenThinRdp/openthinrdp-manager/releases), signed with the same project key. This
  release carries one last manager (0.2.28): it updates itself to the releases of the manager, and from there to
  **1.0.0**, by itself. From the next release of the devices on, their release no longer carries the manager.
- What manager 1.0.0 brings: the Health Center no longer stays empty when a number goes down very slowly (the days
  until it ran out were too many for the reading, and nothing was shown, not even the last reading); the last reading
  at once when it opens, then the new one part by part, with its progress in Home too; no long .NET error when the
  window closes after **Update the manager**; an error nobody caught is written to
  `%LOCALAPPDATA%\OpenThinRDP\manager-errors.log` and said in a few words. The servers, the iDRACs and the rest are
  read at the same time, the iDRACs with one session each (a reading of a whole site went from 3 minutes to under one),
  and the progress moves part by part.
- **Anonymous counts, one per device**: the counter tells visitors apart by internet address and program, so the
  devices of a site, all behind one address, counted as one (7 devices sent, 1 counted). Each send now carries a
  random number made for that send only, kept nowhere and taken from nothing of the device
  ([privacy](docs/privacy.md)). The manager sends once a day instead of once a week.

## 0.2.27 (2026-10-28)

- **The anonymous counts get out** ([#167](https://github.com/OpenThinRdp/openthinrdp/issues/167)): a device started
  them in the background of its report, which runs as a oneshot service, and systemd stopped them when the report
  ended, before anything was sent, on every device. They now run in a unit of their own (`systemd-run`): seen on an
  OptiPlex 3000 Thin Client, they reach the counter within a minute. What is sent does not change
  ([privacy](docs/privacy.md)), and `ANON_STATS=off` still turns them off.
- **Manager: no more `-EncodedCommand`**: the launcher started Windows PowerShell with the manager as a Base64 command
  line, which EDRs such as SentinelOne report as suspicious. It now starts `OpenThinRDP-Manager.start.ps1`, a fixed
  script of a few lines signed with the release, and hands it the manager on its standard input: nothing of the
  manager goes on a command line or to the disk. After the update the manager starts once more through the launcher
  of before; from the next start on, through the new one.
- **Manager: the site key reaches every device by itself**: a device that was off when the site key was sent, or was
  installed again, took no update from the folder any more (`UPDATE_KEY=site`: "invalid signature"). The manager, open
  with the vault, now sends the key to such a device as soon as it is on (SSH), and notes it in `changes.log`.
- **Manager: it opens again after updating itself**: after an update of 0.2.24-0.2.26 it could close instead of
  starting again (the new start found the one still closing and gave way to it). It now waits for it.

## 0.2.26 (2026-10-26)

- **Webcams that keep up** ([#165](https://github.com/OpenThinRdp/openthinrdp/issues/165)): a webcam that compresses
  to H.264 by itself sent that H.264 to Windows as it was, and those frames cannot be dropped: a late one held the
  next and the picture fell behind. The webcam is now read in MJPEG and encoded by the device, which drops a late
  frame and keeps up, on the **video engine of the processor** (Intel Quick Sync, VA-API) so the processor stays
  free: 30 fps at 1080p on an OptiPlex 3000 Thin Client, the processor 89% idle. And Windows is offered at most
  **1080p** (720p on a device without such a video engine), where it picked the largest a 2K webcam had. Three
  settings change it: `CAMERA_H264`, `CAMERA_HWACCEL`, `CAMERA_MAX`, in the manager too.
- FreeRDP [fb0198dbe](https://github.com/OpenThinRdp/openthinrdp/releases/tag/freerdp-fb0198dbe): the options of the
  camera channel (`h264`, `hwaccel`, `maxres`), built with VA-API.
- Tip: in a dark room many webcams lengthen their exposure and give half the frames (10 fps instead of 20-30). More
  light, or a webcam with a fixed frame rate, helps more than any setting.

## 0.2.25 (2026-10-26)

- **The manager is signed with Authenticode**: `OpenThinRDP-Manager.exe` carries the signature of the project
  (`CN=OpenThinRDP Project`, with a timestamp). An EDR or antivirus that held the manager back (SentinelOne,
  [#133](https://github.com/OpenThinRdp/openthinrdp/issues/133)) is told once to allow it by signer, and every next
  release passes: [how](https://github.com/OpenThinRdp/openthinrdp-manager/blob/main/docs/code-signing.md). Your own
  code signing certificate still works too (*Settings > Security > Code signing*).
- **The right time after the change of the clock**: Windows takes the time zone of the device only when a session
  opens, so a session open across the change to or from daylight saving time showed the time one hour off until it
  was opened again. The device now opens it again by itself when the clock changes: a few seconds, the programs stay
  open.
- **A new release is said where you look**: Home lists *New version for the devices* (or of the manager) with
  what the folder publishes now, and the menu counts it on *Updates*. In 0.2.24 the window checked GitHub but showed
  it nowhere.
- **Readings that end**: the iDRACs are read in parallel, firmware, memory modules and processors only every 6
  hours, and the next reading starts 3 minutes after the end of the last one (a reading longer than 3 minutes ran
  back to back). Each step and each part of a controller keeps how long it took.
- **Rings in proportion**: memory, disks and the other rings of the manager were drawn full or empty, never in between.
- **A narrow window** puts the cards of a row two by two, then one under the other, instead of a scroll to the side.
- **Charts** keep their words straight (they were stretched with the drawing), the days of the scheduled jobs come in
  the language of the manager, and the hints that still named the settings of 0.2.23 lead to the line of the server.

## 0.2.24 (2026-10-26)

- **A new window for the manager**: every page and every dialog drawn on the WebView2 of Windows (the installer of
  Microsoft comes with the manager when a PC lacks it). Columns you can widen and sort, filters, a right click menu
  on each line, a page that stays as you left it when you come back, one copy open at a time, and a start in a
  fraction of a second.
- **Settings in one place**: *Site* first (time zone, language and keyboard of all the devices, language of the
  manager), then *Infrastructure and servers*, where each iDRAC, Proxmox, vCenter or Veeam server has its own account
  and a **Test** button that says in plain words what is wrong. No setting is written in two places any more.
- **The hardware of the servers as the iDRAC shows it**: what the iDRAC says of each part (processors, memory, disks
  and RAID, power supplies, fans, temperatures, voltages, batteries, chassis intrusion, licences, log), then every
  disk with its remaining life and predicted failure, RAID volumes and the controller battery, memory module by
  module, processors, network ports, temperatures with their thresholds, the hardware log of 30 days and every
  firmware version. One line per server in Home.
- **Ignore a notice for a while**, or until you restore it, with a note of why; it comes back by itself if it gets
  worse.
- **Who opens the manager**: personal access with the Windows account (a user or an AD group, at their level),
  the access code kept for emergencies.
- **A USB device as a drive, also when the others go whole**: `USB_LOCAL` (VID:PID) keeps it on the device in every
  mode, its storage a drive in Windows; the manager sets it, or `USB_REDIRECT`, from the peripherals of a device, for
  that device, its group or all, and plugs a device in again from there.
- **The time zone from a list** in the settings of the device: every zone of tzdata, with a search while typing
  ("rome" finds Europe/Rome) instead of the exact name to type ([#154](https://github.com/OpenThinRdp/openthinrdp/issues/154)).
- **Anonymous counts from the devices really leave now**: they were sent with curl, which is not in the image, so
  no device ever sent one; now python3, already in the image, sends them. A new device sends its first counts with
  its own settings, before it takes the central ones; `ANON_STATS=off` in the central settings holds from then on,
  also after an update ([privacy](docs/privacy.md)).

## 0.2.23 (2026-10-25)

- **The manager is a project of its own**: [openthinrdp-manager](https://github.com/OpenThinRdp/openthinrdp-manager),
  free for any use, also commercial, and closed from this release. What it runs on your servers stays readable
  (`commands\`, `rds\`), and it shows what it will do before you confirm. The manager of the releases up to 0.2.22
  stays under the GNU GPL. The thin client does not change: GPLv3, open.
- **It works without devices too**: the first start offers the servers alone, a Health Center for Hyper-V, clusters,
  Remote Desktop, SQL and backups.
- **A new Home**: the infrastructure, the devices, one list of what to look at, the sign-ins of today in their phases,
  the jobs of today, 30 days of memory with a forecast. It shows the last reading of your PC at once, with its time,
  while the new one comes (the infrastructure takes about half a minute).
- **Experience**: how long each sign-in takes (broker, VM, Windows), the latency of the sessions, dropped and frozen
  ones, per user and device, kept 40 days. Tell your users: see [privacy](docs/privacy.md).
- **Scheduled jobs**: restart, switch off, a message or an update, once, daily or weekly, on devices or groups; each
  device reports how it went.
- **Certificates and the enterprise CA**: every certificate of every server on its page (what uses it, when it
  expires, whether it renews by itself), the CA and its revocation list, and which RDP servers present a certificate a
  device could verify. *Security > Enterprise CA* requests the signing certificate of the manager from your CA and
  follows its renewals, sends the CA to the devices, which trust it from their next report, and gives the desktops
  their RDP certificate from your CA (a template and the GPO, renewed by themselves): the way to `RDP_CERT=verify`,
  the pilot groups first.
- **Not only Hyper-V**: Proxmox VE, VMware vSphere, Veeam Backup & Replication and Citrix Virtual Apps and Desktops in
  the Health Center, each from its own API, read only; the hardware of HPE iLO, Lenovo XClarity and Supermicro too.
- **Peripherals and inventory**: model, serial number, BIOS and the USB devices of each device; a required peripheral
  that is gone is shown to look at. Rules per group, an inventory to export, a status page in HTML.
- **Health Center**: maintenance per item, notices when a problem comes or goes, history and forecast, the services
  as their users reach them, leftovers, a baseline to come back to, iDRAC (power, supplies, temperatures), custom
  checks and commands, backup of the VMs to a share (a Linux VM is copied with its memory), the witness and the FSMO
  roles, administration without administrator rights (JEA), and `-HealthReport -Json` for Task Scheduler.
- **The manager starts at once**: its launcher draws the access window in a fraction of a second while the manager
  loads behind it; the menu and the titles come first, each page whole after. `OpenThinRDP-Manager.cmd` and `.vbs` go:
  start `OpenThinRDP-Manager.exe` (`-Install` for a shortcut on each PC).
- **The manager refuses changed files**: the files of a release are signed (`MANIFEST.txt`, the project key); a file
  changed, missing or added stops the start with their list.
- **Remote screen with consent**: `REMOTE_CONSENT=ask` asks the user of the device before the screen is shared.
- Note: Microsoft Defender with old signatures may hold the manager back; update its signatures.

## 0.2.22 (2026-10-23)

- **Diagnostics of a device in one file**: the events, the log of the last session and of the frozen ones, the
  journal, the kernel, the update logs, the network, the hardware and the settings without their secrets. From the
  manager (*Collect its diagnostics*, then *Open its diagnostics*, with a GitHub issue only if you want), from the
  diagnostics screen of the device (*Send to the administrator*), or by itself after a frozen session or a power off
  in a session. It lands in `diag\` of the management folder; nothing goes to the project unless you send it.

## 0.2.21 (2026-10-23)

- **Major updates go through the manager**: we mark in the release the ones that change how a session connects or
  runs. A device with a management folder installs one only once the manager released it to that device, after a
  second confirmation, also when it updates straight from GitHub. The first major update marked this way comes later:
  0.2.21 itself is not one.
- **The update question only without a management folder**: the live system from the USB stick, or an image of its
  own with `site.conf` only, asks every new version at the sign-in, with its changes. A normal update installs after
  30 seconds without an answer, a major one only with a yes; *Not now* lasts until the next start. Installed and
  managed devices update as the site says, without a question.
- **Pilot devices are a group**: *Release from GitHub* sends a new version to all devices or to the groups ticked.
- **The manager starts in under 2 seconds** instead of about 9: the other pages are built right after the window shows.
- **The manager updates itself** (on by default, *Updates > This manager*) when nothing is being edited, and starts
  again with the vault still open.

## 0.2.20 (2026-10-23)

- **A major update asks once more**: a release marked *Test first* changes how a session connects or runs. The
  manager says so above the notes, proposes the pilot devices first, and before it goes to all devices it asks once
  more, with *No* as the default answer.
- **A release to the groups you choose**: *Release from GitHub* can send the new version to the groups ticked in a
  list (one or more, with the pilot devices); every other device stays on the version it has. The manager now also
  reads the version of a group and of the devices inside groups.
- **The manager accepts a session collection with spaces**: `tsv://MS Terminal Services Plugin.1.<collection>` was
  refused with *RDS collection not valid*, although the devices take it since 0.2.2. The manager now uses the same
  rule as the devices, and a test keeps the two equal.

## 0.2.19 (2026-10-23)

- **The time zone of the device**: `TIMEZONE=Europe/Amsterdam` (any zone, in the settings of the device, centrally or
  in the manager). The published ISO runs on UTC, so outside the UTC zone the clock, the power schedule and the time
  zone of the session were off by hours until now. Empty keeps the one of the image.

## 0.2.18 (2026-10-23)

- **Test first. A session whose UDP transport stalls comes back by itself**: seen twice in a video call, the pointer
  moved but the picture, the camera and the microphone stayed stuck until the device was switched off, while the
  server sent nothing for hours. When FreeRDP keeps sending over UDP and nothing comes back for 60 seconds, the
  session is closed and reopened over TCP until the device restarts (`TRANSPORT=auto`); what FreeRDP was doing goes to
  `session-hang.log`. An idle session is never taken for one.
- **The log of the last session survives a power off**: the FreeRDP log (in memory) is kept at shutdown as
  `/var/log/openthinrdp/last-session.log`. A device switched off during a session says so in its events, with the
  threads of FreeRDP in `session-hang.log`. Both, and a stalled UDP transport, are in the anonymous counts.
- **A reinstalled device: its new SSH key is confirmed from any command**: *Restart*, *Update* and the other device
  commands now ask whether to accept the new host key, as the remote screen did, instead of showing the ssh warning.

## 0.2.17 (2026-10-23)

- **The anonymous counts say what went wrong**: frozen and dropped sessions (with the exit code of FreeRDP),
  connections that failed or timed out, failed updates, programs that crashed, graphics hangs, kernel errors and
  stops without a shutdown, counted since the last send, by version and by model. Only the kind, a code number and the
  name of a program leave the device, never the text of a message. [docs/privacy.md](docs/privacy.md) lists them.

## 0.2.16 (2026-10-23)

- **The network on the sign-in screen, and a Wi-Fi page**: a small sign at the top right shows Wi-Fi with its signal,
  cable or no network, and the address. With the PIN of the settings it opens a page that lists the Wi-Fi networks in
  range: pick one, type the password, and the page says whether it joined, with its address and whether the
  management folder answers. A wrong password changes nothing: it is tried apart first, and the Wi-Fi of before comes
  back by itself. Also from the settings (*Wi-Fi networks…*).
- **Anonymous counts for the project**, on by default: the model of the computer, its processor and memory, the
  versions and a few yes/no, at the first start and then once a week; the manager its version, Windows and how many
  devices, in ranges. Never names, addresses or users. Off with `ANON_STATS=off` (the last setting of a device, or
  centrally) and in *Settings > Manager*. Everything sent is listed in [docs/privacy.md](docs/privacy.md).
- **Room for a failure counted on the memory a VM needs to restart**: a VM with dynamic memory restarts on another
  node with its startup memory, not with what it grew to during the day. 123 GB of memory in use were 114 GB to
  restart, and a node with 121 GB free was reported as too small.

## 0.2.15 (2026-10-22)

- **Two more commands for a device in the manager**: *Force update* (looks for an update at once, also past the
  3-hour pause of GitHub; an open session stays open) and *Disconnect the session* (its desktop stays open, the device
  goes back to the sign-in and does not reconnect; the device needs 0.2.15).
- **A restart or power off that did not reach the device says so**: they run 2 seconds later on the device, so the
  command answers before the connection drops. A failed connection used to count as done (*restarting*, with
  nothing sent).

## 0.2.14 (2026-10-22)

- **How many updates, on Updates in the menu**: a number instead of a dot, one for the devices (a release on GitHub
  newer than the one published to them) and one for the manager; the tooltip says which.

## 0.2.13 (2026-10-22)

- **A connection can always be left**: *Cancel* on the connecting screen ends the attempt and goes back to the
  sign-in; with no desktop after 150 seconds the attempt ends by itself and says so; a FreeRDP stopped by the
  system for 10 seconds is ended too. FreeRDP runs without a console: missing a user it can no longer wait
  forever for an answer nobody can give (a till stuck on *connecting* until switched off).
- **Never a sign-in without a user**: an empty field is the default user as it is at that moment, and without one
  the name is asked. The sign-in screen is drawn again when the settings change (a default user or the kiosk mode
  that arrived a second after the screen).
- **A device keeps its last settings when its file is not in the folder** (moved by hand, a group its version did
  not know): before, its own settings went back to the defaults. *Remove all exceptions* in the manager now leaves an
  empty file, which is what says *no exceptions*.

## 0.2.12 (2026-10-22)

- **New versions in sight, with what they change**: an orange dot on Updates in the menu and on *Release from
  GitHub* when GitHub has a release newer than the one published to the devices (and on Updates for a newer
  manager); the Updates page says which version GitHub has. Before *Release from GitHub* and *Update the manager*
  a window shows the notes of every version in between, then asks. The check runs at the start and every 6 hours.
- **The Health Center reads in 25 seconds instead of 60**: the hosts, the domain controllers and the other servers are
  asked together, and SQL Server is read while they answer. The same checks with the same results (compared check
  by check on a real site).
- **Leftovers of earlier versions removed from the manager**: 44 texts no window used any more, a function never
  called, a settings tab built and never shown, values assigned and never read.
- **A fault that is over gives no warning any more**: critical events and errors of the RDVH agent warn only while
  they go on (the last one within the hour); a broker silent for more than an hour is the row of a broker that is
  gone, not a third broker. A file share witness down for five hours had kept four servers yellow for the next 24.

## 0.2.11 (2026-10-21)

- **Health Center settings by area**: general, Hyper-V and cluster, domain and DNS, remote desktops, SQL Server, file
  and other servers, devices and appliances, backup. Each area has its switch, the servers it reads (one line each,
  with a remove button and *+ Add*, instead of a small grid), its own settings, its thresholds as numbers with their
  names (no more `DiskPct=10; ...` to type) and its checks; the list on the left says which areas are on and how many
  of their checks. An area switched on without what it needs (a host, a domain controller, a broker...) is not saved:
  the window goes there and says what is missing. An area never configured opens switched off.
- **Save in the Health Center settings saved nothing**: the buttons were created twice, and the Save in front had no
  action.
- **A frozen session reconnects by itself**: a FreeRDP still connected but no longer reading (data waiting in its
  sockets, the queue never shrinking for 60 s) is killed and the session reopened, like after any drop. Seen during a
  call with microphone and camera: the screen stayed frozen for hours until the device was switched off. What it was
  doing (its sockets, its threads, the end of its log) is kept in `/var/log/openthinrdp/session-hang.log`.
- **10 000 lines a day less in the journal**: the kiosk no longer asks systemd every 5 s about the collected update
  unit ("Failed to open /run/systemd/transient/openthinrdp-update.service").
- **A device before 0.2.9 is not moved into a group**: it looks for its file only in `config\`, so in a group it
  lost the settings of its own (they went back to the defaults). The manager now refuses the move and says to update
  the device first.

## 0.2.10 (2026-10-21)

- **An address for every device that is on the network**: when its main adapter has no IPv4, a device reports the
  address and adapter of its default route instead of `IP=none`; and for a report without an address the manager
  looks the name of the device up in the DNS before saying it has none (remote screen, power and commands) (#80).
- **The age of a device right in every time zone**: devices write the time of their report in UTC too
  (`UPDATED_UTC`), and the manager uses it. The ISO is built with `Etc/UTC`: a manager two hours east of UTC saw
  every device two hours old, as *off or offline* (#80).
- **The actions of a device on a line of their own, with their names**: remote screen, power and commands, version,
  group, logo. They used to be bare icons in the top right corner and, on a small screen, covered the state of the
  device. Past two lines only the secondary ones keep just their icon.
- **A narrow window works**: the column of the pages keeps only its icons under 1200 points, the group links sit
  under the count instead of over it, the note of the site is never cut, the help under the settings has no empty
  title line.
- **Where a value comes from, said right**: a value set by the group of the device reads *group Sales*, no longer
  *common settings*; the others read *site* or *local*.

## 0.2.9 (2026-10-21)

- **Groups of devices, as folders of the management folder.** `config\groups\<group>\_group.conf` holds the settings
  of a group (between `common.conf` and each device); the files of its devices sit next to it, so the folder a file
  is in is the group of the device, and moving the file moves the device. Devices with different accounts, or the
  same one, in as many groups as you like. The manager shows the devices in collapsible groups, creates and deletes
  groups, and moves a device to another group (its file moves in the share).
- **The devices as a tree, as in the Health Center**: the site (your domain), its groups and the devices, each with
  the dot of its state. Selecting the site shows the settings of every device (moved here from the Settings page),
  a group its own (what is ticked is set there and wins from there down, the rest shows the value inherited from
  the site), a device its own. Drag a device onto a group, or right click; *New group* above the tree.
- **Health Center settings in tabs** (Hyper-V, domain and desktops, SQL and files, devices and backups, checks),
  in a window of fixed size with Save always in sight. The updates of the manager are on the Updates page.
- **Fewer false problems in the Health Center**: a former broker still named as fallback by some devices is no
  longer shown as a broker failing every sign-in, nor as missing in the permissions of the hosts; the time source
  of a server is not judged before the domain controllers are read.
- **A renamed device just gets its new name**: no empty file of its own is left behind, and it stays in its group.
- **A faster manager.** The vault opens in 0.2 s instead of 2.4 s after the access code (the PBKDF2 of Windows,
  the same keys); its C# is compiled once and kept, so it loads in half the time; and while the Health Center reads
  the servers it no longer stops the window when its page is not open.
- 0.2.8 (hardware test, package list) was not published on its own: it is part of this release, with the new ISO.

## 0.2.8 (2026-10-21)

- **Hardware test.** The live system tests the device at its first start, and any device does from Diagnostics
  (*Hardware test*): processor, memory, disk, graphics driver, missing firmware, kernel errors, network, DNS, clock,
  sound, USB, TPM, Secure Boot, FreeRDP with UDP, the broker and the management folder. *Send to the OpenThinRDP
  project* opens a ready-made hardware report on GitHub, sent with your own account; nothing in it identifies the
  device or the network (no name, address, MAC or serial number, checked by the tests).
- **The package list of every ISO** (`openthinrdp-<version>.packages.txt`), name and version of each package.
- **New ISO**: the licence (GPLv3), the folder from the domain and the hardware test from the first start (built as 0.2.9).

## 0.2.7 (2026-10-21)

- **Zero-touch on devices converted from another system.** Their account is only in the credentials file, without
  `MGMT_USER`: emptying the management folder (to take it from the domain) with `UPDATE_FROM=share` was refused.
  The device kept its previous settings, safely; now the credentials file is enough. Found by testing on a
  production device ([#97](https://github.com/OpenThinRdp/openthinrdp/issues/97)).
- **Production readiness, area by area**: [docs/maturity.md](docs/maturity.md), with the tests run on a production
  device (rollback in 30 s, an interrupted update that installs again by itself, a network cut, zero-touch,
  sign-in through each broker, power) and what is still missing.

## 0.2.6 (2026-10-20)

- **Licence: GNU GPL version 3 or later.** Anyone may use, study, change and share OpenThinRDP, and every copy or
  modified version that is distributed must stay under the same licence, with its source. Releases up to 0.2.5
  stay under the Apache License 2.0. The name and the logo are not part of the licence: a distributed fork needs a
  name of its own ([NOTICE](NOTICE)). The device now carries the licence in `/opt/openthinrdp/LICENSE`. No other
  change from 0.2.5.

## 0.2.5 (2026-10-20)

- **Manager: power and commands for a device.** In the header of a device, *Power and commands*: power on with
  Wake-on-LAN (to the broadcast of the network it reported), restart, switch off, send its status now, run a command
  and see its output. Over SSH with the key of the vault; restart and switch off warn when someone is working on it.

## 0.2.4 (2026-10-20)

- **Manager: *Name it in the domain* works on a real domain.** Found in the first real use of 0.2.3: the account of
  the devices, when it is set on each device and not in `common.conf`, was not found (now the account the devices
  report is used), and in a new `folders.conf` the entry was glued to the comment line, so no device could read it
  (now one line per account; a glued line is split again). Tried on a production device: with its own account it
  reads the folder from NETLOGON and unmounts it again.

## 0.2.3 (2026-10-20)

- **Dutch interface** (`LANGUAGE=nl`), translated by @wvanommen
  ([#83](https://github.com/OpenThinRdp/openthinrdp/issues/83)); the start screen shows day and month in Dutch too.
  Every language file is now checked: only `KEY="text"` lines, no unknown key, the same `%s` as English.
- **First start: a device always gets its own name** ([#80](https://github.com/OpenThinRdp/openthinrdp/issues/80)).
  One invalid setting (a hand-written `openthinrdp.conf`, an image built with settings of its own) made the rename
  fail silently and the device stayed `thinclient`; now the name is set anyway and the event log says which setting
  to fix.
- **Zero-touch from the domain account** ([#82](https://github.com/OpenThinRdp/openthinrdp/issues/82)). A device with
  a domain account and no folder of its own finds the management folder in
  `\\<domain>\NETLOGON\OpenThinRDP\folders.conf`, written by the manager (Settings > Manager > *Name it in the
  domain*): a new device needs only domain, account and password, and follows the folder when it moves.
- **Manager: move the management folder** in one step (Settings > Manager > *Move the folder...*): everything is
  copied, every device follows at its next report, the manager goes on in the new folder.
- **Manager: correct the permissions of the devices' account.** *Check permissions*, when it finds a problem, offers
  (after asking) to give the account what it needs and no more: read on the folder, modify on `status\` only; write
  rights of its own elsewhere are removed, rights through groups only reported.
- **Manager: the configuration as text** ([#82](https://github.com/OpenThinRdp/openthinrdp/issues/82)).
  **Edit as text...** opens `common.conf` or a device's file as plain text, comments included; it is saved after the
  same checks as the page, in the form the page writes, with a backup. Passwords show as `********`.
- **Health Center: switch checks on and off** in Settings > Health Center; an unticked check is neither performed nor
  shown. The Server Manager list check is gone.
- **Health Center: fewer false warnings.** Names are looked up in the DNS itself: the computer running the manager no
  longer sees its own storage, cluster and APIPA addresses under its name. VMs of one role on one node are a warning
  only when the cluster has a free node for one of them (three brokers on two nodes always share one).

## 0.2.2 (2026-10-20)

- **Manager: the access code first.** A copy of the manager with a vault asks its access code before anything else, in a
  window of its own: no folder, no device, no window behind it. A wrong code can be typed again (after three, each try
  waits longer); Exit ends the manager; the right code keeps the vault open for the session. Without a vault, as before.
- **Manager: the SSH keys of the devices are on the Vault page**, under the SSH key of the manager; the menu has no
  SSH keys page any more. Same list, same buttons, same file (`config\authorized_keys`).
- **Manager: Health Center, the health of the whole Hyper-V and RDS infrastructure**
  ([#78](https://github.com/OpenThinRdp/openthinrdp/issues/78)). A page under Desktops; details in
  [docs/manager.md](docs/manager.md#health-center-the-whole-infrastructure).
- **Health Center: every check with its result.** Each item lists every check it ran, OK ones included, with one short
  line; new checks: RD Gateway and RD Web (service, certificate, policies, port 443, failed connections), network
  adapters and their drivers, UPS, the cluster volumes from each node, the witness on its device; new actions: move all
  VMs to the other node, restart or shut down a server with its guards, the LAPS password (read only), and on a
  personal desktop the session actions. Which check of the original runbook script is where:
  `docs/health-center-coverage.md`.
- **Health Center: every server entered by its role, nothing found by itself.** Settings > Health Center has one list
  per role (Hyper-V hosts with or without a cluster, DCs, DNS, brokers, RD Gateway, RD Web, SQL listener and replicas or
  single SQL servers, file servers, other servers, devices), each entry with a note; an empty part says *not
  configured* with a button to the settings. The settings of before move into the lists by themselves.
- **Health Center: the reading shows its steps** with a progress bar, and the first one fills the tree part by part.
  Without a backup log in the settings the backups are not judged: one note *source not configured*, never a false
  *no recent backup*.
- **Health Center: custom checks.** Your own diagnostic and repair scripts, on the servers you choose, shown in the tree
  like the others; kept in `config\health-checks` of the management folder, with a warning when people other than the
  administrators can write there.
- **Manager: the Desktops page is the Distribution view of the Health Center**: one table, searchable, user -> device ->
  desktop -> host -> VM -> session; who cannot sign in opens the headline of the Health Center.
- **Manager: Settings with tabs**: Devices (the common settings), Health Center (with the desktops and the thresholds),
  Manager (its updates, its language, a local copy of the management folder for when the file server is down), Custom
  checks.  - A tree of the infrastructure (cluster, hosts, VMs; domain, DCs, DNS; SQL AlwaysOn and its replicas; brokers;
    devices such as a NAS or the witness; backups), each item with its state; the selected one with its facts, its
    checks (what is wrong and what it means, in one sentence each) and its actions. On top *everything OK* or the
    problems. Read in the background every 3 minutes.
  - Checks of hosts (services, stuck services, memory, disks, clock against the PDC emulator, pending restart, errors),
    of the failover cluster (nodes, witness, failed roles and resources, CSVs, storage pool and disks, repair jobs, live
    migration networks, vTPM VMs it would save, guardian keys on every node, room for the VMs of a failed node), of the
    VMs (heartbeat, saved, paused, not watched by the cluster, old checkpoints, stop action, disks inside), of AD and
    DNS (DC services and start mode, SYSVOL, replication, FSMO owners, DNS servers, names with more than one address,
    slow reverse lookups, reverse zones), of an optional SQL AlwaysOn group (replicas, databases, services, logins and
    jobs alike on every replica, backups), of devices (ping, ports, a share) and of an optional backup log. The
    findings of the Desktops page on brokers and hosts show up there too, read once.
  - *Diagnosis only* or *Diagnosis and repair*, for the page and for each item: in repair mode only safe repairs run by
    themselves (start a service a role needs, unblock a stuck service with time limits, resynchronise a clock, the
    witness online, `OfflineAction` 2, Wake-on-LAN...), each in `config\changes.log`; the others always ask. Never a
    saved VM, never two DCs, SQL replicas or brokers at once, no SQL failover; a node is drained only with the others
    up, the witness online, no storage repair and room for its VMs.
  - Settings of the account (hosts, cluster yes/no, devices to watch, DNS servers, shared broker name, SQL listener,
    backup log); hosts, cluster nodes, VMs, DCs and brokers are found by themselves.
  - Tests in Windows PowerShell 5.1 in CI from recorded data (`tests/windows/health-tests.ps1`).
- **Manager: the Windows side of the desktops** ([#74](https://github.com/OpenThinRdp/openthinrdp/issues/74)).
  For Remote Desktop Services with Hyper-V; details in [docs/manager.md](docs/manager.md#users-and-desktops-sessions-and-experience).
  - A **Desktops** page: each user with the device, the personal desktop, its Hyper-V host, the state of the VM, the
    Windows session (active, idle, disconnected) and the last sign-in (which broker, ok or failed, second try). Who
    cannot sign in now is on top. Read in the background every 2 minutes.
  - **Brokers and hosts** at the top of the same page: sign-ins ok and failed per broker, a broker that fails every request
    (with its known signature, event 4648 of `tssdis.exe` without the `$`), stuck services, the self-repair task, the
    shared name answering on every address; on each host the brokers in the three local groups (through groups too),
    a stuck RDVH agent or vmms, the broker the agent is attached to, VMs with a vTPM the cluster would save. Each
    problem in one sentence, with a Fix button when a safe fix exists.
  - Actions, each confirmed with what happens and to whom, and logged in `config\changes.log`: restart the broker
    services (only while another broker is healthy, never two at once), purge its tickets, repair the host
    permissions, install the broker self-repair (`management/windows/rds`), unblock the RDVH agent; start, restart
    and shut down a VM (never saved); log off, disconnect, message, shadow; assign a personal desktop.
  - No rights on the servers: one sentence, and the rest of the manager as before.
  - The **Problems** page is now **History**: the past problems of the devices, from their event logs; what is wrong
    now is on Desktops.
  - Tests of the manager in Windows PowerShell 5.1 in CI, from recorded data (`tests/windows`).
- The settings dialog accepts spaces in the collection (`LOAD_BALANCE_INFO`), as in `tsv://MS Terminal Services Plugin.1.<collection>` for RDS session collections (#76).
- **Raspberry Pi 4 (arm64), experimental** ([#61](https://github.com/OpenThinRdp/openthinrdp/issues/61)).
  - `image/build-rpi.sh` makes an SD card image: Debian 13 arm64 with Debian's kernel and `raspi-firmware`, the same
    kiosk, and a first boot that grows the root to the card. There is no installer.
  - The FreeRDP with the UDP transport is built for arm64 too (`ARCH=arm64 image/freerdp/build-debs.sh`).
  - Update packages carry FreeRDP per architecture (`debs/amd64/`, `debs/arm64/`), and a device installs only its own.
  - Tested in QEMU (arm64 `virt`): it boots with no failed unit and opens the settings dialog, FreeRDP has UDP, and an
    update installs. It is not yet tested on a real Pi. What to check there: [docs/arm.md](docs/arm.md).
  - A Pi 4 decodes the graphics in software; the Pi 5 needs a newer kernel layout and is not supported yet.
- **The USB disk the system runs from is never passed to Windows** (a live stick with `USB_MODE=all` or listed in
  `USB_REDIRECT`), and its port is never switched off by `usb-hold.sh`.
- **Only USB disks mounted under `/media` are unmounted when the USB settings change**, so a system booted from a
  USB disk keeps its own partitions.
- **Image build:** `ADMIN_PASSWORD_HASH` of `build.conf` reaches the image intact. Its `$` parts were expanded, and
  `otradmin` got a broken hash.

## 0.2.1 (2026-10-18)

- **802.1X on the cable, and WPA2/WPA3-Enterprise Wi-Fi** ([#60](https://github.com/OpenThinRdp/openthinrdp/issues/60)).
  Networks that open a switch port only to devices that authenticate now take OpenThinRDP.
  - `DOT1X=peap|tls` for the cable, `WIFI_SECURITY=peap|tls` for Wi-Fi, with one set of EAP settings for both:
    PEAP with a domain or machine account, or EAP-TLS with a certificate from your CA (e.g. AD CS).
  - The RADIUS server's certificate is checked against your CA and its name before any password is sent.
  - The password and the certificate's key are secrets of the device, sealed in the TPM when there is one. The
    manager sends them over SSH (**802.1X...**), never through the management folder.
  - DHCP waits for the authentication. On a switch with no 802.1X at all the device goes on after 15 s and says so.
  - A password the server refuses is not tried again for an hour, so a domain account is not locked.
  - Tested against hostapd and FreeRADIUS (cable, and Wi-Fi on virtual radios). Setup notes for Windows NPS:
    [docs/configuration.md](docs/configuration.md#8021x-and-wi-fi-enterprise).
- **PCs with a legacy BIOS** ([#62](https://github.com/OpenThinRdp/openthinrdp/issues/62)). The live system already
  started on them, but the installation stopped at the boot loader. The Debian installer tried to remove the Secure
  Boot chain the image carries, a protected package, to put in the BIOS GRUB. Now on a BIOS the EFI packages are
  removed and GRUB for BIOS goes onto the disk. The boot menu is the same on BIOS as on UEFI: our entries and the 10 s
  timeout, instead of isolinux with Debian's. Old thin clients without UEFI (Dell Wyse 5060, HP t620 and the like)
  can now be installed. Tested in QEMU with SeaBIOS: live system, confirmed installation, first start from the disk.
- **No 90-second wait at every start of a device without a TPM.** The service that opens the secrets pulled
  `tpm2.target`, which on Debian waits up to 90 s for `/dev/tpmrm0`. It no longer does. It waits for the TPM itself, at
  most 10 s, only when the firmware declares one.
- **The first start of a new device no longer stays black.** At its first start a device renames itself (from its
  MAC address). With the boot now that fast, the screen could start under the old name, and after the rename no
  program could open it, the settings dialog included. The screen now starts after the rename (at most 10 s later).
  Measured in QEMU: start to settings dialog in about 20 s with a BIOS and 9 s with UEFI, from about 2 minutes.
- **An internal SATA disk is never unmounted when the USB settings change.** With `USB_MODE=all`, a change of the
  USB rules unmounted every mounted `sd*` partition that was not on USB, `/boot/efi` included, on PCs with a SATA disk.
  Now only USB disks are considered.
- **Docs: drivers and hardware.** The ISO has the complete Debian kernel and every firmware package, and the
  documentation now says so. [docs/hardware.md](docs/hardware.md) has the requirements, the tested devices, and used
  thin clients that meet the requirements.
- **Docs: FAQ and the alternatives.**
  - [docs/faq.md](docs/faq.md) answers what people ask first: hardware, drivers, UDP, Azure, PXE, 802.1X, maturity.
  - [docs/alternatives.md](docs/alternatives.md) compares OpenThinRDP with Linux Mint + Remmina, IGEL OS, Dell
    ThinOS, Stratodesk, ThinStation and openthinclient.
- **Docs: a page of its own for the manager** ([#56](https://github.com/OpenThinRdp/openthinrdp/issues/56)):
  [docs/manager.md](docs/manager.md), and screenshots of the 0.2.0 manager.
- **The manager names the devices a pilot-only release cannot hold back**
  ([#57](https://github.com/OpenThinRdp/openthinrdp/issues/57)). Devices before 0.2.0 do not know `UPDATE_TO` and take
  the newest version in the folder anyway.

## 0.2.0 (2026-10-17)

- **Pilot devices first, and going back to an earlier version** ([#50](https://github.com/OpenThinRdp/openthinrdp/issues/50)).
  New setting `UPDATE_TO`: `latest` (the default), or a version that a device installs also when it is older than its
  own, FreeRDP included, and keeps until the setting changes. The current version in `common.conf` and `latest` on a
  few devices make a pilot group. It works from GitHub (the release `v<version>`) and from the management folder,
  where every published version now has its signed index in `updates\versions\`. In the manager, **Release from
  GitHub** asks *all devices* or *pilot devices only*; a device can be made a pilot or set to a version of its own; the
  new **Updates** page shows what the fleet is on, the pilots and the versions in the folder, with **Release to all
  devices**, **Version for all devices...** and **Version from GitHub...**. A device goes back only to 0.2.0 or later.
- **The manager updates itself** ([#51](https://github.com/OpenThinRdp/openthinrdp/issues/51)). Every release carries
  `openthinrdp-manager-<version>.zip`, named and hashed in the signed `LATEST.txt`. At start the manager checks the
  latest release in the background and shows *Manager X available*; **Update the manager** checks signature and hash,
  keeps the replaced files in `previous\`, never touches `vault.otr`, the launcher `.exe` or its `.args`, restores
  everything when something fails, and restarts. `OpenThinRDP-Manager.cmd -UpdateManager` does it without a window.
- **Desktops in the cloud** ([#52](https://github.com/OpenThinRdp/openthinrdp/issues/52)): the README and
  [docs/configuration.md](docs/configuration.md#desktops-in-the-cloud) say what works with RDS or Windows virtual
  machines in Azure, AWS or any cloud (through the RD Gateway or a VPN, UDP through a VPN), and that Azure Virtual
  Desktop and Windows 365 are not supported yet.

## 0.1.15 (2026-10-17)

- **FreeRDP `dda5414`: sessions start 5 seconds sooner, the newest UDP transport**
  ([#47](https://github.com/OpenThinRdp/openthinrdp/issues/47)). FreeRDP 3.32.2 with the UDP pull request
  [#13608](https://github.com/FreeRDP/FreeRDP/pull/13608) at its 58 commits (acknowledgements as the specification
  asks, about 40% less CPU per UDP packet, no more connections that Windows 11 ended in their first second, fixes for
  Windows Server 2016) and nine fixes of FreeRDP master. With UDP
  (`/network:auto`) Windows started every session 5 s late, because the client did not count the header of the
  bandwidth measurement: from the broker's redirect to the desktop now takes 0.13–0.21 s instead of 5.1 s. With
  `RDP_GATEWAY_USE=detect` a server reached straight keeps UDP. The microphone no longer stops and restarts when
  Windows changes only its bit rate. RD Gateway and USB fixes. See [docs/udp.md](docs/udp.md#the-freerdp-in-the-image).

## 0.1.14 (2026-10-16)

- **VPN: WireGuard and OpenVPN** ([#44](https://github.com/OpenThinRdp/openthinrdp/issues/44)). A device outside
  the office reaches the broker, the management folder and the DNS of the office through its own tunnel
  (`VPN=wireguard|openvpn`); inside WireGuard the session keeps UDP. The WireGuard key is made on the device and only
  its public key is reported (the manager copies the `[Peer]` block for the server); the OpenVPN profile and its
  password go to the device from the manager over SSH, as secrets. A password the server refuses is not retried for
  an hour, so that the account is not locked.
- **RD Gateway: `RDP_GATEWAY`** ([#42](https://github.com/OpenThinRdp/openthinrdp/issues/42)). Devices outside the
  office connect through the Remote Desktop Gateway of the deployment, over HTTPS, with the credentials of the
  session; `RDP_GATEWAY_USE=detect` reaches a server on the local network straight. Through a gateway the session
  uses TCP. The diagnostics test the gateway, the manager has both settings.

- **The manager fits every screen** ([#38](https://github.com/OpenThinRdp/openthinrdp/issues/38)). The columns of
  the lists and grids share the width (the Exception column was behind a scroll bar even on large screens), rows of
  buttons wrap instead of running out of the window, the top bar and the device actions keep only their icons when
  the room is short, the window opens at 85% of the screen and can be made as small as 860×560.
- **SSH host keys by device name.** After DHCP gave the devices new addresses, a device answering at an address
  another one had was refused (remote screen, sending the site key). The manager now keeps the host keys by device
  name in its own `known_hosts`, and says so when a device really presents a new key.
- **The OpenThinRDP icon** on the windows of the manager (title bar, taskbar) and in its top bar, and
  `build-launcher.ps1`: an `OpenThinRDP-Manager.exe` with the icon that starts the manager without a console window,
  its arguments in a `.args` file next to it.
- **Updates install missing Debian packages without the recommended ones**, as the image is built: a package
  needed by a new version never brings more than its own dependencies.

## 0.1.13 (2026-10-15)

- **A vault in the manager for the SSH key and the signing key** ([#35](https://github.com/OpenThinRdp/openthinrdp/issues/35)).
  At the first start the manager asks for an access code and keeps, encrypted with it in `vault.otr` next to the
  manager, a new SSH key for the remote screen and the key that signs the update packages. Every administrator who
  starts the same manager opens it with the same code; without the code the settings can still be edited, but no
  screen opens and nothing is signed. The remote screen offers only the key of the vault, never the keys in the
  profile of the PC. Update packages are signed in the manager (**Vault > Sign an update**, or
  `OpenThinRDP-Manager.cmd -Sign <path>\LATEST.txt`), with the same Ed25519 signature `gpg` writes; `make-update.sh`
  without `-k` builds the package and leaves `LATEST.txt` to be signed there.
- **A fleet on its own key: `UPDATE_KEY=site`** ([#35](https://github.com/OpenThinRdp/openthinrdp/issues/35)).
  Devices updating from the management folder can accept only the key of the site, which the manager creates in its
  vault and sends to the devices over SSH (`site-key.sh`). **Release from GitHub** checks the project signature in
  the manager (no gpg needed any more) and signs the release again with the site key: a stolen project key installs
  nothing on such a fleet. A device without the site key still accepts the project key, so none is left without
  updates. Each device reports its site key (`SITE_KEY`, Summary > Update signatures).
- The manager read its texts with `Import-PowerShellDataFile`, which refuses more than 500 entries: the texts are
  now read entry by entry, as constants.

## 0.1.12 (2026-10-15)

- **H.264 was on although `RDP_GFX` turns it off** ([#33](https://github.com/OpenThinRdp/openthinrdp/issues/33)).
  With UDP the kiosk passes `/network:auto`, and FreeRDP applied it after `/gfx`, turning the H.264 codecs back on:
  the server encoded the whole desktop with AVC444 and dark text on saturated colours came out smeared (labels of
  point of sale buttons on magenta and yellow). The FreeRDP build of OpenThinRDP now applies `/network` before the
  other options ([FreeRDP#13748](https://github.com/FreeRDP/FreeRDP/pull/13748)): the default
  `progressive,AVC420:off,AVC444:off` gets progressive and ClearCodec again, text pixel exact, over UDP as before.
  The update installs FreeRDP `1529245ac` (3.32.2 + the UDP transport of #13608 + this fix). A
  `RDP_EXTRA=/network:lan` set to work around it can be removed once the devices have this version.

## 0.1.11 (2026-10-15)

- **A clearer manager** ([#23](https://github.com/OpenThinRdp/openthinrdp/issues/23)). Pages on the left (Devices,
  Common settings, SSH keys, Problems), the folder actions in a bar on top. The device list has five columns (a
  coloured state, who is signed in, version, last report) and a search box; the selected device has a header with
  its address and its actions (Remote screen, Logo and background) and four tabs: Settings, Summary, Events, Full
  report. Every setting shows the value in use, where it comes from (the device itself, the common settings, this
  device) and *on its way* when a saved value has not reached the device yet; the help of the selected setting is
  shown in full under the list. **Add the key of this PC** on the SSH keys page (created when missing), so another
  administrator is ready for the remote screen in one click. A screen that shows its kiosk web page is listed as
  *kiosk*. Fixed: the Problems headline stayed empty when there were no problems.
- **Settings, PIN and diagnostics in the look of the sign-in screen** ([#28](https://github.com/OpenThinRdp/openthinrdp/issues/28)).
  The settings of the device in sections (Remote desktop, Network, Wi-Fi, USB, Web page, Power on and off,
  Management) with a hint under every field; same values, same checks. When the new screen cannot open, the earlier
  dialog opens instead: the settings must always be reachable.
- **`USB_MODE=auto`** ([#26](https://github.com/OpenThinRdp/openthinrdp/issues/26)): device by device, a device that
  is only storage (a stick, a card reader) appears in Windows as a drive, a device with storage and something else
  (an instrument, a key with its own driver) goes whole. Smart card readers with storage: the reader through the
  smart card channel, the storage as a drive. Plugged in during a session, `auto` works as `disks` for now. A device
  that does not know `auto` yet reads it as `all`.
- **Kerberos only: `RDP_AUTH=kerberos`** ([#22](https://github.com/OpenThinRdp/openthinrdp/issues/22)): the sign-in
  fails instead of falling back to NTLM, for domains that turned NTLM off and to see a broken Kerberos setup at once.
- README: OpenThinRDP is not openthinclient ([#30](https://github.com/OpenThinRdp/openthinrdp/issues/30)).

## 0.1.10 (2026-10-15)

- **Remote screen from the manager** ([#19](https://github.com/OpenThinRdp/openthinrdp/issues/19)). *Device settings >
  Remote screen...* shows the screen of a device in your browser and lets you use it: to help a user, or to sign in
  once to a dashboard on a screen with no keyboard. Over SSH only (administrators' key, one-time password, x11vnc and
  the viewer on 127.0.0.1 as the account that owns the screen), nothing to install on the PC (Windows' `ssh.exe` and
  the browser). The device shows *Remote assistance active* while it lasts and records it in its events; it ends with
  the manager's window or after 2 hours. `REMOTE_SCREEN=off` turns it off. The update installs `x11vnc` (11 MB, needs
  the Debian mirror once); the viewer, noVNC 1.7.0, is included unmodified, with a standard-library WebSocket bridge
  instead of websockify (about 50 MB of dependencies).
- README: the manager gets a section of its own, with the remote screen.
- **The device's secrets in the TPM, when there is one** ([#17](https://github.com/OpenThinRdp/openthinrdp/issues/17)).
  The management folder password, the Wi-Fi key and the SSH host keys are kept encrypted with a key that never
  leaves the TPM 2.0 and decrypted at every start into memory, before the network and SSH; a disk or eMMC taken
  out of the device gives nothing. Devices set up before move their plain files into the TPM at the next start,
  keeping the same SSH host keys. Bound to the TPM only, so BIOS updates do not lose them. Without a TPM nothing
  changes, so older PCs keep working. The status file says which mode a device is in (`SECRETS=`). The update
  installs the TPM libraries systemd needs (needs the Debian mirror once). The folder password and the Wi-Fi key
  keep their usual paths (links to memory), so the network configuration does not change; each secret is read back
  and compared before its plain file goes. `TPM_SECRETS=off` keeps a device out of the TPM or brings it back out,
  and set centrally it counts from the first start after the update: a fleet can be moved one device at a time.

## 0.1.9 (2026-10-14)

- **Started from the ISO, the latest version first** ([#12](https://github.com/OpenThinRdp/openthinrdp/issues/12)).
  A device still on the version of its image (live system, or installed and never updated) checks for updates
  before the kiosk opens and, when there is a newer version, asks *Download and use 0.1.x* or *Use 0.1.y* (no
  answer in 30 s: the newer one, so unattended installs end up current). It used to update in the background a few
  seconds after the kiosk had opened, and restart it. The ISO is no longer rebuilt for every release: a release
  is the signed update package plus the ISO already published, a new ISO only when the base system changes.
- **A USB device that hangs no longer ends the session** ([#10](https://github.com/OpenThinRdp/openthinrdp/issues/10)).
  Windows started the devices passed whole together with the display of the session; a USB stick that hung at
  start held Plug and Play for 60 s and Windows closed the session ("display driver not ready", reported to
  FreeRDP as [#13719](https://github.com/FreeRDP/FreeRDP/issues/13719)), and at the second time the kiosk took it
  for a session taken over and switched the device off. The devices passed whole now arrive 15 s after the
  desktop: their hub port is off while the session starts (`usb-hold.sh`), then on again, so for Windows they are
  plugged in with the session running and a device that hangs fails on its own. If anything goes wrong the ports
  come back on by themselves after 2 minutes.

## 0.1.8 (2026-10-14)

- **A USB network adapter works as soon as it is plugged in** ([#8](https://github.com/OpenThinRdp/openthinrdp/issues/8)).
  It used to stay without an address until the settings were saved: the udev rule matched the adapter's name
  before udev renamed it (`eth0`/`usb0`, then `enx…`), so it never matched a USB adapter; at boot an adapter
  appearing while the settings were being applied was configured by nobody; and the address request started in
  the background was killed with the udev job. Plugged in with the device running or present at boot, it now gets
  its address within seconds, without touching the adapter in use. A Wi-Fi adapter whose driver loads late is
  picked up the same way.
- **Wi-Fi survives kernel updates** ([#7](https://github.com/OpenThinRdp/openthinrdp/issues/7)). The initramfs
  built for the device included the Wi-Fi driver without the part it loads later (Intel: `iwlwifi` without
  `iwlmvm`), so after the next kernel update a device on Wi-Fi came up with no Wi-Fi adapter at all and no network.
  Only wired and graphics drivers go in now; devices set up by older versions get the Wi-Fi drivers taken out at
  the next boot (the boot after that has the adapter back).
- The DROPPED event names why FreeRDP ended the session (its last connection error), not the channels that
  fail while the connection closes behind it (it named a smart card channel after the UDP tunnel broke down).

## 0.1.7 (2026-10-13)

- **Manager: Problems tab.** The event logs of all devices read together for a period and grouped: failed sign-in
  attempts by broker, dropped sessions by cause, refused sign-ins, sessions taken over, failed updates. The same
  problem on 3 or more devices is highlighted ([management.md](docs/management.md#problems-across-the-fleet)).
- **`USB_MODE=disks` keeps USB sticks on the thin client also when they are plugged in during a session.** The
  class filter did not include storage, so FreeRDP took a stick plugged in mid-session as a whole USB device and
  Windows got a raw disk without a drive letter instead of the shared drive. Devices listed in `USB_REDIRECT` still
  go whole.
- **Waiting for Windows instead of failing.** When the broker answers but the virtual machine refuses the desktop
  (it is restarting or installing a Windows update), the device no longer spends its attempts and ends on "desktop
  not available", nor reconnects every few seconds to sessions that Windows drops after ~22 s while it finishes the
  update. It shows *Waiting for Windows* with the minutes elapsed and a Cancel button, tries again every 20 s, and
  connects as soon as the desktop is ready (up to 20 minutes). One event when the wait starts, one every 5 minutes.
- **Dropped sessions keep their log.** The FreeRDP log of a dropped session stays as `/tmp/kiosk.log.prev` (the
  reconnection starts a new one at once) and the DROPPED event ends with its last error, so the cause can be read
  afterwards, also in the manager's Problems tab.
- Updates from GitHub are checked every 3 hours instead of 6.
- The central settings are not applied while an update is installing (a valid setting could be rejected with half
  the files updated).

## 0.1.6 (2026-10-13)

- **Session taken over from another device.** Windows 11 ends the session of the device left behind with code 1, the
  same as a VM shutdown (measured directly on the VM and through the broker), never with 5. The device now checks
  whether the VM still answers: if it does, it shows "Session opened elsewhere" with Resume here, instead of the
  shutdown page that switched it off.
- **Startup progress.** The progress screen showed each step one step late (it read one line per wake-up), so it
  stayed on "Connecting to the broker" while the broker was starting the VM. Every step now shows at once, and after
  5 s on the broker it says the virtual machine is being started.
- **Kerberos behind a broker alias.** With `RDP_AUTH=negotiate` the device connects to one of the brokers behind
  a round-robin name by that broker's own name: the Kerberos ticket was otherwise asked for whichever broker the
  Kerberos library looked up, and the other one refused it. NTLM-only (`RDP_AUTH=ntlm`) is no longer needed there,
  and the device keeps two ways to sign in instead of one.
- **Manager: Check permissions.** Lists what the devices' account can change in the management folder
  besides `status\`, through which group, and what every user can change there
  ([management.md](docs/management.md#account)).
- Devices report the account of the management folder (`MGMT_ACCOUNT`, never the password).
- `SUMMARY.csv` moves into `status\`, so the devices need write access there only.

## 0.1.5 (2026-10-12)

- **The installer asks before erasing the disk.** *Install* shows the internal disk it is going to use and
  the partitions it will write, and asks ("No" preselected); old LVM volumes or software RAID on that disk are
  never removed without a question either. *Unattended install*, a separate entry of the boot menu, keeps the
  old behaviour for rollouts on known hardware.
- **FreeRDP: pull request #13608 unchanged, no patches of ours.** The author took our two fixes into the pull
  request (ten SYN attempts, and the root cause of the false "stream is stuck" on lossy lines), which also
  removes a 1 s freeze at every wrap of the channel sequence under loss: with 70% of the packets lost the
  session now keeps 18-19 frames per second instead of 9-13.
- **Settings PIN salted and stretched** (PBKDF2-SHA256, 600,000 iterations) when set from the manager; a PIN
  of 0.1.4 and earlier keeps working.
- Docs: the devices' account needs write access to `status\` only ([management.md](docs/management.md#account));
  replacing or revoking the release key through the update channel ([SECURITY.md](SECURITY.md)).
- FreeRDP gets 20 s instead of 30 to bring a connection up: a broker that accepts the connection and then hangs
  costs this much on every attempt before the next broker is tried. Still above the 15 s a broker took to prepare
  a virtual machine.
- The system tests (93) and a shell syntax check run in Debian 13 on every push and pull request
  ([CI](https://github.com/OpenThinRdp/openthinrdp/actions/workflows/tests.yml)).

## 0.1.4 (2026-10-12)

- **The project moved to the OpenThinRDP organization**: https://github.com/OpenThinRdp/openthinrdp, website
  https://openthinrdp.github.io/. The old addresses redirect, and devices already installed keep updating.

- **Security: FreeRDP 3.32.2**, the security release of 2026-10-12, with the UDP transport (pull request #13608)
  on top. The USB fixes #13674, #13679 and #13618 are part of 3.32.2.
- **UDP holds on lossy lines.** We found and fixed a bug in the UDP transport: after the channel sequence wrapped,
  a wrong elapsed time (an unsigned difference going below zero) made the client believe the stream had been stuck
  for ages, and it ended the connection within seconds whenever packets were being lost. Now the session keeps
  **20 frames per second with 50% of the packets lost and 9 with 70%**, and still draws at 80%; TCP is down to
  0.6 at 20%. The tunnel is also set up with ten attempts instead of four. Both fixes are proposed to FreeRDP in
  pull request #13608. See [docs/udp.md](docs/udp.md).
- FreeRDP gets 30 s instead of 9 to bring a connection up and to wait for the TCP connection beside the UDP
  tunnel (`/timeout`): a broker preparing a virtual machine in 15 s no longer makes the first attempt fail, and on
  a very lossy line the TCP connection is not given up while the UDP tunnel still carries the session.
- **Fix: no microphone in meetings with a webcam.** A webcam was passed to Windows as a whole USB device, and
  Windows keeps the microphone of such a device in the console session: Teams and Zoom in the remote session found
  no microphone at all. Webcams and USB headsets now stay on the thin client: the camera goes through the RDP
  camera channel ([MS-RDPECAM]), the microphone and the speaker through the RDP audio channels. Devices plugged in
  during the session follow the same rule, and a webcam an earlier version had passed over USB is given back to
  the thin client by itself (its Linux drivers are attached again).
- **Updates installed during a session take effect when it is over**: as soon as the device is back to the
  sign-in screen, or a new connection starts, the screen reloads with the new version (before: at the next start).
- The mouse pointer on the kiosk screens (sign-in, progress, messages) hides while the mouse is still and comes
  back as soon as it moves; in the remote desktop it is Windows' own pointer as before.
- Fix: a device moved to another management folder by `MGMT_SHARE` in the common settings went back to the
  folder of its image at the next report, and kept bouncing between the two.

## 0.1.3 (2026-10-12)

In production: this version runs a fleet of thin clients converted in place, updated from their management folder.

- **New screens for the user** (GTK, full screen, on the background of the site): sign-in with the clock and date,
  information and settings small in the top right corner, power with **Restart** and **Shut down** bottom right,
  the web button bottom left; desktop start with a progress bar that follows the real steps (broker, redirection,
  desktop on screen); errors, no network, session open elsewhere, session taken over, end of session with a
  countdown. Settings, diagnostics and PIN stay simple dialogs (administrators only).
- **Software updates**: a notice with the progress in the top right corner while one installs; **Shut down
  during an update** shows it full screen and switches off when it is done (before, it interrupted the install).
- The boot screen always shows the picture and colors of the image (OpenThinRDP's, or yours when you build your
  own image); the picture of the management folder is the background of the sign-in screen, which is drawn
  again as soon as a new one arrives. In the manager the button is now **Logo and background...**.
- Devices still showing the provisional logo of 0.1.0 get the current one (only exact project pictures are
  replaced, never those of your own image).
- **FreeRDP**: the USB fix for a client hanging on disconnect is now [FreeRDP#13679](https://github.com/FreeRDP/FreeRDP/pull/13679)
  (by the FreeRDP maintainer, from our #13677); [#13674](https://github.com/FreeRDP/FreeRDP/pull/13674) was approved.
- Manager: a picture whose width already fit was not scaled to the height.
- Day and month of the sign-in screen follow `LANGUAGE`, not the system locale.

## 0.1.2 (2026-10-12)

- **Fix**: update packages always carry 755/644 modes. The 0.1.1 package was built with umask 002, and a device
  that installed it got a group-writable `/etc`, so sshd refused every key. Installing 0.1.2 repairs it.
  The 0.1.1 package was withdrawn; the 0.1.1 ISO was not affected.
- The README links always point to the latest release.

## 0.1.1 (2026-10-12)

- **Security**: no text consoles. Ctrl+Alt+F1..F12 and Ctrl+Alt+Backspace do nothing in the kiosk, no spare
  consoles with a login prompt, the `kiosk` account is locked. In 0.1.0 `kiosk` had no password: anybody at the
  keyboard could get a shell with Ctrl+Alt+F2. Devices updated from 0.1.0 are fixed too.
- Secrets (Wi-Fi key, management folder password) are never printed back, only their hash.
- Logo and boot image from the Windows manager, for every device or for one (`config\branding\`); the boot
  splash follows, also when only the colors change.
- Diagnostics button (ℹ) on the sign-in form, without a PIN: network, brokers, time, management folder, events.
- A new device names itself `thinclient-` + the last 6 digits of its MAC address.
- Management folder account in the settings dialog and in the central settings (`MGMT_USER`, `MGMT_PASSWORD`).
- `MULTIMON=auto|off`: one remote desktop over every monitor.
- Certificate authorities of the site are trusted by the system too.
- Settings labels with a colon (`hh:mm`, `VID:PID`) were cut short since 0.1.0.
- README: direct connection to a Windows PC, what comes next.

## 0.1.0 (2026-10-11, pre-release)

- First public version: kiosk with FreeRDP and the UDP transport, USB for VDI, management from a shared folder
  with a Windows manager, signed updates from GitHub or the folder, ISO with a live system and automatic
  installation.
