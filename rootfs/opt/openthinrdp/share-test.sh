#!/bin/bash
# Test of the management folder from the settings of the device (#280), run as root by the settings screen (sudo).
# Standard input, one KEY=value per line: MGMT_SHARE, MGMT_USER, MGMT_PASSWORD, DOMAIN as the form holds them, before
# Save. An empty password is the saved one (smb.cred, when the user is the same or empty); an empty user is the saved
# account. The folder is mounted read-only in a folder of its own, read and unmounted at once: nothing is written,
# nothing stays. One line on the output, in the language of the device: OK, or the reason. Exit 0 only when it was read.
. /opt/openthinrdp/lib/common.sh
. /opt/openthinrdp/lib/secrets.sh
otr_lang
declare -A V
while IFS= read -r l; do [[ $l =~ ^(MGMT_SHARE|MGMT_USER|MGMT_PASSWORD|DOMAIN)=(.*)$ ]] && V[${BASH_REMATCH[1]}]=${BASH_REMATCH[2]%$'\r'}; done
SH=$(tr '\\' '/' <<< "${V[MGMT_SHARE]}")
[[ $SH =~ ^//[^/[:space:]]+/[^/[:space:]] ]] || { echo "$L_SHARE_TEST_NONE"; exit 1; }
CRED=$(secret_path smb.cred)
sv(){ sed -n "s/^$1=//p" "$CRED" 2>/dev/null | head -1; }
MU=${V[MGMT_USER]}; MD=${V[DOMAIN]}
case "$MU" in *\\*) MD=${MU%%\\*}; MU=${MU#*\\} ;; *@*) MD=${MU#*@}; MU=${MU%%@*} ;; esac
PW=${V[MGMT_PASSWORD]}
# the saved password goes with the saved account only: a new user typed without its password is not tried with it
if [ -z "$PW" ] && { [ -z "$MU" ] || [ "$MU" = "$(sv username)" ]; }; then PW=$(sv password); fi
[ -n "$MU" ] || { MU=$(sv username); MD=${MD:-$(sv domain)}; }
[ -n "$MU" ] && [ -n "$PW" ] || { echo "$L_SHARE_TEST_NOACCOUNT"; exit 1; }
D=$(mktemp -d /run/otr-share-test.XXXXXX); chmod 700 "$D"; mkdir "$D/m"; C="$D/cred"
trap 'mountpoint -q "$D/m" && umount -l "$D/m"; rm -rf "$D"' EXIT
( umask 077; { echo "username=$MU"; echo "password=$PW"; [ -n "$MD" ] && echo "domain=$MD"; } > "$C" )
err=$(timeout 20 mount -t cifs "$SH" "$D/m" -o "ro,credentials=$C,vers=3.0,sec=ntlmssp,uid=0,gid=0,file_mode=0600,dir_mode=0700,iocharset=utf8" 2>&1); rc=$?
if [ $rc = 0 ] && ls "$D/m" >/dev/null 2>&1; then
  ev "management folder tested from the settings: $SH read"
  if [ -d "$D/m/config" ]; then echo "$L_SHARE_TEST_OK"; else echo "$L_SHARE_TEST_NOCONFIG"; fi
  exit 0
fi
# mounted but its list refused: the account may connect, not read
[ $rc = 0 ] && { ev "management folder tested from the settings: $SH mounted, not readable"; echo "$L_SHARE_TEST_AUTH"; exit 1; }
ev "management folder tested from the settings: $SH not read (${err:-no answer in 20 s})"
case "$err" in
  *"Permission denied"*|*"(13)"*|*"Key has been rejected"*) echo "$L_SHARE_TEST_AUTH" ;;
  *"No such file or directory"*|*"(2)"*|*"(6)"*) echo "$L_SHARE_TEST_PATH" ;;
  *"resolve"*|*"Name or service not known"*) echo "$L_SHARE_TEST_NAME" ;;
  *"Host is down"*|*"timed out"*|*"No route to host"*|*"Connection refused"*|*"(112)"*|*"(113)"*|*"(111)"*|*"(110)"*|"") echo "$L_SHARE_TEST_HOST" ;;
  *) printf "$L_SHARE_TEST_OTHER\n" "$(tail -1 <<< "$err" | cut -c1-160)" ;;
esac
exit 1
