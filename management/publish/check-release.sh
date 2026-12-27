#!/bin/bash
# After a release: checks from the outside, as a device, a user and a search engine see it, that everything went out.
#   management/publish/check-release.sh [-v <OpenThinRDP version>] [-m <manager version>] [-i] [-b]
#     -v  the release of the devices: GitHub release (latest, not a draft), its files and signatures, VERSION and
#         CHANGELOG.md on main, and the line "Current release" at the top of README.md and README.it.md
#     -m  the release of the manager: the same in OpenThinRdp/openthinrdp-manager
#     -i  the release of the devices has an ISO (with its .sha256)
#     -b  the release of the devices is a beta: a GitHub pre-release that is not the latest, and the site does not give
#         it as the current release (it has it in the changelog). The release of the manager is checked as always
#   Then the site, with what was given: the home page, the changelog, the manager page, llms.txt, llms-full.txt,
#   the sitemap and its last build; and the announcement in the Discussions (with gh signed in).
# One line per check, "ok" or "FAIL" with what is wrong; exit 1 if anything failed. The site rebuilds itself every
# 15 minutes and GitHub Pages serves for a few more: a FAIL of the site right after a release can be early, run it
# again after 20 minutes.
# Needs: bash, curl, python3, sha256sum, sqv (or gpgv with gpg), openssl 3.5 or newer (ML-DSA), gh optional
# (Discussions, more requests).
set -u
. "$(dirname "$0")/mldsa.sh"
V="" M="" ISO="" BETA=""
while getopts "v:m:ib" o; do
  case $o in
    v) V=$OPTARG ;;
    m) M=$OPTARG ;;
    i) ISO=1 ;;
    b) BETA=1 ;;
    *) exit 2 ;;
  esac
done
[ $OPTIND -gt $# ] || {
  echo "too many arguments: ${!OPTIND}"
  exit 2
}
[ -n "$V$M" ] || {
  echo "usage: $0 [-v <version>] [-m <manager version>] [-i] [-b]"
  exit 2
}
[ -z "$BETA" ] || [ -n "$V" ] || {
  echo "-b needs -v: it is the release of the devices that is a beta"
  exit 2
}
for x in "$V" "$M"; do
  [ -z "$x" ] || [[ $x =~ ^[0-9]+\.[0-9]+\.[0-9]+$ ]] || {
    echo "not a version: $x"
    exit 2
  }
