"""What the browsers may do, from the settings.

WEB_BUTTON=app opens WEB_URL and the sites of WEB_ALLOW alone; otherwise every site, never the files of the device (the
settings, the logs) nor the pages of the browser itself. Always: no sign-in, no sync, no extensions, no downloads, no
developer tools, no guest or private windows, no file dialogs. Every browser that can be chosen has the rules before it
is there: Chromium and its kin read the same JSON, each in a folder of its own; Firefox has words of its own, and none
that forbids downloads or closes about:preferences: what it downloads goes to /tmp, emptied at every start."""

import json
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from .. import conf, files, paths, proxy

CHROMIUM_FOLDERS = (
    Path("/etc/chromium/policies/managed"),
    Path("/etc/brave/policies/managed"),
    Path("/etc/opt/chrome/policies/managed"),
    Path("/etc/opt/edge/policies/managed"),
)
FIREFOX = Path("/etc/firefox/policies/policies.json")  # Debian's folder
CHROMIUM_ALWAYS = {
    "AllowFileSelectionDialogs": False,
    "BrowserSignin": 0,
    "SyncDisabled": True,
    "BrowserGuestModeEnabled": False,
    "BrowserAddPersonEnabled": False,
    "IncognitoModeAvailability": 1,
    "DeveloperToolsAvailability": 2,
    "DownloadRestrictions": 3,
    "ExtensionInstallBlocklist": ["*"],
    "PasswordManagerEnabled": False,
    "DefaultBrowserSettingEnabled": False,
    "MetricsReportingEnabled": False,
    "PromotionalTabsEnabled": False,
    "TranslateEnabled": False,
    "BackgroundModeEnabled": False,
    "AutoplayAllowed": False,
    "BraveRewardsDisabled": True,
    "BraveWalletDisabled": True,
    "BraveVPNDisabled": True,
    "BraveAIChatEnabled": False,
    "HideFirstRunExperience": True,
    "EdgeCollectionsEnabled": False,
    "ShowRecommendationsEnabled": False,
}
FIREFOX_ALWAYS = {
    "BlockAboutConfig": True,
    "BlockAboutProfiles": True,
    "BlockAboutAddons": True,
    "BlockAboutSupport": True,
    "AllowFileSelectionDialogs": False,
    "DownloadDirectory": "/tmp/downloads",
    "PromptForDownloadLocation": False,
    "Permissions": {"Autoplay": {"Default": "block-audio-video", "Locked": True}},
    "TranslateEnabled": False,
    "UserMessaging": {"SkipOnboarding": True, "MoreFromMozilla": False, "FeatureRecommendations": False},
    "DisableFirefoxAccounts": True,
    "DisableDeveloperTools": True,
    "DisablePrivateBrowsing": True,
    "DisableTelemetry": True,
    "DisableFirefoxStudies": True,
    "DisablePocket": True,
    "DontCheckDefaultBrowser": True,
    "OverrideFirstRunPage": "",
    "OverridePostUpdatePage": "",
    "ExtensionSettings": {"*": {"installation_mode": "blocked"}},
    "PasswordManagerEnabled": False,
}
INSIDE = ["file://*", "view-source:*", "chrome://*", "edge://*", "brave://*"]
NEW_TAB = ["chrome://print", "chrome://newtab", "chrome://new-tab-page", "edge://newtab", "brave://newtab"]


def only(settings: conf.Layers) -> list[str]:
    """The addresses that can be opened, nothing else beside them; none: every site."""
    home = settings.get("WEB_URL")
    if settings.get("WEB_BUTTON") != "app" or not home:
        return []
    site = urlsplit(home)
    return [f"{site.scheme}://{site.netloc}", *settings.get("WEB_ALLOW").split()]


def chromium(settings: conf.Layers) -> dict[str, Any]:
    sites, home = only(settings), settings.get("WEB_URL")
    site = proxy.read(settings.get("PROXY"))  # with a user, the relay of this device: the browser asks nothing
    through = {"ProxyMode": "fixed_servers", "ProxyBypassList": ",".join(proxy.bypass(settings))}
    return {
        **({"ProxySettings": {**through, "ProxyServer": site.local}} if site else {}),
        "URLBlocklist": ["*"] if sites else INSIDE,
        "URLAllowlist": [*sites, "chrome://print"] if sites else NEW_TAB,
        **({"HomepageLocation": home, "HomepageIsNewTabPage": False} if home else {}),
        **CHROMIUM_ALWAYS,
    }


def match_pattern(address: str) -> str:
    """Everything under ADDRESS, as Firefox writes it: always with a path, never with a port (every one matches)."""
    parts = urlsplit(address)
    return f"{parts.scheme}://{parts.hostname}{parts.path or '/'}*"


def firefox(settings: conf.Layers) -> dict[str, Any]:
    """The authorities of the organization too: Chromium and its kin take them from NSS (otr/kiosk/browser.py)."""
    sites, home = only(settings), settings.get("WEB_URL")
    authorities = sorted(map(str, (paths.ETC / "ca").glob("*.crt")))
    allowed = {"Block": ["<all_urls>"], "Exceptions": [match_pattern(site) for site in sites]}
    site = proxy.read(settings.get("PROXY"))
    through = {"Mode": "manual", "Locked": True, "UseHTTPProxyForAllProtocols": True}
    bypass = {"Passthrough": ", ".join(proxy.bypass(settings))}
    return {
        **({"Proxy": {**through, **bypass, "HTTPProxy": site.local}} if site else {}),
        "WebsiteFilter": allowed if sites else {"Block": ["file:///*"]},
        **({"Homepage": {"URL": home, "StartPage": "homepage", "Locked": True}} if home else {}),
        **({"Certificates": {"Install": authorities}} if authorities else {}),
        **FIREFOX_ALWAYS,
    }


def write(settings: conf.Layers) -> None:
    rules = json.dumps(chromium(settings), indent=2) + "\n"
    for folder in CHROMIUM_FOLDERS:
        files.update(folder / "openthinrdp.json", rules)
    files.update(FIREFOX, json.dumps({"policies": firefox(settings)}, indent=2) + "\n")
