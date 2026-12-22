# Signing in with a PIN or a badge (SIGNIN): what the sign-in screen asks, whose secret it was (signin-key.sh find,
# as root), the Kerberos and the options of a sign-in with a certificate, the badge readers, leaving an idle session.
# Part of kiosk.sh; sourced by kiosk.sh only, after its state and the other libraries.
# Its state is in kiosk.sh (SIGNIN_*, BADGE_*).


# signin_ui: SIGNIN_UI and SIGNIN_FIXED for the next sign-in screen. The PIN or the badge only on a device with a TPM 2.0
# and somebody enrolled here (the folders of the people are listed for anyone, their content is root's; a folder .new
# is a person still waiting for the certificate, who cannot sign in yet)
signin_ui(){ local v
  SIGNIN_UI=""; SIGNIN_FIXED=0
  cfgv v SIGNIN; case "$v" in pin|badge|badge-pin) ;; *) return 0 ;; esac
  [ -c "$SIGNIN_TPM" ] && compgen -G "$SIGNIN_DIR/p/*/user" | grep -qv '\.new/user$' || return 0
  SIGNIN_UI=$v
  cfgv v SIGNIN_DESKTOP; [ "$v" = personal ] || SIGNIN_FIXED=1; }

# a wait in words: "2 minutes", "45 seconds" (the texts of the device have no plural forms: the number and the unit)
signin_wait_text(){ local s=$1; if [ "$s" -ge 120 ]; then printf '%d min' $(( (s + 59) / 60 )); else printf '%d s' "$s"; fi; }

# signin_find USER SECRET: whose secret it is (signin-key.sh find, as root: it counts the wrong ones). 0 = found: U, P,
# SIGNIN_KIND and SIGNIN_ID set (P is the credential: the PIN of the key, or the Windows password); 1 = said on the
# screen, back to the sign-in
signin_find(){ local out rc first t
  SIGNIN_KIND=""; SIGNIN_ID=""
  out=$(printf '%s\n' "$2" | sudo -n "$OTR/signin-key.sh" find "$1" 2>/dev/null); rc=$?
  case $rc in
    0) first=${out%%$'\n'*}; read -r SIGNIN_KIND SIGNIN_ID U <<< "$first"; P=${out#*$'\n'}; P=${P%$'\n'}
       if [ "$SIGNIN_KIND" = cert ] && ! signin_krb5; then
         SIGNIN_KIND=""; P=""; ui message --icon=error --text="$(plain "$L_SIGNIN_UNAVAILABLE")" --timeout=20 --button="$L_OK:0" --primary=0 --default=0; return 1
       fi
       return 0 ;;
    3) t=$L_SIGNIN_WRONG ;;
    4) printf -v t "$L_SIGNIN_WAIT" "$(signin_wait_text "${out:-60}")" ;;
    5) t=$L_SIGNIN_BLOCKED ;;
    *) t=$L_SIGNIN_UNAVAILABLE ;;
  esac
  ui message --icon="$([ $rc = 3 ] && echo warn || echo error)" --text="$(plain "$t")" --timeout=10 --button="$L_OK:0" --primary=0 --default=0
  return 1; }

# the domain controllers the certificate of the KDC may name: SIGNIN_KDCS, else the names of the addresses of the domain
# name (every domain controller registers one). MIT Kerberos accepts the KDC's certificate when its DNS name is one of
# these (pkinit_kdc_hostname): the certificates of Windows domain controllers carry no Kerberos name for it.
signin_kdcs(){ local v ip n; cfgv v SIGNIN_KDCS; [ -n "$v" ] && { echo "$v"; return; }
  for ip in $(getent ahostsv4 "$1" 2>/dev/null | awk '{print $1}' | sort -u); do
    n=$(getent hosts "$ip" 2>/dev/null | awk '{print $2; exit}'); [[ $n == *.* ]] && echo "$n"; done | sort -u | paste -sd' '; }
