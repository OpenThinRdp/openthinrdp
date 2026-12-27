"""otrd: who may ask, what may be asked, how a work ends. On a real socket, with programs written here."""

import ast
import io
import os
import socket
import tempfile
import threading
import time
import unittest
from collections.abc import Generator, Iterator, Mapping
from unittest import mock

from daemon_room import ME, account
from otr.daemon import fields, operations, script, server, wire
from otr.daemon.operations import OPERATIONS, Function
from otr.daemon.script import TOO_LONG, Script
from recorder import stand_in


def _asked_of_otrd() -> Iterator[tuple[str, ast.Call, str]]:
    """File, call and name of each thing that is asked of otrd with a name written out."""
    for file, call in _calls_of_otrd():
        first = call.args[0]
        for name in (first.body, first.orelse) if isinstance(first, ast.IfExp) else (first,):
            if isinstance(name, ast.Constant):
                yield file, call, str(name.value)


def _calls_of_otrd() -> Iterator[tuple[str, ast.Call]]:
    for file in (operations.save.paths.HOME / "otr").rglob("*.py"):
        for call in ast.walk(ast.parse(file.read_text(encoding="utf-8"))):
            if isinstance(call, ast.Call) and ast.unparse(call.func) in ("client.ask", "client.request"):
                yield file.name, call


