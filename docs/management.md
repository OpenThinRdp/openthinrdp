# Management folder

One SMB share (a folder on any Windows or Samba file server) is the whole management system. Every device
mounts it every 5 minutes, at boot and at every new event, writes its status and reads settings and updates.

```
\\fileserver\thinclients\
  status\<hostname>.txt        status: KEY=value lines + last errors and events
  status\<hostname>-events.log event log
  status\SUMMARY.csv           one line per device (rewritten by the devices)
  config\common.conf           settings for every device
  config\<hostname>.conf       settings for one device (wins over common.conf)
  config\groups\<group>\_group.conf      settings for a group of devices (between common.conf and each device)
  config\groups\<group>\<hostname>.conf  the file of a device of that group: the folder it is in IS its group;
                               moving it to another group folder (manager: Group..., or by hand) moves the device
  config\authorized_keys       SSH public keys of the administrators (optional)
  config\branding\logo.png, splash.png              logo and background picture for every device (optional)
  config\branding\<hostname>\logo.png, splash.png   for one device (wins over the common ones)
  config\backup\, changes.log  written by the Windows manager
  updates\LATEST.txt(.sig)     signed update index of the newest version, and the packages
  updates\versions\<version>.txt(.sig)   the index of every version that can be chosen (UPDATE_TO)
  updates\available\LATEST.txt(.sig, .mldsa)   the index of the newest release of the project, as GitHub has it
                               (written by the manager: the devices tell at their sign-in screen that it is out)
```

## Account

The devices log in with `/etc/openthinrdp/smb.cred` (root only). Two ways to get it there:

- **On the device**, also with the downloadable ISO: in the settings dialog, *Management folder user*
  (`user`, `DOMAIN\user` or `user@domain`; without a domain, `DOMAIN` is used) and *Management folder
  password*. The user is a normal setting (`MGMT_USER`); the password goes only into `smb.cred`, is never shown
  again, never in the status files, and an empty field keeps the saved one. Central settings can change both
  (`MGMT_USER=`, `MGMT_PASSWORD=` in `config\common.conf` or `config\<hostname>.conf`), e.g. to rotate it.
- **In your own image**: `image/site/smb.cred`:

  ```
  username=svc-thinclients
  password=...
  domain=EXAMPLE
  ```

Every device can read this password, so use an account that can do as little as possible: not a member of
Domain Users, no rights outside this folder, and inside it **write access to `status\` only**. A device only
writes its status and events there; settings, branding and updates it only reads. So a stolen device gives
its holder an account that can fill `status\` with nonsense, but cannot change the settings of the other
devices or put anything in `updates\`.

| folder | devices' account | administrators |
|---|---|---|
| the management folder itself | Read (to list and open the subfolders) | Full control |
| `status\` | Modify | Full control |
| `config\` (with `branding\`) | Read | Full control |
| `updates\` | Read | Full control |

With PowerShell on the file server (example account `EXAMPLE\svc-thinclients`, folder `D:\thinclients`):

```powershell
icacls D:\thinclients /grant "EXAMPLE\svc-thinclients:(OI)(CI)RX"
icacls D:\thinclients\status /grant "EXAMPLE\svc-thinclients:(OI)(CI)M"
```

The icacls lines only add rights: whatever the folder inherits stays, and a group such as Users or Domain
Users with write access inherited from above still lets the devices, or every user, change the settings.
**Check permissions** in the Windows manager reads the permissions of the folder for the account the devices
report (`MGMT_ACCOUNT` in their status, from 0.1.6; older devices: it asks for the account) and lists:

- whether the devices can write in `status\`;
- every place outside `status\` they can change (the folder itself, `config\` and its files, logos,
  `updates\`), and through which account or group;
- every place outside `status\` that Everyone, Authenticated Users, Users or Domain Users can change.

It follows the order of the rules as Windows does (the first rule that allows or denies a right decides it),
and the groups of the account in the domain, nested ones included. It reads the NTFS permissions only: the
permissions of the share can only take rights away. Check also from a device that the account cannot list
anything outside the folder.

## Central settings

Besides the settings, the folder holds what the managers share: `config\jobs.conf` (the scheduled jobs, read and run
by the devices: [manager.md](manager.md#scheduled-jobs)), `config\changes.log` (every change made from a manager),
and in `health\` the history of the infrastructure, the experience of the users (`experience\`, 40 days), the
required peripherals, the inventory and the group rules. The devices read none of `health\`; only the managers do.

`config\common.conf` and `config\<hostname>.conf` hold the same keys as [configuration.md](configuration.md).
Files saved on Windows are fine (BOM, CRLF, spaces around `=`, `#` and `;` comments). A device:

- merges common, then its own file, over its current settings;
- validates the result with the same rules as the settings dialog, and applies it only if something changed;
- refuses the whole result if anything is invalid (event "central configuration REJECTED", reported once),
  keeping the previous settings;
- keeps the last good copy when the folder is unreachable;
- does not apply them while a software update is installing (since 0.1.7): the next run does.

Central values win: a key in the central files is written into the device settings at every run (every 5
minutes and at boot), so a change made in the settings dialog of a device lasts only until then. Keys that the
central files do not set stay as set on the device.

Removing a key from the central files gives it back to the device defaults: the device drops it from its
settings and follows `site.conf` or the project defaults again, like a device installed today. If the result
would not be valid (e.g. removing `WEB_URL` while `WEB_BUTTON=app` stays), the key is kept, the event is logged
once and the release is retried at every run. The name of the device, the management
folder, its account and the passwords are never released: without them the device would be lost to its manager.

The [Windows manager](https://openthinrdp.com/manager.html) (`OpenThinRDP-Manager.exe`, from
[its own releases](https://github.com/OpenThinRdp/openthinrdp-manager/releases/latest)) shows the devices, their status and events,
and edits these files with the same validation, a backup of every file it overwrites and a change log.
Before saving `common.conf` it lists the devices that would reject it.

The window has on the left the pages of the modules installed ([manager.md](manager.md#modules-only-what-you-need)):
**Home**, **Devices** (the list, and the selected device with its parameters, state, updates, jobs and PIN and badge),
**Desktops and users**, **Health centre**, **This PC**, **USB stick** and **Settings** (*General*, *Folder and copies*,
*Security and keys*, *Modules*, *Log*); **Ctrl+K** searches them. For updates see
[Pilot devices and going back](#pilot-devices-and-going-back) and
[The manager updates itself](#the-manager-updates-itself). The actions on the folder are on their pages (refresh on
**Devices**, a release from GitHub on **Devices > Updates**, open the folder and check its permissions in
**Settings > Folder and copies**), and **Lock** is in the bar at the top. In a settings list each row shows
the value in use on the device, where it comes from (*the device itself*, *common settings*, *this device* for an
exception) and *on its way* when a saved value has not reached the device yet (it reads the folder every 5 minutes;
if it stays, the device has probably rejected the configuration: see its state). The help of the selected setting is
under the list; the search box finds a setting by name, key or help text.
It is available in English, German, Spanish, French, Italian, Dutch and Chinese: it follows the Windows display
language (English for any other), or the one chosen in **Settings > General**; `-Language <code>` (`en`, `it`, `de`...)
wins over both.

The window opens at 85% of the screen (at least 1440×880, maximized on a smaller screen) and works down to 860×560:
the columns of every list and grid share the width instead of hiding behind a scroll bar, the rows of buttons wrap,
and the buttons of the top bar and of the device header keep only their icon (their text in the tooltip) when the
room is short.

**Starting it.** `OpenThinRDP-Manager.exe` starts the manager with no console window, and draws the access window at
once while the manager loads behind it (what is typed goes to the manager through a pipe, never a file or the command
line). It is not signed with a certificate: Windows SmartScreen or an antivirus that holds back unknown programs may
ask the first time. Its arguments can live next to it, in `<name>.args` (one line, e.g.
`-Folder "\\fileserver\thinclients" -Language en`), so a shortcut needs none.

**Installing it on a PC.** `OpenThinRDP-Manager.exe -Install`, run once from the folder of a release:

```
\\fileserver\it\manager\OpenThinRDP-Manager.exe -Install -Name "Thin clients" -Folder \\fileserver\thinclients
```

It asks for administrator rights and puts the signed release into `C:\Program Files\OpenThinRDP Manager`, with
shortcuts on the desktop and in the Start menu of every user, an entry in the Apps of Windows (to remove it) and the
task that keeps it up to date. A `vault.otr` and site key next to the copy it runs from are copied there too (the originals stay
where they are), when the installed folder has none yet.

### Diagnostics of a device

One file with what is needed to understand a problem: the events, the log of the last session (kept also when the
device was switched off) and of the frozen ones, the status, the journal of this start and of the one before, the
kernel, the update logs, the network, the hardware, and the settings **without their secrets** (passwords, Wi-Fi
keys, PIN and private keys are removed; the credential, Wi-Fi and 802.1X files and the keys are never taken). User
and server names stay in it.

- **From the manager**: the power menu of a device, *Collect its diagnostics*. The device answers at its next report
  (within 5 minutes; at once when SSH is on and the vault open) and the file lands in `diag\` of the management
  folder. *Open its diagnostics* shows the newest one in Explorer and, if you want, opens a new issue on GitHub with
  the version filled in: you look at the file and attach it there yourself.
- **From the device**: the diagnostics screen (ℹ), *Send to the administrator*. Without a management folder the file
  stays on the device, in `/var/lib/openthinrdp/diag`.
- **By itself**: when the kiosk ends a frozen session, or the device is switched off with a session open, it
  collects them (at most once an hour) and sends them to `diag\` at the next report. The header of the device in the
  manager shows when there are some.

Nothing goes to the project unless you send it.

### The manager updates itself

Since 1.0.0 the manager has releases of its own on [its repository](https://github.com/OpenThinRdp/openthinrdp-manager/releases),
numbered apart from the devices (up to 0.2.27 it came with each release of the devices, with their number). Each one
carries `openthinrdp-manager-<version>.zip`: the manager (`OpenThinRDP-Manager.exe`, the manager itself sealed in
`OpenThinRDP-Manager.core`, the commands it runs on servers in `commands\` and `rds\`, its languages), `VERSION` and
`MANIFEST.txt`, the SHA-256 of each file signed with the project key, which the launcher checks before the manager
starts. Its name and SHA-256 are in the `LATEST.txt` of that release (`version=`, `manager=`, `manager_sha256=`),
signed with the project key.

- At every start the manager reads `VERSION` next to it, and in the background (the window does not wait) the
  `LATEST.txt` of the latest release of the manager, checked against the project key next to it
  (`openthinrdp-release.asc`). When it is a newer manager, the top bar shows *Manager X available*. The latest release
  of the devices (`UPDATE_GITHUB`) is read apart, for **Release from GitHub**.
- **By itself**: the window checks at the start and every 6 hours, and a newer manager goes in as soon as nothing is
  being edited and no dialog is open (otherwise it tries again every 10 minutes). There is no switch to turn this off.
  It starts again on the same folder with the vault still open: the access code passes to the new start in a file
  protected with DPAPI (this Windows user on this PC only), read once and deleted at once, worth 60 seconds. The copy
  installed in Program Files is updated by its own task too, with no window open.
- **Update the manager** (that notice, or **Settings > General > This manager**) downloads the zip, checks its hash against the
  signed `LATEST.txt`, checks that it holds the manager and `VERSION` of that version, copies the files
  it replaces into `previous\` next to the manager (the copy of the update before goes), puts the new ones in place
  and starts the manager again. `vault.otr`, the arguments of the launchers (`.args`, `.script`) and anything else that
  is not in the zip stay as they are. A file in use is renamed to `.old` and removed at the next start. If anything fails,
  the files of `previous\` go back.
- The copy that matters is the one the administrators start: on a file share, update it from a PC that can write
  there (the manager says so when it cannot). A newer launcher in the release takes the place of the older one at the
  next start of the manager.
- Without the window, from a console or a script: `OpenThinRDP-Manager.exe -UpdateManager` (exit code 0 =
  updated, 1 = error, 2 = nothing to do).
- A copy without `VERSION` is a development copy and never updates itself.

The manager keeps the SSH host keys of the devices by device **name** in its own file
(`%LOCALAPPDATA%\OpenThinRDP\known_hosts`, `HostKeyAlias`), not by address: DHCP may give a device the address
another device had. A device that presents another key under its name (reinstalled) is reported, and the remote
screen asks whether to forget the old key. The first key a device presents is learned as it is; what carries a
secret (a key, a password, a profile, a stick of the site) goes only to a key already kept, learned with your yes, and
listing the USB sticks of the devices learns none.

## Logo and background picture

`logo.png` is the logo of the dialogs and of the sign-in form; `splash.png` is the background picture, shown
behind the sign-in form on the `BG_TOP`/`BG_BOTTOM` gradient. In `config\branding\` they are for every device,
in `config\branding\<hostname>\` for that device only; a device without them uses the ones of its image.
The manager's **Logo and background...** button (common settings, or a device) takes any picture, scales it
down and saves it as PNG there; files copied by hand are fine too.

<p align="center"><img src="screenshots/manager-branding.png" alt="Manager: logo and background" width="60%"></p>

The boot screen never changes from here: it always shows the picture and colors of the image (OpenThinRDP's,
or your own when you build your image with `image/site/splash.png`). At power on the device shows the boot
screen, then the background of your site from the sign-in form on.

A device accepts PNG files only, up to 2 MB, a logo up to 400 x 240 pixels and a background up to 1024 x 640
(anything else is refused once with an event, and the previous picture stays), and shows them within 5
minutes. The status file says where each picture comes from: `BRANDING=logo=common splash=image` (`image`,
`common` or `device`).

## Problems across the fleet

Every device sends its event log to `status\<hostname>-events.log`. The **Problems** tab of the site and of each group,
on the **Devices** page of the Windows manager, reads them together for a period (today, 24 hours, 7 or 30 days) and
groups what went wrong:
sign-in attempts that failed (by the broker really contacted), desktops that did not start, sign-ins refused, sessions dropped (by
cause: network lost, FreeRDP stuck, error code), sessions taken over, UDP blocked, failed updates, rejected settings.
A dropped session's event ends with FreeRDP's last error, and the device keeps the FreeRDP log of the attempt
before as `/run/openthinrdp/kiosk/kiosk.log.prev`, in memory (at a shutdown its end goes to
`/var/log/openthinrdp/last-session.log`). Each line of the tab says how many times, on which devices and for which users, first
and last time; a line is orange when the same problem hit 3 or more devices, which points at a server or the network rather than at a device. The line at
the top sums up the problems that touched most devices; selecting a line shows its events. A device keeps the last
2000 lines of its log, which is weeks for a normal device.

## SSH keys

With `SSH=on`, the `otradmin` account accepts only the keys in `/etc/openthinrdp/authorized_keys`: from the image
(`image/site/authorized_keys`) or from `config\authorized_keys`. Removing `config\authorized_keys` after it
was used revokes those keys and brings back the image ones.

## Vault

Two keys give power over the whole fleet: the SSH key that opens the screen of any device, and the OpenPGP key
that signs the update packages every device installs. The manager keeps both in `vault.otr`, next to
`OpenThinRDP-Manager.exe`, encrypted with an **access code**:

- At the first start the manager asks for the code (at least 8 characters) and creates the vault, with a new SSH
  key inside (`openthinrdp-manager`) that it adds to the **SSH keys of the devices** (**Settings > Security and keys**): Save there,
  and the devices take it within 5 minutes. At every later start it asks the code **before anything else** (no folder,
  no device, no window behind it): **Exit** ends the manager, a wrong code can be typed again (from the third on, each try
  waits longer), and the right one keeps the vault open for the session.
- Every administrator who starts the same copy of the manager (e.g. from a file share only the administrators can
  write) opens the same vault with the same code: nothing to copy from PC to PC. **Change the code...** re-encrypts
  it, and the old code stops working at once.
- With accesses by account, lowering a level or removing an access renews the keys it had: an old copy of the vault
  opens nothing written after. The accounts with a password that hold those keys (the emergency code is one) have to
  give it again; the domain accounts follow by themselves.
- Whoever can write `vault.otr` can put another vault in its place: keep it where only the administrators can write.
- The code is not stored anywhere. Keep it where you keep the other passwords of your servers: if it is lost, the
  keys are lost with it (a new SSH key is easy; a lost signing key means a key change, see
  [SECURITY.md](../SECURITY.md)).
- Encryption: PBKDF2-HMAC-SHA256 with 600000 rounds (about 2 seconds to open, on purpose), AES-256-CBC and
  HMAC-SHA256 over the whole file. The secrets stay in memory while the window
  is open; the SSH key is written for `ssh.exe` only into a folder that just your account and SYSTEM can read
  (`%LOCALAPPDATA%\OpenThinRDP\vault-keys`), removed when the vault closes.

<img src="screenshots/manager-vault.png" alt="The vault of the manager: the SSH key of the manager, the key that signs the updates" width="100%">

| Block | Where | Actions |
|---|---|---|
| Vault | **Settings > Security and keys** | Open, Change the code (**Lock**, in the top bar, closes it) |
| SSH key of the manager | **Settings > Security and keys** | Add to the devices (to the SSH keys of the devices below, then Save), Create a new key, Import a private key (e.g. the one used so far: the file stays where it is, delete it yourself) |
| Key that signs the updates | **Settings > Security and keys** | Sign an update (see [Signed updates](#signed-updates)), Create the site key (see [A fleet on its own key](#a-fleet-on-its-own-key)), Save the public key (`update-key.asc`), Import the key: the file of `gpg --export-secret-keys --armor <key>` from a key without a passphrase; the manager offers to delete that file afterwards. |
| SSH keys of the devices | **Settings > Security and keys** | The public keys `otradmin` accepts (`config\authorized_keys`, one per line, # for notes): Save, Undo changes, Add the key of the manager, Add a key from a file |

The card of the signing key says whether it is the project key (releases for every installation) or one of yours
(`update-key.asc` of your image).

## Licence of the sign-in with a PIN or a badge

Signing in with a PIN, a badge or a QR card needs a licence of the site, and the devices must be able to confirm it: no
list, no licence. **Until 28 February 2027 included the sign-in is free for everybody** (as announced with the
manager 1.3.4): no licence is asked, nothing is removed; from 1 March 2027 the licence counts. To activate one, in the manager, **Settings > Security and keys > Licence** shows the **licence activation code** of the
site: send it to activate the licence. Nothing else is sent or imported.

The licence is a line in `active.txt`, the list of the licences in force, published at
`https://openthinrdp.com/licenses/active.txt` with two signatures (`.sig` OpenPGP, `.mldsa` post-quantum) made with a key
of the project that only signs licences. The list is public and holds no name, no site, no code and no date: a
fingerprint for each licence and module, which counts for that site alone and cannot be turned back, among made-up lines
that look the same. The same file for everybody.

- The manager gets it from the website every few hours (**Check now** on the Licence page asks at once) and keeps it in
  `license\` of the management folder; each device takes it at its next report.
- A device set up for the sign-in also gets it by itself from the website, every few hours (not with `UPDATE_FROM=off`);
  other devices ask nothing.
- The devices must know the key of the site (`update-key.asc`, see
  [A fleet on its own key](#a-fleet-on-its-own-key); on a device `site-key.sh show`), and only that one.

The sign-in is there while the line of the site is in the newest list seen and that list is at most 30 days old: a
device or a manager that cannot reach the website has 30 days. Otherwise the sign-in screen asks for the Windows password
and says that the licence is not active, without saying why; the people enrolled stay on the device. `signin-key.sh
status` says `license=yes` or `license=no`.

Without a synchronized clock (no NTP server in reach) the day that counts is the latest of the clock of the device, the
day its version was built and the last day seen before. A list older than one already seen does not count.

## Remote screen

**Remote screen...**, in the header of the selected device, shows its screen in your browser and lets you use it:
to see what a user sees, or to sign in once to a web page on a screen with no keyboard (the kiosk page keeps the
sign-in in its profile).

**What it needs**
- On the device: `SSH=on`, the key of the manager among the SSH keys, and `REMOTE_SCREEN=on` (the default). On
  **Settings > Security and keys**, **Add the key of the manager** adds it (from the [vault](#vault)); then Save, and the
  devices take it within 5 minutes.
- On your PC: the OpenSSH client of Windows 10/11 (`ssh.exe`, an optional feature that is usually there), the
  vault open with the access code, and a browser. Nothing else is installed. Only the key of the vault is offered
  to the device (`ssh -i ... -o IdentitiesOnly=yes`): keys in your profile (`%USERPROFILE%\.ssh`) are not used.

**How it works**
1. Over SSH, as `otradmin`, the manager asks the device to start the remote screen (`remote-screen.sh start`). The
   device starts x11vnc on its screen and the noVNC viewer with a small WebSocket bridge (`otr/remote_screen/bridge.py`), both on
   127.0.0.1 only and as the account that owns the screen, not root, with a one-time password.
2. The manager opens an SSH tunnel from a free port of your PC to the viewer and opens your browser on it with that
   password. The screen is reached only through the tunnel: nothing new listens on the network.
3. While it is on, the device shows *Remote assistance active: an administrator can see this screen* in the top
   right corner, and its event log records the start and the end.
4. Closing the small window in the manager ends it on the device (`remote-screen.sh stop`); it also ends by itself
   after 2 hours.

During a remote session the screen is the Windows desktop the user is working on: tell the user, as the notice does.
`REMOTE_SCREEN=off`, for all devices or one, turns it off. `REMOTE_CONSENT=ask` asks the user first: a question at
the top of the screen, over the session too, answered with the mouse or the touch screen; refused or unanswered within
a minute, nothing starts, the event log says which, and the manager tells you. The viewer is noVNC 1.7.0, included unmodified
(`/opt/openthinrdp/novnc`, MPL 2.0 and BSD licenses).

**When it does not start** the manager shows why: SSH off on the device, no address reported yet, the vault
closed or without an SSH key, the key not accepted (Add the key of the manager under SSH keys of the devices, then Save),
or a device that has not received the version
with the remote screen yet. A device reinstalled with the same address has a new SSH host key: remove the old one
with `ssh-keygen -R <address>`.

## Signed updates

Software updates (kiosk, FreeRDP with UDP, fixes) come from where `UPDATE_FROM` says:

| `UPDATE_FROM` | Source | Signature accepted |
|---|---|---|
| `github` (default) | the latest release of `UPDATE_GITHUB` (not pre-releases), asked every 3 hours | the project key only |
| `share` | `updates\` in the management folder: you decide when the devices get a version | the project key, or your own key |
| `off` | none | |

The project key is `/opt/openthinrdp/keys/openthinrdp-release.asc`, in the image and in every update
(fingerprint `8552 734B 5C1B 67D7 C576 F1AB 79B2 3AE6 1CD4 F6AF`, see [SECURITY.md](../SECURITY.md)). A
device installs a package only if `LATEST.txt` carries a valid signature, the hash of the package matches, and
the version is newer than the installed one (or than the image, when no update was installed yet), or is the one
`UPDATE_TO` asks for (see [Pilot devices and going back](#pilot-devices-and-going-back)).
Installation runs in the background and never interrupts a session: a running kiosk is replaced as soon as the
session is over.
Three failed attempts per version at most; **Force update** in the manager tries such a version again. The status
file shows the source (`UPDATE_FROM`) and the result.

**No Internet needed** (from 0.5.1). The package carries our `.deb` files (FreeRDP and the others) and the `.deb`
files of Debian a device of an earlier release may lack for them; they are installed from the package, without
reaching the network. A Debian mirror is asked only when that is not enough (a device changed by hand, for example).
What stays out then is reported as missing and tried again later. Not in the package: the firmware of hardware added
later and, on a Raspberry Pi, the kernel of Raspberry Pi; both come when the device reaches the Internet.

**A fleet you manage**: set `UPDATE_FROM=share` in `config\common.conf`. **Release from GitHub...** in the manager
copies the latest release into `updates\` (package first, then signature and index), and into
`updates\versions\<version>.txt` (+ `.sig`) too: every device checks the signature itself. The 3 newest packages
stay, and any package a device is kept on (`UPDATE_TO`, below); a package removed takes its `versions\` index with it.

**Major updates.** We mark in the release the ones that change how a session connects or runs: **Major update** in
the CHANGELOG, and `major=<version>` in the signed `LATEST.txt` of that release and of every later one. A device with
a management folder (central settings) never installs one by itself, also with `UPDATE_FROM=github`: only once
`UPDATE_MAJOR` is at that version, written by the manager after a second confirmation, in `common.conf` or in the
`_group.conf` of the groups it goes to. Until then its status says so.

**A device without a management folder** (the live system from the USB stick, or an image of its own with
`site.conf` only, without central settings) has nobody else to decide: it takes every update from GitHub and installs
it by itself, a major one too, in the background (during a session too: the next session has it). A device left on an
old version keeps the faults the newer ones fixed.

**A newer release, on a fleet you manage.** Nothing is installed by itself: the site decides. At every check of the
releases the manager puts the index of the newest release of the project in `updates\available\` (with its
signatures, checked by every device with the key of the project). A device below it shows a small band at its
sign-in screen: the version is out, ask your IT. The manager says the same on its Home, a white message, until the
devices have it or IT presses **Ignore this version** (`UPDATE_IGNORE` in `common.conf`: the band goes too). A release
with security fixes shows in red and cannot be ignored: a device older than the last release that had them
(`security_since=` in the signed `LATEST.txt`) is told so also when a later release is the newest one.

### Pilot devices and going back

`UPDATE_TO` says which version a device installs: `latest` (the default, the newest published) or a version such as
`0.2.0`, installed also when it is older than the installed one, and kept until the setting changes. In
`common.conf` it is the version of every device, in `<hostname>.conf` of one device. A device kept on a version
reads `updates\versions\<version>.txt` and its signature (with `UPDATE_FROM=github`, the release with tag
`v<version>`). Devices with a version that does not know `UPDATE_TO` ignore it and install the newest. For the
same reason a device goes back only to **0.2.0 or later**: an older version would bring back an updater that does
not know `UPDATE_TO` and goes straight up again. The device refuses it and says so in its status. Going back below
**0.5.0**, the PIN of the settings goes back into the settings files, where those versions read it; the next update
takes it out again.

- **Pilot devices are a group.** **Release from GitHub...** asks: *all devices*, or *only the groups ticked* (one
  or more, e.g. a group *Pilot*). Some groups keeps every other device on the version published now
  (`UPDATE_TO=<that version>` in `common.conf`, written before the new release is there; a folder published before
  `versions\` existed gets its index from the current `LATEST.txt` first), and the ticked groups take the new one
  (`UPDATE_TO=latest` in their `_group.conf`).
- **Release to all devices** (**Devices > Updates**) puts `common.conf` back to `UPDATE_TO=latest` when the pilots are
  fine. The page shows the newest version, the one all devices are on, the pilot devices, the devices on a version of
  their own and what the devices run now; the status bar too.
- **Going back.** **Version for all devices...** (**Devices > Updates**) or **Software version...** of a device (its row on the same page) chooses
  any version of `updates\versions\`, newest first. A version that is not there comes from GitHub with **Version from
  GitHub...** (the release with tag `v<version>`, with the same checks: project signature, hash, signed again with
  the site key when there is one); an older version goes into `updates\` and `updates\versions\` without changing
  `updates\LATEST.txt`.

Every change goes through the same files as any setting (`config\backup\`, `config\changes.log`), and the devices
apply it within 5 minutes, never during a session.

### Signed configuration

Whoever can write in the management folder can change every device: its settings, its group, the SSH keys. With
`CONFIG_SIGNED=required` in `common.conf` that is no longer enough: the manager signs every file it writes in
`config\` (and `authorized_keys`) with the key of the site in its vault, `<file>.sig` next to it, and the devices take
a file only with a valid signature of the site key they have (`update-key.asc`, the same key as the updates of
[a fleet on its own key](#a-fleet-on-its-own-key)).

- Turning it on signs every file there is; the manager first lists the devices that do not have the site key yet
  (give it to them first: *Settings > Security and keys > Send to the devices...*), since they would take nothing more.
- A file without its signature, or changed after it, is not taken: the device keeps its last good settings and says
  so in its events. A missing file does not release its settings either: deleting a file is no way around it.
- With the vault closed, or without the site key, the manager saves nothing in `config\`.
- Only a signed `common.conf` switches it off again.

### A fleet on its own key

With `UPDATE_KEY=any` a device on the folder accepts the project key too: whoever held the project key could get a
package installed, if they could also write into `updates\`. With `UPDATE_KEY=site` the devices accept only the key
of your site, which exists only in the [vault](#vault) of your manager: the releases still come from GitHub, but
nothing reaches the devices unless an administrator with the access code passes it on.

1. **Settings > Security and keys > Create the site key...**: an Ed25519 key made in the manager, kept only in the vault. **Save the public
   key...** writes its public half, `update-key.asc` (nothing secret: put it into your image too, if you build one).
2. **Settings > Security and keys > Send to the devices...**: the public half to every device that is on, over SSH with the key of the
   manager (`site-key.sh` checks it and logs it). It cannot come through the folder: whoever may write there would
   choose the key. Each device reports it (**Summary > Update signatures**); send it again for the devices that were
   off.
3. `UPDATE_FROM=share` and `UPDATE_KEY=site` in `common.conf` (a pilot device first, as an exception).
4. From then on **Release from GitHub...** checks the project signature, **signs the release again with the site
   key** and publishes it: the new signature replaces the project one. A release whose project signature cannot be
   checked in the manager is never signed again.

A device without the site key yet (off during step 2, or reinstalled from the ISO) still accepts the project key, so
it is never left without updates; it reports `site key: none` until it gets it. If the vault and its code are lost,
the devices on `UPDATE_KEY=site` install nothing more from the folder: create a new site key, send it over SSH (step
2: SSH is enough, the folder is not involved), and they accept the new one.

**Your own packages** (changes of yours, or your site files) need your own key, built into your image as
`/etc/openthinrdp/update-key.asc`. Create it once, on a machine you trust, without a passphrase (the vault
protects it), put it into the [vault](#vault) and remove it from gpg:

```
gpg --quick-gen-key "Thin client updates <it@example.com>" ed25519 sign never
gpg --armor --export it@example.com > image/site/update-key.asc
gpg --armor --export-secret-keys it@example.com > it-signing.asc     # Settings > Security and keys > Import the key..., then delete it
gpg --delete-secret-keys it@example.com
```

Build a version without signing it (Linux or WSL), then sign it in the manager:

```
management/publish/make-update.sh -v 2026.10.1
OpenThinRDP-Manager.exe -Sign <path>\out\update-2026.10.1\LATEST.txt
```

`-Sign` asks only the access code and writes `LATEST.txt.sig` next to `LATEST.txt` (also **Settings > Security and keys > Sign an
update...**). It checks the format of `LATEST.txt` and, when the package is next to it, its hash; the signature
is the one `gpg --armor --detach-sign` would write (Ed25519, SHA-512), checked by `sqv` on the devices. Then copy
the package, `LATEST.txt.sig` and `LATEST.txt`, in this order, into `updates\`.

With the key still in gpg on the build machine, `-k` signs there and `-o` publishes at once (Linux, WSL or Git
Bash with Gpg4win; the folder mounted or reachable as a path):

```
management/publish/make-update.sh -v 2026.10.1 -k it@example.com -o /mnt/thinclients
```

`-d <folder>` adds `.deb` files (installed only when newer); `-s image/site` ships your site files too. An update
whose FreeRDP cannot be installed on a device is not installed on it at all: the device stays on its version and says
why.

### Post-quantum signatures

Next to every OpenPGP (Ed25519) signature the devices check, a second, independent one with **ML-DSA-65** (FIPS 204):
forging an update or a file of the central configuration then needs both broken. The Ed25519 signature stays required
as before; the post-quantum one comes on top of it.

| What | OpenPGP signature | Post-quantum signature |
|---|---|---|
| a release, an update package | `LATEST.txt.sig`, `versions\<version>.txt.sig` | `LATEST.txt.mldsa`, `versions\<version>.txt.mldsa` (the package is covered by its hash in `LATEST.txt`) |
| the central configuration | `config\MANIFEST.conf.sig`, `<file>.sig` | `config\MANIFEST.conf.mldsa`, `<file>.mldsa` |

**Format.** `<file>.mldsa` is a text file of two lines: `OTR-MLDSA65 1`, then the ML-DSA-65 signature (pure ML-DSA,
empty context, 3309 bytes) of the exact bytes of `<file>`, in base64 on one line. The public keys are PEM files
(SubjectPublicKeyInfo, what `openssl pkey -pubout` writes):

| Key | On the device | Comes from |
|---|---|---|
| the project's | `/opt/openthinrdp/keys/openthinrdp-release-mldsa.pem` | the image and every update, next to `openthinrdp-release.asc` |
| your site's | `/etc/openthinrdp/update-key-mldsa.pem` | the manager, over SSH with the site key (`site-key.sh install-pq`), or your image (`update-key-mldsa.pem` in its site folder) |

**What a device checks** (`SIGN_PQ`, [configuration.md](configuration.md)):

- Without the post-quantum key of whoever signs, nothing changes: the OpenPGP signature alone, as before. Every
  device of before this version, and every device until it gets a post-quantum key, works so.
- With it, a `.mldsa` next to the file must be good, or the file is refused as with a bad `.sig`.
- `SIGN_PQ=auto` (default): a file without `.mldsa` is still taken until the first good post-quantum signature comes
  from that channel (GitHub, the updates of the management folder, the central configuration); from then on that
  channel needs it for good (`/var/lib/openthinrdp/pq-required.<channel>`), so taking the `.mldsa` files away is no
  way back to the OpenPGP signature alone. `SIGN_PQ=required`: always. There is no `off`.
- The status file reports `SITE_KEY_PQ`, `PROJECT_KEY_PQ` (SHA-256 of the key, or `none`) and `PQ_REQUIRED`.

**The manager** signs with ML-DSA-65 through Windows itself (CNG): Windows 11 24H2 or Windows Server 2025 with
current updates. **Settings > Security and keys > Create the site key...** makes the post-quantum half too, kept in the vault next to the
Ed25519 one; a vault with a site key of before gets it with **New post-quantum key...** on the same card. **Save the
public key...** writes `update-key-mldsa.pem` next to `update-key.asc`, **Send to the devices...** sends both. On a
Windows without ML-DSA the manager signs with Ed25519 alone and says so: the devices that already had good
post-quantum signatures from it then refuse what it signs, until it signs on a Windows that can.

**Your own packages**: `make-update.sh -q <key.pem>` writes `LATEST.txt.mldsa` with an ML-DSA-65 private key of
OpenSSL 3.5 or later (made by `management/publish/make-mldsa-key.sh`); `-Sign` in the manager does it with the key
of the vault.
