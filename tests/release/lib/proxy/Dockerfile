# The proxy of a company: Squid that asks for NTLM (checked by Samba's ntlm_auth) or for "Basic", and, behind it, the
# websites of the scenario: github.com and openthinrdp.com are https.py inside this container (scenarios/proxy.sh).
FROM debian:trixie
RUN apt-get update && DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends squid winbind python3 openssl ca-certificates && rm -rf /var/lib/apt/lists/*
COPY start.sh /start.sh
CMD ["bash", "/start.sh"]
