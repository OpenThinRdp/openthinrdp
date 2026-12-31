# Privacy: the anonymous data

OpenThinRDP is free, and anonymous data is how we learn which computers it runs on, how it is set up and used, how
well it runs and what goes wrong, so we know what to fix and what to support first. You choose how much is sent, and
this page lists all of it, item by item. Nothing on it can tell who you are, where you are or what you do in a session.

## Three levels

| Level | What is sent |
|---|---|
| **Full** (the default) | Once a week what the device is, how it is set up and used and how well it runs; how each access to a desktop went; what went wrong as soon as it happens |
| **Errors only** | Only what went wrong, the accesses that failed among it, as soon as it happens, on which version and computer |
| **Off** | Nothing |

*Full* is on from the first start (0.4.7): a new device does not ask, it says so for a few seconds in the corner of
the screen, with where to change it. Then: *Anonymous data for the project*, the last setting of the device, or `ANON_STATS` (`full`,
`errors`, `off`) for a whole site or group from the manager. The manager has the same three levels for itself
(*Settings > General*). Devices and managers that sent anonymous counts before 0.3.3 and manager 1.1.7 send *Full*.

**Features in beta.** While a feature in beta is on, the data stay *Full* whatever is chosen, to help us find what goes
wrong with it before it is tried on many sites: on the device that uses it, and on the manager of a site where it is on.
Turn the feature off and your choice holds again. Today two, from OpenThinRDP 0.5.0: the sign-in with a PIN, a badge or
a QR card (`SIGNIN` other than `password`) and the protected sign-in (`RDP_REMOTE_GUARD=on`). The manager says so where
the feature is set.

`sudo /opt/openthinrdp/run stats --print` on a device prints exactly what it would send now, and sends nothing.

## What a device sends

The week once a week, and at once after an update; what went wrong as soon as it happens (at most one send every 10
minutes). The report starts `run stats`, which does the sending; a new device sends the first at its first report, with
its own settings.

**The week** (`otr_week`, *Full* only):

| What | Example |
|---|---|
| OpenThinRDP and FreeRDP versions | `0.3.3`, `3.33.0` |
| Maker and model, processor, memory in GB, architecture | `HP t530 Thin Client`, `AMD GX-215JJ`, `4`, `amd64` |
| Live system or installed, language | `live`, `it` |
| First send of this device | `yes` / `no` |
| Wi-Fi adapter, TPM, managed from a management folder | `yes` / `no` |
| How many Wi-Fi networks it knows (a number, never their names) | `2` |
| Domain or workgroup; a broker or one computer | `workgroup`, `pc` |
| RD Gateway; kind of VPN; where updates come from; transport | `no`, `tailscale`, `github`, `auto` |
| Password remembered, Wake-on-LAN, a Bluetooth device paired | `on`, `yes`, `no` |
| Connected by cable or Wi-Fi | `cable` |
| Web button and the browser chosen | `app`, `firefox` |
| Screens: how many, class of the widest, resolution and scale chosen | `2`, `4k`, `native`, `auto` |
| Kinds of USB devices plugged in (never which ones) | `camera`, `smart-card`, `audio`, `storage`, `printer` |
| Installed alongside Windows; a live stick that keeps its settings, and if not why (no room on the stick, turned off, not a stick of its own) | `yes` / `no`; `on`, `made`, `not-copied`, `off`, `no-room`, `not-a-live-stick` |
| Sessions, days used, hours in session, sessions over UDP and over TCP | `12`, `5`, `31.5`, `10`, `2` |
| Seconds from power on to the sign-in screen; sign-in in seconds, by step (broker, virtual machine, Windows) | `38`, `4.2` |
| Latency of the sessions (median, ms) | `12.5` |
| How many kinds of problems | `0` |

**What went wrong** (`otr_errors`, *Full* and *Errors only*, only in a week with something wrong): the version,
model, processor, memory, FreeRDP, live or installed and language as above, and

