# Debian 13 with what builds FreeRDP (as image/freerdp/inside-debs.sh does) and what the tests drive it with
FROM debian:trixie
RUN echo "deb http://deb.debian.org/debian trixie-backports main" >/etc/apt/sources.list.d/bp.list \
  && echo "deb-src http://deb.debian.org/debian trixie-backports main" >>/etc/apt/sources.list.d/bp.list \
  && apt-get update -qq \
  && export DEBIAN_FRONTEND=noninteractive \
  && apt-get install -y -qq --no-install-recommends ninja-build ccache cmake g++ xvfb xdotool x11-xkb-utils xkb-data \
    openssl iptables iproute2 python3 ca-certificates >/dev/null \
  && apt-get build-dep -y -qq --no-install-recommends -t trixie-backports freerdp3 >/dev/null
