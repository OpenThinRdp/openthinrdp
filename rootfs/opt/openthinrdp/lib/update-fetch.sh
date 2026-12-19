# The download of the software updates from GitHub, one function for everything that fetches from there: auto-update.sh
# (the index, its signatures, the package, the security notice) and update-bridge.sh. Part of an update package too.
# upd_http URL DEST: the file at URL written to DEST. Exit 3 = the server answered with an error (e.g. 404, no release
# yet), 1 = no answer at all. python3 is in the image, curl is not; GitHub answers with a redirect, which urllib follows.
# The 60 s of urllib are for each read: a server that sends a trickle is cut after 30 minutes in all (report.sh waits
# for this).
upd_http(){
  timeout 1800 python3 - "$1" "$2" <<'PY' 2>/dev/null
import sys, urllib.request, urllib.error
try:
    with urllib.request.urlopen(sys.argv[1], timeout=60) as r, open(sys.argv[2], "wb") as f:
        while True:
            b = r.read(1 << 16)
            if not b: break
            f.write(b)
except urllib.error.HTTPError:
    sys.exit(3)
except Exception:
    sys.exit(1)
PY
}