| What | Example |
|---|---|
| A session that froze and was ended by the watchdog | `session-frozen` |
| A session that dropped after its desktop appeared, with the exit code of FreeRDP | `session-dropped`, code `147` |
| A connection that got no desktop in time | `connect-timeout` |
| Why a computer could not be reached, as the device checked it: name not found, nothing answers, Remote Desktop not answering, another network, Remote Desktop answers | `cannot-connect`, `rdp-off` |
| The same check right after the address of the computer was saved in the settings | `setup-check`, `rdp-answers` |
| A sign-in refused, with the code | `sign-in-refused`, code `134` |
| A connection that worked after the help to connect, with the case of the help | `connected-after-help`, `name` |
| A UDP transport that stalled; a power off with a session open | `udp-stalled`, `switched-off-in-session` |
| A software update that failed; the settings screen that failed | `update-failed`, `screen-failed` |
| A program that crashed, by its name | `crash`, `xfreerdp3` |
| The graphics stuck, an error of the kernel | `graphics-hang`, `kernel-error` |
| A stop that was no shutdown (a power cut, or frozen and switched off by hand) | `stopped-without-shutdown` |
| A check of the hardware test that failed, by its name | `hardware-test-fail`, `ip-address` |
| No graphics driver or no sound card, from the same test | `hardware-test-warn`, `sound` |
| A firmware file the computer asked for and the system lacks, by its file name | `missing-firmware`, `iwlwifi-8265-36.ucode` |
| Whether the device is on a cable or on Wi-Fi at that moment, and connects to a broker or to one computer (never which; from 0.5.0) | `cable`, `broker` |

Each kind with how many times it happened since the last send. Only the kind, the number of a code, the name of a
program, the name of a check of the hardware test and the name of a firmware file leave the device, never the text of
a message: those hold user and server names.

**Each access** (`otr_access`, from 0.5.0; *Full*: every one, *Errors only*: those that failed): one for each time
a desktop is asked for, at a sign-in or after a drop, with the version, model and the rest as above, and

| What | Example |
|---|---|
| The way there, as fixed words: through a broker or straight to a computer, through an RD Gateway, through a VPN | `broker`, `direct+gateway`, `broker+vpn` |
| How far it got: network, computer name, reaching the computer, security, sign-in, broker, virtual machine, desktop | `broker` |
| Seconds in each of those phases | `s_login: 2`, `s_broker: 14` |
| How it ended: a desktop, an error, cancelled at the device, or given up after the attempts and waits | `ok`, `failed`, `cancelled`, `gave-up` |
| Why, by the name of the error of FreeRDP, of Windows or of the gateway, or by a fixed word of ours | `CB_DESTINATION_POOL_NOT_FREE`, `BROKER_STUCK` |
| The NTSTATUS code Windows refused the sign-in with, if it sent one | `0xc000006d` |
| How many status messages the broker sent, and the code of the last | `4`, `0x503` |
| Attempts, seconds spent waiting, whether Wake-on-LAN was sent, whether it was a reconnection | `3`, `25`, `no`, `no` |

Only fixed words and numbers: never a name, an address, a user, a server or a domain.

**The hardware** (`otr_hardware`, *Full* and *Errors only*, after each run of the hardware test: by itself in the
background at the first start of a device, and from *Diagnostics*): each check of the test by its name and result,
the network, Wi-Fi, graphics and sound cards by their PCI ids and the driver that took them (or none), and the
version of the kernel. It tells which computers OpenThinRDP runs on and which cards still lack a driver.

| What | Example |
|---|---|
| A check of the test and its result | `t_ip_address`, `FAIL` |
| A card by its PCI ids and its driver | `pci_wifi_1`, `8086:7740 none` |
| The version of the kernel | `6.12.57` |

**The hardware report** (`otr_hardware_report`, only when somebody presses *Send to the OpenThinRDP project* under the
hardware test, never by itself): the text of the test exactly as the screen shows it, with the version, model and the
rest as above. It holds no name, address, serial number or server. Pressing the button sends it also with the anonymous
data *Off*: then under a random identifier made for it alone and not kept, without the identifier of the site.

**The first desktop** (`otr_first`, *Full* and *Errors only*, once in the life of a device): the version, model and the
rest as above, and how it got to its first desktop. With the new devices of the week it tells how many get that far.

