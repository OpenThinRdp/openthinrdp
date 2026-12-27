#!/bin/bash
# The network on systemd-networkd, for real: the switch from ifupdown, the return by itself, the settings, WireGuard.
# As root on a Linux host with docker. ONE privileged container with a network namespace of its own and no network: the
# "LAN" is a second namespace inside it. Nothing of the host's interfaces is touched.
set -eu
LAB=$(dirname "$(readlink -f "$0")")
REPO=$(readlink -f "$LAB/../..")
docker build -q -t otr-net-lab:test "$LAB" >/dev/null
docker rm -f otr-net-lab >/dev/null 2>&1 || true
trap '[ "${KEEP:-0}" = 1 ] || docker rm -f otr-net-lab >/dev/null' EXIT
# systemd-binfmt masked: started in a privileged container it empties the list of the host (no arm64 build after)
docker run -d --name otr-net-lab --hostname thin1 --privileged --network none --cgroupns=private -v "$REPO:/src:ro" \
  -v /dev/null:/etc/systemd/system/systemd-binfmt.service:ro \
  --tmpfs /run --tmpfs /run/lock otr-net-lab:test /lib/systemd/systemd >/dev/null
sleep 3
docker exec otr-net-lab bash /src/tests/net-lab/inside.sh