done
KEYS=$(cd "$(dirname "$0")/../../rootfs/opt/openthinrdp/keys" 2>/dev/null && pwd) || {
  echo "run it from the repository (rootfs/opt/openthinrdp/keys)"
  exit 2
}
SITE=https://openthinrdp.com
T=$(mktemp -d) || exit 2
trap 'rm -rf "$T"' EXIT
FAILS=0
ok() { echo "ok    $1"; }
bad() {
  echo "FAIL  $1"
  FAILS=$((FAILS + 1))
}
check() {
  local what=$1
  shift
  if "$@"; then ok "$what"; else bad "$what"; fi
}
GH=""
if command -v gh >/dev/null && gh auth status >/dev/null 2>&1; then GH=1; fi
# GitHub API: through gh when it is there (signed in, more requests), else curl
api() {
  if [ -n "$GH" ]; then
    gh api "$1"
  else
    local signed=()
    [ -z "${GH_TOKEN:-}" ] || signed=(-H "Authorization: Bearer $GH_TOKEN")
    curl -fsSL "${signed[@]}" "https://api.github.com/$1"
  fi
}
get() { curl -fsSL --retry 2 -o "$2" "$1"; }
# version_in VERSION: the pattern of that version and not of one that only starts or ends like it (0.5.1, 0.5.10)
version_in() { echo "(^|[^0-9.])${1//./\\.}([^0-9]|\$)"; }
# jv FILE PATH: a value of the JSON of the API, PATH as key.0.key; nothing when it is not there
jv() {
  python3 -I -c 'import json, sys
try:
    value = json.load(open(sys.argv[1], encoding="utf-8"))
    for step in sys.argv[2].split("."):
        value = value[int(step) if isinstance(value, list) else step]
except (OSError, ValueError, LookupError, TypeError):
    sys.exit(1)
print(value if isinstance(value, str) else json.dumps(value))' "$1" "$2" 2>/dev/null
}
# the sha256 GitHub gives a file of a release ("digest": "sha256:..."); empty when GitHub gives none
digest() {
  python3 -I -c 'import json, sys
for asset in json.load(open(sys.argv[1], encoding="utf-8"))["assets"]:
    if asset["name"] == sys.argv[2] and asset.get("digest"):
        print(asset["digest"].removeprefix("sha256:"))' "$1" "$2" 2>/dev/null
}
pgp_ok() {
  local kr="$T/kr.gpg"
  if command -v sqv >/dev/null; then
    sqv --keyring "$KEYS/openthinrdp-release.asc" "$2" "$1" >/dev/null 2>&1
  else
    [ -s "$kr" ] || gpg --dearmor <"$KEYS/openthinrdp-release.asc" >"$kr" 2>/dev/null
    gpgv --keyring "$kr" "$2" "$1" >/dev/null 2>&1
  fi
}
pq_ok() { mldsa_verify "$KEYS/openthinrdp-release-mldsa.pem" "$1" "$2"; }
# the newest entry of a CHANGELOG.md is "## <version> (yyyy-mm-dd)"
top_entry() { grep -m1 '^## ' "$1"; }
# entry_ok <entry> <version>: the entry is "## <version> (yyyy-mm-dd)" (the quoted parts are matched as they are)
entry_ok() { [[ $1 == "## $2 ("[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]")" ]]; }
# same_hash SIGNED SERVED: the hash LATEST.txt signs is there, and it is the one of the file GitHub serves
same_hash() { [ -n "$1" ] && [ "$1" = "$2" ]; }
# not_before DATE DAY: both there (yyyy-mm-dd), DATE not before DAY
not_before() { [ -n "$1" ] && [ -n "$2" ] && ! [[ $1 < $2 ]]; }

# another_latest LATEST VERSION: the latest release is there and is not that version
another_latest() { [ -n "$1" ] && [ "$1" != "v$2" ]; }

# release <repo> <version> <files...>: the release is out, the latest, its files there; LATEST.txt signed both ways.
# With "pre" set by the caller it is a beta: a pre-release, and another one is the latest
release() {
  local repo=$1 v=$2 r="$T/rel-${1//\//-}" f
  shift 2
  if ! api "repos/$repo/releases/tags/v$v" >"$r.json" 2>/dev/null; then
    bad "$repo: no release v$v"
    return 1
  fi
  ok "$repo: release v$v"
  api "repos/$repo/releases/latest" >"$r-latest.json" 2>/dev/null
  if [ -n "${pre:-}" ]; then
    check "$repo: v$v published as a beta (a pre-release, not a draft)" \
      [ "$(jv "$r.json" draft)$(jv "$r.json" prerelease)" = falsetrue ]
    check "$repo: v$v is not the latest release (devices take a beta only when asked)" \
      another_latest "$(jv "$r-latest.json" tag_name)" "$v"
  else
    check "$repo: v$v published (not a draft, not a pre-release)" \
      [ "$(jv "$r.json" draft)$(jv "$r.json" prerelease)" = falsefalse ]
    check "$repo: v$v is the latest release (what devices and the site read)" \
      [ "$(jv "$r-latest.json" tag_name)" = "v$v" ]
  fi
  for f; do check "$repo: v$v has $f" [ -n "$(digest "$r.json" "$f")" ]; done
  for f in LATEST.txt LATEST.txt.sig LATEST.txt.mldsa; do
    get "https://github.com/$repo/releases/download/v$v/$f" "$r-$f" || bad "$repo: $f not downloaded"
  done
  check "$repo: LATEST.txt names its file or the manager" grep -qE '^(file|manager)=.' "$r-LATEST.txt"
  check "$repo: LATEST.txt says version=$v" grep -qx "version=$v" "$r-LATEST.txt"
  check "$repo: LATEST.txt signed with the project key (OpenPGP)" pgp_ok "$r-LATEST.txt" "$r-LATEST.txt.sig"
  check "$repo: LATEST.txt signed with the project key (ML-DSA-65)" pq_ok "$r-LATEST.txt" "$r-LATEST.txt.mldsa"
  # the files LATEST.txt names: the hash it signs is the one of the file GitHub serves
  local k n h
  for k in file manager; do
    n=$(sed -n "s/^$k=//p" "$r-LATEST.txt")
    [ -n "$n" ] || continue
    h=$(sed -n "s/^$([ $k = file ] && echo sha256 || echo manager_sha256)=//p" "$r-LATEST.txt")
    check "$repo: $n is the file LATEST.txt signs (sha256)" same_hash "$h" "$(digest "$r.json" "$n")"
  done
  return 0
}

