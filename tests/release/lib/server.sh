# The servers a scenario talks to, on the test machine: the device reaches them at 10.0.2.2. Sourced after common.sh.

# container_server NAME FOLDER: a container of the image of FOLDER listening on 3389; sets SRV_PORT (host) and SRV_CT
container_server() {
  docker build -q -t "$1" "$2" >/dev/null || notrun "the image $1 could not be built"
  SRV_CT=$(docker run -d -p 127.0.0.1::3389 "$1") || notrun "the container $1 did not start"
  CT+=("$SRV_CT")
  SRV_PORT=$(docker port "$SRV_CT" 3389/tcp | sed 's/.*://')
  need 60 "$1 listens" docker exec "$SRV_CT" sh -c 'grep -q ":0D3D .* 0A" /proc/net/tcp /proc/net/tcp6'
}
# rdp_server: a Linux desktop (xrdp); sets RDP_PORT and RDP_CT
rdp_server() {
  container_server otr-rt-xrdp "$LIB/xrdp"
  RDP_PORT=$SRV_PORT
  RDP_CT=$SRV_CT
}
# nla_server: a server that checks the password as Windows does; sets NLA_PORT
nla_server() {
  container_server otr-rt-nla "$LIB/nla"
  NLA_PORT=$SRV_PORT
}
# The session of tester on the Linux desktop is the xterm of its window manager: its pid
session_pid() { docker exec "$RDP_CT" pgrep -u tester xterm 2>/dev/null; }
rdp_session() { session_pid >/dev/null; }
# same_session PID: still that one, not another opened after it
same_session() { [ -n "$1" ] && [ "$(session_pid)" = "$1" ]; }
no_session() { absent "pgrep -u tester xterm" docker exec "$RDP_CT" sh -c; }

# smb_share FOLDER: FOLDER as the share \\10.0.2.2\otr. The port of SMB is one on the machine: one scenario at a time
smb_share() {
  exec 6>/tmp/otrrt-smb.lock
  flock -w 5400 6 || notrun "port 445 of the test machine stayed busy"
  docker build -q -t otr-rt-samba "$LIB/samba" >/dev/null || notrun "the samba image could not be built"
  SMB_CT=$(docker run -d -p 127.0.0.1:445:445 -v "$1":/share otr-rt-samba) ||
    notrun "port 445 of the test machine is taken"
  CT+=("$SMB_CT")
  need 60 "the share answers" bash -c '</dev/tcp/127.0.0.1/445'
}
# managed_disk FILE: the device belongs to a management folder: the credentials of the share and the key of the site
managed_disk() {
  disk_mount "$1"
  printf 'username=otr\npassword=Share-1234\n' | sudo -n tee "$S/mnt/etc/openthinrdp/smb.cred" >/dev/null
  sudo -n chmod 600 "$S/mnt/etc/openthinrdp/smb.cred"
  sudo -n install -m 644 "$S/key.asc" "$S/mnt/etc/openthinrdp/update-key.asc"
  disk_umount
}
managed_settings() { printf '%s\n' UPDATE_FROM=share 'MGMT_SHARE=\\10.0.2.2\otr'; }
