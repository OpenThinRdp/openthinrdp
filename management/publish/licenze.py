#!/usr/bin/env -S python3 -I
"""The licences, run where the licence keys are (installed as ~/otr-licenze/licenze). The program of who sells them calls
it over SSH: JSON on the output; an error is {"errore": "..."} and exit code 1.

    licenze stato --json
    licenze cliente-nuovo --nome N [--azienda A] [--email E] [--note T]
    licenze cliente-modifica --id ID [--nome N] [--azienda A] [--email E] [--note T]
    licenze cliente-cancella --id ID      with its licences revoked or past; refused while one is in force
    licenze emetti --codice C --moduli signin,android --cliente ID [--fino AAAA-MM-GG|mai]   without --fino: a year
    licenze rinnova --codice C --fino AAAA-MM-GG|mai
    licenze revoca --codice C [--moduli m]
    licenze pubblica

A value may open with "-": --note -x and --note=-x are the same. There is one licence for each code: emetti on a code
that has one already gives it these modules, this customer and this last day; rinnova on one revoked in full brings it
back.

C is the activation code of the licence the customer sends: the ID of the site (the fingerprint of its OpenPGP key,
40 hex digits) in base32 of Crockford (32 characters) and 2 of check (the ID modulo 1021), in groups of 4.

The data, next to the keys (LICENSE_HOME, else the folder of this file), 600: registro.json, a record for each site and
module ({sito, modulo, cliente, emessa, fino, revocata}; fino null = no last day), and clienti.json. A change is
followed by publish-active.sh, which signs the list again when its lines changed and publishes it.

For sign-active.sh: "righe" prints the lines of the licences in force, "numero" the line with the number of the next
list (numero.txt: it only grows, and is never under the time of now)."""

import argparse
import datetime
import fcntl
import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any, NoReturn

HERE = Path(__file__).resolve().parent
HOME = Path(os.environ.get("LICENSE_HOME") or HERE)
CROCKFORD = "0123456789ABCDEFGHJKMNPQRSTVWXYZ"
CHECK = 1021  # prime, under 32*32: any one character changed, or two swapped, is seen
HEADER = "OTR-ACTIVE 4"
NUMBER = b"OTRSEQN1"
KEY = hashlib.sha256(f"{HEADER} key".encode()).hexdigest()
MODULES = ("android", "signin")
NEAR = 30  # days: "in-scadenza"
CLIENT = ("nome", "azienda", "email", "note")
WAIT = 60  # seconds for the lock

Record = dict[str, Any]


class Refused(Exception):
    """Why nothing is done."""


def encode(site: str) -> str:
    """The activation code of the ID of a site."""
    number = int(site, 16)
    check = number % CHECK
    text = "".join(CROCKFORD[number >> 5 * at & 31] for at in range(31, -1, -1))
    text += CROCKFORD[check >> 5] + CROCKFORD[check & 31]
    return "-".join(text[at : at + 4] for at in range(0, len(text), 4))


def decode(code: str) -> str:
    """The ID of the site of an activation code, as it was typed: lower case, spaces, O for 0, I and L for 1."""
    text = re.sub(r"[\s-]", "", code.upper()).translate(str.maketrans("OIL", "011"))
    if len(text) != 34 or not all(c in CROCKFORD for c in text):
        raise Refused("codice di attivazione non valido: controlla di averlo copiato per intero")
    number = check = 0
    for c in text[:32]:
        number = number * 32 + CROCKFORD.index(c)
    for c in text[32:]:
        check = check * 32 + CROCKFORD.index(c)
    if number % CHECK != check:
        raise Refused("codice di attivazione non valido: c'è un errore di copiatura")
    return f"{number:040X}"


def line(site: str, module: str) -> str:
    return hashlib.sha256(f"{HEADER}\0{site}\0{module}".encode()).hexdigest()


def number_line(number: int) -> str:
    clear = NUMBER + number.to_bytes(8) + os.urandom(16)
    command = ["openssl", "enc", "-e", "-aes-256-ecb", "-nopad", "-K", KEY]
    done = subprocess.run(command, input=clear, capture_output=True, check=True)
    return done.stdout.hex()


