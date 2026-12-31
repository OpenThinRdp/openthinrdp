"""licenze.py, the command of the server: what the program of who sells the licences calls, and the list it signs and
publishes, here with keys made here and thrown away, and a repository of the list next to them."""

import datetime
import json
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from typing import Any
from unittest import mock

from license_room import PUBLISH, licence_keys, run, seal, second_key, server
from otr import licensing, signed

SITE = "8552734B5C1B67D7C576F1AB79B23AE61CD4F6AF"
SCRIPTS: tuple[str, ...] = ("licenze.py", "sign-active.sh", "publish-active.sh", "license-lib.sh")
SCRIPTS += ("seal.py", "sign-mldsa.sh", "mldsa.sh")
FILES = ("active.txt", "active.txt.sig", "active.txt.mldsa")


class Server(unittest.TestCase):
    keys: Path
    ours: signed.Key

    @classmethod
    def setUpClass(cls) -> None:
        cls.keys = Path(tempfile.mkdtemp())
        cls.addClassCleanup(shutil.rmtree, cls.keys)
        cls.ours = licence_keys(cls.keys / "ours")

    def setUp(self) -> None:
        """A folder of the licences laid out as on the server, the scripts in it, its site a clone."""
        self.dir = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.dir)
        self.home = self.dir / "home"
        shutil.copytree(self.keys / "ours", self.home, ignore=shutil.ignore_patterns("S.*"))
        for name in SCRIPTS:
            shutil.copy(PUBLISH / name, self.home / name)
            (self.home / name).chmod(0o700)
        (self.home / "registro.json").write_text('{"licenze": []}\n')
        self.origin = self.dir / "origin.git"
        run("git", "init", "-q", "--bare", "-b", "main", self.origin)
        run("git", "clone", "-q", self.origin, self.home / "site")
        git = ("git", "-C", self.home / "site")
        run(*git, "-c", "user.name=t", "-c", "user.email=t@example.invalid", "commit", "-q", "--allow-empty", "-m", "a")
        run(*git, "push", "-q", "origin", "HEAD:main")
        run(*git, "branch", "-q", "-u", "origin/main")

    def licenze(self, *arguments: str, fails: bool = False) -> Any:
        done = subprocess.run(
            [self.home / "licenze.py", *arguments], capture_output=True, text=True, check=False, cwd=self.dir
        )
        self.assertEqual(done.returncode != 0, fails, done.stdout + done.stderr)
        answer = json.loads(done.stdout)
        if fails:
            self.assertEqual(list(answer), ["errore"])
        return answer

    def served(self) -> dict[str, str]:
        """The three files in the repository of the website."""
        return {name: run("git", "-C", self.origin, "show", f"main:{name}") for name in FILES}

    def complete(self) -> Path:
        """The files of the website, as they are served."""
        there = Path(tempfile.mkdtemp(dir=self.dir))
        for name, text in self.served().items():
            (there / name).write_bytes(text.encode())
        return there

    def signatures(self) -> tuple[str, str]:
        """Those of the licence key on the website."""
        served = self.served()
        return served["active.txt.sig"], served["active.txt.mldsa"]

    def commits(self) -> int:
        return int(run("git", "-C", self.origin, "rev-list", "--count", "main"))

    def published(self) -> list[str]:
        """The lines of the list of the website, checked with all its signatures."""
        there = self.complete()
        replaced = (
            mock.patch.object(licensing, "key", lambda: self.ours),
            mock.patch.object(licensing, "second_key", lambda: second_key(self.home)),
        )
        with replaced[0], replaced[1]:
            return sorted(licensing.read_active(there / "active.txt").entries)

    def number(self) -> int:
        """The number of the list of the website."""
        text = self.served()["active.txt"]
        clear = seal.cipher("-d", bytes.fromhex("".join(text.split("\n")[1:-1])))
        rows = [clear[at : at + 32] for at in range(0, len(clear), 32)]
        found = [int.from_bytes(row[8:16]) for row in rows if row.startswith(seal.NUMBER)]
        self.assertEqual(len(found), 1)
        return found[0]

    def client(self, name: str = "Rossi") -> str:
        return str(self.licenze("cliente-nuovo", "--nome", name)["id"])

    def held(self) -> list[tuple[Any, ...]]:
        state = self.licenze("stato", "--json")
        return [(tuple(x["moduli"]), x["cliente"], x["fino"], x["stato"]) for x in state["licenze"]]

    def test_the_activation_code(self) -> None:
        code = server.encode(SITE)
        self.assertRegex(code, r"\A([0-9A-HJKMNP-TV-Z]{4}-){8}[0-9A-HJKMNP-TV-Z]{2}\Z")
        for typed in (code, code.lower(), code.replace("-", " "), code.replace("-", "").replace("1", "l")):
            self.assertEqual(server.decode(typed), SITE)
        self.assertEqual(server.decode(server.encode("0" * 40)), "0" * 40)
        self.assertEqual(server.decode(server.encode("F" * 40)), "F" * 40)
        bare = code.replace("-", "")
        wrong = [bare[:-1], bare + "0", "U" + bare[1:]]
        for at in range(34):  # any one character changed
            wrong += [bare[:at] + c + bare[at + 1 :] for c in server.CROCKFORD if c != bare[at]]
        for at in range(31):  # two neighbours swapped
            if bare[at] != bare[at + 1]:
                wrong.append(bare[:at] + bare[at + 1] + bare[at] + bare[at + 2 :])
        for typed in wrong:
            with self.assertRaises(server.Refused, msg=typed):
                server.decode(typed)

    def test_every_publication_is_one_commit_with_all_the_signatures(self) -> None:
        client, code = self.client(), server.encode(SITE)
        before = self.commits()
        self.licenze("emetti", "--codice", code, "--moduli", "signin", "--cliente", client)
        self.assertEqual(self.commits(), before + 1)
        self.assertIn(server.line(SITE, "signin"), self.published())
        number = self.number()
        self.licenze("revoca", "--codice", code)
        self.assertEqual(self.commits(), before + 2)
        self.assertNotIn(server.line(SITE, "signin"), self.published())
        self.assertGreater(self.number(), number)
        # nothing changed: the signatures of the list stay, the second pair is made again
        signatures = self.signatures()
        self.licenze("pubblica")
        self.assertEqual(self.commits(), before + 3)
        self.assertEqual(self.signatures(), signatures)
        self.published()

    def test_without_the_second_pair_nothing_is_published(self) -> None:
        client, code = self.client(), server.encode(SITE)
        (self.home / "license-2.key").unlink()
        before = self.commits()
        said = self.licenze("emetti", "--codice", code, "--moduli", "signin", "--cliente", client)
        self.assertFalse(said["pubblicato"])
        self.assertEqual(self.commits(), before)

    def test_clients(self) -> None:
        first = self.licenze("cliente-nuovo", "--nome", "Bäckerei", "--azienda", "Süd", "--email", "a@example.com")
        self.assertEqual((first["id"], self.client()), ("C0001", "C0002"))
        self.assertEqual(self.licenze("cliente-modifica", "--id", "C0001", "--note", "paid"), {"ok": True})
        clients = self.licenze("stato", "--json")["clienti"]
        self.assertEqual(
            clients[0],
            {"id": "C0001", "nome": "Bäckerei", "azienda": "Süd", "email": "a@example.com", "note": "paid"},
        )
        self.licenze("cliente-modifica", "--id", "C0001", "--note", "-x")
        self.assertEqual(self.licenze("stato", "--json")["clienti"][0]["note"], "-x")
        self.licenze("cliente-modifica", "--id=C0001", "--note=--y")
        self.assertEqual(self.licenze("stato", "--json")["clienti"][0]["note"], "--y")
        self.licenze("cliente-modifica", "--id", "C0001", "--note", "paid")
        self.licenze("cliente-modifica", "--id", "C0009", "--note", "x", fails=True)
        self.licenze("cliente-nuovo", "--nome", " ", fails=True)
        self.licenze("cliente-nuovo", fails=True)
        self.assertEqual((self.home / "clienti.json").stat().st_mode & 0o777, 0o600)

    def test_a_client_deleted(self) -> None:
        first, other, code = self.client(), self.client("Verdi"), server.encode(SITE)
        site = "3A8D56700261E45282FCAA70FAD438081F0C775A"
        self.licenze("emetti", "--codice", code, "--moduli", "signin,android", "--cliente", first)
        self.licenze("emetti", "--codice", server.encode(site), "--moduli", "signin", "--cliente", other)
        self.licenze("revoca", "--codice", code, "--moduli", "android")
        said = self.licenze("cliente-cancella", "--id", first, fails=True)
        self.assertEqual(said, {"errore": "Il cliente ha licenze attive: revocale prima."})
        self.licenze("rinnova", "--codice", code, "--fino", str(datetime.date.today() + datetime.timedelta(3)))
        self.licenze("cliente-cancella", "--id", first, fails=True)  # about to end: in force still
        self.assertEqual(len(self.licenze("stato", "--json")["clienti"]), 2)
        self.licenze("revoca", "--codice", code)
        published = self.published()
        self.assertEqual(self.licenze("cliente-cancella", "--id", first), {"ok": True})
        self.assertEqual(self.published(), published)  # nothing of it was listed: not signed again
        state = self.licenze("stato", "--json")
        self.assertEqual([c["id"] for c in state["clienti"]], [other])
        self.assertEqual([x["sito"] for x in state["licenze"]], [site])
        self.assertIn(server.line(site, "signin"), published)
        self.licenze("cliente-cancella", "--id", first, fails=True)
        self.licenze("cliente-cancella", fails=True)

    def test_a_client_deleted_takes_its_line_still_listed(self) -> None:
        client, code = self.client(), server.encode(SITE)
        self.licenze("emetti", "--codice", code, "--moduli", "signin", "--cliente", client)
        register = json.loads((self.home / "registro.json").read_text())
        register["licenze"][0]["fino"] = str(datetime.date.today() - datetime.timedelta(1))
        (self.home / "registro.json").write_text(json.dumps(register))
        self.assertIn(server.line(SITE, "signin"), self.published())  # past, and not signed again since
        said = self.licenze("cliente-cancella", "--id", client)
        self.assertEqual(said, {"ok": True, "pubblicato": True, "perche": None})
        self.assertNotIn(server.line(SITE, "signin"), self.published())
        state = self.licenze("stato", "--json")
        self.assertEqual((state["clienti"], state["licenze"]), ([], []))

    def test_issued_renewed_revoked_and_published(self) -> None:
        client, code = self.client(), server.encode(SITE)
        said = self.licenze("emetti", "--codice", code, "--moduli", "signin", "--cliente", client)
        self.assertEqual(said, {"ok": True, "pubblicato": True, "perche": None})
        self.assertIn(server.line(SITE, "signin"), self.published())
        year = server.a_year_on()
        self.assertEqual(self.held(), [(("signin",), client, year, "attiva")])
        # again on the same code: that licence with these modules, this customer and this last day
        other = self.client("Verdi")
        self.licenze("emetti", "--codice", code, "--moduli", "android", "--cliente", other, "--fino", "mai")
        self.assertEqual(self.held(), [(("android",), other, None, "attiva")])
        self.assertNotIn(server.line(SITE, "signin"), self.published())
        self.licenze("emetti", "--codice", code, "--moduli", "signin,android", "--cliente", client)
        self.assertEqual(self.held(), [(("android", "signin"), client, year, "attiva")])
        soon = str(datetime.date.today() + datetime.timedelta(30))
        self.licenze("rinnova", "--codice", code, "--fino", soon)
        self.assertEqual(self.held(), [(("android", "signin"), client, soon, "in-scadenza")])
        self.assertLessEqual({server.line(SITE, "signin"), server.line(SITE, "android")}, set(self.published()))
        self.licenze("revoca", "--codice", code, "--moduli", "android")
        self.assertNotIn(server.line(SITE, "android"), self.published())
        self.assertIn(server.line(SITE, "signin"), self.published())
        state = self.licenze("stato", "--json")
        self.assertEqual([x["stato"] for x in state["licenze"]], ["revocata", "in-scadenza"])
        self.assertEqual(state["licenze"][0]["revocata"], str(datetime.date.today()))
        today = str(datetime.date.today())
        self.assertEqual(state["elenco"]["firmato"], today)
        self.assertEqual(state["elenco"]["pubblicato"], today)
        self.assertEqual(state["elenco"]["righe_vere"], 1)
        self.assertGreaterEqual(state["elenco"]["righe_finte"], 150)
        self.licenze("revoca", "--codice", code)
        self.assertNotIn(server.line(SITE, "signin"), self.published())
        self.licenze("revoca", "--codice", code, fails=True)
        self.licenze("rinnova", "--codice", code, "--fino", "mai")  # revoked in full: back again
        self.assertEqual(self.held(), [(("android", "signin"), client, None, "attiva")])
        self.assertIn(server.line(SITE, "signin"), self.published())
        self.assertEqual((self.home / "registro.json").stat().st_mode & 0o777, 0o600)

    def test_a_licence_past_its_last_day_is_not_in_the_list(self) -> None:
        client = self.client()
        yesterday = str(datetime.date.today() - datetime.timedelta(1))
        record = {"sito": SITE, "modulo": "signin", "cliente": client, "emessa": "2026-01-01", "revocata": None}
        (self.home / "registro.json").write_text(json.dumps({"licenze": [record | {"fino": yesterday}]}))
        self.assertEqual(self.licenze("pubblica")["pubblicato"], True)
        self.assertNotIn(server.line(SITE, "signin"), self.published())
        self.assertEqual(self.held(), [(("signin",), client, yesterday, "scaduta")])

    def test_what_is_refused_changes_nothing(self) -> None:
        client, code = self.client(), server.encode(SITE)
        yesterday = str(datetime.date.today() - datetime.timedelta(1))
        good = ["emetti", "--codice", code, "--moduli", "signin", "--cliente", client]
        for arguments in (
            [*good[:2], code[:-1], *good[3:]],
            [*good[:4], "other", *good[5:]],
            [*good[:6], "C0099"],
            [*good, "--fino", yesterday],
            [*good, "--fino", "2999-02-30"],
            [*good, "--fino", "20990101"],
            ["rinnova", "--codice", code, "--fino", "mai"],
            ["cancella"],
            [],
        ):
            with self.subTest(arguments):
                self.licenze(*arguments, fails=True)
        self.assertEqual((self.home / "registro.json").read_text(), '{"licenze": []}\n')
        self.assertFalse((self.home / "active").exists())

    def test_a_register_that_is_not_there_or_broken_signs_nothing(self) -> None:
        for text in (None, "x", '{"licenze": [{"sito": "1"}]}'):
            with self.subTest(text):
                (self.home / "registro.json").unlink(missing_ok=True)
                if text is not None:
                    (self.home / "registro.json").write_text(text)
                self.licenze("pubblica", fails=True)
                self.assertFalse((self.home / "active/active.txt").exists())

    def test_without_the_website_the_licence_is_kept_and_it_is_said(self) -> None:
        client = self.client()
        shutil.rmtree(self.origin)
        said = self.licenze("emetti", "--codice", server.encode(SITE), "--moduli", "signin", "--cliente", client)
        self.assertEqual((said["ok"], said["pubblicato"], bool(said["perche"])), (True, False, True))
        self.assertEqual(len(self.held()), 1)
        self.assertIsNone(self.licenze("stato", "--json")["elenco"]["pubblicato"])

    def decoys(self, kind: str = "") -> set[str]:
        rows = [row.split(" ") for row in (self.home / "decoys.txt").read_text().splitlines()]
        return {line for line, its in rows if its == kind or not kind}

    def test_the_made_up_lines_stay_and_some_turn_at_every_signature(self) -> None:
        client, code = self.client(), server.encode(SITE)
        self.licenze("pubblica")
        made, fixed = self.decoys(), self.decoys("fixed")
        self.assertEqual((len(made), len(fixed)), (200, 100))
        self.assertEqual((self.home / "decoys.txt").stat().st_mode & 0o777, 0o600)
        issue = ("emetti", "--codice", code, "--moduli", "signin", "--cliente", client)
        for change in (issue, ("revoca", "--codice", code)) * 4:
            before = self.decoys()
            self.licenze(*change)
            listed = set(self.published())
            now = self.decoys()
            self.assertIn(len(now - before), range(1, 4))
            self.assertIn(len(before - now), range(1, 4))
            self.assertEqual(self.decoys("fixed"), fixed)
            self.assertGreaterEqual(len(now), 150)
            self.assertLessEqual(now, listed)
            # the number of the list and, with a licence, its line
            self.assertEqual(len(listed - now), 2 if change == issue else 1)
        (self.home / "decoys.txt").write_text("all\n")
        self.licenze(*issue)
        self.assertEqual((self.home / "decoys.txt").read_text(), "all\n")

    def test_the_list_is_signed_only_when_its_lines_change(self) -> None:
        client, code = self.client(), server.encode(SITE)
        self.licenze("pubblica")
        first, number, decoys = self.signatures(), self.number(), self.decoys()
        self.licenze("pubblica")
        self.assertEqual((self.signatures(), self.number(), self.decoys()), (first, number, decoys))
        self.licenze("emetti", "--codice", code, "--moduli", "signin", "--cliente", client)
        self.assertGreater(self.number(), number)
        issued = self.signatures()
        self.licenze("rinnova", "--codice", code, "--fino", "mai")  # the same lines
        self.assertEqual(self.signatures(), issued)

    def test_the_number_of_the_list_never_goes_back(self) -> None:
        now = int(datetime.datetime.now().timestamp())
        (self.home / "numero.txt").write_text(f"{now + 1000}\n")
        self.licenze("pubblica")
        self.assertEqual(self.number(), now + 1001)
        self.assertEqual((self.home / "numero.txt").read_text(), f"{now + 1001}\n")
        # lost: the time of now is under it
        (self.home / "numero.txt").unlink()
        (self.home / "active/true.txt").unlink()
        self.licenze("pubblica")
        self.assertGreaterEqual(self.number(), now)

    def test_published_over_a_second_pair_put_in_where_the_list_is_served(self) -> None:
        client, code = self.client(), server.encode(SITE)
        self.licenze("pubblica")
        there = self.complete()
        later = int(datetime.datetime.now().timestamp()) + 60
        seal.seal(self.home, there, later)
        clone = self.dir / "other"
        run("git", "clone", "-q", self.origin, clone)
        shutil.copy(there / "active.txt", clone / "active.txt")
        git = ("git", "-C", clone, "-c", "user.name=t", "-c", "user.email=t@example.invalid")
        run(*git, "commit", "-q", "-a", "-m", "b")
        run(*git, "push", "-q")
        self.published()
        before, number = self.commits(), self.number()
        self.licenze("emetti", "--codice", code, "--moduli", "signin", "--cliente", client)
        self.assertEqual(self.commits(), before + 1)
        self.assertIn(server.line(SITE, "signin"), self.published())
        self.assertGreater(self.number(), number)


if __name__ == "__main__":
    unittest.main()