# main_ok <repo> <version> <VERSION file or "">: the newest dated entry of CHANGELOG.md is this version
main_ok() {
  local repo=$1 v=$2 c="$T/cl-${1//\//-}.md" e
  get "https://raw.githubusercontent.com/$repo/main/CHANGELOG.md" "$c" || {
    bad "$repo: CHANGELOG.md not read"
    return
  }
  e=$(top_entry "$c")
  check "$repo: CHANGELOG.md starts with the dated entry of $v (it is \"$e\")" entry_ok "$e" "$v"
  if [ "$3" = VERSION ]; then
    get "https://raw.githubusercontent.com/$repo/main/VERSION" "$T/VERSION" || {
      bad "$repo: VERSION not read"
      return
    }
    check "$repo: VERSION on main is $v" [ "$(tr -d '[:space:]' <"$T/VERSION")" = "$v" ]
  fi
}

devices() {
  local iso_url files pre=${BETA:-}
  echo "--- OpenThinRDP $V"
  files=("openthinrdp-update-$V.tar.gz")
  [ -n "$ISO" ] && files+=("openthinrdp-$V.iso" "openthinrdp-$V.iso.sha256")
  release OpenThinRdp/openthinrdp "$V" LATEST.txt LATEST.txt.sig LATEST.txt.mldsa "${files[@]}"
  iso_url=https://github.com/OpenThinRdp/openthinrdp/releases/download/v$V/openthinrdp-$V.iso.sha256
  if [ -n "$ISO" ]; then
    if get "$iso_url" "$T/iso.sha256"; then
      check "OpenThinRdp/openthinrdp: openthinrdp-$V.iso.sha256 is the hash of the ISO GitHub serves" \
        [ "$(cut -d' ' -f1 <"$T/iso.sha256")" = "$(digest "$T/rel-OpenThinRdp-openthinrdp.json" "openthinrdp-$V.iso")" ]
    else
      bad "OpenThinRdp/openthinrdp: openthinrdp-$V.iso.sha256 not downloaded"
    fi
  fi
  main_ok OpenThinRdp/openthinrdp "$V" VERSION
}
manager() {
  echo "--- OpenThinRDP Manager $M"
  release OpenThinRdp/openthinrdp-manager "$M" LATEST.txt LATEST.txt.sig LATEST.txt.mldsa "openthinrdp-manager-$M.zip"
  main_ok OpenThinRdp/openthinrdp-manager "$M" ""
}

