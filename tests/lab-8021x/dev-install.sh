#!/bin/bash
# Inside the thin client of the lab (d1x-dev), after lab.sh sync copied the rootfs in: what install.sh of an update does
# that matters here, the CAs of the lab as the CAs of the site, and the parts not under test as no-ops.
set -e
chown -R root:root /opt/openthinrdp /etc/systemd/system /etc/sudoers.d /etc/udev/rules.d 2>/dev/null || true
chmod 755 /opt/openthinrdp/*.sh
mkdir -p /etc/openthinrdp/ca /var/lib/openthinrdp /var/log/openthinrdp
touch /var/log/openthinrdp/events.log
id kiosk >/dev/null 2>&1 || useradd -m kiosk
cp /lab/pki/ca.crt /etc/openthinrdp/ca/lab-ca.crt
cp /lab/pki/rogue-ca.crt /etc/openthinrdp/ca/rogue-ca.crt
mv /opt/openthinrdp/run /opt/openthinrdp/run.real
printf '#!/bin/bash\n[[ $1 =~ ^(browser|schedule)$ ]] || exec "$0.real" "$@"\n' >/opt/openthinrdp/run
chmod 755 /opt/openthinrdp/run
# a device already on networkd, as every new installation is
echo "new lab" >/var/lib/openthinrdp/network
# no udev in a container: systemd never sees an adapter as a device, networkd sees that there is none from a read-only
# /sys
sed -i "/sys-subsystem-net-devices/d" /etc/systemd/system/openthinrdp-{dot1x,wifi}@.service
mount -o remount,ro /sys
systemctl daemon-reload
systemctl restart systemd-networkd
echo installed
