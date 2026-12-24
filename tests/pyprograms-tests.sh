# The key made by the TPM (lib/signin-keygen.py) and the wait for the Raspberry Pi of QEMU. Sourced by run-tests.sh (ok, $OTR).
PD=$(mktemp -d)

# --- lib/signin-keygen.py: what can be tested without a TPM -----------------------------------------------------------
python3 $OTR/lib/signin-keygen.py >/dev/null 2>$PD/k1.err
k1=$?
echo 1234 | python3 $OTR/lib/signin-keygen.py $PD/k.tss >/dev/null 2>$PD/k2.err
k2=$?
echo 0123456789abcdef0123456789abcdef | python3 $OTR/lib/signin-keygen.py $PD/nodir/k.tss >/dev/null 2>$PD/k3.err
k3=$?
echo 0123456789ABCDEF0123456789abcdef | python3 $OTR/lib/signin-keygen.py $PD/k.tss >/dev/null 2>$PD/k4.err
k4=$?
echo 0123456789abcdef0123456789abcdef | python3 $OTR/lib/signin-keygen.py $PD/k.tss >/dev/null 2>$PD/k5.err
k5=$?
ok "signin-keygen: the usage, a bad authorization (length, capitals) and an unwritable file are told as what they are, each ends with a code" '[ $k1 = 1 ] && grep -q "^usage: signin-keygen.py FILE" $PD/k1.err && [ $k2 = 1 ] && grep -q "32 hexadecimal" $PD/k2.err &&
  [ $k4 = 1 ] && grep -q "32 hexadecimal" $PD/k4.err && [ $k3 = 1 ] && grep -q "cannot write .*nodir/k.tss" $PD/k3.err && ! grep -q "TPM" $PD/k3.err'
ok "signin-keygen: with no TPM it ends with the reason, leaves no key file, and the file would have been made 0600 (umask 077 first)" '[ $k5 = 1 ] && [ ! -e $PD/k.tss ] && grep -q "missing\|did not make" $PD/k5.err &&
  grep -q "^os.umask(0o077)" $OTR/lib/signin-keygen.py'
ok "signin-key.sh: the wrapped key is 640 for the kiosk group only (FreeRDP of the kiosk reads it), not for everybody (source: no TPM to enrol here)" 'grep -q "chmod 640 \"\$SD/p/\$id.new/key.tss\"" $OTR/signin-key.sh'

# rpi-qemu.sh wait-boot (the Raspberry Pi image booted in QEMU needs the built image: no CI runner has it, so the
# waiting is tested against a serial.log written here): the marker found ends it with 0, no marker in the time given is
# 1, a missing log too
RQ=$(mktemp -d)
printf 'kernel messages\nDebian GNU/Linux 13 openthinrdp ttyAMA0\n\nopenthinrdp login: ' >$RQ/serial.log
ok "rpi-qemu.sh wait-boot: a login prompt on the serial log is a boot" 'POLL=1 bash /src/tests/rpi-qemu.sh wait-boot $RQ 10 | grep -q "^booted after"'
printf 'kernel messages\nstill starting\n' >$RQ/serial.log
ok "rpi-qemu.sh wait-boot: no boot marker in the time given is a failure, said" '! POLL=1 bash /src/tests/rpi-qemu.sh wait-boot $RQ 2 2>$RQ/err && grep -q "no boot marker" $RQ/err'
ok "rpi-qemu.sh wait-boot: a missing serial log is a failure, a marker of the caller is used" 'rm $RQ/serial.log; ! POLL=1 bash /src/tests/rpi-qemu.sh wait-boot $RQ 1 2>/dev/null && echo "up now" > $RQ/serial.log && BOOT_MARKER="up now" POLL=1 bash /src/tests/rpi-qemu.sh wait-boot $RQ 5 >/dev/null'
rm -rf $RQ
rm -rf $PD
