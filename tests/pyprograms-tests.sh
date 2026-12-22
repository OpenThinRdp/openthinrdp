# The Python programs of the thin client, run as they are: the VNC bridge of the remote screen (vncbridge.py), the badge
# reader (lib/badge.py), the key made by the TPM (lib/signin-keygen.py), the background of X (background.py) and the
# screens of ui.py (its modes, its arguments, its Wi-Fi helpers). Sourced by run-tests.sh (ok, $OTR).
apt-get install -y -qq --no-install-recommends xvfb xdotool procps python3-gi python3-gi-cairo gir1.2-gtk-3.0 adwaita-icon-theme fonts-dejavu-core >/dev/null 2>&1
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
# REMOTE_CONSENT=ask: the question to the user of the device (ui.py ask, a stand-in runuser answering), and only a yes (0)
# starts the unit; no (11), no answer (70) or a question that could not be shown = refused, nothing started or written
printf '#!/bin/bash\ncase "$*" in *"ui.py ask "*) echo "$*" > %s/ask.args; exit $(cat %s/answer) ;; esac\nexit 0\n' $RS $RS > $RS/bin/runuser; chmod 755 $RS/bin/runuser
cp $OTR_CONF $RS/conf.was 2>/dev/null; echo REMOTE_CONSENT=ask >> $OTR_CONF
rsask(){ echo $1 > $RS/answer; rm -rf $RS/ask.args $RS/systemd-run.args /run/openthinrdp-rs; : > $OTR_EVENTS; PATH=$RS/bin:$PATH $OTR/remote-screen.sh start > $RS/out 2>&1; RSRC=$?; }
rsask 0
ok "remote screen with consent: the question on the screen, and a yes starts it" '[ $RSRC = 0 ] && grep -q "ui.py ask .*--timeout=60" $RS/ask.args && [ -s $RS/systemd-run.args ] && grep -qx "PORT=6080" $RS/out && grep -q "allowed by the user" $OTR_EVENTS'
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

# --- lib/badge.py: the events, the file, the readers ------------------------------------------------------------------
cat > $PD/badge.py <<'PY'
import importlib.util, os, struct, sys, tempfile
OTR, PD = sys.argv[1], sys.argv[2]
sp = importlib.util.spec_from_file_location('badge', OTR + '/lib/badge.py'); b = importlib.util.module_from_spec(sp); sp.loader.exec_module(b)
res = []
def check(name, cond): res.append(('OK ' if cond else 'BAD ') + name)
def ev(*codes, value=1): return b''.join(struct.pack('llHHi', 0, 0, 1, c, value) for c in codes)
# 1 2 3 4 Enter, a short number (dropped), letters and the keypad, a key release (ignored), more than 64 keys (cut at 64)
buf = []; check('feed-digits', b.feed(buf, ev(2, 3, 4, 5, 28)) == ['1234'])
check('feed-short-dropped', b.feed(buf, ev(2, 3, 28)) == [] and buf == [])
check('feed-letters-keypad', b.feed(buf, ev(30, 48, 79, 80, 96)) == ['ab12'])
check('feed-release-ignored', b.feed(buf, ev(2, 3, 4, 5, 28, value=0)) == [] and buf == [])
check('feed-split-reads', b.feed(buf, ev(2, 3)) == [] and b.feed(buf, ev(4, 5, 28)) == ['1234'])
check('feed-cut-at-64', len(b.feed(buf, ev(*([2] * 70), 28))[0]) == 64)
# the file: mode 600, replaced whole, nothing left beside it, a link planted at the old fixed name not followed
d = tempfile.mkdtemp(dir=PD); f = d + '/badge.tap'; target = d + '/target'; open(target, 'w').write('keep')
os.symlink(target, f + '.new')
b.write(f, '12345678'); check('write-content', open(f).read() == '12345678\n')
check('write-mode-600', oct(os.stat(f).st_mode & 0o777) == '0o600')
check('write-no-leftover', sorted(os.listdir(d)) == ['badge.tap', 'badge.tap.new', 'target'])
check('write-link-not-followed', open(target).read() == 'keep')
b.write(f, '87654321'); check('write-replaces', open(f).read() == '87654321\n')
try: b.write(d + '/nodir/badge.tap', '1234'); check('write-error-raised', False)
except OSError: check('write-error-raised', True)
# the readers: by USB id, else by name, a keyboard with a reader in it never by its name
sysd = d + '/sys'
def dev(n, vid, pid, name):
    p = '%s/event%d/device' % (sysd, n); os.makedirs(p + '/id')
    for k, v in (('id/vendor', vid), ('id/product', pid), ('name', name)): open(p + '/' + k, 'w').write(v + '\n')