# signin_krb5: the Kerberos configuration of a sign-in with a certificate, in the kiosk's folder. 1 = not possible (no
# domain, no authority certificate on the device, no domain controller found), with the reason in the events.
#  - pkinit_anchors: the authority certificates of the site (the ones of the management folder, /etc/openthinrdp/ca)
#  - canonicalize: the reply may name the user's realm in its own way (the NetBIOS name, below)
#  - the realm SIGNIN_NETBIOS (else the first part of the domain) is the same domain: the broker sends the user of the
#    virtual machine with that name (CONTOSO\user), and FreeRDP asks for a ticket in that "realm"
signin_krb5(){ local d r c=$OTR_KRUN/signin-ca.pem f=$OTR_KRUN/krb5-signin.conf k kd nb
  cfgv d DOMAIN; [[ $d == *.* ]] || { ev "sign-in with a certificate: no domain (DOMAIN) set"; return 1; }
  r=${d^^}
  cat "$OTR_ETC"/ca/*.crt > "$c" 2>/dev/null
  grep -q 'BEGIN CERTIFICATE' "$c" 2>/dev/null || { ev "sign-in with a certificate: no authority certificate on the device (ca\\ of the management folder): the domain controller cannot be checked"; return 1; }
  kd=$(signin_kdcs "$d"); [ -n "$kd" ] || { ev "sign-in with a certificate: no domain controller found for $d (SIGNIN_KDCS)"; return 1; }
  cfgv nb SIGNIN_NETBIOS; nb=${nb:-${d%%.*}}; nb=${nb^^}
  { printf '[libdefaults]\n default_realm = %s\n dns_lookup_kdc = true\n canonicalize = true\n pkinit_anchors = FILE:%s\n' "$r" "$c"
    for k in $kd; do printf ' pkinit_kdc_hostname = %s\n' "$k"; done
    if [ "$nb" != "$r" ]; then printf '[realms]\n %s = {\n' "$nb"; for k in $kd; do printf '  kdc = %s\n' "$k"; done; printf ' }\n'; fi
  } > "$f"; }

# signin_options: in connect, for a sign-in with a certificate. The certificate and the key in the TPM as an emulated
# smart card whose PIN is the authorization of the key: the TPM checks it at every use of the key, which never leaves
# it (OpenSSL with the provider of the TPM, lib/openssl-tpm2.cnf; the kiosk is in the group tss). As with a real smart
# card Windows gets the PIN inside the encrypted sign-in, of no use without this TPM. Kerberos only (no NTLM with a
# smart card), with the Kerberos of the image (paChecksum2 for Windows Server 2025, image/freerdp/inside-krb5.sh), for
# this FreeRDP only: connect runs apart from the kiosk (session), nothing else gets these variables.
# Adds to the array o of connect; the authentication package list of RDP_AUTH is not added after it.
signin_options(){ local d=$SIGNIN_DIR/p/$SIGNIN_ID
  # shellcheck disable=SC2054,SC2140  # the comma and the quotes are FreeRDP syntax (/smartcard-logon:cert:FILE,key:FILE), one word
  o+=(/smartcard-logon:cert:"$d/cert.pem",key:"$d/key.tss" /sec:nla /kerberos:pkinit-anchors:FILE:"$OTR_KRUN/signin-ca.pem" /auth-pkg-list:"$KRBPKG")
  export KRB5_CONFIG=$OTR_KRUN/krb5-signin.conf OPENSSL_CONF=$OTR/lib/openssl-tpm2.cnf TPM2OPENSSL_TCTI=device:$SIGNIN_TPM
  [ -d "$SIGNIN_KRB/lib" ] && export LD_LIBRARY_PATH=$SIGNIN_KRB/lib
  return 0; }

# --- the badge readers ------------------------------------------------------------------------------------------------
# lib/badge.py takes the readers for itself (BADGE_READER, else the ones that call themselves so) and writes the number
# of a badge shown into BADGE_TAP: the sign-in screen takes it from there, a session ends on it (session_watch). Started
# with the kiosk and again when the setting changes; stopped when no sign-in asks for a badge.
badge_watch(){ local v ids idsa
  cfgv v SIGNIN; cfgv ids BADGE_READER
  case "$v" in badge|badge-pin) ;; *) [ -n "$BADGE_PID" ] && kill "$BADGE_PID" 2>/dev/null; BADGE_PID=""; return 0 ;; esac
  [ -n "$BADGE_PID" ] && kill -0 "$BADGE_PID" 2>/dev/null && [ "$ids" = "${BADGE_IDS-}" ] && return 0
  [ -n "$BADGE_PID" ] && kill "$BADGE_PID" 2>/dev/null
  : > "$OTR_KRUN/badge.log"; read -ra idsa <<< "$ids"; BADGE_IDS=$ids; python3 "$OTR/lib/badge.py" "$BADGE_TAP" -- "${idsa[@]}" >/dev/null 2>>"$OTR_KRUN/badge.log" & BADGE_PID=$!; }

# --- leaving the session ----------------------------------------------------------------------------------------------
# signin_leave_check FREERDP-PID: in session_watch, every few seconds once the desktop is up, for a sign-in with a PIN or
# a badge. The session leaves the device (FreeRDP ends: the session stays open on its server, as with a disconnect) when
# nobody touched keyboard and mouse for SIGNIN_LOCK minutes, or when a badge is shown (it signs in next). The flag
# kiosk.signinleft tells session why FreeRDP ended. 0 = it left now.
signin_leave_check(){ local m idle
  [ -n "$SIGNIN_KIND" ] && [ -n "$1" ] || return 1
  if [ -s "$BADGE_TAP" ]; then
    mv -f "$BADGE_TAP" "$BADGE_NEXT" 2>/dev/null; echo badge > "$OTR_KRUN/kiosk.signinleft"; kill -TERM "$1" 2>/dev/null; return 0
  fi
  # the time without input: every 5 s (the check of the badge above runs every second)
  (( EPOCHSECONDS - SIGNIN_IDLE_T >= 5 )) || return 1; SIGNIN_IDLE_T=$EPOCHSECONDS
  cfgv m SIGNIN_LOCK; [[ $m =~ ^[0-9]{1,3}$ ]] && [ "$m" -gt 0 ] || return 1
  idle=$(xprintidle 2>/dev/null) || return 1
  [[ $idle =~ ^[0-9]+$ ]] && [ "$idle" -ge $(( m * 60000 )) ] || return 1
  echo "idle $m" > "$OTR_KRUN/kiosk.signinleft"; kill -TERM "$1" 2>/dev/null; return 0; }
