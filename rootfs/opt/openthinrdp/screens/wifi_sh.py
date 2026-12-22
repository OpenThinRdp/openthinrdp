# The calls of wifi.sh (root, through sudo) for the Wi-Fi page: no window here.
# All of them block: they run in a thread.
import os, select, subprocess, sys, time

WIFI_DEADLINE = 120      # seconds a connect may take, wifi.sh's own waits included

# a WPA2 passphrase: 8 to 63 printable ASCII characters (bytes, not characters: no accented letters)
def wifi_password_ok(pw):
    return pw.isascii() and pw.isprintable() and 8 <= len(pw) <= 63

# the text key for what wifi.sh answered to forget: pin, notpersonal (kept by the settings, not by this page), busy; any
# other answer (an error in the call) has its own text
def wifi_forget_key(out):
    r = (out.split()[1:2] or ['error'])[0]
    return r if r in ('pin', 'notpersonal', 'busy') else 'error'

def wifi_scan(WIFI, state):
    """wifi.sh scan and known (blocking: runs in a thread). Keeps the networks and the known ones in state. Returns
    (the networks found, True when the device has no Wi-Fi adapter, 'fail' when it did not answer the search); after a failure, what was read so far."""
    nets = []
    try:
        p = subprocess.run(WIFI + ['scan'], capture_output=True, text=True, timeout=40)
        if p.returncode == 2: return [], True
        if p.returncode == 3: return [], 'fail'   # the adapter did not answer: not the same as "no networks"
        for l in p.stdout.splitlines():
            f = l.split('\t', 2)
            if len(f) == 3: nets.append({'dbm': int(f[0]), 'sec': f[1], 'ssid': f[2]})
        state['nets'] = nets
        # the networks the device knows: main (settings), extra (settings), personal (added here)
        kn = {}
        q = subprocess.run(WIFI + ['known'], capture_output=True, text=True, timeout=20)
        for l in q.stdout.splitlines():
            k, _, s = l.partition('\t')
            if s and s not in kn: kn[s] = k
        state['known'] = kn
    except Exception as e:
        # sudo refused, wifi.sh missing, a timeout: said on the page, not a list that looks complete
        print('ui.py wifi: the search failed: %s' % e, file=sys.stderr, flush=True)
        if not nets: return [], 'fail'
        state['scan_error'] = True   # the networks were found, the known ones were not read
    return nets, False

def wifi_forget(WIFI, ssid, pin):
    """wifi.sh forget (blocking: runs in a thread). Returns its "result ..." line."""
    out = 'result busy'
    try:
        p = subprocess.run(WIFI + ['forget'], input=ssid + '\n' + pin + '\n', capture_output=True, text=True, timeout=60)
        out = ([l for l in p.stdout.splitlines() if l.startswith('result ')] or [out])[-1]
    except Exception as e:
        print('ui.py wifi: forget failed: %s' % e, file=sys.stderr, flush=True)
        out = 'result error'
    return out

def wifi_connect(WIFI, ssid, pw, pin, on_step):
    """wifi.sh connect (blocking: runs in a thread). on_step gets the name of each step it reports. Returns its
    "result ..." line. At WIFI_DEADLINE seconds it is stopped and the answer is the timeout: a wifi.sh that stops
    printing without ending would keep the page busy for ever (Close and Escape are off meanwhile)."""
    out = 'result timeout'
    p = None
    try:
        p = subprocess.Popen(WIFI + ['connect'], stdin=subprocess.PIPE, stdout=subprocess.PIPE)
        try:
            p.stdin.write((ssid + '\n' + pw + '\n' + pin + '\n').encode()); p.stdin.close()
        except BrokenPipeError:
            pass        # it ended before reading: what it printed is read below
        # read with a deadline (not "for line in p.stdout": that waits for the end of the output, which a child that
        # outlives wifi.sh can hold open)
        end = time.monotonic() + WIFI_DEADLINE; buf = b''; fd = p.stdout.fileno()
        while True:
            left = end - time.monotonic()
            if left <= 0:
                p.terminate()      # sudo passes it on to wifi.sh
                break
            if not select.select([fd], [], [], left)[0]:
                continue
            d = os.read(fd, 4096)
            if not d:
                break
            buf += d
            while b'\n' in buf:
                l, _, buf = buf.partition(b'\n'); l = l.decode('utf-8', 'replace').strip()
                if l.startswith('step '): on_step(l[5:])
                elif l.startswith('result '): out = l
        p.wait(timeout=10)
    except Exception as e:
        print('ui.py wifi: connect failed: %s' % e, file=sys.stderr, flush=True)
        out = 'result error'
    finally:
        if p is not None:
            if p.poll() is None:
                p.kill(); p.wait()
            p.stdout.close()
    return out
