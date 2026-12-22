# The Python programs of the thin client, run as they are: the VNC bridge of the remote screen (vncbridge.py) and the key made by
# the TPM (lib/signin-keygen.py). Sourced by run-tests.sh (ok, $OTR).
PD=$(mktemp -d)

# --- vncbridge.py: started against a stand-in for x11vnc, spoken to with raw WebSocket frames ------------------------
mkdir -p $PD/web/empty; echo '<html>viewer</html>' > $PD/web/index.html
cat > $PD/bridge.py <<'PY'
import base64, hashlib, os, socket, struct, subprocess, sys, threading, time
OTR, PD = sys.argv[1], sys.argv[2]
res = []
def check(name, cond): res.append(('OK ' if cond else 'BAD ') + name)
def free():
    s = socket.socket(); s.bind(('127.0.0.1', 0)); p = s.getsockname()[1]; s.close(); return p
# the stand-in for x11vnc: says RFB, keeps what it is sent, sends back what it is told to
got = bytearray(); conns = []
vs = socket.socket(); vs.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1); vs.bind(('127.0.0.1', 0)); vs.listen(8)
VPORT = vs.getsockname()[1]
def vnc_loop():
    while True:
        try: c, _ = vs.accept()
        except OSError: return
        conns.append(c); c.sendall(b'RFB 003.008\n')
        def rd(c=c):
            while True:
                try: d = c.recv(65536)
                except OSError: return
                if not d: return
                got.extend(d)
        threading.Thread(target=rd, daemon=True).start()
threading.Thread(target=vnc_loop, daemon=True).start()
LPORT = free()
br = subprocess.Popen(['python3', OTR + '/vncbridge.py', str(LPORT), str(VPORT), PD + '/web'], stderr=subprocess.PIPE)
for _ in range(50):
    try: socket.create_connection(('127.0.0.1', LPORT), timeout=1).close(); break
    except OSError: time.sleep(0.1)
KEY = 'dGhlIHNhbXBsZSBub25jZQ=='
def handshake(host=None, origin=None, key=KEY):
    s = socket.create_connection(('127.0.0.1', LPORT), timeout=5)
    h = 'GET / HTTP/1.1\r\nHost: %s\r\nUpgrade: websocket\r\nConnection: Upgrade\r\nSec-WebSocket-Key: %s\r\nSec-WebSocket-Version: 13\r\n' % (host or '127.0.0.1:%d' % LPORT, key)
    if origin: h += 'Origin: %s\r\n' % origin
    s.sendall((h + '\r\n').encode())
    buf = b''
    while b'\r\n\r\n' not in buf:
        d = s.recv(4096)
        if not d: break
        buf += d
    head, _, rest = buf.partition(b'\r\n\r\n')
    return s, head.decode(errors='replace'), rest
def mframe(op, data, fin=True, rsv=0, mask=b'\x01\x02\x03\x04'):
    n = len(data)
    b0 = (0x80 if fin else 0) | rsv | op
    if n < 126: head = struct.pack('>BB', b0, 0x80 | n)
    elif n < 65536: head = struct.pack('>BBH', b0, 0x80 | 126, n)
    else: head = struct.pack('>BBQ', b0, 0x80 | 127, n)
    return head + mask + bytes(c ^ mask[i & 3] for i, c in enumerate(data))
def read_frame(s, rest=b''):
    buf = bytearray(rest)
    def need(n):
        while len(buf) < n:
            d = s.recv(65536)
            if not d: raise EOFError
            buf.extend(d)
    need(2); op, n = buf[0] & 0x0F, buf[1] & 0x7F; o = 2
    if n == 126: need(4); n = struct.unpack('>H', bytes(buf[2:4]))[0]; o = 4
    elif n == 127: need(10); n = struct.unpack('>Q', bytes(buf[2:10]))[0]; o = 10
    need(o + n); return op, bytes(buf[o:o + n]), bytes(buf[o + n:])
