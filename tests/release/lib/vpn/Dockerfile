# The VPN servers of the scenario vpn.sh: OpenVPN (TCP 1194) and WireGuard (UDP 51820), keys made at each start. Behind
# them 10.8.0.1 and 198.18.9.1 (of the range for tests: no network answers it), which the device reaches through the
# tunnel only.
FROM debian:trixie
RUN apt-get update && DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends openvpn wireguard-tools openssl iproute2 iputils-ping && rm -rf /var/lib/apt/lists/*
COPY serve.sh /serve.sh
CMD ["/bin/bash", "/serve.sh"]
