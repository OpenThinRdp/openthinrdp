#!/bin/bash
# Make and sign a piece of news (NEWS.txt), for the release tagged "notice" on GitHub, next to the security notice. Only
# OpenThinRDP Manager (1.4.0 or later) shows it, in a band at the top of its window, under a security notice; the devices
# never read it. The manager looks at the start and every 6 hours, sends nothing, and shows nothing unless both
# signatures are those of the project.
#   make-news.sh -i <id> -t "<text in English>" [-l <lang>=<text>]... [-u <https url>] [--from YYYY-MM-DD]
#                [--until YYYY-MM-DD] [--min <version>] [--max <version>] [--modules <id,id>]
#                -k <gpg key id> -q <ML-DSA key PEM> [-o <folder>]
#     -i  an id (letters, digits, . _ -, at most 40): news closed with the X stays closed by its id
#     -t  the text in English (required, one line, at most 400 characters); -l adds one in another language (one of
#         translations/), a language without one shows the English
#     -u  a link with more (https only): the button "Learn more"
#     --from, --until  the first and the last day it is shown (both included)
#     --min, --max     the versions of the manager it is shown to (both included): for "a new version is out", --max is
#                      the version before it, so who has it already does not see it
#     --modules        shown only while none of these modules is installed (signin, android, ...): for an offer
#     -k, -q  the OpenPGP key and the ML-DSA-65 private key of the project, as for make-notice.sh
#     -o      where the files go (default out/news)
# Publish (the release "notice" exists since the first security notice; else: gh release create notice --prerelease
# --title "Security notice" --notes "Signed messages read by the manager and the devices. Do not remove."):
#   gh release upload notice <folder>/NEWS.txt <folder>/NEWS.txt.sig <folder>/NEWS.txt.mldsa --clobber
# Withdraw:
#   gh release delete-asset notice NEWS.txt --yes   (and NEWS.txt.sig, NEWS.txt.mldsa)
set -euo pipefail
export LC_ALL=C.UTF-8
HERE=$(cd "$(dirname "$0")" && pwd)
ROOT=$(cd "$HERE/../.." && pwd)
# shellcheck source=note-lib.sh
. "$HERE/note-lib.sh"
ID="" TXT="" URL="" FROM="" UNTIL="" MIN="" MAX="" MODULES="" KEY="" PQK=""
OUT="$ROOT/out/news"
LT=()
while [ $# -gt 0 ]; do
  o=$1
  [ $# -ge 2 ] || {
    echo "$o: an option without its value, or an argument too many"
    exit 2
  }
  v=$2
  shift 2
  case $o in
    -i) ID=$v ;;
    -t) TXT=$v ;;
    -l) LT+=("$v") ;;
    -u) URL=$v ;;
    --from) FROM=$v ;;
    --until) UNTIL=$v ;;
    --min) MIN=$v ;;
    --max) MAX=$v ;;
    --modules) MODULES=$v ;;
    -k) KEY=$v ;;
    -q) PQK=$v ;;
    -o) OUT=$v ;;
    *)
      echo "unknown option: $o"
      exit 2
      ;;
  esac
done
[[ $ID =~ ^[A-Za-z0-9._-]{1,40}$ ]] || {
  echo "-i: an id of letters, digits, . _ - (at most 40)"
  exit 2
}
one "-t" "$TXT"
check_url "$URL"
for d in "$FROM" "$UNTIL"; do
  [ -z "$d" ] || [ "$(date -u -d "$d" +%F 2>/dev/null)" = "$d" ] || {
    echo "--from, --until: a day as YYYY-MM-DD"
    exit 2
  }
done
for x in "$MIN" "$MAX"; do
  [ -z "$x" ] || [[ $x =~ ^[0-9A-Za-z._-]{1,30}$ ]] || {
    echo "--min, --max: a version of the manager (e.g. 1.4.0)"
    exit 2
  }
done
[ -z "$MODULES" ] || [[ $MODULES =~ ^[a-z]+(,[a-z]+)*$ ]] || {
  echo "--modules: ids of modules separated by commas (e.g. signin,android)"
  exit 2
}
[ -n "$KEY" ] && [ -n "$PQK" ] || {
  echo "-k and -q are needed: news are signed with both keys of the project"
  exit 2
}
mkdir -p "$OUT"
# never the signatures of the one before next to a new text
rm -f "$OUT/NEWS.txt" "$OUT/NEWS.txt.sig" "$OUT/NEWS.txt.mldsa"
{
  echo "kind=news"
  echo "id=$ID"
  echo "text_en=$TXT"
  for x in "${LT[@]}"; do lang_line "$x"; done
  [ -z "$URL" ] || echo "url=$URL"
  [ -z "$FROM" ] || echo "from=$FROM"
  [ -z "$UNTIL" ] || echo "until=$UNTIL"
  [ -z "$MIN" ] || echo "min_version=$MIN"
  [ -z "$MAX" ] || echo "max_version=$MAX"
  [ -z "$MODULES" ] || echo "modules=$MODULES"
} >"$OUT/NEWS.txt"
sign_note "$OUT/NEWS.txt"
files="$OUT/NEWS.txt $OUT/NEWS.txt.sig $OUT/NEWS.txt.mldsa"
echo "news ready in $OUT: gh release upload notice $files --clobber"
