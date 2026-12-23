"""Wi-Fi: the configuration of wpa_supplicant, and the page of the kiosk (wifi.sh, as root through otrd).
    wifi scan       "signal_dBm<TAB>security<TAB>ssid" per line, strongest first, one line per name (psk, eap, open, wep).
                    Exit 2 = no Wi-Fi adapter, 3 = the adapter did not answer the search.
    wifi connect    name, password and PIN of the settings (empty without one) on stdin. Tried FIRST with a wpa_supplicant
                    of its own, the settings untouched; only a right password is saved and the Wi-Fi started with it.
                    Prints "step NAME" lines and ends with "result CODE [detail]": ok <address> | added <address> | noip |
                    wrongkey | notfound | timeout | invalid | nowifi | busy | pin | saveerror <message>; "central" after
                    it when the folder sets another network, which will come back at its next check
    wifi known      "main|extra|personal<TAB>ssid" per line
    wifi forget     one of the device's own networks (name, then the PIN, on stdin)
    wifi names      the device's own networks
    wifi conf       the file again, the keys typed now on stdin ("1 KEY" main, "2 KEY".. the others) (lib/eap.sh)
"""
import contextlib
import fcntl
import hashlib
import re
import sys
import tempfile
import time
from collections.abc import Iterator
from pathlib import Path

from .. import conf, events, files, paths
from ..settings import pin, save
from ..settings.device import Device, started_by_kiosk
from . import address, eap, forget_secret, renew, run, secret_path, store_secret, switched, wireless
from .render import Get, hexed, psk_block, wpa

# The networks the device keeps by itself, joined from the page while another one is the main network of the settings:
# a secret, "name in hex<TAB>key" per line, the last joined first. They are the user's: the folder never touches them
KNOWN_MAX = 10
KNOWN = re.compile(r"^([0-9a-f]+)\t([0-9a-f]{64})$", re.MULTILINE)
OTHERS = ("2", "3", "4")
HEX_KEY = re.compile(r"[0-9a-fA-F]{64}")
WPA_CLI = ("wpa_cli", "-p", "/run/wpa_supplicant", "-i")
WAIT_ONLINE = "/usr/lib/systemd/systemd-networkd-wait-online"
LOCK = Path("/run/openthinrdp-wifi.lock")


class Ended(Exception):
    """The result line of a connect or a forget that stops here."""


def known() -> list[tuple[str, str]]:
    return KNOWN.findall(files.read(secret_path("wifi-known")) or "")


def known_names() -> list[str]:
    return [bytes.fromhex(name).decode(files.ENCODING, files.ERRORS) for name, _ in known()]


def _keep_known(networks: list[tuple[str, str]]) -> None:
    if networks:
        store_secret("wifi-known", "".join(f"{name}\t{key}\n" for name, key in networks[:KNOWN_MAX]))
    else:
        forget_secret("wifi-known")


def add(ssid: str, key: str) -> None:
    _keep_known([(hexed(ssid), key), *(n for n in known() if n[0] != hexed(ssid))])


def forget_known(ssid: str) -> None:
    _keep_known([n for n in known() if n[0] != hexed(ssid)])


def configuration(get: Get, keys: dict[str, str], device: Device, own: list[tuple[str, str]]) -> tuple[list[list[str]], bool]:
    """The network blocks, and whether the main network set cannot be used (enterprise settings incomplete, no key).
    wpa_supplicant joins whichever of them is around, the strongest when more are."""
    ssid, security = get("WIFI_SSID"), get("WIFI_SECURITY")
    blocks, names, missing = [], {hexed(ssid)}, False
    if ssid and security in ("peap", "tls"):
        if not (missing := bool(eap.missing(get, security))):
            blocks.append([f'ssid="{ssid}"', "key_mgmt=WPA-EAP WPA-EAP-SHA256", "ieee80211w=1", *eap.block(get, security)])
    elif ssid:
        if key := keys.get("1") or device.wifi_key(ssid):
            blocks.append(psk_block(f'"{ssid}"', key))
        missing = not key
    others = [(hexed(name), keys.get(n) or device.wifi_key(name)) for n in OTHERS if (name := get(f"WIFI_SSID_{n}"))]
    for name, key in [*others, *own]:
        if key and name not in names:
            names.add(name)
            blocks.append(psk_block(name, key))
    return blocks, missing


