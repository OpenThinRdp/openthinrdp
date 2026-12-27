"""Where a way to a desktop stopped, and why: a phase of progress.PHASES and a word, of FreeRDP's own names or ours.
Never a name or an address: both go to the statistics."""

import re

from .progress import End, Stage

# what the exit code alone says, when FreeRDP gives no name of an error
NAME_CODES = {139, 140}
SECURITY_CODES = {143, 146}
LOGIN_CODES = {132, 134, 135, 144, *range(148, 160)} - {150}
LOGIN_WORDS = ("PASSWORD", "ACCOUNT", "LOGON", "AUTHENTICATION", "KDC", "ACCESS_DENIED", "CREDENTIALS", "REVOKED")
LOGIN_STATES = ("NLA", "AAD", "RDSTLS", "EARLY_USER_AUTH")
BEFORE_LOGIN = ("", "INITIAL", "NEGO")
BROKER_ERRORS = range(0x400, 0x413)  # ERRINFO_CB_...
NEVER_AUTHENTICATED = (*BEFORE_LOGIN, *LOGIN_STATES)
# the codes of an RD Gateway (MS-TSGU), by their low word: FreeRDP names only those of the long form 0x800759xx, the
# short one 0x000059xx reads ERRBASE_UNKNOWN. Written without their E_, which would read as the key of a text
GATEWAY = {
    0x59D8: "PROXY_INTERNALERROR",
    0x59DA: "PROXY_RAP_ACCESSDENIED",
    0x59DB: "PROXY_NAP_ACCESSDENIED",
    0x59DD: "PROXY_TS_CONNECTFAILED",
    0x59E6: "PROXY_MAXCONNECTIONSREACHED",
    0x59E9: "PROXY_CAPABILITYMISMATCH",
    0x59ED: "PROXY_QUARANTINE_ACCESSDENIED",
    0x59EE: "PROXY_NOCERTAVAILABLE",
    0x59F8: "PROXY_COOKIE_AUTHENTICATION_ACCESS_DENIED",
    0x59F9: "PROXY_UNSUPPORTED_AUTHENTICATION_METHOD",
}
GATEWAY_FORMS = (0, 0x8007)  # the high word of the two forms


def _state(end: End) -> str:
    return end.state.removeprefix("CONNECTION_STATE_")


def authenticated(end: End) -> bool:
    """The connection got beyond the sign-in."""
    return _state(end) not in NEVER_AUTHENTICATED


def gateway(end: End) -> str:
    """The name of the error of an RD Gateway, "PROXY_..."; "" when it is none."""
    error = end.error.removeprefix("E_")
    if error.startswith("PROXY_"):
        return error
    return GATEWAY.get(end.last_error & 0xFFFF, "") if end.last_error >> 16 in GATEWAY_FORMS else ""


def _by_error(end: End) -> str:
    """The phase the error itself belongs to; "" when it says none."""
    error = end.error.removeprefix("ERRCONNECT_")
    if "DNS" in error or end.code in NAME_CODES:
        return "name"
    if end.info in BROKER_ERRORS:
        return "broker"
    if found := gateway(end):
        return "reachable" if found == "PROXY_TS_CONNECTFAILED" else "login"
    if any(word in error for word in ("SECURITY_NEGO", "TLS_CONNECT", "HYBRID")) or end.code in SECURITY_CODES:
        return "security"
    return "login" if any(word in error for word in LOGIN_WORDS) or end.code in LOGIN_CODES else ""


def phase(end: End, stage: Stage, brokered: bool) -> str:
    if stage >= Stage.WINDOW:
        return "desktop"
    if stage == Stage.MOVED:
        return "vm"
    if found := _by_error(end):
        return found
    state = _state(end)
    if state == "NEGO":
        return "security"
    if state in LOGIN_STATES:
        return "login"
    if state not in BEFORE_LOGIN or stage == Stage.ANSWERED:
        return "broker" if brokered else "desktop" if state else "login"
    return "reachable"


def reason(end: End) -> str:
    """The name of the code, without the ERRINFO_, ERRCONNECT_ or E_ before it."""
    if found := gateway(end):
        return found
    if end.info:
        name = end.info_name or end.error or f"ERRINFO_0x{end.info:X}"
    else:
        name = end.error or f"EXIT_{end.code}"
    name = name.removeprefix("ERRINFO_").removeprefix("ERRCONNECT_")
    return re.sub("[^A-Z0-9_]", "_", name.upper())[:60]
