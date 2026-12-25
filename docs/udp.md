# RDP over UDP: why Remote Desktop freezes on Wi-Fi and VPN, and the fix

**Remote Desktop slow, laggy or freezing on Wi-Fi, a VPN or a busy line?** Most often the session is running over
TCP. Windows' own client switches to UDP; the Linux clients based on a released FreeRDP do not. OpenThinRDP does.

Windows sends Remote Desktop graphics over UDP when the client supports MS-RDPEMT/RDPEUDP. Over TCP a busy
server or a lossy line makes the screen fall behind: every lost packet holds up everything after it. Over UDP
the server measures the line and lowers frame rate and quality instead, so the session stays responsive.

The UDP transport is part of FreeRDP since [pull request #13608](https://github.com/FreeRDP/FreeRDP/pull/13608),
which came out of this project, but upstream ships it switched off. OpenThinRDP ships FreeRDP with it switched on,
so it works out of the box.

## What travels over UDP

With the UDP transport Windows moves the dynamic virtual channels onto the reliable UDP tunnel (with Soft-Sync):
graphics, USB redirection, audio, camera, input and the other dynamic channels. The static channels stay on the
TCP connection: clipboard, drive redirection (smart cards and serial ports included) and printing. The TCP
connection also carries sign-in and licensing and is always needed, also with `TRANSPORT=udp`: if it drops, the
session drops.

A USB stick passed whole over the UDP tunnel moved 1 GiB each way and 4000 small files each way, all with the
same SHA-256 at both ends.

## Modes

`TRANSPORT`, per device or for all of them (settings dialog, central settings, manager):

| Value | Behaviour |
|---|---|
| `auto` (default) | UDP, TCP when UDP is blocked. When the UDP tunnel breaks down during a session while the computer still answers, the device uses TCP until it restarts |
| `udp` | UDP only. A connection without UDP 10 s after its window is up is closed and opened again; after 3 in a row the device shows "UDP not available". For networks where UDP is known to work, and for testing |
| `tcp` | TCP only |

The kiosk runs FreeRDP with `/network:auto` for `auto` and `udp`, and with `/network:lan -multitransport` for `tcp`. It does
not use `/auto-reconnect`: when FreeRDP's own reconnection fails it exits with the same code as an
administrator disconnect, and the device would stop. The kiosk reopens the session itself instead.

The `status\<hostname>.txt` line `TRANSPORT=auto (in use: udp)` shows what the session really uses.

## Server side

Nothing to install. UDP must be allowed:

- Group Policy *Computer Configuration > Administrative Templates > Windows Components > Remote Desktop Services
  > Remote Desktop Session Host > Connections > Select RDP transport protocols*: not configured, or "Use both
  UDP and TCP".
- UDP port 3389 open on the session hosts (Windows opens it by default) and on any firewall in between. The
  broker does not need it: it only redirects.

## On a lossy line

Loss emulated with netem on the thin client, on the traffic from the virtual machine only, raised step by step
until the session gave up. Windows 11 VDI behind the broker, full-screen
load that changes every pixel at 30 frames per second; frame rate and loss as reported by the server; 90-120 s per
step.

| packets lost | OpenThinRDP over UDP | TCP, same line and load |
|---|---|---|
| 0% | 15-21 fps | not measured |
| 5% | not measured | 7-12 fps |
| 10% | not measured | 6 fps |
| 20% | not measured | **0.6 fps**, the screen barely moves |
| 30% | not measured | 0.2 fps, 26 frames a second dropped by the server |
| 50% | **19-21 fps** | not measured (already at 0.2 fps with 30%) |
| 60% | 14-21 fps | not measured |
| **70%** | **18-19 fps**\*\* | not measured |
| 80% | 4 fps, then the tunnel gives up after 18 s | not measured |

\*\* With the FreeRDP of OpenThinRDP 0.1.5 (no 1 s freeze at every wrap of the channel sequence; 9-13 fps
before). At 70% the first thing to give up is the TCP connection that RDP keeps beside the UDP tunnel: after
20 s without an acknowledgement (`/timeout`, set by the kiosk) it ends the session, which happened once after
100 s and not in another run of 150 s.

On UDP no frame was dropped by the server for network reasons up to 70%. A session opened when the line is
already bad is set up over UDP too.

**Measure it on your network:** these numbers come from one environment (Dell OptiPlex 3000 Thin Client, Windows 11 VDI on Hyper-V behind an
RD Connection Broker), one kind of load, loss emulated with netem on the client. The method and the scripts are
in [tests/udp-bench](../tests/udp-bench/README.md): numbers from other networks and servers are very welcome.

Over TCP every lost packet holds up everything behind it until it is resent; over UDP the lost packets are resent
while the rest of the stream goes on. Getting there took a fix to the UDP transport: after the channel sequence
wrapped, an unsigned difference went below zero, the client believed the stream had been stuck for ages and
ended the connection within 1-25 seconds of the loss starting. We reported it with a fix in the pull request; its
author fixed the root cause there (the client now skips channel sequence 0 like Windows does).

## The FreeRDP in the image

`image/freerdp/freerdp.conf` names the exact source: branch
[`otr-3.34.2`](https://github.com/Ceschi-ops/FreeRDP/tree/otr-3.34.2) of a FreeRDP fork, which is the **FreeRDP 3.34.2**
release with commits of ours on top, each with its own description: the options of the webcam channel, what signing
in with a PIN or a badge needs, and how the session goes, told to the kiosk. The UDP transport is in FreeRDP itself since 3.33, switched off by default; the
packages of OpenThinRDP switch it on.

What came out of our tests is in that release too: no false "stream is stuck" on lossy lines (see above), ten SYN
attempts instead of four, reconnecting through the broker after its one-time token, `/network` applied before the other
options ([#13748](https://github.com/FreeRDP/FreeRDP/pull/13748)), the microphone that keeps capturing when only the bit
rate changes ([#13751](https://github.com/FreeRDP/FreeRDP/pull/13751)), the USB fixes #13674 and #13679, two quick presses
of the same key ([#14380](https://github.com/FreeRDP/FreeRDP/pull/14380)) and the start of a sound without gaps
([#14379](https://github.com/FreeRDP/FreeRDP/pull/14379)).

The packages are built by `image/freerdp/build-debs.sh` (Debian's trixie-backports packaging, with
`-DWITH_RDPEUDP=ON`). The image build downloads the prebuilt ones from the release named in `freerdp.conf`
and checks them against `image/freerdp/SHA256SUMS`, or builds them when that file is missing. To use Debian's
FreeRDP instead (TCP only), set `FREERDP_FROM=backports` in `build.conf`.

## Reporting

Problems with UDP itself (a session that freezes, drops, falls back to TCP) are worth reporting to
[FreeRDP](https://github.com/FreeRDP/FreeRDP/issues), with:

- the FreeRDP log of the session (`/run/openthinrdp/kiosk/kiosk.log` on the device; for a session that dropped,
  `kiosk.log.prev` next to it; after a shutdown `/var/log/openthinrdp/last-session.log`) and the events (`status\<hostname>-events.log` in the management folder: the DROPPED
  event ends with FreeRDP's last error);
- what the network was doing (Wi-Fi, VPN, loss), and the Windows version of the session host.

Problems with the kiosk or the image: issues in this repository.