def next_number() -> int:
    """More than the last one given, and not under the time of now: it grows also when the file is lost."""
    file = HOME / "numero.txt"
    try:
        last = int(file.read_text(encoding="ascii"))
    except FileNotFoundError:
        last = 0
    number = max(last + 1, int(time.time()))
    handle, new = tempfile.mkstemp(prefix=".numero.", dir=HOME)
    with os.fdopen(handle, "w", encoding="ascii") as out:
        out.write(f"{number}\n")
        out.flush()
        os.fsync(out.fileno())
    os.replace(new, file)
    return number


def today() -> datetime.date:
    return datetime.date.today()


def in_force(record: Record) -> bool:
    return not record["revocata"] and (record["fino"] is None or record["fino"] >= today().isoformat())


def state_of(record: Record) -> str:
    if record["revocata"]:
        return "revocata"
    if record["fino"] is None:
        return "attiva"
    left = (datetime.date.fromisoformat(record["fino"]) - today()).days
    return "scaduta" if left < 0 else "in-scadenza" if left <= NEAR else "attiva"


def load(name: str, key: str, missing: list[Record] | None = None) -> list[Record]:
    """The list KEY of the file NAME; MISSING when the file is not there, Refused when it is not what it should be."""
    file = HOME / name
    try:
        found = json.loads(file.read_text(encoding="utf-8"))[key]
    except FileNotFoundError:
        if missing is not None:
            return missing
        raise Refused(f"manca {name}") from None
    except (ValueError, KeyError, TypeError):
        raise Refused(f"{name} non è leggibile") from None
    if not isinstance(found, list):
        raise Refused(f"{name} non è leggibile")
    return found


def records() -> list[Record]:
    """The register. It is never taken as empty when it is not there: that would sign "nobody has a licence"."""
    found = load("registro.json", "licenze")
    for r in found:
        good = isinstance(r, dict) and set(r) == {"sito", "modulo", "cliente", "emessa", "fino", "revocata"}
        if not good or not re.fullmatch(r"[0-9A-F]{40}", str(r["sito"])) or r["modulo"] not in MODULES:
            raise Refused("registro.json ha una voce non valida")
    return found


def clients() -> list[Record]:
    return load("clienti.json", "clienti", [])


def save(name: str, key: str, found: list[Record]) -> None:
    """Whole or not at all, readable by its owner alone."""
    text = json.dumps({key: found}, ensure_ascii=False, indent=1) + "\n"
    handle, new = tempfile.mkstemp(prefix=f".{name}.", dir=HOME)
    with os.fdopen(handle, "w", encoding="utf-8") as out:
        out.write(text)
        out.flush()
        os.fsync(out.fileno())
    os.replace(new, HOME / name)


@contextmanager
def locked() -> Iterator[None]:
    """One change at a time, the signing of the list (sign-active.sh) too."""
    with open(HOME / ".lock", "a", encoding="ascii") as lock:
        until = time.monotonic() + WAIT
        while True:
            try:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except BlockingIOError:
                if time.monotonic() > until:
                    raise Refused("un altro lavoro sulle licenze è in corso: riprova fra poco") from None
                time.sleep(0.2)
        yield


def publish() -> Record:
    """The list signed again and put on the website: what the answer says of it."""
    done = subprocess.run([HERE / "publish-active.sh"], capture_output=True, text=True, check=False)
    if not done.returncode:
        return {"pubblicato": True, "perche": None}
    said = [text for text in (done.stderr + done.stdout).splitlines() if text.strip()]
    return {"pubblicato": False, "perche": said[-1] if said else f"codice {done.returncode}"}


def day(said: str) -> str | None:
    """The last day of --fino; None = no last day."""
    if said == "mai":
        return None
    try:
        found = datetime.date.fromisoformat(said)
    except ValueError:
        found = None
    if found is None or found.isoformat() != said or found < today():
        raise Refused("--fino: un giorno AAAA-MM-GG, da oggi in poi, oppure mai")
    return said


