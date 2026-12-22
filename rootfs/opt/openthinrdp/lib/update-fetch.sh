# The download of the software updates from GitHub, one function for everything that fetches from there: auto-update.sh
# (the index, its signatures, the package, the security notice) and update-bridge.sh. Part of an update package too.
# upd_http URL DEST: the file at URL written to DEST. Exit 3 = the server answered 404 (no release yet),
# 1 = no answer at all or any other error (403 rate limit, 429, 5xx: tried again at the next run). python3 is in the image, curl is not; GitHub answers with a redirect, which urllib follows.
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
except urllib.error.HTTPError as e:
    sys.exit(3 if e.code == 404 else 1)
except Exception:
    sys.exit(1)
PY
}
# upd_verify_index GET IDX SRC DIR KEYS PQKEYS: the index DIR/LATEST.txt (fetched by the caller) checked as every release index
# is: its signature with one of the keys (the names of two arrays), then, when the device has a post-quantum key of whoever
# signs, its ML-DSA signature (lib/signatures.sh). GET NAME DEST is the caller's function that fetches one file of the source;
# IDX is the name of the index there (LATEST.txt, or versions/<v>.txt in the folder), its signatures IDX.sig and IDX.mldsa,
# kept as DIR/LATEST.txt.sig and .mldsa. 0 = good; 1 = the signature is not good; 3 = the post-quantum check failed (PQWHY
# says why). UPD_PQ_RC is what fetching the ML-DSA file said (1 = no answer from the server at all: the caller decides whether
# that ends the check), for a device that has a key to check it with.
upd_verify_index(){ local get=$1 idx=$2 src=$3 d=$4 k; local -n _vk=$5 _vpq=$6
  UPD_PQ_RC=0
  "$get" "$idx.sig" "$d/LATEST.txt.sig" || : > "$d/LATEST.txt.sig"
  sig_verify "$d/LATEST.txt.sig" "$d/LATEST.txt" "${_vk[@]}" || return 1
  # only the post-quantum key that pairs with the OpenPGP key that verified the file (the arrays are in the same order)
  local i v=-1 pq=()
  for i in "${!_vk[@]}"; do sig_verify "$d/LATEST.txt.sig" "$d/LATEST.txt" "${_vk[$i]}" && { v=$i; break; }; done
  [ $v -ge 0 ] || return 1
  pq=("${_vpq[$v]-}")
  for k in "${pq[@]}"; do
    pq_key_ok "$k" || continue
    "$get" "$idx.mldsa" "$d/LATEST.txt.mldsa"; UPD_PQ_RC=$?; [ $UPD_PQ_RC = 0 ] || rm -f "$d/LATEST.txt.mldsa"
    break
  done
  pq_check "$src" "$d/LATEST.txt" "${pq[@]}" || return 3
  return 0; }
# upd_pq_key KEY OTHER: KEY when it is a usable post-quantum key, else OTHER
upd_pq_key(){ if pq_key_ok "$1"; then echo "$1"; else echo "$2"; fi; }
# upd_index_fields FILE: the version, the package and its hash of an index, into UPD_V, UPD_F, UPD_H; 1 when any of them is
# not what an index holds (names of letters, digits and . _ -, a .tar.gz package, 64 hex digits of SHA-256)
upd_index_fields(){ UPD_V=$(kv version "$1"); UPD_F=$(kv file "$1"); UPD_H=$(sed -n 's/^sha256=//p' "$1" | tr -d '\r' | head -1)
  [[ $UPD_V =~ ^[0-9A-Za-z._-]+$ ]] && [[ $UPD_F =~ ^[0-9A-Za-z._-]+\.tar\.gz$ ]] && [[ $UPD_H =~ ^[0-9a-f]{64}$ ]]; }
# upd_hash_ok FILE HASH: FILE is there and is the one the signed index names
upd_hash_ok(){ [ -f "$1" ] && [ "$(sha256sum < "$1" | cut -c1-64)" = "$2" ]; }
# upd_unpack PACKAGE DIR: the package unpacked, DIR there only when it is whole and on the disk. The mark of an update that
# failed may name DIR still, and the next start runs what is in it (update-resume.sh): a cut while it is unpacked again
# must leave no half package there, only none
upd_unpack(){ rm -rf "$2" "$2.new"; mkdir -p "$2.new" && tar -xzf "$1" -C "$2.new" && sync && mv -T "$2.new" "$2" || { rm -rf "$2" "$2.new"; return 1; }; }