dev(0, '1111', '2222', 'Sycreader RFID Reader'); dev(1, '046d', 'c31c', 'Logitech USB Keyboard'); dev(2, '0c2e', '0200', 'Honeywell scanner')
dev(3, '3333', '4444', 'Combo ID card keyboard'); dev(4, '5555', '6666', 'Reader 13.56MHz'); dev(5, '7777', '8888', 'Thing 13.56')
check('readers-by-name', b.readers(set(), sysd) == ['/dev/input/event0', '/dev/input/event4'])
check('readers-by-id', b.readers({'0c2e:0200'}, sysd) == ['/dev/input/event2'])
check('readers-by-id-keyboard-ok', b.readers({'3333:4444'}, sysd) == ['/dev/input/event3'])
# main(): the reader is taken (EVIOCGRAB) and its badge goes to the file; a reader another program holds is closed again, not kept
class Stop(Exception): pass
def run_main(grab_fails):
    r, w = os.pipe(); calls = {'grab': 0, 'closed': []}; f2 = d + '/main.tap'
    if not grab_fails: os.write(w, ev(2, 3, 4, 5, 28))
    def fioctl(fd, req, arg):
        calls['grab'] += 1
        if grab_fails: raise OSError('busy')
    realclose = os.close
    def fclose(fd): calls['closed'].append(fd); realclose(fd)
    def fsel(rl, wl, xl, t):
        if grab_fails or calls.get('looped'): raise Stop()
        calls['looped'] = 1; return (rl, [], [])
    realopen = os.open
    def fopen(p, *a): return r if p == '/dev/input/fake' else realopen(p, *a)
    b.readers = lambda ids, sysdir='/sys/class/input': ['/dev/input/fake']
    b.os.open = fopen; b.fcntl.ioctl = fioctl; b.os.close = fclose; b.select.select = fsel
    b.time.sleep = lambda s: (_ for _ in ()).throw(Stop())
    sys.argv = ['badge.py', f2]
    try: b.main()
    except Stop: pass
    return calls, f2
try:
    c, f2 = run_main(True); check('main-grab-failed-closed', c['grab'] == 1 and len(c['closed']) == 1 and not os.path.exists(f2))
except Exception as e: check('main-grab-failed-closed', False); print('main test:', repr(e), file=sys.stderr)
try:
    c, f2 = run_main(False); check('main-grab-and-badge', c['grab'] == 1 and os.path.exists(f2) and open(f2).read() == '1234\n')
except Exception as e: check('main-grab-and-badge', False); print('main test:', repr(e), file=sys.stderr)
print('\n'.join(res))
PY
python3 -I $PD/badge.py $OTR $PD > $PD/badge.out 2> $PD/badge.err
for n in feed-digits feed-short-dropped feed-letters-keypad feed-release-ignored feed-split-reads feed-cut-at-64 write-content write-mode-600 write-no-leftover write-link-not-followed write-replaces write-error-raised readers-by-name readers-by-id readers-by-id-keyboard-ok main-grab-failed-closed main-grab-and-badge; do
  ok "badge.py: $n" 'grep -qx "OK $n" $PD/badge.out || { cat $PD/badge.err; false; }'
done
ok "badge.py: a number that cannot be written is said on stderr and the reader goes on; kiosk-signin.sh keeps that text" 'grep -q "cannot write %s" $OTR/lib/badge.py && grep -qF '\''badge.py" "$BADGE_TAP" -- "${idsa[@]}" >/dev/null 2>>"$OTR_KRUN/badge.log"'\'' $OTR/lib/kiosk-signin.sh'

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

