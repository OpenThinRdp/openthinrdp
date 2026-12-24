# Signing in with a PIN or a badge: its settings, and what the image has for it (the rest: tests/python/test_credentials.py).
# Sourced by run-tests.sh.
ok "sign-in settings: password by default, the Windows password as a way out off; the values (anything but on is off), the minutes, the NetBIOS name and the domain controllers checked; kept for the management folder" '[ "$(cfg SIGNIN)" != x ] &&
  grep -q "^SIGNIN=password$" $OTR_DEFAULTS && grep -q "^SIGNIN_PASSWORD=off$" $OTR_DEFAULTS && grep -q "^SIGNIN_DESKTOP=station$" $OTR_DEFAULTS &&
  check x "$(printf "SIGNIN=badge-pin\nSIGNIN_PASSWORD=on\nSIGNIN_DESKTOP=personal\nSIGNIN_LOCK=15\nSIGNIN_KDCS=dc1.example.test dc2.example.test\nSIGNIN_NETBIOS=EXAMPLE\nBADGE_READER=ffff:0035")" &&
  [ "$(printf "SIGNIN_PASSWORD=maybe\n" > $T; $OTR/save-config.sh $T --print 2>/dev/null | grep "^SIGNIN_PASSWORD=")" = SIGNIN_PASSWORD=off ] && ! check x "SIGNIN_LOCK=999" &&
  ! check x "SIGNIN_NETBIOS=ABCDEFGHIJKLMNOP" && ! check x "SIGNIN_KDCS=dc1.example.test bad/name" && ! check x "BADGE_READER=nope" &&
  grep -q "^&fixed SIGNIN SIGNIN_PASSWORD SIGNIN_DESKTOP SIGNIN_LOCK SIGNIN_KDCS SIGNIN_NETBIOS BADGE_READER$" $OTR/settings.schema'

ok "sign-in image: the Kerberos for Windows Server 2025 and the TPM provider built with FreeRDP, tpm2-tools in the image" 'grep -qF "\"\$IMG\" bash /inside-krb5.sh" /src/image/freerdp/build-debs.sh && grep -qF "\"\$IMG\" bash /inside-tpm2-openssl.sh" /src/image/freerdp/build-debs.sh &&
  grep -qx "FREERDP_OPTIONAL=\"openthinrdp-krb5 tpm2-openssl\"" /src/image/common.sh && grep -q "freerdp_copy /out/freerdp" /src/image/customize.sh && grep -qx "tpm2-tools" /src/image/packages.list &&
  grep -q "case TPM2_RH_ENDORSEMENT:" /src/image/freerdp/tpm2-openssl-endorsement-parent.patch'
ok "OpenSSL for the TPM keeps everything else on the default provider" 'grep -qx "default_properties = ?provider=default" $OTR/lib/openssl-tpm2.cnf &&
  [ "$(grep -c "^activate = 1" $OTR/lib/openssl-tpm2.cnf)" = 2 ] && OPENSSL_CONF=$OTR/lib/openssl-tpm2.cnf openssl dgst -sha256 /etc/hostname >/dev/null 2>&1'