def a_year_on() -> str:
    start = today()
    try:
        return start.replace(year=start.year + 1).isoformat()
    except ValueError:  # 29 February
        return start.replace(year=start.year + 1, day=28).isoformat()


def modules(said: str) -> list[str]:
    found = sorted({m.strip() for m in said.split(",") if m.strip()})
    if not found or any(m not in MODULES for m in found):
        raise Refused(f"--moduli: uno o più fra {', '.join(MODULES)}, separati da virgola")
    return found


def field(name: str, value: str) -> str:
    text = value.strip()
    if len(text) > 500 or any(ord(c) < 32 for c in text) or (name == "nome" and not text):
        raise Refused(f"--{name}: una riga, al massimo 500 caratteri, il nome mai vuoto")
    return text


def licences(found: list[Record]) -> list[Record]:
    """The records as they are shown: the modules of a site with the same terms together."""
    together: dict[tuple[Any, ...], list[str]] = {}
    for r in sorted(found, key=lambda r: (r["sito"], r["modulo"])):
        terms = (r["sito"], r["cliente"], r["emessa"], r["fino"], r["revocata"])
        together.setdefault(terms, []).append(r["modulo"])
    shown = []
    for (site, client, issued, end, revoked), these in together.items():
        said = {"codice": encode(site), "sito": site, "moduli": these, "cliente": client, "emessa": issued}
        said |= {"fino": end, "revocata": revoked, "stato": state_of({"fino": end, "revocata": revoked})}
        shown.append(said)
    return shown


def _text(name: str) -> list[str]:
    try:
        return (HOME / name).read_text(encoding="ascii").split()
    except FileNotFoundError:
        return []


def the_list() -> Record:
    signed, published = _text("firmato.txt"), _text("pubblicato.txt")
    return {
        "firmato": signed[0] if signed else None,
        "pubblicato": published[0] if published else None,
        "righe_vere": int(signed[1]) if signed else 0,
        "righe_finte": int(signed[2]) if signed else 0,
    }


def status(_: argparse.Namespace) -> Record:
    return {"clienti": clients(), "licenze": licences(records()), "elenco": the_list()}


def new_client(said: argparse.Namespace) -> Record:
    with locked():
        found = clients()
        number = 1 + max((int(c["id"][1:]) for c in found), default=0)
        client = {"id": f"C{number:04d}"} | {name: field(name, getattr(said, name) or "") for name in CLIENT}
        save("clienti.json", "clienti", [*found, client])
    return {"id": client["id"]}


def change_client(said: argparse.Namespace) -> Record:
    changes = {name: field(name, getattr(said, name)) for name in CLIENT if getattr(said, name) is not None}
    with locked():
        found = clients()
        client = next((c for c in found if c["id"] == said.id), None)
        if client is None:
            raise Refused(f"cliente sconosciuto: {said.id}")
        client.update(changes)
        save("clienti.json", "clienti", found)
    return {"ok": True}


def delete_client(said: argparse.Namespace) -> Record:
    """The customer and its licences, all out of force: one in force stops it."""
    with locked():
        found = clients()
        if not any(c["id"] == said.id for c in found):
            raise Refused(f"cliente sconosciuto: {said.id}")
        register = records()
        gone = [r for r in register if r["cliente"] == said.id]
        if any(in_force(r) for r in gone):
            raise Refused("Il cliente ha licenze attive: revocale prima.")
        # the licences first: cut here, the customer is still there to be deleted again
        save("registro.json", "licenze", [r for r in register if r["cliente"] != said.id])
        save("clienti.json", "clienti", [c for c in found if c["id"] != said.id])
    # a licence past or revoked whose publication failed may still have its line in the list signed last
    listed = set(_text("active/active.txt"))
    return {"ok": True} | (publish() if any(line(r["sito"], r["modulo"]) in listed for r in gone) else {})


