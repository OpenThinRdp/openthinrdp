# bt.sh (the Bluetooth page of the settings, run as root): scan, pair and remove with a bluetoothctl and a systemctl that
# say what the test wants. Sourced by run-tests.sh (ok, $OTR).
BTD=$(mktemp -d); mkdir $BTD/bin $BTD/sys $BTD/sys/hci0
cat > $BTD/bin/bluetoothctl <<EOT
#!/bin/bash
echo "\$*" >> $BTD/log
for a; do case \$a in devices|info|pair|remove|trust|connect|scan|power) c=\$a ;; esac; done
case \$c in
  devices) [ "\${2-}" = Paired ] && cat $BTD/paired || cat $BTD/devices ;;
  info) echo "	Name: Headset" ;;
  pair) cat $BTD/pair-out ;;
  remove) cat $BTD/rm-out; exit \$(cat $BTD/rm-rc) ;;
esac
exit 0
EOT
printf '#!/bin/bash\nexit 0\n' > $BTD/bin/systemctl
chmod +x $BTD/bin/*
bt(){ PATH=$BTD/bin:$PATH OTR_BT_SYS=$BTD/sys OTR_LOCK_WAIT=1 $OTR/bt.sh "$@" </dev/null; }
printf 'Device AA:BB:CC:DD:EE:01 Speaker\t1\nDevice AA:BB:CC:DD:EE:02 Mouse\nDevice AA:BB:CC:DD:EE:03 AA-BB-CC-DD-EE-03\nDevice AA:BB:CC:DD:EE:04 Key\033board\nDevice nonsense Bad\n' > $BTD/devices
printf 'Device AA:BB:CC:DD:EE:02 Mouse\n' > $BTD/paired
r=$(bt scan); rc=$?
ok "bt.sh scan: a name from the air has no tab or control character (it cannot fake the paired flag), no name or a bad address is left out" '[ $rc = 0 ] &&
  [ "$r" = "$(printf "AA:BB:CC:DD:EE:01\tSpeaker1\t0\nAA:BB:CC:DD:EE:02\tMouse\t1\nAA:BB:CC:DD:EE:04\tKeyboard\t0")" ]'
: > $BTD/log
ok "bt.sh pair/remove: a bad address is refused (2) and bluetoothctl is not asked" '! bt pair "AA:BB;id" >/dev/null && [ $(bt pair "zz"; echo $?) = 2 ] && [ $(bt remove ""; echo $?) = 2 ] && ! grep -qE "pair|remove" $BTD/log'
echo "Pairing successful" > $BTD/pair-out; : > $BTD/log
ok "bt.sh pair: paired, trusted and connected (a lower case address is read as upper case), the event says it" 'bt pair aa:bb:cc:dd:ee:09 >/dev/null; [ $? = 0 ] && grep -q "trust AA:BB:CC:DD:EE:09" $BTD/log && grep -q "connect AA:BB:CC:DD:EE:09" $BTD/log && grep -q "Bluetooth: Headset (AA:BB:CC:DD:EE:09) paired" $OTR_EVENTS'
echo "Failed to pair: org.bluez.Error.AuthenticationFailed" > $BTD/pair-out; : > $BTD/log
ok "bt.sh pair: a pairing that fails exits 1, nothing is trusted" 'bt pair AA:BB:CC:DD:EE:09 >/dev/null; [ $? = 1 ] && ! grep -q "trust" $BTD/log'
echo 0 > $BTD/rm-rc; : > $BTD/rm-out; : > $BTD/paired
ok "bt.sh remove: removed exits 0 and the event says it" 'bt remove AA:BB:CC:DD:EE:09 >/dev/null; [ $? = 0 ] && grep -q "Bluetooth: AA:BB:CC:DD:EE:09 removed" $OTR_EVENTS'
echo 1 > $BTD/rm-rc; echo "Failed to remove device" > $BTD/rm-out
r=$(bt remove AA:BB:CC:DD:EE:09); rc=$?
ok "bt.sh remove: a failure exits 1, says why in the language of the device and is in the events" '[ $rc = 1 ] && [ "$r" = "$(. $OTR/lib/common.sh; otr_lang; echo "$L_BT_REMOVE_FAIL")" ] && grep -q "Bluetooth: removing AA:BB:CC:DD:EE:09 failed" $OTR_EVENTS'
echo 0 > $BTD/rm-rc; echo "Device has been removed but Failed to something" > $BTD/rm-out
ok "bt.sh remove: a failure said in words with exit 0 (older bluetoothctl) is a failure too" '[ $(bt remove AA:BB:CC:DD:EE:09 >/dev/null; echo $?) = 1 ]'
( flock 9; sleep 4 ) 9>/run/openthinrdp-bt.lock & sleep 0.5
r=$(bt scan); rc=$?; wait
ok "bt.sh: a second run waits for the first and, not served in time, says it is busy (6)" '[ $rc = 6 ] && [ "$r" = "$(. $OTR/lib/common.sh; otr_lang; echo "$L_BT_BUSY")" ]'
rmdir $BTD/sys/hci0
r=$(bt scan); rc=$?
ok "bt.sh: no adapter says so (3)" '[ $rc = 3 ] && [ "$r" = "$(. $OTR/lib/common.sh; otr_lang; echo "$L_BT_NOADAPTER")" ]'