def update(keys: dict[str, str], *, force: bool = False) -> bool:
    """The file written when it changes, and wpa_supplicant told. FORCE: also when the main network is not usable or no
    network is left (the device's own just changed). False: not written."""
    get = conf.Layers().get
    blocks, missing = configuration(get, keys, Device(), known())
    if not force and (missing or not blocks):
        return True
    country = [f"country={get('WIFI_COUNTRY')}"] if get("WIFI_COUNTRY") else []
    text = wpa(blocks, "ctrl_interface=/run/wpa_supplicant", *country)
    if text == files.read(secret_path("wifi.conf")):
        return True
    if not store_secret("wifi.conf", text):
        return False
    for nic in wireless():
        run(*WPA_CLI, nic, "reconfigure")
    return True


def _name(said: str) -> str:
    """iw writes every byte that is not printable ASCII as \\xNN; a name that is not text stays as iw says it."""
    raw = re.sub(rb"\\x([0-9a-f]{2})", lambda byte: bytes([int(byte[1], 16)]), files.to_bytes(said))
    name = raw.decode(files.ENCODING, files.ERRORS)
    return name if name.isprintable() else said


def parse_scan(text: str) -> list[tuple[int, str, str]]:
    """(signal, security, name) from "iw dev X scan", strongest first; hidden networks out."""
    def found(pattern: str, block: str) -> str:
        match = re.search(pattern, block, re.MULTILINE)
        return match[1] if match else ""

    best: dict[str, tuple[int, str]] = {}
    for block in re.split(r"^BSS [0-9a-f:]{17}", text, flags=re.MULTILINE)[1:]:
        name = _name(found(r"^[ \t]+SSID: (.+)$", block))
        if not name or re.fullmatch(r"(\\x00)+", name):
            continue
        signal = int(float(found(r"^[ \t]+signal: (-?[\d.]+)", block) or -100))
        security = ("eap" if found(r"Authentication suites:.*(802\.1X)", block) else "psk" if found(r"^[ \t]+(RSN|WPA):", block)
                    else "wep" if found(r"capability:.*(Privacy)", block) else "open")
        if name not in best or signal > best[name][0]:
            best[name] = signal, security
    return sorted(((signal, security, name) for name, (signal, security) in best.items()), key=lambda n: -n[0])


def scan(nic: str) -> int:
    run("ip", "link", "set", nic, "up")
    for _ in range(5):                  # busy while the adapter is joining a network
        done = run("iw", "dev", nic, "scan")
        if done.returncode == 0:
            for network in parse_scan(done.stdout):
                print("%d\t%s\t%s" % network)
            return 0
        time.sleep(1)
    events.event(f"Wi-Fi: the search of networks failed 5 times: {done.stderr.strip()[-120:]}")
    return 3


def radio(nic: str, on: bool) -> None:
    """The Wi-Fi of the settings stopped or started."""
    if switched():
        run("systemctl", "restart" if on else "stop", f"openthinrdp-wifi@{nic}.service")
    elif on:    # in a scope of its own: wpa_supplicant and the DHCP client outlive whatever started this
        run("systemd-run", "--scope", "--quiet", "--collect", "ifup", nic)
    else:
        run("timeout", "-s", "KILL", "20", "ifdown", "--force", nic)
        run("pkill", "-f", f"wpa_supplicant.*-i *{nic}( |$)")


def routable(nic: str, seconds: int) -> str:
    """Its address, waited for: "" when none came."""
    if switched():
        run(WAIT_ONLINE, f"--interface={nic}:routable", "--ipv4", f"--timeout={seconds}")
    else:
        for _ in range(seconds * 2):
            if address(nic):
                break
            time.sleep(0.5)
    return address(nic)


