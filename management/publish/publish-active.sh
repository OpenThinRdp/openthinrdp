#!/bin/bash
# The list signed (sign-active.sh) and put on the website: https://openthinrdp.com/licenses/active.txt, the three files
# committed and pushed in a clone of the repository that serves it (site/ next to the keys, or LICENSE_SITE; the folder
# of the files in it: LICENSE_PATH, "." for a repository of the licences alone). A list that did not change is left as
# it is there. The clone is of this script alone: it is put back as the repository is before the files go in. Run by
# licenze.py after every change. pubblicato.txt says the day of the last run that left the list published.
#   publish-active.sh
set -euo pipefail
HERE=$(cd "$(dirname "$0")" && pwd)
. "$HERE/license-lib.sh"
SITE=${LICENSE_SITE:-$LH/site}
WHERE=${LICENSE_PATH:-.}
[ -d "$SITE/.git" ] || die "$SITE is not a clone of the repository of the list"
# one publication at a time: the pull, the signature and the push together
exec 8>"$LH/.lock-publish"
flock -w 300 8 || die "another publication is running"
"$HERE/sign-active.sh"
# somebody else pushes there too: again from what is there now when the push is refused
for _ in 1 2 3; do
  git -C "$SITE" fetch -q
  git -C "$SITE" reset -q --hard '@{upstream}'
  if ! cmp -s "$LH/active/active.txt.sig" "$SITE/$WHERE/active.txt.sig" ||
    ! cmp -s "$LH/active/active.txt.mldsa" "$SITE/$WHERE/active.txt.mldsa"; then
    mkdir -p "$SITE/$WHERE"
    cp "$LH"/active/active.txt{,.sig,.mldsa} "$SITE/$WHERE/"
    git -C "$SITE" add -- "$WHERE"/active.txt{,.sig,.mldsa}
    git -C "$SITE" -c user.name=Ceschi-ops -c user.email=203820048+Ceschi-ops@users.noreply.github.com \
      commit -q -m "List of the licences in force ($(date -u +%F))"
    git -C "$SITE" push -q || continue
  fi
  date +%F >"$LH/pubblicato.txt"
  echo "published"
  exit 0
done
die "the list could not be pushed"
