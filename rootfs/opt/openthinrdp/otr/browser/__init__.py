"""The browsers a device can have (BROWSER). None is in the image: the one chosen is installed where a page is shown."""

from dataclasses import dataclass
from pathlib import Path

from .. import conf, device
from ..repository import Repository

EVERYWHERE = ("amd64", "arm64")
ORIGIN = "53openthinrdp-browser"
UNIT = "openthinrdp-browser-install"  # the install in the background


@dataclass(frozen=True)
class Browser:
    name: str  # of the setting
    label: str
    package: str  # its command too
    family: str  # the packages that go with it, as dpkg-query matches them
    architectures: tuple[str, ...] = EVERYWHERE
    repository: Repository | None = None  # None: Debian's
    defaults: Path | None = None  # where its daily job, which writes its repository again, is told not to


CHROMIUM = Browser("chromium", "Chromium", "chromium", "chromium*")
TABLE = {
    browser.name: browser
    for browser in (
        CHROMIUM,
        Browser("firefox", "Firefox ESR", "firefox-esr", "firefox-esr*"),
        Browser(
            "brave",
            "Brave",
            "brave-browser",
            "brave-*",
            repository=Repository(
                source="https://brave-browser-apt-release.s3.brave.com/ stable main",
                key="https://brave-browser-apt-release.s3.brave.com/brave-browser-archive-keyring.gpg",
                pins=(
                    "DBF1A116C220B8C7164F98230686B78420038257",
                    "47D32A74E9A9E013A4B4926C68D513D36A73CD96",
                    "B2A3DCA350E67256740DF904DE4EC67BE4B0DCA0",
                ),
                keyring="otr-brave.gpg",
                list="brave-browser-release",
                origin=ORIGIN,
            ),
        ),
        Browser(
            "chrome",
            "Google Chrome",
            "google-chrome-stable",
            "google-chrome-stable",
            architectures=("amd64",),
            repository=Repository(
                source="https://dl.google.com/linux/chrome/deb/ stable main",
                key="https://dl.google.com/linux/linux_signing_key.pub",
                pins=("EB4C1BFD4F042F6DDDCCEC917721F63BD38B4796",),
                keyring="otr-chrome.asc",
                list="google-chrome",
                origin=ORIGIN,
            ),
            defaults=Path("/etc/default/google-chrome"),
        ),
        Browser(
            "edge",
            "Microsoft Edge",
            "microsoft-edge-stable",
            "microsoft-edge-stable",
            architectures=("amd64",),
            repository=Repository(
                source="https://packages.microsoft.com/repos/edge stable main",
                key="https://packages.microsoft.com/keys/microsoft.asc",
                pins=("BC528686B50D79E339D3721CEB3E94ADBE1229CF",),
                keyring="otr-edge.asc",
                list="microsoft-edge",
                origin=ORIGIN,
            ),
            defaults=Path("/etc/default/microsoft-edge"),
        ),
    )
}


def available() -> dict[str, Browser]:
    """Those their makers build for this processor, in the order of the settings page."""
    return {name: browser for name, browser in TABLE.items() if device.architecture() in browser.architectures}


def chosen(settings: conf.Layers) -> Browser:
    return TABLE.get(settings.get("BROWSER"), CHROMIUM)


def wanted(settings: conf.Layers) -> Browser | None:
    """A web page, on a button or as the whole kiosk, is the only reason a device has a browser."""
    page = settings.get("KIOSK_URL") or settings.get("WEB_BUTTON") not in ("", "none")
    return chosen(settings) if page else None
