#!/bin/bash
# Make and sign a security notice (NOTICE.txt), for the release tagged "notice" on GitHub. The devices read it every 3
# hours (otr/updates/notice.py); a device below the version named in -f shows the text above its sign-in screen, with a
# button to update now. The notice changes without a release: signed here, where the release keys are, then uploaded.
#   make-notice.sh -i <id> -f <fixed in version> -t "<text in English>" [-l <lang>=<text>]... [-u <https url>]
#                  -k <gpg key id> -q <ML-DSA key PEM> [-o <folder>]
#     -i  an id of the notice (letters, digits, . _ -, at most 40): a notice closed on a screen stays closed by its id
#     -f  the version that fixes the problem: devices below it are affected
#     -t  the text in English (required, one line, at most 400 characters); -l adds one in another language (one of
#         translations/), the devices of a language without one show the English
#     -u  a link with more (https only), shown under the text
#     -k  the OpenPGP key that signs: the project key (as for make-update.sh -k)
#     -q  its ML-DSA-65 private key (as make-update.sh -q): NOTICE.txt.mldsa, with the public key of the project it
#         must match
#     -o  where the files go (default out/notice)
# Then, once the files are there (the tag exists after the first one: gh release create notice --prerelease --title
# "Security notice" --notes "Signed notice read by the devices. Do not remove."):
#   gh release upload notice <folder>/NOTICE.txt <folder>/NOTICE.txt.sig <folder>/NOTICE.txt.mldsa --clobber
# To withdraw it: gh release delete-asset notice NOTICE.txt (and the .sig and .mldsa): the devices drop it at their
# next check.
set -euo pipefail
# characters are counted as the devices count them (UTF-8)
export LC_ALL=C.UTF-8
HERE=$(cd "$(dirname "$0")" && pwd)
ROOT=$(cd "$HERE/../.." && pwd)
ID=""
FIX=""
TXT=""
URL=""
KEY=""
PQK=""
OUT="$ROOT/out/notice"
LT=()
while getopts "i:f:t:l:u:k:q:o:" o; do
  case $o in
    i) ID=$OPTARG ;;
    f) FIX=$OPTARG ;;
    t) TXT=$OPTARG ;;
    l) LT+=("$OPTARG") ;;
    u) URL=$OPTARG ;;
    k) KEY=$OPTARG ;;
    q) PQK=$OPTARG ;;
    o) OUT=$OPTARG ;;
    *) exit 2 ;;
  esac
done
[ $OPTIND -gt $# ] || {
  echo "too many arguments: ${!OPTIND}"
  exit 2
}
[[ $ID =~ ^[A-Za-z0-9._-]{1,40}$ ]] || {
  echo "-i: an id of letters, digits, . _ - (at most 40)"
  exit 2
}
[[ $FIX =~ ^[0-9A-Za-z._-]{1,30}$ ]] || {
  echo "-f: the version that fixes it (e.g. 0.5.1)"
  exit 2
}
one() { [[ $2 != *[$'\n\r']* ]] && [ -n "$2" ] && [ ${#2} -le 400 ] || {
  echo "$1: one line, 1 to 400 characters"
  exit 2
}; }
one "-t" "$TXT"
RE='^https://[A-Za-z0-9./_~%?=&#:+-]{1,200}$'
[ -z "$URL" ] || [[ $URL =~ $RE ]] || {
  echo "-u: an https link"
  exit 2
}
[ -n "$KEY" ] && [ -n "$PQK" ] || {
  echo "-k and -q are needed: a notice is signed with both keys of the project"
  exit 2
}
PQPUB="$ROOT/rootfs/opt/openthinrdp/keys/openthinrdp-release-mldsa.pem"
mkdir -p "$OUT"
# never the signatures of the notice before next to a new text
rm -f "$OUT/NOTICE.txt" "$OUT/NOTICE.txt.sig" "$OUT/NOTICE.txt.mldsa"
{
  echo "id=$ID"
  echo "severity=security"
  echo "fixed_in=$FIX"
  echo "text_en=$TXT"
  for x in "${LT[@]}"; do
    l=${x%%=*}
    t=${x#*=}
    [[ $l =~ ^[a-z]+$ && $l != en && -f $ROOT/translations/$l.txt ]] || {
      echo "-l: <lang>=<text>, lang a language of translations/ (English is -t)"
      exit 2
    }
    one "-l $l" "$t"
    echo "text_$l=$t"
  done
  [ -z "$URL" ] || echo "url=$URL"
} >"$OUT/NOTICE.txt"
gpg --batch --yes --local-user "$KEY" --armor --detach-sign -o "$OUT/NOTICE.txt.sig" "$OUT/NOTICE.txt"
# a signature of another key would verify here and be refused by every device
pfp=$(gpg --batch --with-colons --show-keys "$ROOT/rootfs/opt/openthinrdp/keys/openthinrdp-release.asc" |
  awk -F: '/^fpr/ && !n++ {print $10}')
signer=$(gpg --batch --status-fd 1 --verify "$OUT/NOTICE.txt.sig" "$OUT/NOTICE.txt" |
  awk '$2 == "VALIDSIG" {print $NF}')
[ -n "$pfp" ] && [ "$signer" = "$pfp" ] || {
  rm -f "$OUT/NOTICE.txt.sig"
  echo "-k $KEY is not the project key: the devices would refuse the notice"
  exit 1
}
"$HERE/sign-mldsa.sh" "$PQK" "$OUT/NOTICE.txt" "$PQPUB"
files="$OUT/NOTICE.txt $OUT/NOTICE.txt.sig $OUT/NOTICE.txt.mldsa"
echo "notice ready in $OUT: gh release upload notice $files --clobber"