# the line "Current release" at the top of the READMEs: search engines and AI assistants read the README, and they
# keep GitHub's page of the releases weeks old
readmes() {
  local f l
  echo "--- the READMEs"
  for f in README.md README.it.md; do
    get "https://raw.githubusercontent.com/OpenThinRdp/openthinrdp/main/$f" "$T/$f" || {
      bad "$f not read"
      continue
    }
    l=$(grep -m1 -i 'current release' "$T/$f")
    [ -z "$V" ] || check "$f: the current release is $V" grep -qF ">OpenThinRDP $V</a>" <<<"$l"
    [ -z "$M" ] || check "$f: the current manager is $M" grep -qF ">OpenThinRDP Manager $M</a>" <<<"$l"
  done
}

# not_current FILE VERSION: FILE has its line of the current release, and it names another one
not_current() {
  grep -q "^Current release: OpenThinRDP " "$1" && ! grep -q "^Current release: OpenThinRDP $2 of " "$1"
}
site_devices() {
  local released dated

  check "site: the changelog has $V" grep -qE ">${V//./\\.}([^0-9]|\$)" "$T/site-changelog.html"
  # the site takes its current release from the latest one of GitHub, which a beta is not
  if [ -n "${BETA:-}" ]; then
    check "site: llms.txt does not give the beta $V as the current release" not_current "$T/site-llms.txt" "$V"
  else
    check "site: the home page offers $V" grep -qE "$(version_in "$V")" "$T/site-index.html"
    check "site: llms.txt says the current release is $V" \
      grep -q "^Current release: OpenThinRDP $V of " "$T/site-llms.txt"
    check "site: llms-full.txt is built from release $V" grep -qF "release $V, built" "$T/site-llms-full.txt"
  fi
  released=$(jv "$T/rel-OpenThinRdp-openthinrdp.json" published_at | cut -c1-10)
  dated=$(tr -d '\n' <"$T/site-sitemap.xml" | grep -o "<loc>$SITE/changelog.html</loc><lastmod>[0-9-]*" |
    grep -o '[0-9-]*$')
  check "site: the sitemap dates the changelog $dated, not before the release ($released)" \
    not_before "$dated" "$released"
}
site() {
  local p ended
  echo "--- the site"
  for p in index.html changelog.html manager.html llms.txt llms-full.txt sitemap.xml; do
    get "$SITE/$p?$(date +%s)" "$T/site-$p" || bad "site: $p not read"
  done
  [ -z "$V" ] || site_devices
  if [ -n "$M" ]; then
    check "site: the manager page offers $M" grep -qE "$(version_in "$M")" "$T/site-manager.html"
    check "site: llms.txt says the current manager is $M" grep -q "OpenThinRDP Manager $M of " "$T/site-llms.txt"
  fi
  api "repos/OpenThinRdp/openthinrdp.github.io/actions/runs?per_page=1&status=completed" >"$T/runs.json" 2>/dev/null
  ended=$(jv "$T/runs.json" workflow_runs.0.conclusion)
  check "site: its last build ended well ($ended)" [ "$ended" = success ]
}

# the announcement: a discussion in Announcements of the repository of the devices, with the version in its title
announcement() {
  local query titles
  [ -n "$GH" ] || {
    echo "--    Discussions: not checked (gh not signed in)"
    return
  }
  query='{ repository(owner:"OpenThinRdp", name:"openthinrdp") {
    discussions(first:100, orderBy:{field:CREATED_AT, direction:DESC}) { nodes { title category { name } } } } }'
  if titles=$(gh api graphql -f query="$query" \
    --jq '.data.repository.discussions.nodes[] | select(.category.name == "Announcements") | .title' \
    2>"$T/graphql.err"); then
    check "Discussions: an announcement of $V" grep -qE "$(version_in "$V")" <<<"$titles"
  else
    bad "Discussions: the GraphQL request failed ($(head -c 200 "$T/graphql.err" | tr '\n' ' '))"
  fi
}

[ -z "$V" ] || devices
[ -z "$M" ] || manager
readmes
site
[ -z "$V" ] || announcement

echo "--- $([ $FAILS = 0 ] && echo "all good" || echo "$FAILS FAILED")"
[ $FAILS = 0 ]
