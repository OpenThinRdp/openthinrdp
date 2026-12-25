# Signing in with a PIN or a badge: its settings, and what the image has for it (the rest:
# tests/python/test_credentials.py). Sourced by run-tests.sh.
ok "sign-in settings: password by default, way out off; values, minutes, NetBIOS, DCs checked; kept for the folder" \
  '[ "$(cfg SIGNIN)" = password ] &&
  grep -q "^SIGNIN=password$" $OTR_DEFAULTS && grep -q "^SIGNIN_PASSWORD=off$" $OTR_DEFAULTS &&
    grep -q "^SIGNIN_DESKTOP=station$" $OTR_DEFAULTS &&
  check x "$(printf "SIGNIN=badge-pin\nSIGNIN_PASSWORD=on\nSIGNIN_DESKTOP=personal\nSIGNIN_LOCK=15
SIGNIN_KDCS=dc1.example.test dc2.example.test\nSIGNIN_NETBIOS=EXAMPLE\nBADGE_READER=ffff:0035")" &&
  [ "$(printf "SIGNIN_PASSWORD=maybe\n" > $T; $OTR/save-config.sh $T --print 2>/dev/null | grep '\
'"^SIGNIN_PASSWORD=")" = SIGNIN_PASSWORD=off ] &&
    refused x "SIGNIN_LOCK=999" &&
  refused x "SIGNIN_NETBIOS=ABCDEFGHIJKLMNOP" && refused x "SIGNIN_KDCS=dc1.example.test bad/name" &&
    refused x "BADGE_READER=nope" &&
  grep -q "^&fixed SIGNIN SIGNIN_PASSWORD SIGNIN_DESKTOP SIGNIN_LOCK SIGNIN_KDCS SIGNIN_NETBIOS BADGE_READER$" '\
'$OTR/settings.schema'

ok "OpenSSL for the TPM keeps everything else on the default provider" \
  'grep -qx "default_properties = ?provider=default" $OTR/lib/openssl-tpm2.cnf &&
  [ "$(grep -c "^activate = 1" $OTR/lib/openssl-tpm2.cnf)" = 2 ] &&
    OPENSSL_CONF=$OTR/lib/openssl-tpm2.cnf openssl dgst -sha256 /etc/hostname >/dev/null 2>&1'
