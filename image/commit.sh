#!/bin/bash
# The commit the sources are of, written into the ISO and into the update package: the release suite tests only an ISO
# and a package of the same one. "-dirty": with changes not committed. A copy made with "git archive" has it in
# image/COMMIT (export-subst).
cd "$(dirname "$0")" || exit 1
c=$(git rev-parse HEAD 2>/dev/null) || {
  read -r c <COMMIT
  [[ $c =~ ^[0-9a-f]{40}$ ]] || c=unknown
  echo "$c"
  exit
}
git diff --quiet HEAD -- .. || c+=-dirty
echo "$c"