class Edges(unittest.TestCase):
    """What is at the limits of a request, and how the service is started."""

    def test_the_size_of_a_field_is_in_bytes(self) -> None:
        sizes = "x" * 1024, "x" * 1025, "à" * 513
        self.assertEqual([fields.LINE(t) for t in sizes], [True, False, False])
        self.assertFalse(fields.LINE("a\x1bb") or fields.LINE("a\u2028b") or fields.LINE(None))
        self.assertTrue(fields.settings({f"K{n}": "v" for n in range(512)}))
        self.assertFalse(fields.settings({f"K{n}": "v" for n in range(513)}))
        self.assertFalse(fields.settings({"K" * 65: "v"}) or fields.settings({"K": "v" * 16385}))
        self.assertTrue(fields.settings({"K" * 64: "v" * 16384}))
        self.assertEqual((fields.YES_NO("yes"), fields.YES_NO("no"), fields.YES_NO("maybe")), (True, True, False))
        self.assertEqual((fields.ACCOUNT(""), fields.ACCOUNT("A\\b@c"), fields.ACCOUNT("-x")), (True, True, False))
        self.assertFalse(fields.LINE("\ud800") or fields.settings({"K": "a\udfff"}))
        self.assertTrue(fields.LINE("\udcff"))  # a byte that is not UTF-8, as it came
        self.assertEqual(fields.wrong({}, []), "fields")
        self.assertEqual(fields.wrong({}, {1: 2}), "fields")

    def test_a_message_is_a_whole_object_on_one_line(self) -> None:
        for said in (b'{"a": 1}', b'{"a": 1}' + b" " * wire.LIMIT + b"\n", b"[1]\n", b"x\n", b"[" * 100000 + b"\n"):
            with self.assertRaises(wire.Bad):
                wire.read(io.BytesIO(said))
        self.assertIsNone(wire.read(io.BytesIO(b"")))
        out = io.BytesIO()
        wire.write(out, line="\udcff à")
        self.assertTrue(out.getvalue().isascii() and out.getvalue().endswith(b"\n"))
        self.assertEqual(wire.read(io.BytesIO(out.getvalue())), {"line": "\udcff à"})

    def test_only_the_socket_of_systemd_is_served(self) -> None:
        with socket.socket(socket.AF_UNIX) as made:
            descriptor = os.dup(made.fileno())
        os.set_inheritable(descriptor, True)
        mine = str(os.getpid())
        for given in ({}, {"LISTEN_PID": "1", "LISTEN_FDS": "1"}, {"LISTEN_PID": mine, "LISTEN_FDS": "2"}):
            with mock.patch.dict(os.environ, given, clear=True), self.assertRaises(SystemExit):
                server.given_by_systemd()
        env = {"LISTEN_PID": mine, "LISTEN_FDS": "1", "LISTEN_FDNAMES": "x"}
        with (
            mock.patch.dict(os.environ, env),
            mock.patch.object(server, "FIRST", descriptor),
            server.given_by_systemd() as listener,
        ):
            self.assertEqual((listener.fileno(), os.get_inheritable(descriptor)), (descriptor, False))
            self.assertFalse(set(env) & set(os.environ))  # not passed on to the programs of root

    def test_a_program_that_will_not_end_is_ended(self) -> None:
        program = ("/bin/sh", "-c", "trap '' TERM; echo on; for i in $(seq 200); do sleep 0.1; done")  # ends alone
        with mock.patch.object(script, "GRACE", 0.3):
            run = Script(program, seconds=1).run({}, {})
            self.assertEqual(next(run), "on")
            start = time.monotonic()
            with self.assertRaises(StopIteration) as end:
                next(run)
        self.assertEqual(end.exception.value, TOO_LONG)
        self.assertLess(time.monotonic() - start, 8)

    def test_what_it_says_on_its_error_output_only_when_asked(self) -> None:
        program = ("/bin/sh", "-c", "echo out; echo err >&2")
        with tempfile.TemporaryFile() as journal:
            keep = os.dup(2)
            os.dup2(journal.fileno(), 2)
            try:
                alone = list(Script(program).run({}, {}))
                both = list(Script(program, with_errors=True).run({}, {}))
            finally:
                os.dup2(keep, 2)
                os.close(keep)
        self.assertEqual((alone, both), (["out"], ["out", "err"]))

    def test_one_that_closes_its_output_and_goes_on_costs_nothing(self) -> None:
        program = ("/bin/sh", "-c", "echo on; exec >&-; sleep 1; exit 2")
        spent, run = time.process_time(), Script(program).run({}, {})
        self.assertEqual(next(run), "on")
        with self.assertRaises(StopIteration) as end:
            next(run)
        self.assertEqual(end.exception.value, 2)
        self.assertLess(time.process_time() - spent, 0.5)

    def test_the_service_keeps_nothing_open_and_the_programs_see_its_environment(self) -> None:
        program = Script(("/bin/sh", "-c", 'echo "$OTR_A $OTR_B"'))
        with mock.patch.dict(os.environ, {"OTR_A": "service"}):
            before = len(os.listdir("/proc/self/fd"))
            for _ in range(5):
                self.assertEqual(list(program.run({}, {"OTR_B": "caller"})), ["service caller"])
        self.assertEqual(len(os.listdir("/proc/self/fd")), before)

    def test_one_that_stops_in_the_middle_of_a_request_is_answered_at_once(self) -> None:
        ours, theirs = socket.socketpair()
        with ours, theirs:
            theirs.sendall(b'{"do": "x"')
            theirs.shutdown(socket.SHUT_WR)
            made = threading.Thread(target=server.Server(theirs, account(ME)).serve, args=(ours,), daemon=True)
            made.start()
            theirs.settimeout(3)
            self.assertIn(b"refused", theirs.recv(100))
            made.join(3)
            self.assertFalse(made.is_alive())

    def test_a_request_as_long_as_the_limit_waits_for_its_end_of_line(self) -> None:
        ours, theirs = socket.socketpair()
        with ours, theirs:
            said = b'{"do": "x"}'.ljust(wire.LIMIT)
            threading.Thread(target=theirs.sendall, args=(said,), daemon=True).start()
            later = threading.Timer(0.5, theirs.sendall, (b"\n",))
            later.start()
            self.assertEqual(server.request_of(ours), {"do": "x"})
            later.join()

    def test_one_that_does_not_take_the_answer_does_not_hold_the_work(self) -> None:
        def much(given: Mapping[str, object], caller: Mapping[str, str]) -> Generator[str, None, int]:
            yield from ("x" * 65536 for _ in range(200))
            return 0

        ours, theirs = socket.socketpair()
        with ours, theirs, mock.patch.object(server, "TAKE", 0.3):
            theirs.sendall(b'{"do": "much"}\n')
            made = server.Server(theirs, account(ME), {"much": Function(much, {})})
            working = threading.Thread(target=made.serve, args=(ours,), daemon=True)
            start = time.monotonic()
            working.start()
            working.join(20)
            self.assertFalse(working.is_alive())
            self.assertLess(time.monotonic() - start, 3)

    def test_the_service_is_the_socket_of_systemd_for_the_kiosk(self) -> None:
        served: list[tuple[object, str]] = []
        with (
            mock.patch.object(server, "given_by_systemd", return_value="the socket"),
            mock.patch.object(server.pwd, "getpwnam", account_of := mock.Mock(return_value=account(ME))),
            mock.patch.object(
                server.Server, "forever", lambda made: served.append((made.listener, made.kiosk.pw_name))
            ),
        ):
            server.main()
        account_of.assert_called_once_with(server.paths.KIOSK_USER)
        self.assertEqual((served, server.FIRST), ([("the socket", "kiosk")], 3))  # SD_LISTEN_FDS_START

    def test_one_that_ends_without_reading_what_is_typed(self) -> None:
        self.assertEqual(list(Script(("/bin/true",), typed="x" * (1 << 20)).run({}, {})), [])


