# Scripts of the site

A script of yours that the devices run when they are ready, when a session opens, when it is over, or when a job says
so. From OpenThinRDP 0.5.0.

## Where a script is

- **In the management folder**: `config\scripts\<name>.sh`, the name 1 to 40 letters, digits, `-` or `_`, at most
  64 KB. It is taken **only with [signed configuration](management.md#signed-configuration)**
  (`CONFIG_SIGNED=required`): signed with the key of the site and listed in the signed manifest, under that name, so
  nobody can rename it or put an older version back. The device keeps its own copy in
  `/var/lib/openthinrdp/scripts/` and runs that one, never the file on the share. Removed from the folder, it is
  removed from the device.
- **Without a manager**: `/etc/openthinrdp/scripts/<name>.sh`, owned by root and writable by nobody else (the folder
  too). With the same name in both places, the one of the management folder is used.

## When it runs

| Setting | Runs |
|---|---|
| `SCRIPT_START` | once at every start of the device, when it is ready |
| `SCRIPT_SESSION` | when a session is open (not again at an automatic reconnection) |
| `SCRIPT_END` | when the session is over, whatever the reason; not when the device is switched off with it open |

The value is the name without `.sh`. The settings are those of the site, of a group or of one device, as all the
others; they are never changed from the settings page of a device.

A [scheduled job](manager.md#scheduled-jobs) with the action `script` runs one at a time of its own, also with a
session open: in `config\jobs.conf` the action is `script` and the text is the name.

## How it runs

It runs with `/bin/sh`, as the kiosk account (the one of the screen, which has the sound), in a unit of its own that
nothing waits for. Two lines of its head change that. The head is the lines at the very start of the file with `#` in
their first column: the first line without, an empty one too, ends it.

```sh
# run-as: root
# timeout: 120
```

`run-as: root` gives it the whole device. `timeout` is in seconds: 60 without the line, at most 900. At the end of its
time it is stopped, and so is whatever it left running. Its memory and the number of its processes are limited. The
same event does not start it again while it is still running.

It is given:

| Variable | What |
|---|---|
| `OTR_EVENT` | `start`, `session`, `end` or `job` |
| `OTR_USER` | the user of the session, as typed at the device (`session` and `end`) |
| `OTR_COMPUTER` | the computer of the session (`session` and `end`) |
| `OTR_CODE` | the exit code of FreeRDP (`end` only) |

Never a password. `OTR_USER` comes from the screen of the device: a name with a character that means something to a
shell is left empty, and a script still writes it between quotes (`"$OTR_USER"`).

## What it did

The events of the device say when it started, its exit code and how long it took, or that it was stopped at its time,
or why it was refused; then the last 20 lines it wrote (2 KB at most). **Whatever a script writes goes into the events,
which the manager reads: never let it write a password or a key.** The status of the device has, for each event, the
name, the code and the time of the last run (`124` = stopped at its time).

## Examples

The microphone and the speakers at the level you want, at every session (as the kiosk account):

```sh
#!/bin/sh
wpctl set-volume @DEFAULT_AUDIO_SOURCE@ 100%
wpctl set-volume @DEFAULT_AUDIO_SINK@ 80%
```

Tell a server of yours that a session is over (the address is an example):

```sh
#!/bin/sh
# timeout: 20
python3 - <<'PY'
import os, urllib.parse, urllib.request

said = {k: os.environ.get(k, "") for k in ("OTR_EVENT", "OTR_USER", "OTR_CODE")}
urllib.request.urlopen("http://server.example.com/thin?" + urllib.parse.urlencode(said), timeout=10)
PY
```
