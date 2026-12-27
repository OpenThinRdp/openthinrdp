# Sourced by run-tests.sh: a local server in place of PostHog.
# posthog_stand_in PORT [hang-up]: what really arrives (one JSON request per send) is kept in $SB/sent. GU: its address,
# GS: its process. hang-up: what arrives is kept and no answer is given
posthog_stand_in() {
  GU=http://127.0.0.1:$1/batch/
  python3 -c '
import http.server, sys
class H(http.server.BaseHTTPRequestHandler):
    def do_POST(s):
        b = s.rfile.read(int(s.headers.get("Content-Length", 0)))
        open(sys.argv[1], "ab").write(b + b"\n")
        if sys.argv[3:]:
            s.close_connection = True
            return
        s.send_response(200); s.end_headers(); s.wfile.write(b"{\"status\":\"Ok\"}")
    def log_message(s, *a): pass
http.server.HTTPServer(("127.0.0.1", int(sys.argv[2])), H).serve_forever()' "$SB/sent" "$1" "${@:2:1}" &
  GS=$!
  for i in $(seq 20); do
    python3 -c 'import socket, sys; socket.create_connection(("127.0.0.1", int(sys.argv[1])), 1)' "$1" 2>/dev/null &&
      break
    sleep 0.5
  done
}
# how many requests arrived
sent() {
  local n
  n=$(grep -c . "$SB/sent" 2>/dev/null)
  echo "${n:-0}"
}
