# The image of the network lab (run.sh): a device of the version before (ifupdown, dhcpcd) with systemd-resolved in a
# repository of its own, as the switch installs it, and no other source (the lab has no Internet)
FROM debian:trixie
ENV DEBIAN_FRONTEND=noninteractive
RUN apt-get update -qq && apt-get install -y -qq --no-install-recommends systemd systemd-sysv dbus ifupdown dhcpcd-base \
      iproute2 dnsmasq-base python3 wpasupplicant openssl procps e2fsprogs wireguard-tools apt-utils sudo >/dev/null && \
    mkdir /repo && cd /repo && apt-get download -qq systemd-resolved && apt-ftparchive packages . > Packages && \
    rm -rf /etc/apt/sources.list /etc/apt/sources.list.d/* && echo 'deb [trusted=yes] file:/repo ./' > /etc/apt/sources.list.d/lab.list && \
    apt-get update -qq
RUN systemctl mask systemd-udevd.service systemd-udevd-control.socket systemd-udevd-kernel.socket getty@tty1.service \
      console-getty.service networking.service >/dev/null && systemctl unmask networking.service