def try_key(nic: str, ssid: str, key: str, country: str) -> str:
    """ok, wrongkey, notfound or timeout, with a wpa_supplicant of its own and nothing written."""
    with tempfile.TemporaryDirectory(dir="/run") as private:
        room = Path(private)
        head = [f"ctrl_interface={room}/ctrl", *([f"country={country}"] if country else [])]
        files.write(room / "conf", wpa([[f"ssid={hexed(ssid)}", "scan_ssid=1", f"psk={key}"]], *head), 0o600)
        run("wpa_supplicant", "-B", "-i", nic, "-D", "nl80211,wext", "-c", f"{room}/conf", "-f", f"{room}/log", "-P", f"{room}/pid")
        try:
            return _watch(room, nic)
        finally:
            if pid := (files.read(room / "pid") or "").strip():
                run("kill", pid)
                time.sleep(0.5)


def _watch(room: Path, nic: str) -> str:
    for _ in range(50):
        time.sleep(0.5)
        if "wpa_state=COMPLETED" in run("wpa_cli", "-p", f"{room}/ctrl", "-i", nic, "status").stdout:
            return "ok"
        log = files.read(room / "log") or ""
        if re.search("WRONG_KEY|pre-shared key may be incorrect|4-Way Handshake failed", log):
            return "wrongkey"
        if log.count("CTRL-EVENT-NETWORK-NOT-FOUND") >= 3:
            return "notfound"
    return "timeout"


def _prefer(nic: str, ssid: str) -> str:
    """Several networks around: wpa_supplicant may join another one than the one chosen here. Then the chosen one first,
    the others enabled again at once (for when it goes away), and its own address. "" = no change needed."""
    cli = (*WPA_CLI, nic)
    for _ in range(20):
        if run(*cli, "status").returncode == 0:
            break
        time.sleep(0.5)

    def joined() -> bool:
        return f"SSID: {ssid}" in [line.strip() for line in run("iw", "dev", nic, "link").stdout.split("\n")]

    listed = [line.split("\t") for line in run(*cli, "list_networks").stdout.split("\n")[1:]]
    number = next((f[0] for f in listed if len(f) > 1 and f[1] == ssid), "")
    if not number or joined():
        return ""
    run(*cli, "select_network", number)
    for _ in range(30):
        if joined():
            break
        time.sleep(0.5)
    run(*cli, "enable_network", "all")
    run("ip", "-4", "addr", "flush", "dev", nic, "scope", "global")
    renew(nic)
    return routable(nic, 20)


def _save(given: dict[str, str], device: Device, *, only_check: bool = False) -> str:
    """"" or why the settings were not saved (or would not be)."""
    done, lines = save.save(given, device, heal=True, only_check=only_check)
    return "" if done else (lines or [""])[0]


def _central_other(ssid: str) -> bool:
    sets = [v["WIFI_SSID"] for f in paths.STATE.glob("central-*.conf")
            if "WIFI_SSID" in (v := conf.parse((files.read(f) or "").removeprefix("\ufeff")))]
    return bool(sets) and ssid not in sets


def _network(ssid: str, psk: str) -> str:
    """The key of the network in hex, refused when name or password cannot be (the rules of the settings)."""
    if not 1 <= len(files.to_bytes(ssid)) <= 32 or not (HEX_KEY.fullmatch(psk) or 8 <= len(files.to_bytes(psk)) <= 63):
        raise Ended("invalid")
    if HEX_KEY.fullmatch(psk):
        return psk.lower()
    return hashlib.pbkdf2_hmac("sha1", files.to_bytes(psk), files.to_bytes(ssid), 4096, 32).hex()


def _step(name: str) -> None:
    print(f"step {name}", flush=True)


