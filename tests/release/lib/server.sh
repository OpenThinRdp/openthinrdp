# The servers a scenario talks to, on the test machine: the device reaches them at 10.0.2.2. Sourced after common.sh.

# rdp_server: a container with xrdp; sets RDP_PORT (host) and RDP_CT
rdp_server(){
  docker build -q -t otr-rt-xrdp "$LIB/xrdp" >/dev/null || notrun "the xrdp image could not be built"
  RDP_CT=$(docker run -d -p 127.0.0.1::3389 otr-rt-xrdp) || notrun "the xrdp container did not start"
  CT+=("$RDP_CT")
  RDP_PORT=$(docker port "$RDP_CT" 3389/tcp | sed 's/.*://')
  need 60 "xrdp listens" docker exec "$RDP_CT" sh -c 'grep -q ":0D3D .* 0A" /proc/net/tcp /proc/net/tcp6'
}
rdp_session(){ docker exec "$RDP_CT" pgrep -u tester xterm >/dev/null 2>&1; }