# --- background.py, more -----------------------------------------------------------------------------------------------
Xvfb :39 -screen 0 400x300x16 -nolisten tcp >/dev/null 2>&1 & PX16=$!
Xvfb :40 -screen 0 800x300x24 -nolisten tcp >/dev/null 2>&1 & PX2=$!
for _ in $(seq 100); do [ -e /tmp/.X11-unix/X39 ] && [ -e /tmp/.X11-unix/X40 ] && break; sleep 0.1; done
DISPLAY=:39 OTR_BG_PNG=$PD/b16.png python3 $OTR/background.py '#0000ff' '#00ff00' 2>/dev/null; r16=$?
ok "background: an X that is not 24-bit colour (16) gives exit 2 and draws nothing" '[ $r16 = 2 ] && [ ! -e $PD/b16.png ]'
python3 -c 'import cairo, sys; s = cairo.ImageSurface(cairo.FORMAT_RGB24, 40, 20); s.write_to_png(sys.argv[1])' $PD/pic.png
DISPLAY=:40 python3 $OTR/background.py '#0000ff' '#00ff00' /nonexistent.png 2> $PD/bgpic.err; r=$?
ok "background: a picture that cannot be read is said on stderr in one line and the gradient is drawn all the same (exit 0)" '[ $r = 0 ] && [ "$(wc -l < $PD/bgpic.err)" = 1 ] && grep -q "cannot read the picture /nonexistent.png" $PD/bgpic.err'
for w in inf nan 1e999; do
  t0=$(date +%s%N); DISPLAY=:41 OTR_BG_WAIT=$w timeout 20 python3 $OTR/background.py '#000000' '#000000' 2>/dev/null; r=$?; t1=$(( ($(date +%s%N) - t0) / 1000000 ))
  ok "background: OTR_BG_WAIT=$w is no wait at all (exit 1 with no X, not a loop for ever)" '[ $r = 1 ] && [ $t1 -lt 8000 ]'
done
mkdir -p /var/tmp/bgcheck; rm -f /var/tmp/bgcheck/x.png /tmp/bgpng-ok.png
DISPLAY=:40 OTR_BG_PNG=/var/tmp/bgcheck/x.png python3 $OTR/background.py '#0000ff' '#00ff00' 2>/dev/null
DISPLAY=:40 OTR_BG_PNG=/tmp/bgpng-ok.png python3 $OTR/background.py '#0000ff' '#00ff00' 2>/dev/null
ok "background: the test PNG is written under /tmp only, not to any path the environment names" '[ ! -e /var/tmp/bgcheck/x.png ] && [ -s /tmp/bgpng-ok.png ]'
kill $PX16 $PX2 2>/dev/null; wait $PX16 $PX2 2>/dev/null
ok "background: when X cannot make the image it ends with 3 (no crash on a NULL image)" 'grep -q "^if not img: sys.exit(3)" $OTR/background.py'

# --- ui.py: the arguments, the helpers and the modes as a person uses them -------------------------------------------
timeout 10 python3 $OTR/ui.py mesage --heading=x >/dev/null 2>$PD/mode.err; r=$?
ok "ui.py: a mode that does not exist (misspelled) ends with 2, it does not fall through to the sign-in card" '[ $r = 2 ] && grep -q "unknown mode mesage" $PD/mode.err'
cat > $PD/uifn.py <<'PY'
import ast, math, os, subprocess, sys, tempfile, threading, time
OTR, PD = sys.argv[1], sys.argv[2]
tree = ast.parse(open(OTR + '/ui.py').read())
want = {'timeout_seconds', 'wifi_forget', 'wifi_connect', 'wifi_password_ok', 'wifi_forget_key', 'update_running', 'update_progress'}
consts = {'WIFI_DEADLINE', 'PROGRESS_FILE'}
body = [n for n in tree.body if (isinstance(n, ast.FunctionDef) and n.name in want) or
        (isinstance(n, ast.Assign) and any(getattr(t, 'id', None) in consts for t in n.targets))]
