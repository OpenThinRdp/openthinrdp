# Throw-away release keys and releases for the tests of the updater (updates, update-cut, notice). release_keys is
# idempotent (run-tests.sh puts the keys back after the file, lib-state.sh).
release_keys(){ [ -n "${REL_HOME-}" ] && return 0
  REL_HOME=$(mktemp -d); export GNUPGHOME=$REL_HOME
  local k; for k in "project <p@example.invalid>" "site <s@example.invalid>" "stranger <x@example.invalid>"; do
    gpg -q --batch --passphrase '' --quick-gen-key "$k" ed25519 sign never; done
  mkdir -p $OTR/keys /etc/openthinrdp; gpg -q --armor --export p@example.invalid > $OTR/keys/openthinrdp-release.asc
  # the post-quantum key of the project in the image is not one of these: away, the tests put their own when they need it
  rm -f $OTR/keys/openthinrdp-release-mldsa.pem
  gpg -q --armor --export s@example.invalid > /etc/openthinrdp/update-key.asc; }
# release VERSION signed by KEY into DIR [MAJOR: the newest major update, major= of LATEST.txt]
release(){ local v=$1 k=$2 d=$3 s; s=$(mktemp -d); rm -rf "$d"; mkdir -p "$d"
  printf '#!/bin/bash\nexit 0\n' > $s/install.sh
  printf '# Changelog\n\n## %s (2026-01-01)\n\n- **New** in %s\n\n## 0.1.5 (2025-12-01)\n\n- between\n\n## 0.1.0 (2025-11-01)\n\n- the image\n' "$v" "$v" > $s/CHANGELOG.md
  tar -czf "$d/openthinrdp-update-$v.tar.gz" -C $s .
  printf 'version=%s\nfile=openthinrdp-update-%s.tar.gz\nsha256=%s\n' "$v" "$v" "$(sha256sum < "$d/openthinrdp-update-$v.tar.gz" | cut -c1-64)" > "$d/LATEST.txt"
  [ -n "${4:-}" ] && echo "major=$4" >> "$d/LATEST.txt"
  gpg -q --batch --yes --local-user "$k" --armor --detach-sign -o "$d/LATEST.txt.sig" "$d/LATEST.txt"
  # the signature is really there and is the one of the key asked for: the tests of a wrong key rest on it (REL_OK)
  REL_OK=0; [ -s "$d/LATEST.txt.sig" ] && gpg --batch --status-fd 1 --verify "$d/LATEST.txt.sig" "$d/LATEST.txt" 2>/dev/null | grep -q "GOODSIG .* <$k>" && REL_OK=1
  [ $REL_OK = 1 ] || echo "ERROR: release $v: no good signature of $k was made" >&2; }
# the updater asks GitHub (here: the folder of OTR_UPDATE_BASE_URL) again at once
github_check(){ rm -f $OTR_LIB/update/github-checked; $OTR/auto-update.sh check-github; }
