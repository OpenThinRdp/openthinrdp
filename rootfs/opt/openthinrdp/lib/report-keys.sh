# The SSH keys of the administrators (config\authorized_keys): only well-formed key lines, revoked with the file.
# Part of report.sh, sourced by it: the code is run as report.sh runs it (same variables), by calling report_keys.
report_keys(){
    # SSH keys of the administrators: config\authorized_keys, only well-formed public key lines.
    # Removed from the folder after being used = keys revoked: back to the keys built into the image,
    # kept aside the first time.
    [ -f "$OTR_LIB/authorized_keys.image" ] || { cp "$OTR_ETC/authorized_keys" "$OTR_LIB/authorized_keys.image" 2>/dev/null || : > "$OTR_LIB/authorized_keys.image"; }
    # With signing off, a file missing from the folder may be a partial copy or a mount glitch: the keys go back to the
    # image only when it is missing at two reports in a row.
    if [ -f "$MNT/config/authorized_keys" ]; then rm -f "$OTR_LIB/authorized_keys.gone"; fi
    if [ ! -f "$MNT/config/authorized_keys" ] && [ -f "$OTR_LIB/authorized_keys.central" ] && ! gone_keep config/authorized_keys &&
       [ "${SIGNED-0}" = 0 ] && [ ! -f "$OTR_LIB/authorized_keys.gone" ]; then
      touch "$OTR_LIB/authorized_keys.gone"
      ev "SSH keys of the management folder: config\\authorized_keys is missing, the keys in use are kept until the next report"
    elif [ ! -f "$MNT/config/authorized_keys" ] && [ -f "$OTR_LIB/authorized_keys.central" ] && ! gone_keep config/authorized_keys; then
      rm -f "$OTR_LIB/authorized_keys.gone"
      install -m644 "$OTR_LIB/authorized_keys.image" "$OTR_ETC/authorized_keys"
      mv -f "$OTR_LIB/authorized_keys.central" "$OTR_LIB/authorized_keys.central.old"
      ev "SSH keys of the management folder removed (config\\authorized_keys is gone, as signed or at two reports in a row): back to the keys of the image"; "$OTR/apply.sh" now
    fi
    AK=""; [ ! -f "$MNT/config/authorized_keys" ] || AK=$(take config/authorized_keys) || AK=keep
    if [ "$AK" = keep ]; then :
    elif [ -n "$AK" ] && ! signed_ok "$AK" config/authorized_keys; then unsigned config/authorized_keys
    elif [ -n "$AK" ]; then
      unsigned config/authorized_keys ok
      touch "$OTR_LIB/authorized_keys.central"
      # a file saved as UTF-16 (Windows PowerShell 5.1 Out-File) is read as such
      { case "$(head -c2 "$AK" | od -An -tx1 | tr -d ' \n')" in fffe|feff) iconv -f UTF-16 -t UTF-8 "$AK" 2>/dev/null ;; *) cat "$AK" ;; esac; } |
        sed '1s/^\xEF\xBB\xBF//' | tr -d '\r' | grep -E '^(ssh-ed25519|ssh-rsa|ecdsa-sha2-nistp(256|384|521)|sk-ssh-ed25519@openssh.com) [A-Za-z0-9+/=]+( .*)?$' > "$OTR_LIB/authorized_keys.new"
      # no valid key line in the signed file: the file in use stays (an empty authorized_keys locks the administrators out)
      if [ ! -s "$OTR_LIB/authorized_keys.new" ]; then ev "SSH keys of the management folder: no valid key line in config\\authorized_keys, the keys in use are kept"
      elif ! cmp -s "$OTR_LIB/authorized_keys.new" "$OTR_ETC/authorized_keys"; then
        install -m644 "$OTR_LIB/authorized_keys.new" "$OTR_ETC/authorized_keys"; ev "SSH keys updated from the management folder ($(wc -l < "$OTR_ETC/authorized_keys"))"
        "$OTR/apply.sh" now
      fi
      rm -f "$OTR_LIB/authorized_keys.new"
    fi
}
