#!/bin/bash
# SCHEME=ntlm|basic: the sign-in the proxy asks for. PROXY_USER, PROXY_PASSWORD, PROXY_DOMAIN: who passes.
# Only the names of the scenario and the mirrors of Debian pass: nothing of a test reaches the project.
set -euo pipefail
if [ "$SCHEME" = ntlm ]; then
  auth="auth_param ntlm program /usr/bin/ntlm_auth --helper-protocol=squid-2.5-ntlmssp --domain=$PROXY_DOMAIN --username=$PROXY_USER --password=$PROXY_PASSWORD
auth_param ntlm children 8"
else
  printf '%s:%s\n' "$PROXY_USER" "$(openssl passwd -apr1 "$PROXY_PASSWORD")" >/etc/squid/users
  auth="auth_param basic program /usr/lib/squid/basic_ncsa_auth /etc/squid/users
auth_param basic realm proxy"
fi
cat >/etc/squid/squid.conf <<CONF
$auth
http_port 3128
cache deny all
pid_filename /run/squid.pid
access_log stdio:/var/log/squid/access.log
shutdown_lifetime 1 seconds
# (Docker gives a container a billion descriptors, and Squid would set memory aside for each)
max_filedescriptors 4096
acl named dstdomain rdp.example.test github.com openthinrdp.com deb.debian.org security.debian.org
acl authed proxy_auth REQUIRED
http_access deny !named
http_access allow authed
http_access deny all
CONF
[ ! -f /certs/web.key ] || python3 -I /lib-https.py 443 /www /certs/web.crt /certs/web.key >/var/log/web.log 2>&1 &
exec squid --foreground -d 1