ns = {'math': math, 'os': os, 'select': __import__('select'), 'subprocess': subprocess, 'sys': sys, 'threading': threading, 'time': time}
exec(compile(ast.Module(body, []), 'ui.py', 'exec'), ns)
res = []
def check(name, cond): res.append(('OK ' if cond else 'BAD ') + name)
t = ns['timeout_seconds']
check('timeout-parse', t('') == 0.0 and t('2.5') == 2.5 and t('7') == 7.0 and t('abc') == 5.0 and t('inf') == 5.0 and t('nan') == 5.0 and t('-3') == 5.0)
ok = ns['wifi_password_ok']
check('wpa-password', ok('12345678') and ok('x' * 63) and not ok('x' * 64) and not ok('short') and not ok('pässwörd1') and not ok('with\ttab12') and not ok('ünïcode' * 2))
k = ns['wifi_forget_key']
check('forget-keys', k('result notpersonal') == 'notpersonal' and k('result pin') == 'pin' and k('result busy') == 'busy' and k('result error') == 'error' and k('') == 'error' and k('result zzz') == 'error')
def script(name, text):
    p = '%s/%s' % (PD, name); open(p, 'w').write('#!/bin/bash\n' + text); os.chmod(p, 0o755); return [p]
check('forget-error-not-busy', ns['wifi_forget'](['/nonexistent/wifi.sh'], 'Net', '1234') == 'result error')
check('forget-notpersonal', ns['wifi_forget'](script('fnp.sh', 'read s; read p; echo "result notpersonal"\n'), 'Net', '1234') == 'result notpersonal')
check('connect-error-not-timeout', ns['wifi_connect'](['/nonexistent/wifi.sh'], 'Net', 'password1', '', lambda s: None) == 'result error')
steps = []
r = ns['wifi_connect'](script('c1.sh', 'read a; read b; read c; echo "step stop"; echo "result ok 1.2.3.4"\n'), 'Net', 'password1', '', steps.append)
check('connect-ok', r == 'result ok 1.2.3.4' and steps == ['stop'])
check('connect-ends-without-reading', ns['wifi_connect'](script('c2.sh', 'echo "result wrongkey"\n'), 'Net', 'password1', '', lambda s: None) == 'result wrongkey')
# a wifi.sh that prints a step and then neither prints nor ends: stopped at the deadline, the answer is the timeout
ns['WIFI_DEADLINE'] = 1; t0 = time.time()
r = ns['wifi_connect'](script('c3.sh', 'read a; read b; read c; echo "step stop"; sleep 60\n'), 'Net', 'password1', '', steps.append)
check('connect-deadline', r == 'result timeout' and time.time() - t0 < 15)
# the update test: a process with that command line counts, one that only mentions it does not
subprocess.Popen(['bash', '-c', 'exec -a "/bin/bash /opt/openthinrdp/auto-update.sh install" sleep 30'])
subprocess.Popen(['sleep', '30', '/opt/openthinrdp/auto-update.sh install'])
time.sleep(1); ns['PROGRESS_FILE'] = PD + '/none'
check('update-running-real', ns['update_running']() is True)
subprocess.run(['pkill', '-f', '^/bin/bash /opt/openthinrdp/auto-update.sh install'])
time.sleep(1)
check('update-running-mention-not', ns['update_running']() is False)
subprocess.run(['pkill', '-f', 'sleep 30']); subprocess.run(['pkill', '-f', 'sleep 60'])
print('\n'.join(res))
PY
python3 -I $PD/uifn.py $OTR $PD > $PD/uifn.out 2> $PD/uifn.err
for n in timeout-parse wpa-password forget-keys forget-error-not-busy forget-notpersonal connect-error-not-timeout connect-ok connect-ends-without-reading connect-deadline update-running-real update-running-mention-not; do
  ok "ui.py helpers: $n" 'grep -qx "OK $n" $PD/uifn.out || { cat $PD/uifn.err; false; }'
done
( . $OTR/lib/common.sh; bash -c 'exec -a "/bin/bash /opt/openthinrdp/auto-update.sh install" sleep 5' & sleep 1; updating ) ; r1=$?
pkill -f "^/bin/bash /opt/openthinrdp/auto-update.sh install"; sleep 1
( . $OTR/lib/common.sh; bash -c 'sleep 5; : /opt/openthinrdp/auto-update.sh install' & sleep 1; updating ); r2=$?
ok "common.sh updating: root's auto-update.sh install counts, a process that only has the text in its arguments does not" '[ $r1 = 0 ] && [ $r2 != 0 ] || { echo "r1=$r1 r2=$r2"; false; }'
pkill -f "auto-update.sh install" 2>/dev/null; pkill sleep 2>/dev/null

