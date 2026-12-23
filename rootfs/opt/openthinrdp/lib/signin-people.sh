# The people of signing in with a PIN or a badge, one folder each. Sourced by signin-key.sh (SD; TAG, the
# fingerprint of the secret being looked at).
# the people enrolled here: ID KIND USER DATE
people() {
  local d k u t
  for d in "$SD"/p/*/; do
    [[ $d == *.new/ ]] && continue
    [ -s "$d/user" ] && [ -s "$d/tag" ] || continue
    k=password
    [ -s "$d/cert.pem" ] && k=cert
    [ -s "$d/key.tss" ] || [ -s "$d/pw.priv" ] || continue
    read -r u <"$d/user"
    t=$(date -r "$d/tag" '+%Y-%m-%dT%H:%M' 2>/dev/null)
    echo "$(basename "$d") $k $u $t"
  done 2>/dev/null
}
# public key of a certificate request or a certificate, to compare them
pub_of() {
  case "$1" in
    req) openssl req -in "$2" -noout -pubkey ;;
    x509) openssl x509 -in "$2" -noout -pubkey ;;
  esac 2>/dev/null | openssl pkey -pubin -outform DER 2>/dev/null | sha256sum | cut -d' ' -f1
}
# the person ID: a folder made new (.new), moved in place by person_done
person_new() {
  rm -rf "$SD/p/$1.new"
  install -d -m 755 "$SD" "$SD/p" "$SD/p/$1.new"
}
person_done() {
  rm -rf "$SD/p/$1"
  mv "$SD/p/$1.new" "$SD/p/$1"
}

# enroll_named ID USER: whose the folder made new is
enroll_named() {
  echo "$2" >"$SD/p/$1.new/user"
  echo "$TAG" >"$SD/p/$1.new/tag"
}

# find_person USER: "ID KIND USER" of who has TAG, of that user when one is named
find_person() {
  local pid kind user
  [ -n "$TAG" ] || return 0
  while read -r pid kind user _; do
    [ "$(cat "$SD/p/$pid/tag")" = "$TAG" ] || continue
    [ -z "$1" ] || [ "${user,,}" = "${1,,}" ] || continue
    echo "$pid $kind $user"
    return
  done < <(people)
}
