#!/bin/bash
# The files of the system owned by the kiosk account, given back to root (0.3.11, #239). Some ISOs were built from a
# cache of the Debian base system that a normal user had copied (uid 1000): about 8700 files of /etc, /usr and /var
# (crontab, nsswitch.conf, /usr/bin...) belonged to uid 1000, which on the device is the kiosk account, so the kiosk
# could change what root runs; and the copy had dropped the set-user-ID bits of su, passwd, mount... Every such file goes
# back to root, then the owners and modes the Debian packages give the few special ones. Runs as root from install.sh
# (every update), and does its work once: the system files of a device come from its ISO, and after that nothing gives
# one to the kiosk again (packages are installed by root), so a device that went through it once (fixed, or found
# clean) keeps a mark ($OTR_LIB/fix-owners-done) and is spared a find over the whole disk at every update.
. /opt/openthinrdp/lib/common.sh
D=$OTR_LIB/fix-owners-done
[ -f "$D" ] && exit 0
k=$(id -u "$OTR_KIOSK_USER" 2>/dev/null) || exit 0
L=$(mktemp); trap 'rm -f "$L"' EXIT
# what the kiosk owns by design: its home, its logs (events.log), the temporary and runtime folders
find / -xdev \( -path /home -o -path /proc -o -path /sys -o -path /dev -o -path /run -o -path /tmp -o -path /var/tmp \
  -o -path /media -o -path /mnt -o -path "$OTR_LOG" -o -path /var/lib/openthinrdp -o -path /etc/openthinrdp \) -prune \
  -o -uid "$k" -print0 2>/dev/null > "$L"
for d in /tmp /var/tmp; do [ "$(stat -c %u "$d" 2>/dev/null)" = "$k" ] && printf '%s\0' "$d" >> "$L"; done
n=$(tr -cd '\0' < "$L" | wc -c)
[ "$n" -gt 0 ] || { touch "$D"; exit 0; }
# the mark only when every file went back (one that could not is looked for again at the next update)
back=1; xargs -0 -r chown -h root:root < "$L" || back=
# the list read as it is (NUL-separated): no pipe, whose writer would complain when grep stops at the first match
# (systemd ignores SIGPIPE in a service, so tr wrote "write error: Broken pipe" into the log of the update)
was(){ grep -qzxF -- "$1" "$L"; }
# the special ones of the Debian base system (dpkg-deb -c of its packages, and what their scripts set)
for f in /usr/bin/chfn /usr/bin/chsh /usr/bin/gpasswd /usr/bin/mount /usr/bin/newgrp /usr/bin/passwd /usr/bin/su /usr/bin/umount; do
  was "$f" && [ -f "$f" ] && chmod 4755 "$f"
done
for f in /usr/bin/chage /usr/bin/expiry /usr/sbin/unix_chkpwd; do was "$f" && [ -f "$f" ] && chgrp shadow "$f" && chmod 2755 "$f"; done
was /var/mail && chown root:mail /var/mail && chmod 2775 /var/mail
was /var/spool/cron/crontabs && chown root:crontab /var/spool/cron/crontabs && chmod 1730 /var/spool/cron/crontabs
for f in /var/log/wtmp /var/log/btmp /var/log/lastlog; do was "$f" && chown root:utmp "$f"; done
# and the overrides dpkg keeps (crontab, ssh-agent...): set again as recorded
dpkg-statoverride --list 2>/dev/null | while read -r u g m p; do
  was "$p" && [ -e "$p" ] && chown "$u:$g" "$p" && chmod "$m" "$p"
done
ev "system files owned by the kiosk account given back to root: $n (ISO built from a copied cache)"
[ -n "$back" ] && touch "$D"
