# A Linux desktop behind RDP for the session scenarios: user tester, its session shows one big word to read on screen.
FROM debian:trixie
RUN apt-get update && DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends xrdp xorgxrdp xterm xfonts-base fonts-dejavu-core openbox dbus-x11 ssl-cert procps && rm -rf /var/lib/apt/lists/*
RUN useradd -m -s /bin/bash tester && echo 'tester:Prova-0300!' | chpasswd && adduser xrdp ssl-cert \
 && printf '%s\n' "xterm -geometry 30x4+40+40 -fa 'DejaVu Sans Mono' -fs 32 -e 'echo OTR-SESSION-OK; exec sleep infinity' &" 'exec openbox-session' > /home/tester/.xsession \
 && chown tester: /home/tester/.xsession
CMD ["/bin/sh", "-c", "/usr/sbin/xrdp-sesman && exec /usr/sbin/xrdp --nodaemon"]
