# An update cut off at any point (power, a reset) is finished at the next start. Before anything is changed the update
# arms openthinrdp-update-resume.service: a copy of update-resume.sh outside the files being replaced, and the folder of
# the unpacked package, which is complete on the disk. Sourced by install.sh of a package and by otr/updates/bridge.py.
RESUME_DIR=${OTR_LIB:-/var/lib/openthinrdp}/update
RESUME_MARK=$RESUME_DIR/unfinished
# resume_put SRC DEST MODE: the file written whole under another name and renamed into place
resume_put() { cp "$1" "$2.otr-new" && chmod "$3" "$2.otr-new" && mv -f "$2.otr-new" "$2"; }
# resume_arm PACKAGE ROOTFS: PACKAGE is run again with its install.sh until it ends well; update-resume.sh and the
# unit are taken from ROOTFS (the package that is installing)
resume_arm() {
  local units=${OTR_UNITDIR:-/etc/systemd/system}
  mkdir -p "$RESUME_DIR" "$units/multi-user.target.wants" || return 1
  resume_put "$2/opt/openthinrdp/update-resume.sh" "$RESUME_DIR/resume.sh" 700 || return 1
  resume_put "$2/etc/systemd/system/openthinrdp-update-resume.service" \
    "$units/openthinrdp-update-resume.service" 644 || return 1
  ln -sfn ../openthinrdp-update-resume.service "$units/multi-user.target.wants/openthinrdp-update-resume.service" ||
    return 1
  # the package on the disk before the mark that points at it
  sync
  printf '%s\n' "$1" >"$RESUME_MARK.new" && mv -f "$RESUME_MARK.new" "$RESUME_MARK" || return 1
  rm -f "$RESUME_MARK.tries"
  sync
}
resume_disarm() {
  rm -f "$RESUME_MARK" "$RESUME_MARK.tries"
  sync
}