| What | Example |
|---|---|
| Minutes from the first start to the first desktop | `14` |
| Connection attempts that failed before it | `3` |
| The help to connect seen last before it, if any | `none`, `rdp-off`, `password` |
| Domain or workgroup | `workgroup` |

## What the manager at home sends (and the old Assistant)

The manager in **Home** (its **This PC** and **USB stick**) sends what every manager sends, below. OpenThinRDP
Assistant, no longer published (Manager 1.4.0 does its work), sends from the copies still around one `pc_setup` event
when its window closes, only with its box ticked: its version, the class of the Windows edition, the build number, the
language, the kind of account, what it fixed and the state of each check. Never the name of the PC, an address, a user
or an account.

## What the manager sends

With phones and tablets set up (module *Phones and tablets*), the manager sends its data as in *Full* while at least one
is in the list, whatever is chosen; remove them all and the choice holds again.

Its first start shows, once, what the manager and the devices send and where each is set. Half a minute after it
starts the first time, then once a day while it is used.

**The day** (`manager_day`, *Full* only):

| What | Example |
|---|---|
| Manager version, Windows, language of the window | `1.1.7`, `Windows Server 2025 Datacenter`, `it` |
| How many devices it manages: in ranges, and from manager 1.3.4 the number | `1-5`, `6-20`, `21-100`, `more than 100`; `14` |
| The size of what it reads, as counts: hosts, VMs, clusters, domain controllers, servers, brokers, SQL replicas, iDRAC, Proxmox, vCenter, Veeam, Citrix, custom checks | `2`, `22`, `1`, `2` |
| The pages opened and the actions used since the last send, by their fixed names, with how many times | `health: 3`, `vm.start: 1` |

**What went wrong** (`manager_errors`, *Full* and *Errors only*, only on a day with errors): version, Windows,
language and devices as above, how many errors the manager and its window wrote in their logs and, from manager
1.3.4, which ones, in names of our code only. Never what they say: the text of an error can hold names and paths.

| What | Example |
|---|---|
| What the manager was doing, the type of the error with its Windows number, and the function of the manager it came from, with how many times | `health report: IOException 0x80070020 at Health.Reader.Read`: `3` |
| An error of a page: its type, our script and the line | `page: TypeError at app.js:36`: `1` |

**Feedback** (`manager_feedback`): once a week, until it is sent, the manager asks how it is going (also from
*Settings > General > Send feedback*). Only when you press *Send*, and only these: the vote (1 to 5) and what it is
used for, if chosen (`home`, `office`, `trying`). The words you write are not sent by the manager: it opens a
discussion on GitHub already written, in your browser, and you decide whether to post it (with your GitHub account, in
public). *Later* asks again in a week. Nothing when the anonymous data are off.

## What the Android app sends

