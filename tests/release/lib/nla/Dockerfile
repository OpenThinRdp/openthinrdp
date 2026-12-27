# A server that asks for the password before the session (NLA, as Windows does), for the wrong password: xrdp asks
# inside its own screen, where the device cannot know. User tester, password Prova-0300!
FROM debian:trixie
RUN apt-get update && DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends freerdp3-shadow-x11 winpr3-utils xvfb xauth && rm -rf /var/lib/apt/lists/*
RUN winpr-hash3 -u tester -p 'Prova-0300!' -f sam > /etc/sam && grep -q tester /etc/sam
CMD ["/bin/sh", "-c", "Xvfb :1 -screen 0 1280x800x24 & i=0; while [ ! -e /tmp/.X11-unix/X1 ] && [ $i -lt 100 ]; do sleep 0.1; i=$((i+1)); done; DISPLAY=:1 exec freerdp-shadow-cli3 /port:3389 /sam-file:/etc/sam /sec:nla"]
