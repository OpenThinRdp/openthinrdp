# Sourced inside the containers that build our own packages of Debian's sources (they need curl, ca-certificates and
# dpkg-dev).

# source_from FOLDER DSC SHA256: the files of a source, from one archive
source_from() {
  local file
  curl -fsSL --retry 3 -o "$2" "$1/$2" && echo "$3  $2" | sha256sum -c --quiet - || return 1
  for file in $(sed -n '/^Checksums-Sha256:/,/^Files:/p' "$2" | awk 'NF == 3 { print $3 }'); do
    curl -fsSL --retry 3 -o "$file" "$1/$file" || return 1
  done
}

# debian_source NAME VERSION SHA256: the source of a package, always the same: one version, by the SHA-256 of its .dsc,
# which has the ones of the other files (dpkg-source checks them). Unpacked in the folder NAME, with the changes of
# Debian. From the archive while it has that version, then from its history. A newer one: its version and its SHA-256,
# where this is called
debian_source() {
  local archive dsc=$1_$2.dsc history=https://snapshot.debian.org/archive/debian/20261201T000000Z
  for archive in "${MIRROR:-https://deb.debian.org/debian}" "$history"; do
    if source_from "$archive/pool/main/${1:0:1}/$1" "$dsc" "$3"; then
      dpkg-source -x "$dsc" "$1" >/dev/null
      return
    fi
  done
  echo "ERROR: the source of $1 $2 not found with its SHA-256"
  exit 1
}
