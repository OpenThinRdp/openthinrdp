#!/bin/bash
# The boot splash. Runs as root. (The pictures of the management folder: otr/report/pictures.py.)
#   branding.sh splash                  the boot splash (Plymouth) always shows the image's own picture and colors
#                                       (site.conf/defaults), never the management folder's; the initramfs is
#                                       rebuilt in the background when it changes (installed system only)
. /opt/openthinrdp/lib/common.sh
BR=$OTR_LIB/branding
THEME=/usr/share/plymouth/themes/openthinrdp

# colors of the image: site.conf, then the defaults (not the device settings nor the central ones)
img_cfg() { kv "$1" "$OTR_SITE" "$OTR_DEFAULTS"; }
IMG_SPLASH=$(otr_image_splash "$(img_cfg BG_TOP)" "$(img_cfg BG_BOTTOM)") # the card on light colours (lib/common.sh)
# what the boot splash should show: picture + colors of the image, as one fingerprint
splash_want() { {
  cat "$IMG_SPLASH"
  echo "$(rgb "$(img_cfg BG_TOP)")|$(rgb "$(img_cfg BG_BOTTOM)")"
} | sha256sum | cut -c1-64; }
# what the theme in the system shows now
# the colour of one end of the splash's background, as it is written now (NAME: Top or Bottom)
splash_colour() { sed -n "s/^Window.SetBackground$1Color(\(.*\));.*/\1/p" "$THEME/openthinrdp.script"; }
splash_have() { {
  cat "$THEME/logo.png"
  echo "$(splash_colour Top)|$(splash_colour Bottom)"
} | sha256sum | cut -c1-64; }

splash() {
  # the live system has no initramfs of its own to rebuild
  otr_installed && [ -f "$THEME/openthinrdp.script" ] || return 0
  # first run: what the theme shows is in the initramfs already (image or previous version)
  [ -f "$BR/splash-applied" ] || {
    mkdir -p "$BR"
    splash_have >"$BR/splash-applied"
  }
  [ "$(splash_want)" = "$(cat "$BR/splash-applied")" ] && return 0
  systemctl is-active -q openthinrdp-splash 2>/dev/null && return 0
  systemd-run -q --unit=openthinrdp-splash --nice=10 "$OTR/branding.sh" splash-now >/dev/null 2>&1
}

splash_now() {
  local want
  want=$(splash_want)
  cp "$IMG_SPLASH" "$THEME/logo.png"
  top=$(rgb "$(img_cfg BG_TOP)")
  bottom=$(rgb "$(img_cfg BG_BOTTOM)")
  sed -i -e "s/^Window.SetBackgroundTopColor(.*);/Window.SetBackgroundTopColor($top);/" \
    -e "s/^Window.SetBackgroundBottomColor(.*);/Window.SetBackgroundBottomColor($bottom);/" "$THEME/openthinrdp.script"
  # never at the same time as the rebuild of the first boot (boot.sh)
  if flock -w 900 /run/openthinrdp-initramfs.lock update-initramfs -u >/dev/null 2>&1; then
    echo "$want" >"$BR/splash-applied"
    ev "boot splash: the image's own again (shown from the next restart)"
  else ev "boot splash: update of the initramfs FAILED, retried at the next report"; fi
}

case "$1" in
  splash) splash ;;
  splash-now) splash_now ;;
  *)
    echo "usage: $0 splash" >&2
    exit 2
    ;;
esac
exit 0