def join(nic: str, ssid: str, psk: str, typed_pin: str, device: Device) -> str:
    """The network tried, saved and started: its result line."""
    key, get = _network(ssid, psk), conf.Layers().get
    main = get("WIFI") != "on" or get("WIFI_SSID") in ("", ssid)
    slot = next((n for n in OTHERS if get(f"WIFI_SSID_{n}") == ssid), "")
    given = {f"WIFI_PSK_{slot}": psk} if slot and not main else {"WIFI": "on", "WIFI_SSID": ssid, "WIFI_SECURITY": "psk",
                                                                 "WIFI_PSK": psk}
    own = not main and not slot         # one more network of the device: the settings stay
    # checked BEFORE the Wi-Fi of now is stopped: a save refused after the try would leave the device without Wi-Fi
    if refused := _save(given, device, only_check=True):
        events.event(f"Wi-Fi from the page: {ssid} not tried, the settings would be refused: {refused}")
        raise Ended(f"saveerror {refused}")
    was_on = get("WIFI") == "on"
    _step("stop")
    radio(nic, False)
    run("ip", "link", "set", nic, "up")
    _step("test")
    if (tried := try_key(nic, ssid, key, get("WIFI_COUNTRY"))) != "ok":
        if was_on:
            radio(nic, True)
        events.event(f"Wi-Fi from the page: {ssid} not joined ({tried}), the settings of before kept")
        raise Ended(tried)
    _step("save")
    if own:
        add(ssid, key)
        update({}, force=True)
        events.event(f"Wi-Fi from the page: {ssid} added to the networks of this device ({len(known())} of {KNOWN_MAX})")
    elif refused := _save({**given, **({"SETTINGS_PIN": typed_pin} if typed_pin else {})}, device):
        if was_on:
            radio(nic, True)
        raise Ended(f"saveerror {refused}")
    _step("dhcp")
    # turned on now, the save started it; already on, it was stopped for the try
    if was_on:
        radio(nic, True)
    if not (found := routable(nic, 20)):
        radio(nic, False)
        radio(nic, True)
        found = routable(nic, 20)
    found = _prefer(nic, ssid) or found
    central = " central" if main and _central_other(ssid) else ""
    if not found:
        events.event(f"Wi-Fi from the page: joined {ssid}, no address from the network")
        return f"noip{central}"
    events.event(f"Wi-Fi from the page: connected to {ssid}, {found}")
    return f"{'added' if own else 'ok'} {found.split('/')[0]}{central}"


@contextlib.contextmanager
def _one_at_a_time(typed_pin: str, device: Device) -> Iterator[None]:
    """the kiosk can ask otrd for this without its screen: the PIN checked here too. One change of the Wi-Fi at a time."""
    if device.from_kiosk and pin.check(typed_pin):
        raise Ended("pin")
    with open(LOCK, "w", encoding="ascii") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            raise Ended("busy") from None
        yield


def connect(typed: list[str]) -> str:
    ssid, psk, typed_pin = typed
    device = Device(for_kiosk=started_by_kiosk())
    with _one_at_a_time(typed_pin, device):
        if not wireless():
            raise Ended("nowifi")
        return join(wireless()[0], ssid, psk, typed_pin, device)


def forget(typed: list[str]) -> str:
    ssid, typed_pin = typed
    with _one_at_a_time(typed_pin, Device(for_kiosk=started_by_kiosk())):
        if ssid not in known_names():
            raise Ended("notpersonal")
        forget_known(ssid)
        update({}, force=True)
        time.sleep(2)                 # a search right after found nothing: the adapter is busy with the new list
        events.event(f"Wi-Fi from the page: {ssid} forgotten")
        return "forgotten"


def listed() -> list[tuple[str, str]]:
    get = conf.Layers().get
    main = [("main", get("WIFI_SSID"))] if get("WIFI") == "on" else []
    others = [("extra", get(f"WIFI_SSID_{n}")) for n in OTHERS]
    return [(kind, name) for kind, name in [*main, *others, *(("personal", n) for n in known_names())] if name]


def _typed(count: int) -> list[str]:
    lines = sys.stdin.read().split("\n")
    return (lines + [""] * count)[:count]


def main(arguments: list[str]) -> int:
    sys.stdin.reconfigure(errors=files.ERRORS)       # type: ignore[union-attr]
    sys.stdout.reconfigure(errors=files.ERRORS)      # type: ignore[union-attr]
    match arguments:
        case ["scan"]:
            return scan(wireless()[0]) if wireless() else 2
        case ["connect" | "forget" as what]:
            try:
                print("result", connect(_typed(3)) if what == "connect" else forget(_typed(2)))
            except Ended as result:
                print("result", result)
        case ["known"]:
            for kind, name in listed():
                print(f"{kind}\t{name}")
        case ["names"]:
            print("".join(f"{name}\n" for name in known_names()), end="")
        case ["conf"]:
            keys = dict(line.split(" ", 1) for line in sys.stdin.read().split("\n") if " " in line)
            return 0 if update(keys) else 1
        case _:
            print("usage: wifi.sh scan | connect (name and password on stdin) | known | forget (name on stdin)")
            return 2
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
