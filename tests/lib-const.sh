# What the product keeps as constants and a test needs elsewhere (a server, a folder, a wait): changed in the installed
# copy, never read from the environment.
# const FILE NAME VALUE: the one line of FILE that defines NAME (NAME=... in shell, NAME = ... in Python, where VALUE is
# Python, a text with its quotes) gets VALUE. Not exactly one such line, as after a rename: the test fails.
const() {
  local n
  n=$(grep -cE "^$2 *=" "$1" 2>/dev/null)
  [ "$n" = 1 ] || {
    echo "const: ${n:-0} definitions of $2 in $1" >&2
    echo "const $2" >>"$MISSING"
    return 1
  }
  [ -e "$1.const" ] || cp -p "$1" "$1.const"
  sed -i -E "s|^($2 *= *)(\"[^\"]*\"\|[^ #]*)|\1$3|" "$1"
  stale "$1"
}
# const_back FILE...: the files as they were before their first const
const_back() {
  local f
  for f; do
    [ ! -e "$f.const" ] || mv -f "$f.const" "$f"
    stale "$f"
  done
}
# a compiled Python module of the same second and size would be taken for the new one
stale() { rm -f "${1%/*}/__pycache__/$(basename "$1" .py)".*.pyc; }
