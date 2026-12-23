#!/bin/bash
# Test of the management folder from the settings of the device, run as root by otrd for the settings screen.
# Standard input, one KEY=value per line: MGMT_SHARE, MGMT_USER, MGMT_PASSWORD, DOMAIN as the form holds them, before
# Save, and SETTINGS_PIN, the PIN of the settings as typed. An empty password is the saved one (smb.cred, when the user
# and the folder are the saved ones, or the user empty); an empty user is the saved account. For the kiosk account only
# with the PIN (when one is set), as save-config.sh: it can ask otrd for this without the settings screen, and the saved
# password would go, as NTLM, to whatever server it named. The folder is mounted read-only in a folder of its own, read
# and unmounted at once: nothing is written, nothing stays. One line on the output, in the language of the device: OK, or
# the reason. Exit 0 only when it was read.
. /opt/openthinrdp/lib/common.sh
. /opt/openthinrdp/lib/secrets.sh
otr_lang
declare -A V
while IFS= read -r l; do [[ $l =~ ^(MGMT_SHARE|MGMT_USER|MGMT_PASSWORD|DOMAIN|SETTINGS_PIN)=(.*)$ ]] && V[${BASH_REMATCH[1]}]=${BASH_REMATCH[2]%$'\r'}; done
if otr_from_kiosk; then
  case $(printf '%s\n' "${V[SETTINGS_PIN]-}" | "$OTR/settings-pin.sh" check) in ok) ;; locked) echo "$L_BAD_PIN_LOCKED"; exit 1 ;; *) echo "$L_BAD_PIN_NEEDED"; exit 1 ;; esac
fi
SH=$(tr '\\' '/' <<< "${V[MGMT_SHARE]}")
[[ $SH =~ ^//[^/[:space:]]+/[^/[:space:]] ]] || { echo "$L_SHARE_TEST_NONE"; exit 1; }
CRED=$(secret_path smb.cred)
smb_account "${V[MGMT_USER]}" "${V[DOMAIN]}"; MU=$SMB_U MD=$SMB_D
PW=${V[MGMT_PASSWORD]}
# the saved password goes with the saved account and the saved folder only: a new user, or another folder, typed without
# the password is not tried with it (the folder named is the kiosk's to choose: the saved password would go to it as NTLM)
if [ -z "$PW" ] && { [ -z "$MU" ] || [ "$MU" = "$(kv username "$CRED")" ]; } && [ -n "$(cfg MGMT_SHARE)" ] && [ "$(smb_share_key "$SH")" = "$(smb_share_key "$(cfg MGMT_SHARE)")" ]; then PW=$(kv password "$CRED"); fi
[ -n "$MU" ] || { MU=$(kv username "$CRED"); MD=${MD:-$(kv domain "$CRED")}; }
[ -n "$MU" ] && [ -n "$PW" ] || { echo "$L_SHARE_TEST_NOACCOUNT"; exit 1; }
D=$(mktemp -d /run/otr-share-test.XXXXXX); chmod 700 "$D"; mkdir "$D/m"; C="$D/cred"
trap 'mountpoint -q "$D/m" && umount -l "$D/m"; rm -rf "$D"' EXIT
( umask 077; { echo "username=$MU"; echo "password=$PW"; [ -n "$MD" ] && echo "domain=$MD"; } > "$C" )
err=$(cifs_mount "$SH" "$D/m" "$C" ro 2>&1); rc=$?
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
  *) printf '%s\n' "$(otr_fmt "$L_SHARE_TEST_OTHER" "$(tail -1 <<< "$err" | cut -c1-160)")" ;;
esac
exit 1