# the screens, on a real X server: --timeout with decimals, the progress read in pieces, the sign-in with its checks
Xvfb :42 -screen 0 1024x768x24 -nolisten tcp >/dev/null 2>&1 & PXU=$!
for _ in $(seq 100); do [ -e /tmp/.X11-unix/X42 ] && break; sleep 0.1; done
export DISPLAY=:42
uiwait(){ local _; for _ in $(seq 50); do eval "$1" && return 0; sleep 0.2; done; return 1; }
uifocus(){ uiwait 'UW=$(xdotool search --onlyvisible --name . 2>/dev/null | head -1); [ -n "$UW" ]' && xdotool windowfocus --sync "$UW"; sleep 1; }
t0=$(date +%s%N); python3 $OTR/ui.py message --heading=x --text=y --timeout=2.5 --button=OK:0 >/dev/null 2>$PD/m1.err; r=$?; t1=$(( ($(date +%s%N) - t0) / 1000000 ))
ok "ui.py message: --timeout=2.5 (decimals) runs 2 seconds and ends with 70, not an error 125" '[ $r = 70 ] && [ $t1 -ge 1900 ] && [ ! -s $PD/m1.err ]'
t0=$(date +%s%N); python3 $OTR/ui.py ask --heading=x --text=y --timeout=abc --button=OK:0 >/dev/null 2>$PD/m2.err; r=$?; t1=$(( ($(date +%s%N) - t0) / 1000000 ))
ok "ui.py ask: --timeout=abc counts as 5 seconds in every screen (ends with 70 after 5 s)" '[ $r = 70 ] && [ $t1 -ge 4800 ] && [ $t1 -lt 9000 ] && [ ! -s $PD/m2.err ]'
# the progress protocol with lines cut across reads: 50 and a text come in two pieces, then 100 ends it with 0
( printf '5'; sleep 0.5; printf '0\n# the tex'; sleep 0.5; printf 't\n'; sleep 0.5; printf '100\n'; sleep 2 ) | python3 $OTR/ui.py message --progress --heading=x --text=y >$PD/p.out 2>$PD/p.err; r=$?
ok "ui.py message --progress: lines split across reads are put together and 100 ends the screen with 0" '[ $r = 0 ] && [ ! -s $PD/p.err ]'
# the sign-in screen: a text the caller must pass; the sign-in output user|password|; a | in the user refused
LOGIN="--heading=Hello --t-user=User --t-password=Password --t-signin=Go --t-show=Show --t-baduser=Bad --t-hosterror=Host --t-diag=D --t-settings=S --t-power=P --t-restart=R --t-shutdown=O"
timeout 10 python3 $OTR/ui.py login --heading=Hello >/dev/null 2>$PD/l0.err; r=$?
ok "ui.py login: a text the screen needs and the caller did not pass is an argument error (2), not an English text on the screen" '[ $r = 2 ] && grep -q "missing --t-" $PD/l0.err'
python3 $OTR/ui.py login $LOGIN --user= >$PD/l1.out 2>$PD/l1.err & LP=$!; uifocus
xdotool type --delay 30 alice; xdotool key Tab; xdotool type --delay 30 secret; xdotool key Return; wait $LP; r=$?
ok "ui.py login: user and password come out as user|password| and the screen ends with 10" '[ $r = 10 ] && [ "$(cat $PD/l1.out)" = "alice|secret|" ] && [ ! -s $PD/l1.err ]'
python3 $OTR/ui.py login $LOGIN --user= >$PD/l2.out 2>$PD/l2.err & LP=$!; uifocus
xdotool type --delay 30 'a|b'; xdotool key Tab; xdotool type --delay 30 secret; xdotool key Return; sleep 1
alive=1; kill -0 $LP 2>/dev/null || alive=0; kill $LP 2>/dev/null; wait $LP 2>/dev/null
ok "ui.py login: a | in the user name is refused on the screen, nothing is sent" '[ $alive = 1 ] && [ ! -s $PD/l2.out ]'
# a badge (the number written to the file by badge.py), then the PIN: one secret joined with +, the file taken once
rm -f $PD/tap; python3 $OTR/ui.py login $LOGIN --t-badge=Badge --t-badgepin=Pin --signin=badge-pin --badge-file=$PD/tap >$PD/l3.out 2>$PD/l3.err & LP=$!; uifocus
echo 12345678 > $PD/tap; sleep 1.5; gone=0; [ ! -e $PD/tap ] && gone=1
xdotool type --delay 30 9999; xdotool key Return; wait $LP; r=$?
ok "ui.py login badge-pin: the badge number and the PIN join as badge+PIN, the badge file is taken once (removed)" '[ $r = 10 ] && [ $gone = 1 ] && [ "$(cat $PD/l3.out)" = "|12345678+9999|" ] && [ ! -s $PD/l3.err ]'
rm -f $PD/tap; python3 $OTR/ui.py login $LOGIN --t-badge=Badge --t-badgepin=Pin --signin=badge --badge-file=$PD/tap >$PD/l4.out 2>$PD/l4.err & LP=$!; uifocus
echo ab12cd34 > $PD/tap; wait $LP; r=$?
ok "ui.py login badge: the badge alone signs in (|number|), ends with 10" '[ $r = 10 ] && [ "$(cat $PD/l4.out)" = "|ab12cd34|" ] && [ ! -s $PD/l4.err ]'
rm -f $PD/tap; timeout 10 python3 $OTR/ui.py login $LOGIN --t-badge=Badge --signin=badge --badge-file=$PD/tap >/dev/null 2>$PD/l5.err; r=$?
ok "ui.py login badge: --t-badgepin missing is an argument error at the start, not an error in a callback later" '[ $r = 2 ] && grep -q "missing --t-badgepin" $PD/l5.err'
# a hosts list whose file cannot be written: the sign-in does not go on and says so (the folder of the file is not there)
mkdir -p /run/openthinrdp/kiosk/kiosk.host.new     # a folder where the file is written: the write fails
rm -f $PD/tap; python3 $OTR/ui.py login $LOGIN --t-badge=Badge --t-badgepin=Pin --signin=badge --badge-file=$PD/tap --hosts='h1|h2' --host=h1 >$PD/l6.out 2>$PD/l6.err & LP=$!; uifocus
echo ab12cd34 > $PD/tap; sleep 2
alive=1; kill -0 $LP 2>/dev/null || alive=0; kill $LP 2>/dev/null; wait $LP 2>/dev/null
rmdir /run/openthinrdp/kiosk/kiosk.host.new
ok "ui.py login: if the choice of the computer cannot be saved the screen stays and the error goes to stderr (no 10)" '[ $alive = 1 ] && [ ! -s $PD/l6.out ] && grep -q "cannot save the choice of the computer" $PD/l6.err || { echo "alive=$alive"; cat $PD/l6.out $PD/l6.err; false; }'
kill $PXU 2>/dev/null; wait $PXU 2>/dev/null; unset DISPLAY
ok "ui.py: the date uses fixed English names for English and for languages without names, not the system locale" 'grep -q "lang = A.lang if A.lang in DAYS else .en." $OTR/ui.py && ! grep -q "strftime(.%A" $OTR/ui.py'
# rpi-qemu.sh wait-boot (the Raspberry Pi image booted in QEMU needs the built image: no CI runner has it, so the waiting is
# tested against a serial.log written here): the marker found ends it with 0, no marker in the time given is 1, a missing log too
RQ=$(mktemp -d); printf 'kernel messages\nDebian GNU/Linux 13 openthinrdp ttyAMA0\n\nopenthinrdp login: ' > $RQ/serial.log
ok "rpi-qemu.sh wait-boot: a login prompt on the serial log is a boot" 'POLL=1 bash /src/tests/rpi-qemu.sh wait-boot $RQ 10 | grep -q "^booted after"'
printf 'kernel messages\nstill starting\n' > $RQ/serial.log
ok "rpi-qemu.sh wait-boot: no boot marker in the time given is a failure, said" '! POLL=1 bash /src/tests/rpi-qemu.sh wait-boot $RQ 2 2>$RQ/err && grep -q "no boot marker" $RQ/err'
ok "rpi-qemu.sh wait-boot: a missing serial log is a failure, a marker of the caller is used" 'rm $RQ/serial.log; ! POLL=1 bash /src/tests/rpi-qemu.sh wait-boot $RQ 1 2>/dev/null && echo "up now" > $RQ/serial.log && BOOT_MARKER="up now" POLL=1 bash /src/tests/rpi-qemu.sh wait-boot $RQ 5 >/dev/null'
rm -rf $RQ
rm -rf $PD /var/tmp/bgcheck /tmp/bgpng-ok.png
