# The wrong secrets of this device in a row. Sourced by signin-key.sh (FAILS, WAIT_FROM, BLOCK_AT; people).
# the count of wrong secrets: a line "N UNTIL" (the time the wait ends), then the name each was tried for, in small
# letters, "-" for none; fails_add NAME counts one more, FW = the wait it brings
fails_read() {
  FN=0 FU=0
  { read -r FN FU <"$FAILS"; } 2>/dev/null
  [[ $FN =~ ^[0-9]{1,4}$ ]] || FN=0
  [[ $FU =~ ^[0-9]{1,12}$ ]] || FU=0
}
fails_add() {
  local now
  now=$(date +%s)
  FN=$((FN + 1))
  FW=0
  [ "$FN" -ge $WAIT_FROM ] && [ "$FN" -lt $BLOCK_AT ] && {
    FW=$((60 << (FN - WAIT_FROM)))
    [ $FW -le 86400 ] || FW=86400
  }
  FU=$((now + FW))
  mkdir -p "$OTR_LIB"
  local name=${1:--}
  (
    umask 077
    {
      echo "$FN $FU"
      tail -n +2 "$FAILS" 2>/dev/null
      echo "${name,,}"
    } >"$FAILS.new" && mv "$FAILS.new" "$FAILS"
  )
}
# fails_forget USER, who got in: forgotten are the wrong ones for that name and those that could open nobody (a name
# nobody here has). Those for no name are forgotten too where a badge has to be held, as a bad reading cannot be told
# from a guess; with a PIN alone they could open anybody's, and stay until the manager unblocks the device
fails_forget() {
  local me=${1,,} enrolled name left=()
  enrolled=$(people | cut -d' ' -f3)
  enrolled=${enrolled,,}
  while read -r name; do
    if [ "$name" = - ]; then
      [ "$(cfg SIGNIN)" = pin ] || continue
    elif [ "$name" = "$me" ] || ! grep -qxF -- "$name" <<<"$enrolled"; then continue; fi
    left+=("$name")
  done < <(tail -n +2 "$FAILS" 2>/dev/null)
  if [ ${#left[@]} = 0 ]; then
    rm -f "$FAILS"
    return
  fi
  (
    umask 077
    printf '%s\n' "${#left[@]} 0" "${left[@]}" >"$FAILS"
  )
}
