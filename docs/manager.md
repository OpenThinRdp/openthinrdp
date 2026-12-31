# The OpenThinRDP manager

The OpenThinRDP Manager is a free program for Windows, with nothing to install, in English, German, Spanish,
French, Italian, Dutch and Chinese. It is two
things in one window:

- **A health center for your Windows infrastructure**, also without any OpenThinRDP device: Hyper-V hosts and failover
  clusters, Remote Desktop Services, domain controllers and DNS, SQL Server AlwaysOn, the backups of the VMs and Dell
  iDRAC. It finds what is wrong, says it in one sentence and repairs it when you confirm. No agent, no server, no
  database; what it runs on your servers is shown before it runs. See [a health check for Hyper-V and Remote Desktop](https://openthinrdp.com/manager.html).
- **The one place where you run a fleet of OpenThinRDP devices**. It works on the shared folder the devices report
  to: what you see is the files in that folder, and everything you change is a file in that folder too, with a backup
  and a line in the change log.

Download: [its releases](https://github.com/OpenThinRdp/openthinrdp-manager/releases/latest). Free for any use: [its license](https://github.com/OpenThinRdp/openthinrdp-manager/blob/main/LICENSE.md).

<p align="center">
<img src="screenshots/manager-devices.png" alt="Devices page: every device with its state, user, version and last report; the selected device with its settings" width="100%">
</p>

- [What you need](#what-you-need)
- [Modules: only what you need](#modules-only-what-you-need)
- [Coming from 1.3.x](#coming-from-13x)
- [Licence](#licence)
- [News and security notices](#news-and-security-notices)
- [Home: everything at a glance](#home-everything-at-a-glance)
- [The installation stick of the site](#the-installation-stick-of-the-site)
- [Devices: the whole fleet at a glance](#devices-the-whole-fleet-at-a-glance)
- [Peripherals and inventory](#peripherals-and-inventory)
- [Settings for all devices or one](#settings-for-all-devices-or-one)
- [Updates: a few devices first, then all, and back when something breaks](#updates-a-few-devices-first-then-all-and-back-when-something-breaks)
- [Phones and tablets](#phones-and-tablets)
- [This PC](#this-pc)
- [Remote screen](#remote-screen)
- [Scheduled jobs](#scheduled-jobs)
- [History: problems across the fleet, and every change](#history-problems-across-the-fleet-and-every-change)
- [Users and desktops: sessions and experience](#users-and-desktops-sessions-and-experience)
- [Health Center: the whole infrastructure](#health-center-the-whole-infrastructure)
- [Security: post-quantum and the certificates of the desktops](#security-post-quantum-and-the-certificates-of-the-desktops)
- [Access by account and levels](#access-by-account-and-levels)
- [Vault, keys and the site key](#vault-keys-and-the-site-key)
- [Logo, background, SSH keys, permissions](#logo-background-ssh-keys-permissions)
- [The manager updates itself](#the-manager-updates-itself)
- [Power and commands of a device](#power-and-commands-of-a-device)
- [Signing, the domain name and moving the folder](#signing-the-domain-name-and-moving-the-folder)
- [Settings: language and local copy](#settings-language-and-local-copy)
- [Starting it, and the command line](#starting-it-and-the-command-line)

## What you need

- A **shared folder** (SMB) that the devices can read and write their status to: `\\fileserver\thinclients`. How
  to create it, its account and its permissions: [management.md](management.md#account).
- A **Windows 10 or 11 PC** of an administrator, with PowerShell 5.1 (it is part of Windows). For the remote screen,
  also the OpenSSH client of Windows (`ssh.exe`, usually there) and a browser.
- **The manager itself**: `openthinrdp-manager-<version>.zip` from the [latest release of the manager](https://github.com/OpenThinRdp/openthinrdp-manager/releases/latest),
  unpacked into a folder only the administrators can write (a share works, so that everybody starts the same copy).
  From then on it [updates itself](#the-manager-updates-itself).
- The devices set to that folder: `MGMT_SHARE` in their settings dialog, or in the image you build.

Start `OpenThinRDP-Manager.exe` (see [Starting it](#starting-it-and-the-command-line)). The access window is on the
screen at once; the manager loads behind it. The first time without a folder it offers the servers alone, without
devices: the Health Center, the desktops, the cluster and the backups work the same.

The manager holds only what it needs to start; everything else is a **module**, added for what you use it for
([Modules](#modules-only-what-you-need)). The menu on the left has the entries of the modules you have, top to bottom:

| Menu | Its tabs | What it is for |
|---|---|---|
| **Home** | | everything at a glance, and what to look at |
| **Devices** | *Parameters*, *State*, *Updates*, *Jobs*, *PIN and badge*, *Hardware* (one device) | the OpenThinRDP devices, their groups, phones and tablets |
| **Desktops and users** | *Sessions*, *Experience*, *Sign-in test*, *Desktop certificates* | who works where, and how it goes |
| **Health centre** | *Status*, *Check*, *Backup*, *Servers and checks* | the servers behind the desktops |
| **This PC** | | the PC you sit at, reachable from a device or a stick |
| **USB stick** | | the installation stick |
| **Settings** | *General*, *Folder and copies*, *Security and keys*, *Modules*, *Log* | the manager itself |

**Search** on top of the menu (**Ctrl+K**) finds a page, a tab or a setting by name and takes you there; it never runs
anything. The settings are next to what they are about: those of the devices in **Devices**, those of the servers in
**Health centre > Servers and checks**, those of the manager in **Settings**.

## Modules: only what you need

On a new installation the manager asks **What would you like to do?** and downloads only those modules, each checked
against the signature of the project before it is used:

| Choice | Modules |
|---|---|
| **Home** | *This PC*, *USB stick* |
| **Business** | *Devices*, *Desktops and users*, *Health centre*, with the updates of the devices; *PIN and badge* is offered apart |
| **Health centre only** | *Health centre* |
| **Custom** | the ones you tick: whatever they need comes with them |

**Settings > Modules** adds (**Add**) and removes (**Remove**) them at any time; your data stays where it is, and a
change is used from the next start (the manager offers to restart). Without the Internet, download the `.otrm` files
from the release page on another PC and **Import modules from file**. *PIN and badge* and *Phones and tablets* are
paid modules ([Licence](#licence)); everything else is free.

## Coming from 1.3.x

Update as usual: the first start downloads the modules (the Internet is needed once, or import them from file) and
everything you used is there again, without asking anything: devices, desktops and users, Health centre, USB stick,
the updates, the vault, the service, and PIN and badge if your site used it. The choice *Home / Business / Health
centre only* is asked on new installations only.

- **This PC** and **Phones and tablets** are new: add them from **Settings > Modules** with **Add**.
- The pages *Scheduled* and *Updates* are now the tabs **Jobs** and **Updates** of **Devices**; *Users* is **Desktops
  and users**; *Infrastructure* is **Health centre**, its settings the tab **Servers and checks**; *Log* is in
  **Settings > Log**; *Tools* (the stick) is **USB stick**; *Access* is the tab **PIN and badge** of **Devices**.
- If you use the JEA endpoint, register it again on the servers ([below](#without-administrator-rights-on-the-servers-jea)).

## Licence

Two modules need a licence; nothing else of the manager does.

- **PIN and badge** (sign-in with a PIN, a badge or a QR card): **free for everybody until 28 February 2027
  included**, as announced with 1.3.4. From 1 March 2027 it needs a licence.
- **Phones and tablets**: needs a licence.

**Settings > Security and keys > Licence**, button **Open the Licence page**: it shows whether a licence is active, the
active modules and the **Licence activation code** (**Copy**). Send that code to activate the licence; nothing else is
sent or imported. The code of a site comes from its signing key, kept in the vault: open the vault, and make the key
first if there is none. Without a site it belongs to your Windows account on this PC, and changes if Windows is
installed again. The manager checks the public list of the licences in force (**Check now** asks at once); without the
network a licence keeps counting for 30 days. How it works: [management.md](management.md#licence-of-the-sign-in-with-a-pin-or-a-badge).

## News and security notices

On top of the window the manager may show a **notice of security** of the project, and under it a **news** of the
project: a new version, an offer for a module. Both are small signed text files of the project; nothing is sent from
your PC to read them, and a file that is not signed by the project is not shown. A news is a banner, never a window:
**Learn more** opens its page, **Close** removes it for good. The devices show none of the news.

## Home: everything at a glance

**Home** is the first page: the whole fleet in cards, and one list of what to look at.

<p align="center">
<img src="screenshots/manager-home.png" alt="Home: the health of the infrastructure, the cluster, the desktops, the hardware; the devices; what to look at, the worst first; the sign-ins of today in their phases" width="100%">
</p>

- On top, when the Health Center reads the infrastructure: its health, the cluster and each host, the desktops, the
  hardware of the iDRACs.
- The devices: how many are on, to look at or off, the versions they run, the problems of 7 days, how many report.
- **To look at**, the worst first: the problems of the servers, the devices in error, a required peripheral that is
  gone, slow sign-ins and sessions with a high latency today. A click opens the item, the device or the experience.
- **Sign-ins** of today: the median time and its three phases (the broker, the VM made ready, Windows until the
  desktop), the latency of the sessions, dropped and frozen sessions, the slowest one.
- **Jobs** for today: what runs, on how many devices, how far it got.
- The free memory of the hosts over 30 days with its forecast, the services over 30 days, the last 24 hours.

The count on **Home** in the menu is how many things there are to look at, red when one is an error.

The infrastructure takes about half a minute to read. Meanwhile **Home** shows the last reading of this PC at once,
with its time on top (*Data from 13:36, the last this PC read: being updated...*), and changes by itself when the new
one comes. The last readings are kept in your profile on this PC (`%LOCALAPPDATA%\OpenThinRDP`), never on the share,
and not shown when older than 3 days.

## The installation stick of the site

The page **USB stick** (at the bottom of the menu) writes the stick for new devices: the
official signed image of the newest release that has one, checked, with the settings of your site after it (the
management folder and its account, the site, SSH keys, certificates). A device started from it reaches the
management folder by itself: nothing to type. Everything on the stick is erased; at least 2 GB, and Windows asks for
an administrator.

## Devices: the whole fleet at a glance

The **Devices** page lists every device that reports to the folder, with a coloured dot for its state, the user
signed in, the version it runs and its last report; the search box finds a device by name, address or user. Devices
report every 5 minutes and at boot, and the list refreshes itself every minute. A device that stopped reporting,
rejected the central settings or has a failed service stands out in its colour.

Select a device and its header shows its address, version, last report and user, with its actions: **Remote
screen**, **Terminal**, **Power and commands**, **Move to group...**. Its tabs (the whole site and each group have the
same ones):

| Tab | What it shows |
|---|---|
| Parameters | every setting: the value in use on the device, where it comes from, and the value you set for it; **Saved versions** goes back to an earlier configuration |
| State | a readable report (session, transport in use, network and Wi-Fi, software and FreeRDP, security updates, management, secrets, uptime), the problems, the event log, what the managers did on it and the status file as the device wrote it |
| Updates | the version it runs, pilots and going back ([Updates](#updates-a-few-devices-first-then-all-and-back-when-something-breaks)) |
| Jobs | what is scheduled on it ([Scheduled jobs](#scheduled-jobs)) and the scripts |
| PIN and badge | how people sign in at it ([PIN and badge](#pin-and-badge-instead-of-the-windows-password)) |
| Hardware | (one device) model, serial number, BIOS, addresses, the fields you write (place, inventory number, installation date, notes) and the peripherals connected, by kind |

**Export...** over the list writes every device with its state, addresses, hardware, peripherals and inventory to a
CSV file Excel opens as a table (UTF-8, the list separator of your PC). **Rules...** (right-click on the site) places the
new devices by themselves: a device that is in no group goes to the group of the first rule it matches, by its
network (`192.168.5.0/24`), its name (`SHOP*`) or its model (`*OptiPlex 3000*`). A device you moved by hand stays
where it is. The rules are applied by the manager of an administrator, and each move goes to the change log.

## Peripherals and inventory

Each device reports its USB peripherals by kind, and its model, serial number and BIOS (0.2.23 and later). On the
**Hardware** tab of a device, select one and choose **Required here** or **Required on the group**: from then on, a
device that does not have it connected is on Home and in the notices ("TM-T88V not connected"). The required
peripherals are kept in `health\peripherals.json` of the folder, the fields of the inventory in
`health\inventory.json`: every manager sees the same.


<p align="center">
<img src="screenshots/manager-pilot.png" alt="A pilot device: the list marks it (pilot), its summary says it installs the newest version" width="100%">
</p>

## Settings for all devices or one

The **Parameters** tab of the whole site on **Devices** holds the settings for every device (`config\common.conf`); in a
device's own **Parameters** tab, tick *Exception*
to give that device a value of its own (`config\<hostname>.conf`), which wins over the common one. **Edit as text...**
opens the same file as plain text, comments included: it is saved only after the same checks as the page, in the form
the page would write (a Wi-Fi passphrase becomes its key, a PIN its hash), with the previous file in `config\backup\`.
Passwords show as `********`: leave them to keep them. Every row shows:

- the value **in use on the device** (from its last report);
- **where it comes from**: the device itself, the common settings, or an exception for this device;
- in orange, ***on its way***: a value you saved that the device has not applied yet. It reads the folder every 5
  minutes; when it stays orange, the device has refused the settings (its state says so).

The help of the selected setting is in full under the list. Before saving, the manager checks every value with the
same rules as the devices (a device refuses a whole configuration with one wrong value), and before saving the
common settings it lists the devices that would refuse them. Every save keeps a copy of the file in
`config\backup\` and adds a line to `config\changes.log`.

<p align="center">
<img src="screenshots/manager-common.png" alt="Parameters of the whole site: every setting, whether it is managed here, its default and its value" width="100%">
</p>

All the settings: [configuration.md](configuration.md).

### Versions: compare and go back

**Saved versions**, on the **Parameters** tab of the site on **Devices** (of each group and device too), lists every state of the central configuration: a new version at every change
(the settings, groups, languages, pictures, CAs, the update a device follows), and one copy of the day before kept
whatever happens. Select one to see what differs from now, file by file and line by line; **Restore...** puts the whole
`config\` of then back, and, if you tick it, the version of OpenThinRDP the devices followed then: almost a snapshot
of the fleet. The history is encrypted and kept outside the management folder (a second copy where you choose, if
you want one), so a folder deleted by mistake can be made again from it, or from a device that still has the last
configuration.

## Security: post-quantum and the certificates of the desktops

**Settings > Security and keys** holds the SSH to the devices and **Desktops and users > Desktop certificates** the
rest of what protects the way to the desktops:

- **SSH to the devices**: the line says whether the manager reaches the devices with a post-quantum key exchange.
  When the OpenSSH of Windows is too old for it, **Install post-quantum OpenSSH...** installs Microsoft's OpenSSH 10
  (the signature of the package is checked first).
- **Post-quantum TLS on the desktops**: **Read the desktops** shows which Windows have ML-KEM and whether it is on;
  **On one VM (test)...** turns it on for one; **Enable via GPO** turns it on for all of them, at once on the running
  ones and through the policy after every restart; **Undo (GPO)** takes it back. Older clients keep connecting.
- **Bind the RDP certificates**: Windows desktops get a certificate from your CA but keep using their self-signed one
  for RDP until it is bound. The manager binds it on every desktop and can install a small task that binds again
  after every renewal. Without an enterprise CA, **Create the manager's own CA for RDP** makes one, and the Health Center
  renews the certificate of a desktop from it.
- **WireGuard post-quantum key...** (on a device with `VPN=wireguard`): a pre-shared key for that device, with the
  lines to add to the server.

What is post-quantum and how it was measured: [post-quantum.md](post-quantum.md).

## Updates: a few devices first, then all, and back when something breaks

The **Updates** tab of **Devices** shows the newest version in the folder, the version all devices are on, the pilot devices,
the devices kept on a version of their own, the versions you can choose, and what the devices run now.

<p align="center">
<img src="screenshots/manager-updates.png" alt="Updates tab of Devices: the versions and who has them, how the newest one is going, the version of each group, the hours of the updates" width="100%">
</p>

Everything here is one setting, `UPDATE_TO`, written for you in the right file:

| `UPDATE_TO` | where | means |
|---|---|---|
| `latest` | `common.conf` | every device takes each new version as soon as it is in the folder (the default) |
| a version, e.g. `0.2.0` | `common.conf` | every device stays on that version, or **goes back** to it |
| `latest` | `groups\<group>\_group.conf` | a **pilot group**: its devices take the newest version even while the others stay |
| a version | `<hostname>.conf` | that device stays on, or goes back to, its own version |

A device installs a version also when it is **older** than its own, FreeRDP included, and installs nothing newer
until the setting changes. As always, an update never interrupts a session: it is installed in the background and
applied when the session is over.

**Hours of the updates** (`UPDATE_HOURS`, e.g. `02-05`, also across midnight: `22-06`): the devices download a new
version when it comes, and install it only in those hours. A scheduled job *Install updates* installs at once.

## Scheduled jobs

The **Jobs** tab of **Devices** lists what the devices do at a time: **restart**, **switch off**, show a **message**, **install
updates**, **run a script** ([scripts](scripts.md)); once, every day or on some days of the week; for all devices, groups or single devices. The devices run
them by themselves, with the manager closed too (`config\jobs.conf`, signed with the site key as the settings are;
read within 5 minutes). For each job the page shows the next time and, for the last one, what each device did:
done, waiting for the session to end, not done because the session stayed open for 3 hours, cancelled by its
user, off at the time, failed, or no answer.

<p align="center">
<img src="screenshots/manager-jobs.png" alt="Jobs: a night restart, a closing message for the shop, the updates on Sunday; each with its next time and what the devices did the last time" width="100%">
</p>

A restart or a power off waits while a remote session is open (at most 3 hours), unless the job says *also with a
session open*: then the user sees a 60 s warning and can cancel it. A device that was off at the time does not do it
later. **Schedule...** in the power menu of a device opens a new job for it.

### Try a new version on a few devices

1. **Make a group of pilot devices.** On the **Devices** page, **New group** (e.g. *Pilot*), and move into it
   devices that look like the rest of the fleet (the same model, the same kind of user), with users who will tell
   you when something is odd.
2. **Bring the new version in for that group only.** **Release from GitHub...** (the **Updates** tab)
   downloads the latest release, checks its project signature and hash, and asks: *all devices* or ***only the
   groups ticked*** (one or more). With some groups, all the other devices are first kept on the version they have
   (`UPDATE_TO=<that version>` in `common.conf`), the ticked groups get `UPDATE_TO=latest` in their `_group.conf`,
   and only then the new version goes into the folder. A device follows its own file first, then its group, then
   `common.conf`; a group left on the newest by an earlier release follows `common.conf` again.
3. **Watch the pilots** for a few days: their **Summary** and **Events**, and the **State** tab of the group.

**Major updates.** We mark in the release the ones that change how a session connects or runs (**Major update** in
the [CHANGELOG](../CHANGELOG.md), `major=` in the signed `LATEST.txt`). A device with a management folder never
installs one by itself, also when it updates straight from GitHub: only once the manager released it to that
device. **Release from GitHub...** says so above the notes and asks a second time, *No* by default, before it goes
to all devices or to the groups ticked; then it writes `UPDATE_MAJOR` in `common.conf` or in their `_group.conf`.
**Release to all devices** and **Version for all devices...** ask the same before the rest of the fleet gets it.
A device without a management folder installs every update by itself instead ([management.md](management.md#signed-updates)).

**A newer release.** When the project publishes a version newer than some of your devices, Home says so in a white
message, with how many devices are on an older one, and the devices show a small band at their sign-in screen (ask
your IT). It stays until they have it or you press **Ignore this version**; a release with security fixes shows in
red and cannot be ignored. Nothing is installed by itself.

### Release it to the whole fleet

When the pilot group is fine: **Devices > Updates > Release to all devices**. `common.conf` goes back to `UPDATE_TO=latest`
and every device takes the new version within 5 minutes, each one when its session is over.

### Something broke: go back

- **The whole fleet:** **Devices > Updates > Version for all devices...**, choose the version that worked (newest first, from
  `updates\versions\`). Every device goes back to it, FreeRDP included, and stays there.
- **One device:** **Software version...** on its row of **Devices > Updates** > *its own version*.
- **A version that is no longer in the folder:** **Version from GitHub...** fetches it (the release `v<version>`,
  with the same checks) into the folder, without changing what the others get.

When the fix is out, **Release from GitHub...** again, pilots first, and **Release to all devices**.

**Good to know**

- Devices go back only to **0.2.0 or later**: older versions do not know `UPDATE_TO`.
- Devices that still run a version **before 0.2.0** ignore `UPDATE_TO` and take the newest version in the folder.
  The manager names them before a pilot-only release: the first time, release 0.2.0 to all devices, or update those
  devices first.
- With `UPDATE_FROM=github` (no management folder for updates) the same setting works: the devices fetch the release
  `v<version>` from GitHub.
- Every published version keeps its signed index in `updates\versions\`; the newest 3 packages stay in the folder,
  plus every version a device is kept on. Details: [management.md](management.md#pilot-devices-and-going-back).

## PIN and badge instead of the Windows password

The module **PIN and badge** (the tab *PIN and badge* of **Devices**; free until 28 February 2027, then it needs a
[licence](#licence)) lets people sign in at the devices with a **PIN**, a **badge**, a **QR card** or **badge and PIN**, instead
of typing the Windows password. A device signs in so when its setting **Sign in with** (Access section of the settings
of the device, a group or the site) says `pin`, `badge` or `badge-pin`, and it has a TPM 2.0 (without one it stays on
the password, and the page says so).

**The operating mode comes first** (the card at the top of the page): whose Windows account the PIN or the badge
opens (`SIGNIN_DESKTOP`). **Where and how they sign in...** chooses the way (`SIGNIN`: the Windows password, PIN, badge,
badge and PIN) and where: the whole site, some groups or some devices, ticked in a list as an update is installed;
After a PIN or a badge it asks whether the Windows password stays as a way out (`SIGNIN_PASSWORD`, off by
default: a link on the sign-in screen, for one sign-in, said in the access log). **Operating mode, and where...** does the same for the mode. Right click on a device in the list of the devices does it
for that device alone. The list shows every device: how its settings say it signs in, its TPM, who it has, and what it
still waits for (its next report, or OpenThinRDP 0.5.0).

- **Desktop of the station** (`station`, the default): the Windows account is the one of the device (its default
  user), the same for everybody who works there. Every person allowed there opens it with their own PIN or badge; the
  access log says who it was.
- **Desktop of the person** (`personal`): the person types their Windows user (a badge alone says it), and their PIN
  or badge opens their own desktop, from every device they are allowed at.

Below it, the people of each mode in their own list: a person belongs to one mode and signs in only at the devices of
that mode. For each person: a name, a PIN (made by the manager, or written by you; not 1111 or 1234), a badge, where
they may sign in (every device, groups, devices) and, for the desktop of the person, their Windows user. PINs and badges
are kept in the vault only: **Show the PIN** tells it again to somebody who forgot it, and a device whose TPM was cleared
gets everybody back by itself. A change goes to the devices at once over SSH (the device needs SSH on and the SSH key of
the vault); a device that is off takes it when it reports again (the manager tries every 5 minutes: the service when
there is one, else the window). Switch off or remove a person: their keys leave every device.

**QR card.** Right click on a person, **QR card**: the manager makes a code of 32 random digits, keeps it as the
person's badge and saves a card the size of a credit card (PNG at 300 dpi) to print at actual size. The devices read it
with a USB QR reader set as their badge reader: write its USB id in **Badge readers** (`BADGE_READER`); a barcode reader
is never taken by its name, so the one of a till keeps typing into Windows. Printing the same card again keeps the code;
a new code makes the old card worthless at every device. A QR card can be copied with a photo: where that matters, sign
in with **badge and PIN**.

**How long a PIN has to be.** 4 to 12 digits, 4 at least everywhere. At a station with the PIN alone, where the PIN also says who the person is,
choose 6 or more (see below).

**Wrong ones.** The device keeps two counts, for every way of signing in. **In a row**: from 5 on a wait of 1 minute that
doubles each time (a day at most), until somebody gets in. **In all**: getting in does not clear it, so knowing one good
PIN buys no endless tries at the others; one is forgiven every hour, and at 20 the device takes no more until the manager
unblocks it (**Unblock** on the device, which clears both). The errors the manager shows are those in all. The TPM counts
too, and nobody at the device can clear it: its lockout has a password of the manager, kept in the vault. After 28 it
takes one more an hour.

**A device that is stolen.** The disk alone, read elsewhere, opens nothing: the credentials open in that TPM only. Who has
the whole device and starts a system of their own on it is held by the TPM, one try an hour: with **badge and PIN**, or
with the user typed, a PIN of 4 digits lasts for months. A **PIN alone at a station** is weaker: which PIN is somebody's
can be asked without a limit, so 4 digits last minutes, 6 about a day and every digit more ten times as long. Where devices can be
taken away choose badge and PIN, set a password on the firmware setup and start from the disk only. In any case change the
passwords of the accounts it had, or revoke their certificates.

**Two ways to sign in Windows**, chosen by the manager:

- **With certificates** (recommended, needs the company's certificate authority): each person gets on each device a
  key made in its TPM, which never leaves it, and a certificate for the Windows user, issued by your authority on behalf
  of that user (the manager signs the request as an *enrollment agent*). Windows sees a smart card sign-in; no Windows
  password is on the device or on the network. Set it under **What the sign-in needs**: the authority (`server\name` as
  certutil shows it; the manager proposes the one Active Directory publishes), the template (a smart card logon template that accepts an enrollment agent) and the certificate of
  the enrollment agent (a PFX, kept in the vault). The devices need the authority certificate in `ca\` of the
  management folder, as for the other certificates.
- **Without certificates**: the Windows password of the desktop user, written once in the manager (kept in the vault),
  is sealed in the TPM of each device under each person's PIN or badge. Simpler, works without a domain too; honestly
  weaker: the password exists and is in the memory of the device while it signs in. When the password changes in Windows,
  write it again in the manager and the devices take the new one.

**Access log.** Who signed in where and when, the wrong PINs, a device blocked or unblocked, a session that left the
device (a badge shown, or minutes without use: setting **Leave the session after**), and what the administrators did
(a person added, changed, switched off; with their name). The devices send their part with their reports; the manager
keeps it in `health\signin\` of the folder for 1 year (or 6 months), each entry chained to the one before: an entry taken
away or changed by hand shows as such on the page.

Needs OpenThinRDP 0.5.0 on the devices.

## Phones and tablets

With the module **Phones and tablets** (needs a licence) the tree of **Devices** has the entry *Phones and
tablets*. **Add a phone or tablet...** asks what it connects to and makes a QR code, protected by a PIN: on the phone,
open the OpenThinRDP app, scan it and type the PIN. The QR code is shown once, only on the screen of the PC of the
manager, and is neither saved nor printed. **QR code to get the app** shows the QR code of the page with the app:
[openthinrdp.com/android.html](https://openthinrdp.com/android.html), with [OpenThinRDP for
Android](https://openthinrdp.com/android.html). The vault must be open: the QR code is signed with the key of the site.
While at least one phone or tablet is in the list, the manager sends its anonymous data in full, whatever is chosen;
remove them all and your choice holds again.

## This PC

The module **This PC** holds the checks and the fixes that were OpenThinRDP Assistant: whether the PC you
sit at can be reached with Remote Desktop (edition of Windows, service, firewall, account, sleep, address), each fix
shown before it is done, what to type on the device, and **Create the stick for this PC**, already filled in (needs the
module *USB stick*).

<p align="center">
<img src="screenshots/manager-this-pc.png" alt="This PC: each check of the computer for Remote Desktop, with its fix, and what to type on the device" width="80%">
</p>

## Remote screen

**Remote screen**, in the header of a device, shows its screen in your browser and lets you use it: to see what a
user sees, or to sign in once to a web page on a screen with no keyboard.

<p align="center">
<img src="screenshots/remote-screen.png" alt="The screen of a device in the browser, with the notice the device shows" width="80%">
</p>

It goes **through SSH only**, with the key of the manager's vault and a one-time password: nothing new listens on
the network, and nothing is installed on your PC. The device shows *Remote assistance active* while it lasts and
records it in its events; it ends when you close the small window, or by itself after 2 hours. `REMOTE_SCREEN=off`
turns it off. With `REMOTE_CONSENT=ask` the device first asks its user, at the top of the screen and over the session
too; without *Allow* within a minute it does not start, and the manager says so. How it works:
[management.md](management.md#remote-screen).

## History: problems across the fleet, and every change

The **State** tab of the site and of each group on **Devices** reads the event logs of its devices together, for
today, 24 hours, 7 or 30 days, and groups what went wrong: failed sign-ins (by broker), desktops that did not start,
sessions dropped (by cause), sessions taken over, UDP blocked, failed updates, rejected settings. Each line says how
many times, on which devices, for which users, first and last time. A line is orange when 3 or more devices had the same
problem: that points at a server or the network, not at a device. "Six devices could not reach the broker this morning"
is one line instead of six logs.

**Settings > Log** is the change log of the managers (`config\changes.log`): who changed what and when, newest first,
searchable, with **Export...**.

## Users and desktops: sessions and experience

**Desktops and users** in the menu has these pages. **Experience** says how the users live the fleet: how long each sign-in takes,
split into its phases (the broker, the VM made ready, often started; Windows until the desktop), and how the sessions
go (the latency to the VM, the bandwidth, drops and frozen sessions). Today in four figures, the median sign-in of
the last 30 days against the limit, the slowest sign-ins of today, each user over 30 days. The devices measure it
(0.2.23 and later), the manager keeps it 40 days in `health\experience\`. Over the limits (60 s and 50 ms by
default, **Change** on the page) a sign-in or a session is on Home and in the
notices.

<p align="center">
<img src="screenshots/manager-experience.png" alt="Experience: today in four figures, the median sign-in of 30 days against the limit of 60 s, the slowest sign-ins of today in their phases" width="100%">
</p>

**Sessions** is who works where. When a user cannot sign in, the cause is often on the Windows side: a broker that
fails every request, a host whose RDVH agent is stuck, a desktop that is saved or off, a session left disconnected.
The desktops are part of the **Health Center**: *Cannot sign in now* opens its headline, each personal desktop (VM) in
its tree shows the user,
the Windows session, the last sign-in and the thin client, with the actions on the session (*Shadow*, *Message*,
*Disconnect*, *Log off*) and *Personal desktop of the user*. **Desktops and users > Sessions** shows the whole deployment as one
table, searchable: user, device, desktop, host, state of the VM, session, last sign-in. It works with Remote Desktop Services and Hyper-V (personal
desktops, and session hosts when there are some).

<p align="center">
<img src="screenshots/manager-health-vm.png" alt="Health Center, a personal desktop selected: the user, the Windows session, the last sign-in, the thin client, every check with OK, and the session actions" width="100%">
</p>

<p align="center">
<img src="screenshots/manager-desktops.png" alt="Sessions: one row per user with the device, the desktop, its host, the state of the VM, the session and the last sign-in" width="100%">
</p>

- **One row per user and device**: the device, the personal desktop (VM), its Hyper-V host, the state of the VM
  (running, off, saved, not responding), the Windows session (active, idle for how long, disconnected since when) and
  the last sign-in: when, through which broker, and whether it took a second try.
- **Who cannot sign in now** is on top, in red, and named in one line above the list with what stops them. A colour
  never comes alone: the state says it in words.
- **Select a row**: one sentence says what is wrong, then the desktop, the session, the device and the last sign-ins,
  each with the broker that served or refused it.
- **Its actions**: *Shadow* (the screen of the session, with the user's consent unless the policy of the desktop says
  otherwise), *Message...*, *Disconnect*, *Start VM*, *Restart VM*, *Desktop...* (the personal desktop of the user),
  *Log off*, *Shut down VM*. The same on the row with a right click or the menu key. A button that cannot be used now
  is grey, and its tooltip says why.
- **Filters and search**: problems only, signed in, disconnected, VM off or saved; a user, device, desktop or host.
- The brokers and hosts are read **in the background every 2 minutes** (and with *Refresh*); the page says when. A
  host that does not answer never holds the window.

### Brokers and hosts

The brokers, the shared name the devices use, and the Hyper-V hosts are items of the Health Center tree: one line per
problem, in one sentence and, when a safe fix exists, with its button; **Show all** adds the healthy ones. When all is
well there is nothing to do there. A right click on a broker or a host gives all its actions.

| It checks | Fix |
|---|---|
| **Each broker**: sign-ins received and failed since midnight (or since its service started), and the last ones. A broker that fails every request it receives is an error even when it receives few: users get in at the second try, through another broker, and nobody reports it. Its known signature (it presents itself to itself without the `$` of its computer account, event 4648 of `tssdis.exe`) is named | **Restart**: Tssdis, TScPubRPC and RDMS stop and start again, Tssdis first, with time limits, a hanging process is ended; then its Kerberos tickets are purged |
| Its services, also those stuck in *StopPending* | **Restart** |
| Its database (events 2048, 2072) | |
| The **self-repair** task (below) | **Install** |
| The broker in the AD group of the settings | **Add** |
| **The shared name** (`BROKER` of the devices): every broker behind it, every address answering on port 3389 | |
| **Each host**: every broker in *RDS Endpoint Servers*, *RDS Management Servers* and *Hyper-V Administrators*, directly or through a group (nested groups too). The RDVH agent moves between brokers by itself: a missing permission breaks one broker at random | **Repair**: the AD group of the settings (or the broker's computer account) into the groups that miss it, then the tickets of the brokers |
| *VmHostAgent* and *vmms* stuck, the RDVH agent attached to no broker or with no broker to attach to | **Unblock**: the service stops with a time limit, its process is ended if it hangs, it starts again |
| VMs with a vTPM that the cluster would **save** when it stops them (`OfflineAction` 1): they may not start again | **Correct**: `OfflineAction` 2, shut down |

### Safe by design

- Every action asks first, saying exactly what will happen and to whom (*Signed in there: alice. Her open programs
  close without saving*; for those, *No* is the default, and also when who is signed in was not read: the question
  says so), and goes into `config\changes.log` like every other change. Two VMs with the same name on one host are
  left alone by the actions that find a VM by its name: rename one first.
- A broker is restarted only while another one is healthy, and never two at once; one action at a time.
- VMs are shut down (Windows closes inside them), **never saved** and never switched off; a VM of the cluster starts as
  a cluster role.
- What stops or ends something is not offered on data older than 5 minutes: *Refresh* first.
- `OTR_MANAGER_VDI_DRYRUN=1`: every action says what it would run, and runs nothing.

### What it needs

- The manager started as an account that administers the brokers and the Hyper-V hosts, with **WinRM** (port 5985)
  open from the PC to them. The sessions are read from the desktops as `quser` reads them (remote RPC, allowed on a
  Windows 10/11 desktop by `AllowRemoteRPC`); log off, disconnect and message fall back to WinRM on the desktop.
  Without the rights, the page says so in one sentence and the rest of the manager works as before.
- Nothing to configure for the desktops in most cases: the brokers come from `BROKER` and `BROKER_FALLBACK` of the
  devices, the active management server of the deployment names the other brokers, the hosts and the desktops, the
  clusters name their nodes. In **Health centre > Servers and checks**, area *Remote desktops*: the **AD group of the brokers**
  (the hosts give their permissions to it, never to single computers), more brokers if they are not found, or the
  desktops turned off.
- How it reads them, and why not the RemoteDesktop cmdlets (blind on any server but the active management server):
  the probe of the Desktops page (`vdi-probe.ps1`), sealed with the manager like every command it runs on servers.

### Broker self-repair

A broker can start failing every sign-in after it leaves and joins the farm again: it presents itself without the `$`,
falls back to NTLM, and every request ends with *access denied* (event 804, `0x80070005`) until its services start
again. `rds\Broker-SelfRepair.ps1` of the manager does that by itself, as a scheduled task started by the event
of that fault, at most once every 15 minutes. *Install the broker self-repair* on a broker of the Health Center installs or updates it; by hand:
`Install-BrokerSelfRepair.ps1 -Broker rdcb1.example.com, rdcb2.example.com` (`-Remove` takes it away). A broker that
already has a self-repair task of its own is left as it is.

## Health Center: the whole infrastructure

The sessions answer "who works where, and who cannot sign in". The **Health Center** (**Health centre** in the
menu) looks one step further, at what all of it stands on: the Hyper-V hosts and their failover cluster, the storage, the VMs, the
domain controllers, DNS, an SQL AlwaysOn group, the NAS or the witness, the backups. One page instead of Failover
Cluster Manager, Hyper-V Manager, Server Manager, SQL Server Management Studio and the event logs.

<p align="center">
<img src="screenshots/manager-health.png" alt="Health Center: on the left the tree of the infrastructure with a dot for each item, on the right the selected host with its facts, its checks and their Fix buttons" width="100%">
</p>

- **On the left a tree**: cluster, its hosts and their VMs (or *Hyper-V hosts* without a cluster); the domain with its
  DCs and DNS; the SQL listener with its replicas; *Remote Desktop* with the brokers; the devices; the backups. Each
  item has a dot and a word (*Saved with a vTPM*, *Free memory*, *to see: 3*), never the colour alone.
- **On the right the selected item**: what is wrong in one sentence, then **every check it ran with its result**
  (*OK*, *Warning*, *Problem*, each with one short line: *Memory: 41% free*, *Clock: 0.2 s from the domain time*). A
  check that found a problem says what is wrong, with its numbers, and what it means in plain words, with a **Fix**
  button where a fix exists. Then its facts (up since, Windows, memory, disks, clock, addresses, VMs...) and its
  actions (*Drain the node*, *Resume the node*, *Start VM*, *Restart VM*, *Shut down VM*, *Move all VMs to the other
  node*, *Restart the server*, *Shut down the server*, *Resynchronise the clock*, *Replicate now*, *Wake up*, *Local
  administrator password (LAPS)*, and on a personal desktop the session actions...). A button that cannot be used now
  is grey and its tooltip says why.
- **On top** the headline (*Everything OK: 2 hosts, 16 VMs, 2 domain controllers*, or the problems), when it was read,
  and the mode. Read in the background every 3 minutes from the start: the menu shows the count of problems on any page.
- **With the desktops**: the findings of the brokers and hosts show up on the same items (read once, fixed the same
  way); a broker or a host has the actions of the desktops too (restart its services, empty its tickets, install the
  self-repair, unblock the RDVH agent, repair the permissions of the brokers).

<p align="center">
<img src="screenshots/manager-health-cluster.png" alt="Health Center, the cluster selected: nodes, witness, shared volume, storage pool, live migration, the VMs with a vTPM it would save and the room left if a node fails" width="100%">
</p>

### What it checks

| Item | Checks |
|---|---|
| **Every server** (host, DC, broker, SQL replica) | free memory and disk, services stuck in *StopPending*/*StartPending*, automatic services stopped with an error, a restart pending (updates), critical events and errors of the last day, the clock against the PDC emulator (SNTP) and where it takes its time from, the secure channel with the domain, active adapters with a 169.254 address |
| **Hyper-V host** | `vmms`, the cluster service, the RDVH agent (when the Desktops page does not watch it), its state in the cluster (up, paused, down), the guardian keys a VM with a vTPM needs on every node |
| **Cluster** | nodes up, the witness online (and its share answering), roles and resources failed, CSVs online and their free space, the health of the storage pool and of the virtual disks as the cluster keeps it (only a warning while a node is paused), cluster networks and the ones live migration may use, *DrainOnShutdown*, VMs with a vTPM it would **save** (`OfflineAction` 1), room on the other nodes for the VMs of each node |
| **VM** | state, heartbeat (not responding), saved (a problem with a vTPM), paused, a running VM whose cluster role is offline (not watched), not a role of the cluster, checkpoints older than 3 days, the stop action of a VM outside a cluster, the disks inside when it answers WinRM by its name |
| **Domain and DCs** | the domain ports from this PC (LDAP, Kerberos, DNS, SMB, global catalog, ADWS), the DC services and their start mode (a *disabled* one is said so), SYSVOL and NETLOGON, inbound replication, the owners of the FSMO roles answering, 127.0.0.1 first in the DNS servers of a DC, the DCs alike (services, DNS zones) |
| **DNS** | every DNS server answers and how fast, every server name resolves to one address of its own and back (a storage or APIPA address registered under the name is the classic way of losing seconds at every connection), reverse lookups that are slow, reverse zones for the networks of the servers |
| **SQL AlwaysOn** (when configured) | the listener and the primary, every replica connected and healthy, every database synchronized (or synchronizing on an asynchronous replica) and not suspended, the SQL services of every replica, the same active logins and SQL Agent jobs on every replica (AlwaysOn copies databases, not logins), failed jobs of the last 3 days, Windows-only authentication on one replica, the last full backup of every database |
| **Hyper-V host, more** | network adapters (up, speed, driver and its date; a driver different from the other node is said), the UPS or battery when Windows sees one (on battery = a problem), the cluster volumes reachable from this node, the vTPM guardian keys |
| **Desktops: their RDP certificate** (VMs of the broker that are running) | self-signed (an error once `RDP_CERT=verify` reaches their devices), expiring in 30 days (an error in 7), expired, a newer certificate of the CA on the VM than the one RDP uses, a name the device connects with that the certificate does not cover; the TLS key exchange each desktop answers with (post-quantum or classic). Repairs: *Bind the RDP certificate*, or *Renew* from the CA of the manager |
| **Remote Desktop Gateway, RD Web** (on any server that has them) | the gateway service, its certificate (found, expired, expiring in 30 days), at least one connection and one resource authorization policy, port 443 answering, the failed connections of the last 24 hours; RD Web: the web server running |
| **Devices** | ping, the TCP ports given, an SMB share, Wake-on-LAN; a device that is the file share witness of a cluster says so, and the state of the witness |
| **Custom checks** | your own scripts, on the servers you choose (below) |
| **Backups** (when configured) | the newest file of a log folder, or the newest one with the text of a success, not older than the hours given |

### Diagnosis only, or diagnosis and repair

The **Mode** on top is for the page; **This item** on the right changes one item and what is under it (a cluster and
its hosts, the domain and its DCs). In *Diagnosis only* nothing is changed without a click and a confirmation. In
*Diagnosis and repair* the **safe** repairs of the items in that mode run by themselves after each reading, one after
the other, and each goes into `config\changes.log` (`health: automatic repair: ...: done`); the headline says what was
repaired last. A repair that was tried waits 30 minutes before it is tried again, also by the other managers of the
same folder (the service, the window of another PC): each one is run by one of them only. Turning repair mode on, for the page
or for an item, first lists what it would repair right now, with *No* as the default.

| Safe: runs by itself in repair mode | Always asks |
|---|---|
| Start a service a role needs (`vmms`, the RDVH agent, the cluster service, the DC services, the SQL services of a replica), unless it is **disabled** | Start a disabled service (someone may have disabled it on purpose), or another automatic service that stopped |
| Unblock `vmms`, the RDVH agent or the time service stuck in *StopPending*: stopped with a time limit, its process ended, started again (never `Restart-Service`, which waits for ever) | Unblock any other service; a service of a DC only while another DC is healthy |
| Resynchronise a clock; restart Netlogon when the secure channel is broken | Take the time from the domain again (`w32tm /config /syncfromflags:domhier`) |
| Bring the witness online | Start a failed cluster role; *DrainOnShutdown* = 1 |
| `OfflineAction` 2 for VMs with a vTPM (nothing running is touched) | Drain a node, resume it |
| Wake-on-LAN of a device that does not answer | Start, restart, shut down or resume a VM; bring its cluster role online; remove its old checkpoints; its stop action |
| The safe fixes of the Desktops page: restart the services of a broker (only while another broker is healthy), repair the permissions of the brokers on a host, unblock the RDVH agent | Replicate AD now; create a reverse DNS zone; resume the data movement of a database |

Never, by hand or by itself: a VM saved or switched off (a VM is shut down, Windows closes inside it), two DCs, two SQL
replicas or two brokers acted on within 10 minutes, SQL Server ended. By itself it also never restarts a server nor
fails SQL over: those are done only when you ask (restarting the primary replica fails over first). **Drain the
node** refuses while another node is not up, the witness is not online (or a two-node cluster has none), the pool or a
virtual disk is not healthy, or the other nodes have not the memory for its VMs: then it moves them live and pauses the node, which can
be restarted; **Resume** puts it back with its VMs. One action at a time on both pages; what stops something is not
offered on data older than 5 minutes; `OTR_MANAGER_VDI_DRYRUN=1` makes every action say what it would run.

### Settings and what it needs

**Health centre > Servers and checks**, card *Servers and thresholds*: the same for every administrator
(`config\manager-shared.json` of the management folder, without passwords: those are in the vault). Apart from the
desktops above, **nothing is found by itself**: servers can be on other networks or anywhere, so every server is
entered by its role, one list each, with a note for you (a name, a full name or an IPv4 address; a new line at the bottom of a list
adds, *Remove* removes):

- **Hyper-V hosts**, and whether they are in a **failover cluster** (*yes* with the name of the cluster: its other
  nodes and all its VMs are read from it, and the actions use the cluster; *no*: single hosts, each with its own VMs);
- **domain controllers** (the FSMO owners are still asked to AD), **DNS servers** besides the DCs;
- **RD Connection Brokers** and the **shared broker name** of the devices, **RD Gateway**, **RD Web Access**;
- **SQL Server**: the AlwaysOn **listener** (`sqlha.example.com` or `sqlha.example.com,1433`) and its **replicas** (the
  group tells its replicas too; those entered are checked even when the listener does not answer), or **single SQL
  servers**;
- **file servers** and **other Windows servers** (basic checks);
- **devices** (NAS, witness, switches, UPS): the address, the TCP ports to test, an SMB share, a MAC for Wake-on-LAN;
- the **critical VMs** (off = a problem), the **backup log** (a file or a folder, the text of a success, the maximum
  age in hours) and the **thresholds** to change, e.g. `DiskPct=10; MemWarnPct=15`.

A part with nothing in its list says *not configured* in the tree, with a button to this tab. The settings of before
(hosts, DNS servers, servers, devices, and the hosts and brokers of the desktops) move into these lists by themselves,
the first time. Servers given by IP address need WinRM over HTTPS or the address in the WinRM *TrustedHosts*.

### Notices, and the Health Center without the window

*Health centre > Servers and checks > Checks and notices > Notices*: when the problems change, a message says what came and
what went, on each channel set: mail (SMTP; with an account only over an encrypted connection), Teams, Slack, Google
Chat, Discord, Telegram, ntfy, Gotify, a webhook (`{"text": ...}`; with the box ticked, structured JSON instead), the
events of Windows, syslog, the browser. Passwords, tokens and webhook addresses are kept in the vault. The last state is kept on the PC (`%LOCALAPPDATA%\OpenThinRDP\health-notice.txt`): the window and
a scheduled run on the same PC do not repeat each other.

`OpenThinRDP-Manager.exe -HealthReport -Json C:\otr\health.json` reads the infrastructure once with the settings of
your account and writes the problems as JSON: the time, the state, the counts, each problem with its check, where,
title and text, and the devices with problems in the last 7 days. The exit code is 0 = good, 1 = warnings,
2 = errors, 3 = the reading failed: for Task Scheduler, Zabbix or Prometheus. The notices go from there too. Custom
checks need the vault (their signature), so they wait for the window. **Export...** on top of the page writes the
servers with their state to a CSV file.

**Status page** (*Health centre > Servers and checks > Checks and notices*): an HTML file with the state of everything, for a phone. Choose where
(a folder that IIS or another web server publishes); the window writes it every 5 minutes and `-HealthReport` at
each run. It holds no script and nothing from outside, refreshes itself every 5 minutes, and says what to look at
first, the devices on, the sign-ins and the servers.

### The summary and the page of an item

The summary of the infrastructure is on **Home**, in cards: the overall health (a ring of the
checks good, to look at and wrong), the cluster with each host (its memory, its VMs, whether it is in maintenance),
the witness and whether the cluster holds if a node fails; the desktops (in session, disconnected, who cannot sign
in); the hardware of the iDRACs; the free memory of the hosts over 30 days with its forecast and the line under which
the VMs of a failed node no longer fit, and how many more desktops like the others there is room for; what to look
at, the worst first (a click opens it); the services over 30 days, one block a day; the last 24 hours of every part,
one box an hour. Each item of the tree opens with its path, its state, its actions on top, then **Overview** (tiles with
its memory, processors, disk, power, each with its trend) and its checks, or **Activity**: what was done on it, from
`config\changes.log`. A filter over the tree finds an item by its name.

### Maintenance

*Maintenance...* on any item: until the time given, its problems and those of what is under it stay in sight, grey,
but they send no notice and nothing is repaired by itself; at that time it is back by itself. Kept in the management
folder (`health\maintenance.json`), so every administrator and the run without the window see it.

### History and forecast

Each reading leaves one line in `health\history` of the management folder (at most every 10 minutes, 40 days): the
free memory, disks, shared volumes, the services and the power of the hosts. From the last two weeks the Health
Center says when a disk, a shared volume or the memory of a host will be full (*Running out*, within
*Warn when full within (days)*, 30 by default). The charts of the summary come from there: a new installation shows
*Collecting* for its first days.

### Services, as their users reach them

*Health centre > Servers and checks*, the list of the services: a web address (`https://...`, with a text the page must contain), a TCP port
(`host:port`) or a database (`sql://server/database`, it connects and runs `SELECT 1`), read from this PC: *Not
answering*, *Wrong page*, *Slow* (over *Service slow over (ms)*, 3000 by default) and the certificate that expires
within 30 days (an error within 7).

### Hardware (Redfish: iDRAC, iLO, XClarity)

*Health centre > Servers and checks*, area *Hyper-V and cluster*: the controller of each host (Dell iDRAC, HPE iLO, Lenovo
XClarity, Supermicro: anything that speaks Redfish) with its account on the same line, read only is enough, kept in
the vault. The Health Center reads the power supplies and their redundancy,
the fans, the temperatures, memory, processors and storage, and the power drawn. The certificate of an iDRAC is trusted
the first time it answers and only that one after: another one refuses the connection before the password is sent.
Without the vault open the hardware is not read, and the host says so.

### Certificates and the enterprise CA

Every server the Health Center reads shows its certificates on its page: for whom, issued by whom, until when, what
uses them (RDP, HTTPS of IIS, RD Gateway, SQL Server, WinRM over HTTPS, LDAPS on a domain controller) and whether they
renew by themselves (a template of the CA with auto-enrolment on). A certificate in use warns 30 days before it
expires and is an error in its last week; a renewal left behind is not counted. The domain shows its enterprise CAs,
until when they are valid, and their revocation list: a list past its next update makes every certificate of the CA
fail where revocation is checked.

The Health Center also asks every broker and every running Windows desktop for the certificate it presents on RDP,
without signing in: whether it comes from a CA this PC trusts and is for its name.

The buttons of the enterprise CA are where they act:

- *Request the signing certificate* (**Settings > Security and keys**): a code signing certificate from a template of your CA, into your personal store;
  the manager signs its launcher with it now, after every update, and when the CA renews it (it follows the new one).
  AppLocker and WDAC can then allow the manager by its publisher.
- *Send the CA to the devices* (**Settings > Security and keys**, card *Certificates on the devices*): the certificates of the CAs of your forest go to `config\ca` of the management folder,
  signed as the settings; the devices (0.2.23 and later) add them to the CAs they trust at their next report.
- *RDP certificates of the VMs* (**Desktops and users > Desktop certificates**): the way of Microsoft, each step shown before it is done. You choose the template: one
  your CA issues already and fits (Server Authentication, the name from Active Directory, the computers of the domain
  may enroll; *Computer* first, so nothing new is made in Active Directory), or the template `OpenThinRDP-RDP` the
  manager creates and publishes on your CA. Then it sets *Server authentication certificate template* in the GPO of
  the desktops you choose (on the PDC emulator, over WinRM). Every VM gets its certificate at its next policy refresh,
  uses it for RDP and renews it by itself. It needs an administrator of the GPO (and of the enterprise to create a
  template).
- *Bind the RDP certificates*: Windows desktops receive the certificate by auto-enrolment but keep their own
  self-signed one for RDP. On every desktop not ready the manager binds the certificate of the CA to its RDP (over
  WinRM, `commands\rdp-bind.ps1`) and can install a task on the desktop that binds the new one by itself after every
  renewal; without the task, bind again when the Health Center shows the desktop not ready.
- *RDP_CERT=verify* (**Settings > Security and keys**): on the groups you choose (the pilot ones first), on every device, or back to what it was; it says
  which servers are not ready before.
- What it says: the CA, the signing certificate, whether the devices have the CA, and how many RDP servers are ready
  for `RDP_CERT=verify` (with the ones that are not, and why: a self-signed certificate, an unknown CA, another name).
  When all are ready, `RDP_CERT=verify` in the common settings: a device then never connects to a server that cannot
  prove who it is. For the desktops, the GPO *Server authentication certificate template* (Remote Desktop Services >
  Remote Desktop Session Host > Security) with a template of your CA.

### Other platforms: Proxmox VE, VMware vSphere, Veeam, Citrix

New in 0.2.23, each an area of *Health centre > Servers and checks* with its own list, and a group of the tree:

| Platform | How it is read | What it checks |
|---|---|---|
| Proxmox VE | its API, port 8006, an API token with the role PVEAuditor | quorum, nodes, memory, storage, HA resources, failed tasks (backups included), failing disks |
| VMware vSphere | the REST API of vCenter (7, 8; 6.7 too), a read-only account | the health of the appliance, hosts disconnected or off, full datastores |
| Veeam Backup & Replication | its REST API, port 9419 (11, 12), an account with the role Veeam Backup Viewer | failed jobs, jobs that stopped running, repositories almost full or offline |
| Citrix Virtual Apps and Desktops | its PowerShell on a Delivery Controller, over WinRM | controllers, unregistered machines, groups without free desktops, licenses in grace period |

The account of each Proxmox, vCenter and Veeam server is on its line there and kept in the vault; the certificate of
each is trusted the first time it answers and only that one after. Nothing is changed on them: read only. These four
were built against their documented APIs; if you run one of them, [tell us how it reads](https://github.com/OpenThinRdp/openthinrdp-manager/issues).

### Leftovers

What points to something that is gone: the **planned VMs** a live migration or an import left on a host (*Remove the
planned VMs*, refused while a migration runs there; the real VMs are not touched), the **virtual disks** on the
shared volumes that no VM uses (only when every host of the cluster was read; nothing is deleted), the **computers**
of the domain not seen for 90 days.

### The baseline

The settings that break things when they change with nobody touching them: the drain on shutdown, the quorum and the
witness of a cluster; the time source and the enhanced session of a host; the stop and offline actions, memory,
vTPM and clustering of each VM; the time source and the DNS order of a domain controller. The first reading takes them
as they are (`health\baseline.json`); a value that changes is *Changed*, with before and now: **Put it back** (the
offline action, the stop action, the drain on shutdown, the enhanced session) or **Approve as it is**.

### Custom commands

*Health centre > Servers and checks > Checks and notices > Custom commands*: your own actions in the **Commands** menu of the items they are for
(hosts, DCs, brokers, SQL, servers, VMs, or names): a script run on the server of the item with your rights (it may
ask one question first, the answer in `$Param`; what it writes is shown), or a **guide** that is only shown (`{name}`
= the name of the item). Each says who may run it (operator or admin). Kept in `config\health-commands`, signed with
the key of the site like the custom checks (changed after = it does not run), never through JEA.

### Backup of the VMs

*Back up the VMs...* on a cluster or a host: all the VMs or some, onto a share (`\\server\share`) that the computer
accounts of the hosts may write. Every host copies its own VMs where they are, none is moved, in a task of its own
(the copy goes on with the window closed): without their memory first (each VM stops for about a second, a session
sees *Connection lost* and comes back), with it when that fails. With them: the settings of the VMs, the certificates
of their vTPM (the password you give is never written next to them: the manager shows it and keeps it in its vault,
when there is one), and `README-RESTORE.txt` with the four traps of a restore. *Logs of the backup* shows how far it got. A Linux VM
cannot give a copy consistent for its applications (no VSS inside): it is copied with its memory, and the log says
so; before starting it from that copy, `Remove-VMSavedState`.

### The witness and the FSMO roles

A file share witness that is not online says why, read from this PC: the server does not answer on SMB, the share is
not there, the account of the cluster is refused, or the logon (1326); a drained node is not shut down while its
witness is not online. On the domain, *FSMO roles: what to do* shows who holds them and the commands to move them, or
to take them when their owner is lost for good, with what to do after.

### Without administrator rights on the servers (JEA)

By default the Health Center and the Desktops reach the servers over WinRM with your own account, which must be an
administrator of each. *Health centre > Servers and checks > Checks and notices > JEA* makes an endpoint called `OpenThinRDP` instead
([Just Enough Administration](https://learn.microsoft.com/powershell/scripting/security/remoting/jea/overview)):
it runs only the readings and actions of this manager, copied into it and named by the fingerprint of their text, as
a virtual account of the server. Two roles, for accounts or groups of the domain:

| Role | What it may do |
|---|---|
| **Operators** | the readings, and the safe repairs with their arguments checked: starting the services each role needs (not a disabled one), unblocking the agent of a host or the services of a broker, the broker tickets, the time, the witness online, the local groups 576/577/578 for computer accounts or the group of the brokers only |
| **Admins** | every action of the manager: restarts, drain, quorum, SQL failover, checkpoints... |

An account in both lists is admin. *Register on the checked* copies the endpoint to the servers checked (with your
rights, once) and restarts WinRM on each 15 seconds later: whatever uses WinRM there drops for a few seconds, so do
it out of hours. Then tick *The Health Center and the Desktops use the endpoint*. After a manager update that changed
its readings or actions, register it again: until then the servers answer that they do not know the action.

Never through the endpoint: the **custom checks** (they run any text, they wait), **LAPS** (on a domain controller the
virtual account is a Domain Admin, so anyone allowed in would read every password: LAPS keeps the rights of your
account) and the **actions inside the VMs** (log off, messages: the VMs have no endpoint). On a domain controller
the endpoint runs as a Domain Admin too: the roles above are what keeps it narrow. Every session is recorded in
`C:\ProgramData\OpenThinRDP\JeaTranscripts` on the server.

**A check that is wrong**: right-click it, *Report a false positive*. The check and what it said, with the names of
your servers, the domain, your user and the addresses replaced (`host1`, `dc1`, `domain`, `ip`), are shown to read and
change; *Open on GitHub* puts them in a new issue, which you still send yourself.

### Custom checks

**Health centre > Servers and checks > Custom checks** adds your own checks, shown in the tree like the others, on the server they ran on.

**Signed.** A custom check runs on the servers with administrator rights, so whoever could change its scripts in
the folder could run anything there. With a site key in the vault, a check runs only once an administrator signed it:
saving it here signs it, and *Sign* signs one after you read its scripts. A script changed in the folder after the
signature does not run, and the Health Center says which. The signature is checked with the key in the vault, never
with a file of the folder; with the vault closed none runs. A manager without a site key runs them unsigned and says
so.

<p align="center">
<img src="screenshots/manager-settings-custom.png" alt="Settings, Custom checks: the list with where each check runs, how often, how its repair runs, and the buttons New check, Change, Open folder, Delete" width="100%">
</p>


- a **name**, **where** it runs (`hosts`, `dcs`, `brokers`, `sql`, `servers`, or names of servers), **every** how many
  minutes (at least 3), what it means;
- a **diagnostic script**, run on each server over WinRM with the time limits of the Health Center, that returns
  `@{ State = 'ok' | 'warn' | 'error'; Text = 'one short line' }`;
- an optional **repair script** (done when it returns `$true`, `@{ State = 'ok' }` or nothing without an error), and
  whether it is **risky**: a repair that is not risky runs by itself on the items in repair mode, a risky one always
  asks (default *No*).

They are kept in the management folder, `config\health-checks\<id>.json`, `<id>.check.ps1` and `<id>.repair.ps1`, so
everyone who opens the folder runs them, with their own rights on the servers: the Health Center says it in red when
someone other than the administrators can write in that folder. Two examples:

```powershell
# 1. Print spooler running (where: servers; repair: Start-Service Spooler, not risky)
$s = Get-Service Spooler -ErrorAction SilentlyContinue
if (-not $s) { @{ State = 'ok'; Text = 'not installed' } }
elseif ($s.Status -eq 'Running') { @{ State = 'ok'; Text = 'running' } }
else { @{ State = 'error'; Text = "Spooler is $($s.Status)" } }
```

```powershell
# 2. A web application answers its health page (where: the name of its server)
try {
  $r = Invoke-WebRequest -Uri 'https://localhost:5001/healthz' -UseBasicParsing -TimeoutSec 10
  if ($r.StatusCode -eq 200) { @{ State = 'ok'; Text = 'answers' } } else { @{ State = 'warn'; Text = "HTTP $($r.StatusCode)" } }
} catch { @{ State = 'error'; Text = $_.Exception.Message } }
```

The manager runs as an account that administers the servers, with **WinRM** (5985) to the hosts, DCs, brokers and SQL
replicas, NTP (UDP 123) from them to the PDC emulator, and a login on every SQL replica (Windows authentication). The
probe only reads: `Get-*` commands, `repadmin /showrepl`, `w32tm /query`, `SELECT` on SQL; how it reads and why:
the probe of the Health Center (`health-probe.ps1`). An action shows its commands before it runs: **Show the
commands** in its confirmation gives each step, the server, its arguments and the very script it sends.
Without rights on a server the item says so in one
sentence and the rest goes on.

## Access by account and levels

*Settings > Security and keys > Who can open the manager* replaces the one code for everybody with one access per person or group:

- **A user or a group of the domain**: its members open the manager with their Windows account, nothing to type
  (DPAPI-NG: the domain unlocks the vault for them, on any PC of the domain).
- **An account of the manager**: a name and a password, for someone outside the domain.
- **The emergency code**: the access code of before, kept as an administrator access for when the domain does not
  answer. Keep it offline.

Each access has a **level**: *Administrator* (everything), *Operator* (commands to the devices, their remote screen,
the actions on desktops; no settings, no releases, no vault), *Read only* (sees everything, changes nothing). The
levels are inside the encrypted vault, so whoever can write the file cannot raise their own. Removing an access gives
the content a new key: a copy of the old access opens nothing that comes after (the domain accesses follow by
themselves, the accounts of the manager get a new password then). `config\changes.log` names the Windows user and,
for an account of the manager, that account.

**Rights on the folder** sets them on the management folder for the domain accesses: administrators may change
`config\`, `updates\` and `diag\`, the others read. Rights from other groups stay as they are: a level is real only
when nobody below *Administrator* can write `config\` some other way.

## Vault, keys and the site key

The vault, the SSH key of the manager, the key that signs the updates and the SSH keys of the devices are in
**Settings > Security and keys**, with who opens the manager and at which level. The access window at the
start opens the vault: once in, it stays open. **Lock** in the top bar closes it and asks for the access again,
for when you leave the PC; with Windows accounts locking Windows does that, and the button is not there.

Two keys rule the fleet: the SSH key that opens the screen of any device, and the key that signs the update packages
every device installs. The manager keeps both in `vault.otr`, next to it, encrypted with an **access code** that only
the administrators know. Every administrator who starts the same copy opens it with the same code; without the code
the settings can still be edited, but no screen opens and nothing is signed.

**The access code first.** When a copy of the manager has a vault, it asks the code before anything else: no folder,
no device, no window behind the question. A wrong code says so and lets you try again (after three, each try waits
longer: 2, 4, 8, 16, then 30 seconds); **Exit** or the close box ends the manager. With the right code the vault stays
open for the session: the remote screen and signing do not ask again. A copy without a vault starts as before and offers
to create one.

<p align="center">
<img src="screenshots/manager-access-code.png" alt="The access code asked at the start, in a window of its own with the name and the icon of the manager" width="45%">
</p>

The **SSH keys of the devices** are the public keys `otradmin` accepts on the devices with `SSH=on` (`config\authorized_keys`),
one per line, with **Save**, **Undo changes**, **Add the key of the manager** and **Add a key from a file...**.

<p align="center">
<img src="screenshots/manager-vault.png" alt="Settings, Security and keys: who can open the manager, the vault, code signing, the SSH key of the manager, the licence, the SSH keys of the devices" width="100%">
</p>

**A fleet on its own key.** With `UPDATE_KEY=site` your devices accept only updates signed by the key of your site,
which exists only in your vault. The manager checks each GitHub release (project signature and hash) and signs it
again with your key: a stolen project key installs nothing on your fleet. Set it up step by step:
[management.md](management.md#a-fleet-on-its-own-key).

## Logo, background, SSH keys, permissions

- **Logo and background...** (the **Parameters** tab of the site, or of a device): any picture, scaled and saved as PNG, for every device
  or one.
- **SSH keys of the devices** (**Settings > Security and keys**): the keys of the administrators, sent to every device (`SSH=on`);
  **Add the key of the manager** puts the vault's key there for the remote screen.
- **Check permissions** tells you what the account of the devices can do in the folder: it needs to write only its
  status, never the settings or the updates.
- The window fits any screen, from a 27" monitor to a laptop with display scaling (down to 860×560).

## The manager updates itself

Since 1.0.0 the manager has [releases of its own](https://github.com/OpenThinRdp/openthinrdp-manager/releases),
numbered apart from the devices and signed with the same project key (up to 0.2.27 it came with each release of the
devices, with their number). At start, in the background, the manager checks its latest release; when there is a
newer manager, the top bar shows
***Manager X available***. **Update the manager** downloads it, checks signature and hash, keeps the files it
replaces in `previous\`, and starts again. Your `vault.otr`, the arguments of the launcher and anything that is not
part of the manager stay as they are; if anything fails, the previous files come back. A window open updates the
manager by itself, as soon as nothing is left unsaved: there is no switch to turn it off.

The manager installed on a PC (in `C:\Program Files\OpenThinRDP Manager`) also updates when no window is open: its
installation adds the task **OpenThinRDP\Manager update** of Windows, run by the system every 6 hours (with a random
delay of up to an hour) and 15 minutes after Windows starts. It runs the installed manager and nothing else, with the
same signature checks as the window, and installs a newer signed release the way the installer does (the service
started again); the result is in the event log of Windows (source *OpenThinRDP Manager*). While a window of the manager
is doing something it waits for the next run; a window left open starts again on the new version when nobody is using
it. Removing the manager removes the task.

Update the copy the administrators start (on a share, from a PC that can write there): everybody who starts it gets
the new version. The card **This manager** of **Settings > General** shows its version and has **Check again**. Details:
[management.md](management.md#the-manager-updates-itself).

### Files as the release signed them

Whoever can write in the folder of the manager could change it to work on your servers with your credentials. From
0.2.23 the manager of a release carries `MANIFEST.txt`, the SHA-256 of each of its files, signed with the project
key. The launcher (`OpenThinRDP-Manager.exe`) checks it before anything of the manager runs: a file changed or
missing, or a script, C# source, language file or library added next to them, and the manager does not start, with
the list of those files. The key is the one written in the launcher, not just any key in the folder.

- A copy without `MANIFEST.txt` (a development copy, a manager you built without the project key) starts as before,
  unless this PC already opened it signed: taking `MANIFEST.txt` away does not turn the check off. If that is wanted,
  the message names the file to delete in your profile.
- An update brings the new `MANIFEST.txt`, and moves to `previous\` the code the new release no longer has.
- The launchers are built again only from signed files.
- The check covers the starts through the launcher. Who can write in the folder can still change the launcher on the
  share itself: start the manager from the copy `OpenThinRDP-Manager.exe -Install` puts on each PC (on its own disk).
- The manager itself is sealed in `OpenThinRDP-Manager.core` and runs from memory, with the commands it runs on your
  servers: each action shows them before it runs (**Show the commands** in its confirmation). The self-repair of the
  brokers stays readable in `rds\`, since it is copied onto them as it is.

## Power and commands of a device

**Power and commands** in the header of a device:

- **Power on (Wake-on-LAN)**: the magic packet to the broadcast of the network the device last reported (e.g.
  `192.168.1.255` for `192.168.0.37/23`) and to `255.255.255.255`. It needs Wake-on-LAN in the BIOS; the device
  enables it on its network card at every start.
- **Restart**, **Switch off**, **Send its status now**, **Run a command...**: over SSH as `otradmin` with the key of
  the vault (SSH on for the device). Restart and switch off warn when someone is working on the device; a command
  shows its output and exit code (`sudo` in front for root). Every action goes to the change log.

## Signing, the domain name and moving the folder

- **Code signing** (**Settings > Security and keys**): where only signed programs run (AppLocker, WDAC), *Sign the manager* signs its launcher with a code
  signing certificate of yours (Current user > Personal, from the CA of the site), again after every update. The
  manager does not run from script files, so AllSigned does not stop it.

- **Settings > Folder and copies > Management folder > Name it in the domain** (#82): writes `<account>=<folder>` into
  `\\<domain>\NETLOGON\OpenThinRDP\folders.conf`, for the account of the devices (`MGMT_USER` of the common
  settings). A device with that account and **no folder of its own** finds the folder there at every report: a new
  device needs only domain, account and password. NETLOGON is on every DC and every domain account reads it over the
  SMB the device uses anyway; no LDAP on the device (LDAP signing, or a domain without an LDAPS certificate, would
  refuse it). The last folder found is kept for when no DC answers. Writing NETLOGON needs a domain administrator.
- **Management folder > Move the folder...**: copies everything to a new network path, points `MGMT_SHARE` to it in
  every `.conf` of both copies (and adds it to the old `common.conf`), updates the domain entry when there is one, and
  goes on working on the new folder. Every device moves at its next report, those switched off when they start; the
  old folder stays until no device reports there any more.

## Settings: language and local copy

- **Language** (**Settings > General**): the language of the window for your Windows user (*Language of Windows* = as today); it applies from
  the next start. `-Language` on the command line still wins.
- **Local copy of the management folder** (**Settings > Folder and copies**): choose a folder on this PC and the manager mirrors the management folder
  there in the background at every start (and with *Update the copy now*), without the packages of the old versions.
  When the file server is down, the manager offers to open the local copy, so the Health Center works when it is
  needed most; *Open the local copy* opens it by hand, or start with `-Folder <local copy>`. The title says *(LOCAL
  COPY)*: what is changed there stays there and does not reach the file server.
- **The manager updates itself**: its card, **This manager**, is in **Settings > General**.

## Starting it, and the command line

- `OpenThinRDP-Manager.exe` starts it: the access window at once, the manager loading behind it.
  `OpenThinRDP-Manager.exe -Install [-Name <name>] [-Folder <folder>] [-Language <code>]` installs it in Program Files,
  with shortcuts that start it there ([details](management.md#central-settings)). An update brings a newer launcher in
  place of the older one by itself.
- `OpenThinRDP-Manager.exe -Folder \\fileserver\thinclients -Language <code>`: the folder and the language (by default
  the Windows display language).
- `OpenThinRDP-Manager.exe -Sign <folder>\LATEST.txt`: signs an update package you built with `make-update.sh`, with
  the key in the vault ([Signed updates](management.md#signed-updates)).
- `OpenThinRDP-Manager.exe -UpdateManager`: updates the manager without a window (exit code 0 = updated, 1 = error,
  2 = nothing to do).
- `OpenThinRDP-Manager.exe -HealthReport -Json <file>`: the Health Center once, without a window
  ([details](#notices-and-the-health-center-without-the-window)). With these three the launcher waits for the manager
  and gives back its exit code and its output, for Task Scheduler and scripts.
- The manager is free for any use, under [its own license](https://github.com/OpenThinRdp/openthinrdp-manager/blob/main/LICENSE.md); its releases and issues
  are on [its project](https://github.com/OpenThinRdp/openthinrdp-manager).

What is in the folder, file by file, and how the devices use it: [management.md](management.md).
