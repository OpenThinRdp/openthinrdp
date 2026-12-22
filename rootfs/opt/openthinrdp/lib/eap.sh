# 802.1X and the Wi-Fi networks are Python (otr/net): their names for the shell programs. Source it after common.sh.
eap_missing(){ "$OTR/run" net.eap missing "$1"; }
eap_warning(){ "$OTR/run" net.eap warning; }
wifi_known_names(){ "$OTR/run" net.wifi names; }
# wifi_conf_update [KEY]: the file of wpa_supplicant written again, with the key of the main network and those of the
# others typed now (WIFI_NEWKEY[2..4])
wifi_conf_update(){ local n
  { [ -z "${1-}" ] || echo "1 $1"; for n in "${!WIFI_NEWKEY[@]}"; do echo "$n ${WIFI_NEWKEY[$n]}"; done; } | "$OTR/run" net.wifi conf; }
