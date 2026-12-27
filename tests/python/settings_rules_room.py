"""What the tests of test_settings_rules*.py share."""

from otr import conf

A_HASH = f"pbkdf2-sha256:600000:{'a' * 32}:{'b' * 64}"


# key -> what is refused for it, with the text the person reads
REFUSED = {
    "HOSTNAME": (["a_b", "12"], "BAD_HOSTNAME"),
    "VPN_ADDRESS": (["10.0.0.1"], "BAD_VPN_ADDRESS"),
    "VPN_ROUTES": (["10.0.0.0"], "BAD_VPN_ROUTE"),
    "VPN_DNS": (["10.0.0"], "BAD_VPN_DNS"),
    "VPN_SERVER_KEY": (["short="], "BAD_VPN_KEY"),
    "WAKE_MAC": (["aa:bb:cc"], "BAD_WAKE_MAC"),
    "EAP_SERVER_NAME": (["a_b"], "BAD_EAP_SERVER"),
    "WEB_ALLOW": (["ftp://x"], "BAD_WEBALLOW"),
    "USB_REDIRECT": (["12:34"], "BAD_USBLIST"),
    "BG_TOP": (["red"], "BAD_COLOR"),
    "SIGNIN_KDCS": (["a_b"], "BAD_SIGNIN_KDCS"),
    "NTP": (["a_b"], "BAD_NTP"),
    "BROKER_FALLBACK": (["pc:0"], "BAD_FALLBACK"),
    "CONNECTIONS": (["a_b"], "BAD_CONNECTIONS"),
    "BROKER": (["pc:65536", "a_b:1"], "BAD_BROKER"),
    "VPN_SERVER": (["a_b"], "BAD_VPN_SERVER"),
    "RDP_GATEWAY": (["a_b"], "BAD_RDP_GATEWAY"),
    "SHUTDOWN_SECS": (["3601", "1.5", ""], "BAD_SHUTDOWN"),
    "SIGNIN_LOCK": (["481"], "BAD_SIGNIN_LOCK"),
    "REPORT_INTERVAL": (["1x", "999", "1", "31"], "BAD_INTERVAL"),
    "TITLE": (["x" * 201, "a|b"], "BAD_TITLE"),
    "DOMAIN": (["a_b"], "BAD_DOMAIN"),
    "DISPLAY_RESOLUTION": (["big", "99x99", "1920x"], "BAD_RESOLUTION"),
    "TIMEZONE": (["Nowhere/City", "Europe/Rome/../Rome", "/etc/passwd"], "BAD_TZ"),
    "LANGUAGE": (["x", "ita"], "BAD_LANGUAGE"),
    "WIFI_COUNTRY": (["ITA", "1T"], "BAD_COUNTRY"),
    "UPDATE_TO": (["1 2", "1/2"], "BAD_UPDATE_TO"),
    "UPDATE_HOURS": (["25-2", "2", "7-7", "1-25"], "BAD_UPDATE_HOURS"),
    "POWER_ON_DAYS": (["8a"], "BAD_DAYS"),
    "SETTINGS_PIN_SHA256": (["1234", "pbkdf2-sha256:1:aa:bb"], "BAD_PIN"),
    "SIGNIN_NETBIOS": (["a_b"], "BAD_SIGNIN_NETBIOS"),
    "EAP_CA": (["../x.crt", "x.pem"], "BAD_EAP_CA"),
    "DEFAULT_USER": (["a b"], "BAD_USER"),
    "WIFI_SSID_2": (['a"b', "a|b", "a\\b"], "BAD_SSID"),
}


# key -> what is typed, what is stored
TAKEN = {
    "SHUTDOWN_SECS": [("0", "0"), ("3600", "3600")],
    "SIGNIN_LOCK": [("480", "480"), ("05", "5")],
    "REPORT_INTERVAL": [("", "5"), ("07", "7"), (str(conf.REPORT_LEAST), str(conf.REPORT_LEAST)), (" 1 0", "10")]
    + [(str(conf.REPORT_MOST), str(conf.REPORT_MOST))],
    "TITLE": [("x" * 200, "x" * 200)],
    "DEFAULT_USER": [("", "")],
    "DISPLAY_SCALE": [("125 %", "125")],
    "CAMERA_MAX": [("720p30", "720p"), ("fhd", "1080p"), ("1080p60", "1080p")],
    "SESSION_CLOSE_KEY": [("Alt+Ctrl+q", "ctrl+alt+q")],
    "DISPLAY_RESOLUTION": [("", "native"), ("Nativa", "native"), ("auto", "native"), ("800*600", "800x600")],
    "TIMEZONE": [("", ""), ("Europe/Rome", "Europe/Rome")],
    "LANGUAGE": [("EN", "en")],
    "WIFI_COUNTRY": [("", ""), ("it", "IT")],
    "UPDATE_TO": [("", "latest"), ("ultimo", "latest"), ("ultima", "latest"), ("0.5.0", "0.5.0")],
    "UPDATE_IGNORE": [("", ""), ("ultima", "ultima")],
    "UPDATE_HOURS": [("", ""), ("2-5", "2-5"), ("22 - 24", "22-24")],
    "POWER_ON_DAYS": [("", "1234567"), ("7,7;1", "17")],
    "SETTINGS_PIN_SHA256": [("", ""), (A_HASH.upper(), A_HASH)],
    "BROKER": [("", ""), ("pc:3390", "pc:3390"), ("fd00::1", "fd00::1"), ("192.0.2.1", "192.0.2.1")],
    "VPN_ADDRESS": [("", "")],
    "VPN_SERVER_KEY": [("", ""), ("A" * 42 + "A=", "A" * 42 + "A=")],
    "WAKE_MAC": [("", "")],
    "EAP_CA": [("", "system"), ("System", "system"), ("site_ca.crt", "site_ca.crt")],
    "WIFI_SSID": [("é" * 16, "é" * 16)],
}


STATIC = {
    "NETMODE": "static",
    "IPADDR": "192.0.2.10",
    "NETMASK": "255.255.255.0",
    "GATEWAY": "192.0.2.1",
    "DNS1": "192.0.2.53",
}