def closed(s):
    s.settimeout(3)
    try:
        while True:
            if not s.recv(65536): return True
    except socket.timeout: return False
    except OSError: return True
first = None
# the handshake: the Sec-WebSocket-Accept of the example of RFC 6455, and the banner of x11vnc arriving as a binary frame
s, head, rest = handshake()
check('accept', '101' in head.split('\r\n')[0] and 's3pPLMBiTxaQ9kYGzzhZRbK+xOo=' in head)
op, data, rest = read_frame(s, rest)
check('banner', op == 2 and data == b'RFB 003.008\n')
# a masked frame goes to x11vnc unmasked, in the three length forms
for n, name in ((5, 'short'), (300, 'len126'), (70000, 'len127')):
    payload = bytes(range(256)) * (n // 256 + 1); payload = payload[:n]
    before = len(got); s.sendall(mframe(2, payload))
    for _ in range(50):
        if len(got) - before >= n: break
        time.sleep(0.1)
    check('frame-' + name, bytes(got[before:before + n]) == payload)
# what x11vnc sends comes back as one frame, also over 64 KB in the two parts it is read in
conns[-1].sendall(b'X' * 200)
op, data, rest = read_frame(s); check('to-browser', op == 2 and data == b'X' * 200)
# a ping is answered with a pong of the same payload
s.sendall(mframe(9, b'ping!')); op, data, rest = read_frame(s); check('pong', op == 10 and data == b'ping!'); s.close()
# a frame above the bound, one with a reserved bit and a fragment end the connection
s, _, _ = handshake(); s.sendall(struct.pack('>BBQ', 0x82, 0x80 | 127, 2 << 20) + b'\0\0\0\0'); check('huge-refused', closed(s))
s, _, _ = handshake(); s.sendall(mframe(2, b'abcd', rsv=0x40)); check('rsv-refused', closed(s))
s, _, _ = handshake(); s.sendall(mframe(2, b'abcd', fin=False)); check('fragment-refused', closed(s))
# when the browser leaves, the connection to x11vnc is closed at once (shutdown before close)
s, _, rest = handshake(); n0 = len(conns); time.sleep(0.5); mine = conns[-1]
s.sendall(mframe(8, b'')); s.close()
mine.settimeout(3)
try:
    while True:
        if not mine.recv(65536): fin = True; break
except socket.timeout: fin = False
except OSError: fin = True
check('vnc-closed-on-leave', fin)
# a Host that is not this machine (a rebound name) and an Origin of another site are refused; the tunnel's own port is fine
s, head, _ = handshake(host='evil.example:%d' % LPORT); check('foreign-host', ' 403 ' in head.split('\r\n')[0])
s, head, _ = handshake(origin='http://evil.example'); check('foreign-origin', ' 403 ' in head.split('\r\n')[0])
s, head, _ = handshake(host='localhost:%d' % (LPORT + 1), origin='http://localhost:%d' % (LPORT + 1)); check('tunnel-port-ok', ' 101 ' in head.split('\r\n')[0]); s.close()
# another page of the administrator's own machine (not the one the bridge served) is refused
s, head, _ = handshake(origin='http://127.0.0.1:%d' % (LPORT + 1)); check('other-local-origin', ' 403 ' in head.split('\r\n')[0])
# HEAD is checked like GET
def head_of(host):
    s = socket.create_connection(('127.0.0.1', LPORT), timeout=5)
    s.sendall(('HEAD / HTTP/1.0\r\nHost: %s\r\n\r\n' % host).encode()); d = b''
    while True:
        x = s.recv(4096)
        if not x: break
        d += x
    return d.decode(errors='replace').split('\r\n')[0]
check('head-foreign-host', ' 403 ' in head_of('evil.example'))
check('head-ok', ' 200 ' in head_of('127.0.0.1:%d' % LPORT))
# the viewer folder serves its page, never a list of a folder
def get(path):
    s = socket.create_connection(('127.0.0.1', LPORT), timeout=5)
    s.sendall(('GET %s HTTP/1.0\r\nHost: 127.0.0.1:%d\r\n\r\n' % (path, LPORT)).encode()); d = b''
    while True:
        x = s.recv(4096)
        if not x: break
        d += x
    return d.decode(errors='replace')
check('page', ' 200 ' in get('/').split('\r\n')[0] and 'viewer' in get('/'))
check('no-listing', ' 404 ' in get('/empty/').split('\r\n')[0])
# at most four viewers at a time: the fifth is refused (503)
time.sleep(1)
held = [handshake()[0] for _ in range(4)]
s5, head, _ = handshake(); check('viewer-cap', ' 503 ' in head.split('\r\n')[0])
for h in held: h.close()
br.terminate(); err = br.stderr.read().decode(); br.wait()
check('logged-refusals', 'refused a frame of' in err and 'refused a request (host or origin)' in err)
# with a token file: the path must carry ?token=<it>; wrong or short token is refused, a connection without one passes only with
# the Origin of the page the bridge served (an older manager); foreign pages are refused without counting, the fifth wrong
# token ends the bridge
open(PD + '/token', 'w').write('Tok_en-0123456789abcdefAB\n')
LP3 = free(); b3 = subprocess.Popen(['python3', OTR + '/vncbridge.py', str(LP3), str(VPORT), PD + '/web', PD + '/token'], stderr=subprocess.PIPE)
for _ in range(50):
    try: socket.create_connection(('127.0.0.1', LP3), timeout=1).close(); break
    except OSError: time.sleep(0.1)
LPORT = LP3
def hs_path(path, origin=None):
    s = socket.create_connection(('127.0.0.1', LP3), timeout=5)
    h = 'GET %s HTTP/1.1\r\nHost: 127.0.0.1:%d\r\nUpgrade: websocket\r\nConnection: Upgrade\r\nSec-WebSocket-Key: %s\r\nSec-WebSocket-Version: 13\r\n' % (path, LP3, KEY)
    if origin: h += 'Origin: %s\r\n' % origin
    s.sendall((h + '\r\n').encode()); d = b''
    while b'\r\n\r\n' not in d:
        x = s.recv(4096)
        if not x: break
        d += x
    return s, d.decode(errors='replace').split('\r\n')[0]
for _ in range(8): s, st = hs_path('/websockify', origin='http://evil.example'); s.close()
s, st = hs_path('/websockify?token=Tok_en-0123456789abcdefAB'); check('token-ok', ' 101 ' in st); s.close()
check('foreign-not-counted', b3.poll() is None)
s, st = hs_path('/websockify?token=Tok_en-0123456789abcdefAC'); check('token-wrong', ' 403 ' in st)
s, st = hs_path('/websockify'); check('token-missing-no-origin', ' 403 ' in st)
s, st = hs_path('/websockify', origin='http://127.0.0.1:%d' % LP3); check('token-missing-local-origin', ' 101 ' in st); s.close()
s, st = hs_path('/websockify', origin='http://evil.example'); check('token-missing-foreign-origin', ' 403 ' in st)
s, st = hs_path('/websockify?token=x'); check('token-short', ' 403 ' in st)
s, st = hs_path('/websockify?token='); check('token-empty', ' 403 ' in st or st == '')
s, st = hs_path('/websockify?token=y'); check('fifth-refused', ' 403 ' in st or st == '')
try: b3.wait(5); check('stops-after-5-refused', b3.returncode == 3)
except subprocess.TimeoutExpired: check('stops-after-5-refused', False); b3.kill()
LPORT = LP2 = None
# x11vnc not there: said on stderr, the browser's connection closed
LP2 = free(); b2 = subprocess.Popen(['python3', OTR + '/vncbridge.py', str(LP2), str(free()), PD + '/web'], stderr=subprocess.PIPE)
for _ in range(50):
    try: socket.create_connection(('127.0.0.1', LP2), timeout=1).close(); break
    except OSError: time.sleep(0.1)
LPORT = LP2; s, head, _ = handshake(); closed(s); b2.terminate(); e2 = b2.stderr.read().decode(); b2.wait()
check('x11vnc-down-logged', 'cannot reach x11vnc' in e2)
print('\n'.join(res))
PY
python3 -I $PD/bridge.py $OTR $PD > $PD/bridge.out 2> $PD/bridge.err
for n in accept banner frame-short frame-len126 frame-len127 to-browser pong huge-refused rsv-refused fragment-refused vnc-closed-on-leave foreign-host foreign-origin tunnel-port-ok other-local-origin head-foreign-host head-ok foreign-not-counted page no-listing viewer-cap logged-refusals x11vnc-down-logged token-ok token-wrong token-missing-no-origin token-missing-local-origin token-missing-foreign-origin token-short token-empty stops-after-5-refused; do
  ok "vncbridge: $n" 'grep -qx "OK $n" $PD/bridge.out || { cat $PD/bridge.err; false; }'
done
python3 $OTR/vncbridge.py >/dev/null 2>$PD/usage.err; r=$?
ok "vncbridge: without its three arguments it says how it is used and ends with 2, no traceback" '[ $r = 2 ] && grep -q "^usage: vncbridge.py" $PD/usage.err && ! grep -q Traceback $PD/usage.err'
ok "remote-screen.sh: prints a TOKEN of 24 characters of [A-Za-z0-9_-] written to a file of the one-time folder" 'grep -q "TK=\$(tr -dc .A-Za-z0-9_-. < /dev/urandom | head -c 24)" $OTR/remote-screen.sh && grep -q "echo \"TOKEN=\$TK\"" $OTR/remote-screen.sh'
# source check: the "run" mode is the unit of systemd, it cannot be run in the container. The bridge's errors are not
# thrown away: they are the unit's (the journal, which stays after the remote screen ended)
ok "remote-screen.sh: what the bridge says stays in the journal of the unit, not in a file the end deletes" 'grep -q "vncbridge.py\" 6080 5900 \"\$OTR/novnc\" \"\$RD/token\" >/dev/null &\$" $OTR/remote-screen.sh && ! grep -q "openthinrdp-remote-screen.log" $OTR/remote-screen.sh'
# the remote screen starts as root: the folder it writes into must be root's, so the kiosk account cannot plant a link in it
RS=$(mktemp -d); mkdir -p $RS/bin
for c in pgrep x11vnc systemd-run systemctl; do printf '#!/bin/bash\nexit 0\n' > $RS/bin/$c; done
# ss: the listeners of the ports, held by process 101 (RS_P6080) and 102 (RS_P5900); PROC says whose they are
cat > $RS/bin/ss <<'SS'
#!/bin/bash
echo "LISTEN 0 5 127.0.0.1:6080 0.0.0.0:* users:((\"python3\",pid=${RS_P6080:-101},fd=3))"
echo "LISTEN 0 5 127.0.0.1:5900 0.0.0.0:* users:((\"x11vnc\",pid=${RS_P5900:-102},fd=3))"
SS
mkdir -p $RS/proc/101 $RS/proc/102 $RS/proc/666
for i in 101 102; do echo "0::/system.slice/otr-remote-screen.service" > $RS/proc/$i/cgroup; done
echo "0::/user.slice/user-1000.slice/session-1.scope" > $RS/proc/666/cgroup
export OTR_PROC=$RS/proc
printf '#!/bin/bash\nprintf "%%s\\n" "$@" > '$RS'/systemd-run.args\n' > $RS/bin/systemd-run
chmod 755 $RS/bin/*; rm -rf /run/openthinrdp-rs
PATH=$RS/bin:$PATH $OTR/remote-screen.sh start > $RS/out 2>&1
ok "remote screen: the folder is root's (755), the files are the kiosk account's (600), its ports its own" '[ "$(stat -c %U:%a /run/openthinrdp-rs)" = root:755 ] && [ "$(stat -c %U:%a /run/openthinrdp-rs/vnc.pass)" = kiosk:600 ] && [ "$(stat -c %U:%a /run/openthinrdp-rs/token)" = kiosk:600 ] && grep -qx "PORT=6080" $RS/out'
ok "remote screen: the unit is started with the full path of the script" 'p=$(readlink -f $OTR/remote-screen.sh); grep -qx "$p" $RS/systemd-run.args && grep -qx "ExecStopPost=$p cleanup" $RS/systemd-run.args'
cp $OTR_CONF $RS/conf.was 2>/dev/null; echo REMOTE_CONSENT=ask >> $OTR_CONF
rsask(){ echo $1 > $RS/answer; rm -rf $RS/ask.args $RS/systemd-run.args /run/openthinrdp-rs; : > $OTR_EVENTS; PATH=$RS/bin:$PATH $OTR/remote-screen.sh start > $RS/out 2>&1; RSRC=$?; }
# the screens of the device: the answer of the question, no notice
printf '#!/bin/bash\n[[ "$*" == *"kiosk.screens.ask ask "* ]] || exit 0\nexit "$(cat %s/answer)"\n' $RS > $RS/bin/runuser; chmod 755 $RS/bin/runuser
rsask 0
ok "remote screen with consent: a yes starts it" '[ $RSRC = 0 ] && grep -q "^TOKEN=" $RS/out && [ -s $RS/systemd-run.args ] && grep -q "allowed by the user of the device" $OTR_EVENTS'
for a in 11:refused 70:"no answer" 1:refused 125:refused; do rsask ${a%%:*}
  ok "remote screen with consent: answer ${a%%:*} is a refusal: ERROR=REFUSED, exit 8, nothing started, no password written" '[ $RSRC = 8 ] && [ "$(cat $RS/out)" = "ERROR=REFUSED" ] && [ ! -e $RS/systemd-run.args ] && [ ! -e /run/openthinrdp-rs ] && grep -q "not allowed by the user of the device (${a#*:})" $OTR_EVENTS'
done
if [ -f $RS/conf.was ]; then cp $RS/conf.was $OTR_CONF; else rm -f $OTR_CONF; fi
rm -f $RS/bin/runuser; PATH=$RS/bin:$PATH $OTR/remote-screen.sh start > /dev/null 2>&1
$OTR/remote-screen.sh cleanup >/dev/null 2>&1
ok "remote screen: the cleanup removes the folder of the password" '[ ! -e /run/openthinrdp-rs ]'
# a program of somebody else on one of the ports (it would get the tunnel, the password and the token): not started
for c in "RS_P6080=666 6080" "RS_P5900=666 5900"; do
  env "${c% *}" PATH=$RS/bin:$PATH $OTR/remote-screen.sh start > $RS/out 2>&1; r=$?
  ok "remote screen: port ${c#* } held by a program that is not the remote screen: refused, nothing given" '[ $r = 7 ] && grep -q "^ERROR=did not start" $RS/out && ! grep -qE "^(PASSWORD|TOKEN)=" $RS/out'
done
printf '#!/bin/bash\n[ "$1" = is-active ] && exit 3\nexit 0\n' > $RS/bin/systemctl
PATH=$RS/bin:$PATH $OTR/remote-screen.sh start > $RS/out 2>&1; r=$?
ok "remote screen: the unit not active: refused also when the ports answer" '[ $r = 7 ] && ! grep -qE "^(PASSWORD|TOKEN)=" $RS/out'
unset OTR_PROC; $OTR/remote-screen.sh cleanup >/dev/null 2>&1; rm -rf $RS
rm -rf $RS

# --- lib/signin-keygen.py: what can be tested without a TPM -----------------------------------------------------------
python3 $OTR/lib/signin-keygen.py >/dev/null 2>$PD/k1.err; k1=$?
echo 1234 | python3 $OTR/lib/signin-keygen.py $PD/k.tss >/dev/null 2>$PD/k2.err; k2=$?
echo 0123456789abcdef0123456789abcdef | python3 $OTR/lib/signin-keygen.py $PD/nodir/k.tss >/dev/null 2>$PD/k3.err; k3=$?
echo 0123456789ABCDEF0123456789abcdef | python3 $OTR/lib/signin-keygen.py $PD/k.tss >/dev/null 2>$PD/k4.err; k4=$?
echo 0123456789abcdef0123456789abcdef | python3 $OTR/lib/signin-keygen.py $PD/k.tss >/dev/null 2>$PD/k5.err; k5=$?
ok "signin-keygen: the usage, a bad authorization (length, capitals) and an unwritable file are told as what they are, each ends with a code" '[ $k1 = 1 ] && grep -q "^usage: signin-keygen.py FILE" $PD/k1.err && [ $k2 = 1 ] && grep -q "32 hexadecimal" $PD/k2.err &&
  [ $k4 = 1 ] && grep -q "32 hexadecimal" $PD/k4.err && [ $k3 = 1 ] && grep -q "cannot write .*nodir/k.tss" $PD/k3.err && ! grep -q "TPM" $PD/k3.err'
ok "signin-keygen: with no TPM it ends with the reason, leaves no key file, and the file would have been made 0600 (umask 077 first)" '[ $k5 = 1 ] && [ ! -e $PD/k.tss ] && grep -q "missing\|did not make" $PD/k5.err &&
  grep -q "^os.umask(0o077)" $OTR/lib/signin-keygen.py'
ok "signin-key.sh: the wrapped key is 640 for the kiosk group only (FreeRDP of the kiosk reads it), no longer 644" '! grep -q "chmod 644 .*key.tss" $OTR/signin-key.sh && grep -q "chmod 640 \"\$SD/p/\$id.new/key.tss\"" $OTR/signin-key.sh'

P=/run/openthinrdp-update-progress; echo "2 9.9" > $P; updating; r1=$?; ( flock 6; sleep 3 ) 6>>$P & sleep 0.5; updating; r2=$?; rm -f $P
ok "common.sh updating: while a program holds the lock of the progress file, not for a file left by a power cut" '[ $r1 != 0 ] && [ $r2 = 0 ] || { echo "r1=$r1 r2=$r2"; false; }'

# rpi-qemu.sh wait-boot (the Raspberry Pi image booted in QEMU needs the built image: no CI runner has it, so the waiting is
# tested against a serial.log written here): the marker found ends it with 0, no marker in the time given is 1, a missing log too
RQ=$(mktemp -d); printf 'kernel messages\nDebian GNU/Linux 13 openthinrdp ttyAMA0\n\nopenthinrdp login: ' > $RQ/serial.log
ok "rpi-qemu.sh wait-boot: a login prompt on the serial log is a boot" 'POLL=1 bash /src/tests/rpi-qemu.sh wait-boot $RQ 10 | grep -q "^booted after"'
printf 'kernel messages\nstill starting\n' > $RQ/serial.log
ok "rpi-qemu.sh wait-boot: no boot marker in the time given is a failure, said" '! POLL=1 bash /src/tests/rpi-qemu.sh wait-boot $RQ 2 2>$RQ/err && grep -q "no boot marker" $RQ/err'
ok "rpi-qemu.sh wait-boot: a missing serial log is a failure, a marker of the caller is used" 'rm $RQ/serial.log; ! POLL=1 bash /src/tests/rpi-qemu.sh wait-boot $RQ 1 2>/dev/null && echo "up now" > $RQ/serial.log && BOOT_MARKER="up now" POLL=1 bash /src/tests/rpi-qemu.sh wait-boot $RQ 5 >/dev/null'
rm -rf $RQ
rm -rf $PD
