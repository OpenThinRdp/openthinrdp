# Helpers for the tests that build their own .deb packages (sourced by run-tests.sh)
# debmk NAME VERSION ARCH OUT.deb [DEPENDS]: a small empty test package
debmk() {
  local d
  d=$(mktemp -d)
  mkdir -p "$d/DEBIAN"
  printf 'Package: %s\nVersion: %s\nArchitecture: %s\nMaintainer: t <t@example.invalid>\nDescription: test\n%s' "$1" \
    "$2" "$3" "${5:+Depends: $5
}" >"$d/DEBIAN/control"
  dpkg-deb -b -Zgzip "$d" "$4" >/dev/null
  rm -rf "$d"
}
# darch VERSION ARCH OUT.deb: the test package otr-dummy of one architecture
darch() { debmk otr-dummy "$1" "$2" "$3"; }