[OpenThinRDP for Android](https://openthinrdp.com/android.html) sends its anonymous data from the start; the switch in
its settings turns them off. Three events, each with the version of the app, the version of Android, the kind of device
(phone, tablet or Chromebook) and a random identifier made on it: the app starting; how a connection went (ok or
failed, with the error number, and whether the VPN was used); how an update of the app went. Never names, addresses,
users, the identifier of the site, MAC addresses or anything of the sessions.

## What is never sent

The name of a device or of a computer, IP or MAC addresses, user names, passwords, the domain, the names or addresses
of servers and brokers, settings, the text of logs and error messages, anything typed on a device, anything shown in
a session.

## Where it goes

To [PostHog](https://posthog.com/) in its European cloud (Frankfurt). The project is set to keep no IP address and
no person profile. A device from 0.5.0 sends a random identifier of its own: made at its first send, taken from
nothing of the device or of you, kept only on it and deleted when the anonymous data are turned off (turned on
again, a new one is made; a live system that keeps nothing makes one at every start). It tells the project whether
the problems it had are gone after an update, never which device it is or whose. Before 0.5.0 each send carried an
identifier made for it alone. From the address of the request PostHog finds the country and the city, which the
project keeps; the address itself is not kept (devices from 0.5.0, managers from 1.3.4, the old Assistant and this
website from 19/12/2026; before, not even the place). A manager from 1.3.4 sends, every day, the same random
identifier of its installation: made at its first send, taken from nothing of the PC or of you, kept only on that PC
(`%LOCALAPPDATA%\OpenThinRDP\install-id`; deleted, a new one is made). It tells the project how many managers, and
so how many sites, use OpenThinRDP and how many devices each has, never which site or where. The first time it saves
the common settings, the manager also writes a random identifier of the site in them (`SITE_ID`, taken from nothing
of the site): its managers and its devices (from 0.5.0) send it, so that the project knows which devices belong to
one site, never which site it is. The project sees totals and averages, such as *HP t530: 12 devices, sign-in 4.2
s*, and how one anonymous device goes from one version to the next. Devices before 0.3.3 and managers before 1.1.7
sent fewer counts to GoatCounter, also without any IP address.

One thing is published, by model: the **names of the models** seen make the list of
[models by brand](hardware.md#models-by-brand) on the website, which grows by itself, each with what its counts
show: whether a device of that model reached a Windows desktop, used Wi-Fi, ran more than one monitor. Never how many
devices of a model, nor anything about one device.

A device set up for the sign-in with a PIN or a badge, and a manager with a key of the site, get the list of the
licences in force from `openthinrdp.com` every few hours
([licence](management.md#licence-of-the-sign-in-with-a-pin-or-a-badge)): the same file for everybody, asked with nothing
about the device or the site. The other devices ask nothing.

A device with a proxy, an update source on the Internet or a licensed sign-in also opens, once an hour, a connection to
`openthinrdp.com` or `github.com` to tell whether it gets out; nothing is sent on it. The answer (yes, no, or what the
proxy said) is in the status in your management folder.

## What stays at your site

Not sent anywhere, but worth knowing: to show the *experience* (0.2.23), each device writes in its event log how long
each sign-in took (with the user name) and the latency and bandwidth of each session, and the manager keeps these
40 days in `health\experience\` of the management folder. They are technical data of the service, readable by whoever
reads that folder; in some countries measuring the work of employees has rules of its own (in Italy art. 4 of the
Statuto dei lavoratori): tell the users, as for the other logs of the fleet.

## This website

The pages of [openthinrdp.com](https://openthinrdp.com/) count their visits in the same PostHog project,
with a small script of our own instead of the PostHog library. It sets no cookie. A visit gets a random identifier,
kept only in that tab of the browser (its session storage): it is forgotten when the tab is closed or after 30 minutes
without a new page, it is made from nothing of the device or of you, and it only tells a visit of one page from a visit
of many. The project keeps no IP address, only the country and the city PostHog finds from it. What is counted: the page, the site you came from (such as Google or GitHub) and the link that brought you, the
language of the browser, the width of the screen and the clicks on the download buttons. When you leave a page, also
how many seconds it was in view (a tab in the background does not count) and how far down it was read, in percent.
Until November 2026 the website counted its visits on GoatCounter, in the same way.

The form of the [stories](stories.md#tell-your-story) sends, only when you press its button, what you wrote in it
(the story; the name, the company, how many devices and what they replace only if you filled them in) and whether you
allow us to publish it, to the same project and in the same way. We read the stories there; one is published on the
stories page only when you allowed it, with the name and company you wrote, and never anything else about you.

## Choosing or switching it off

- **One device**: *Anonymous data for the project*, the last setting of the device: *Full*, *Errors only* or *Off*.
- **Every device of a site**: the same setting in the manager, last in the *Settings* of the site (or of a group), or
  `ANON_STATS=off` (or `errors`) in `common.conf`.
- **Before the first start**: `ANON_STATS=off` (or `errors`) in `image/site/site.conf` of your own image, or in the
  settings the manager writes on a stick: nothing is ever sent (or only what went wrong) and the
  corner does not say it. `ANON_STATS` in `common.conf` holds from the moment a device has taken the central settings:
  a new device sends its first data before that, with *Full*.
- **The manager**: *Settings > General > Anonymous data for the project*.

When it is off, nothing is sent by itself. A device with no internet sends nothing and tries again at its next report.
