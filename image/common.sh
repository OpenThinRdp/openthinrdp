# What the PC image (image/lb/inside.sh) and the Raspberry Pi image (image/rpi/inside.sh, customize.sh) do the same
# way. Sourced with B (the source tree) and S (the site folder) set.

# get KEY: a setting of the site, else its default
get(){ sed -n "s/^$1=//p" "$S/site.conf" "$B/rootfs/opt/openthinrdp/defaults.conf" 2>/dev/null | grep -v '^$' | head -1; }

# rgb #rrggbb: "r, g, b" between 0 and 1, as Plymouth wants it
rgb(){ local h=${1#\#}
       awk -v h="$h" 'BEGIN{ for(i=0;i<3;i++){ x=substr(h,i*2+1,2); v=0; for(j=1;j<=2;j++){ c=index("0123456789abcdef", tolower(substr(x,j,1)))-1; v=v*16+c }; printf "%s%.3f", (i?", ":""), v/255 } }'; }

# dpkg_slim LOCALE: the dpkg settings that keep the documentation, manuals and translations a thin client never shows
# off its disk (licenses kept, and the languages en, it and those of LOCALE). In place before the packages are
# installed, and kept in the system for later updates. ${1%%.*} as well as ${1%%_*}: the gettext folder of a language
# is named after the whole locale (zh_CN, pt_BR), so "zh" alone kept no Chinese message at all and the system stayed
# English with LANG=zh_CN.UTF-8; the two-letter form keeps the folders of the languages that have only that (it, nl).
dpkg_slim(){ local l
  echo "# OpenThinRDP: no documentation, manuals or translations on a thin client (licenses kept)"
  # quoted: these are dpkg patterns, the shell must not expand them against the build container
  printf 'path-exclude=%s\n' '/usr/share/doc/*' '/usr/share/man/*' '/usr/share/info/*' '/usr/share/help/*' \
    '/usr/share/locale/*' '/usr/lib/chromium/locales/*'
  echo "path-include=/usr/share/doc/*/copyright"; echo "path-include=/usr/share/locale/locale.alias"
  for l in $(printf '%s\n' en it "${1%%.*}" "${1%%_*}" | sort -u); do
    echo "path-include=/usr/share/locale/$l/*"; echo "path-include=/usr/lib/chromium/locales/$l*.pak"
  done
}