class TheList(unittest.TestCase):
    """The operations as they are: each program is there, each field is used, none can become an option of the
    program."""

    def test_what_the_screen_and_the_session_ask_is_in_the_list(self) -> None:
        """A name or a field that does not match is refused by otrd: the button would do nothing."""
        asked = 0
        for file, call, name in _asked_of_otrd():
            asked += 1
            given = {word.arg for word in call.keywords} - {"on_line"}
            self.assertIn(name, OPERATIONS, file)
            if None not in {word.arg for word in call.keywords}:  # not **typed
                self.assertEqual(given, set(OPERATIONS[name].fields), f"{file}: {name}")
        self.assertGreater(asked, 15)

    def test_the_programs_are_on_the_device(self) -> None:
        for name, work in OPERATIONS.items():
            if isinstance(work, Script) and not work.words[0].startswith("/"):
                self.assertTrue((operations.save.paths.HOME / work.words[0]).is_file(), name)

    def test_every_field_is_used_and_exists(self) -> None:
        for name, work in OPERATIONS.items():
            if isinstance(work, Script):
                text = " ".join(work.words) + work.typed
                used = {part.split("}")[0] for part in text.split("{")[1:]}
                self.assertEqual(used, set(work.fields), name)

    def test_secrets_are_typed_never_words(self) -> None:
        for name, work in OPERATIONS.items():
            if isinstance(work, Script):
                self.assertFalse({"{pin}", "{password}", "{secret}", "{key}"} & set(work.words), name)

    def test_what_becomes_a_word_is_never_an_option(self) -> None:
        for name, work in OPERATIONS.items():
            for word in work.words[1:] if isinstance(work, Script) else ():
                right = work.fields.get(word[1:-1])
                if right and name != "password.keep":  # after a fixed word, compared with the default user and no more
                    self.assertFalse(right("--help") or right(["--help"]), f"{name} {word}")

    def test_a_save_as_the_kiosk_and_as_root(self) -> None:
        asked: list[tuple[object, ...]] = []

        def save(given: object, device: object, *, heal: bool) -> tuple[bool, list[str]]:
            asked.append((given, stand_in(device).from_kiosk, heal))
            return heal, ["said"]

        work = OPERATIONS["settings.save"]
        with mock.patch.object(operations.save, "save", save):
            for caller, heal, code in (({"SUDO_UID": "1"}, "yes", 0), ({}, "no", 1)):
                run = work.run({"settings": {"TITLE": "a"}, "heal": heal}, caller)
                self.assertEqual(next(run), "said")
                with self.assertRaises(StopIteration) as end:
                    next(run)
                self.assertEqual(end.exception.value, code)
        self.assertEqual(asked, [({"TITLE": "a"}, True, True), ({"TITLE": "a"}, False, False)])

    def test_settings_are_lines_of_a_file(self) -> None:
        self.assertTrue(fields.settings({"TITLE": "a = b"}))
        bad: object
        for bad in ({}, {"title": "a"}, {"TITLE": "a\nSSH=on"}, {"TITLE": 1}, {"A=B": ""}, []):
            self.assertFalse(fields.settings(bad), bad)
