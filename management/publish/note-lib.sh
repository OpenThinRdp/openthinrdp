# Shared by make-notice.sh and make-news.sh: the checks of what is written and the two signatures.
# Sourced, with HERE and ROOT set.

# one WHAT TEXT: one line, 1 to 400 characters
one() {
  [[ $2 != *[$'\n\r']* ]] && [ -n "$2" ] && [ ${#2} -le 400 ] || {
    echo "$1: one line, 1 to 400 characters"
    exit 2
  }
}

# check_url URL: empty, or an https link
check_url() {
  local re='^https://[A-Za-z0-9./_~%?=&#:+-]{1,200}$'
  [ -z "$1" ] || [[ $1 =~ $re ]] || {
    echo "-u: an https link"
    exit 2
  }
}

# lang_line "<lang>=<text>": the text_<lang> line
lang_line() {
  local l=${1%%=*} t=${1#*=}
  [[ $l =~ ^[a-z]+$ && $l != en && -f $ROOT/translations/$l.txt ]] || {
    echo "-l: <lang>=<text>, lang a language of translations/ (English is -t)"
    exit 2
  }
  one "-l $l" "$t"
  echo "text_$l=$t"
}

# sign_note FILE: FILE.sig and FILE.mldsa with KEY and PQK, refused unless they are the keys of the project
sign_note() {
  local pfp signer
  gpg --batch --yes --local-user "$KEY" --armor --detach-sign -o "$1.sig" "$1"
  # a signature of another key would verify here and be refused by whoever reads it
  pfp=$(gpg --batch --with-colons --show-keys "$ROOT/rootfs/opt/openthinrdp/keys/openthinrdp-release.asc" |
    awk -F: '/^fpr/ && !n++ {print $10}')
  signer=$(gpg --batch --status-fd 1 --verify "$1.sig" "$1" | awk '$2 == "VALIDSIG" {print $NF}')
  [ -n "$pfp" ] && [ "$signer" = "$pfp" ] || {
    rm -f "$1.sig"
    echo "-k $KEY is not the project key: it would be refused"
    exit 1
  }
  "$HERE/sign-mldsa.sh" "$PQK" "$1" "$ROOT/rootfs/opt/openthinrdp/keys/openthinrdp-release-mldsa.pem"
}