def issue(said: argparse.Namespace) -> Record:
    site, wanted = decode(said.codice), modules(said.moduli)
    end = a_year_on() if said.fino is None else day(said.fino)
    with locked():
        if not any(c["id"] == said.cliente for c in clients()):
            raise Refused(f"cliente sconosciuto: {said.cliente}")
        found = [r for r in records() if r["sito"] != site]
        new = {"sito": site, "cliente": said.cliente, "emessa": today().isoformat(), "fino": end, "revocata": None}
        save("registro.json", "licenze", found + [new | {"modulo": module} for module in wanted])
    return {"ok": True} | publish()


def _change(site: str, these: Callable[[list[Record]], list[Record]], changes: Record, nothing: str) -> Record:
    """CHANGES made to those THESE picks among the records of the site."""
    with locked():
        found = records()
        mine = these([r for r in found if r["sito"] == site])
        if not mine:
            raise Refused(nothing)
        for r in mine:
            r.update(changes)
        save("registro.json", "licenze", found)
    return {"ok": True} | publish()


def renew(said: argparse.Namespace) -> Record:
    """The modules not revoked; with all of them revoked, all of them again."""

    def these(mine: list[Record]) -> list[Record]:
        return [r for r in mine if not r["revocata"]] or mine

    nothing = "nessuna licenza per questo codice: emettine una"
    return _change(decode(said.codice), these, {"fino": day(said.fino), "revocata": None}, nothing)


def revoke(said: argparse.Namespace) -> Record:
    wanted = MODULES if said.moduli is None else modules(said.moduli)
    changes = {"revocata": today().isoformat()}

    def these(mine: list[Record]) -> list[Record]:
        return [r for r in mine if not r["revocata"] and r["modulo"] in wanted]

    return _change(decode(said.codice), these, changes, "nessuna licenza da revocare")


def publish_now(_: argparse.Namespace) -> Record:
    said = publish()
    if not said["pubblicato"]:
        raise Refused(f"elenco non pubblicato: {said['perche']}")
    return {"ok": True} | said


class Options(argparse.ArgumentParser):
    def error(self, message: str) -> NoReturn:
        raise Refused(f"comando non valido: {message}")


def joined(arguments: list[str]) -> list[str]:
    """ "--note -x" as "--note=-x": else a value that opens with "-" is taken for an option."""
    found: list[str] = []
    waiting = False
    for argument in arguments:
        if waiting:
            found[-1] += f"={argument}"
        else:
            found.append(argument)
        waiting = not waiting and argument.startswith("--") and "=" not in argument and argument != "--json"
    return found


def options() -> Options:
    top = Options(prog="licenze", add_help=False)
    commands = top.add_subparsers(dest="command", required=True, parser_class=Options)

    def command(name: str, act: Callable[[argparse.Namespace], Record], *needed: str, **more: bool) -> None:
        one = commands.add_parser(name, add_help=False)
        one.set_defaults(act=act)
        for option in needed:
            one.add_argument(f"--{option}", required=True)
        for option in more:
            one.add_argument(f"--{option}")

    command("stato", status)
    commands.choices["stato"].add_argument("--json", action="store_true")
    command("cliente-nuovo", new_client, "nome", azienda=True, email=True, note=True)
    command("cliente-modifica", change_client, "id", nome=True, azienda=True, email=True, note=True)
    command("cliente-cancella", delete_client, "id")
    command("emetti", issue, "codice", "moduli", "cliente", fino=True)
    command("rinnova", renew, "codice", "fino")
    command("revoca", revoke, "codice", moduli=True)
    command("pubblica", publish_now)
    return top


def main(arguments: list[str]) -> int:
    os.umask(0o077)
    try:
        if arguments == ["righe"]:
            found = records()
            print("".join(f"{line(r['sito'], r['modulo'])}\n" for r in found if in_force(r)), end="")
            return 0
        if arguments == ["numero"]:
            print(number_line(next_number()))
            return 0
        said = options().parse_args(joined(arguments))
        answer, code = said.act(said), 0
    except Refused as why:
        answer, code = {"errore": str(why)}, 1
    except (OSError, subprocess.SubprocessError, ValueError, KeyError, TypeError) as why:
        answer, code = {"errore": f"errore interno: {type(why).__name__}: {why}"}, 1
    print(json.dumps(answer, ensure_ascii=False))
    return code


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
