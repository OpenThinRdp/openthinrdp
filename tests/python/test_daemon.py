"""otrd: who may ask, what may be asked, how a work ends. On a real socket, with programs written here."""

import ast
import contextlib
import io
import os
import pwd
import socket
import stat
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

from otr import client
from otr.daemon import fields, operations, script, server, wire
from otr.daemon.operations import OPERATIONS, Function
from otr.daemon.script import TOO_LONG, Script

ME = os.getuid()
OTHER = 4_000_000  # an account that is not here


def account(uid: int) -> pwd.struct_passwd:
    return pwd.struct_passwd(("kiosk", "x", uid, 77, "", "/", "/bin/sh"))


def broken(given: object, caller: object) -> object:
    raise RuntimeError("the password is hunter2")
    yield


class Daemon(unittest.TestCase):
    def setUp(self) -> None:
        room = tempfile.TemporaryDirectory()
        self.addCleanup(room.cleanup)
        self.room = Path(room.name)
        self.listener = socket.socket(socket.AF_UNIX)
        self.addCleanup(self.listener.close)
        self.listener.bind(str(self.room / "s"))
        self.listener.listen()
        self.said: list[str] = []
        for patch in (
            mock.patch.object(wire, "SOCKET", self.room / "s"),
            mock.patch.object(server.events, "event", self.said.append),
            mock.patch.object(server.traceback, "print_tb"),
        ):
            patch.start()
            self.addCleanup(patch.stop)

    def program(self, text: str) -> str:
        path = self.room / f"p{len(list(self.room.iterdir()))}"
        path.write_text(f"#!/bin/bash\n{text}\n", encoding="utf-8")
        path.chmod(stat.S_IRWXU)
        return str(path)

    def start(self, *, kiosk: int = OTHER, **works: Script | Function) -> server.Server:
        """One work per name, answered until the test ends."""
        made = server.Server(self.listener, account(kiosk), works)
        threading.Thread(target=self._answer, args=(made,), daemon=True).start()
        return made

    @staticmethod
    def _answer(made: server.Server) -> None:
        try:
            made.forever()
        except OSError:
            pass  # the test ended and closed the socket

    def refused(self, operation: str, **given: object) -> str:
        with self.assertRaises(client.Refused) as e:
            client.ask(operation, **given)
        return str(e.exception)

    def test_the_lines_the_code_and_the_input(self) -> None:
        program = self.program(
            'IFS= read -r a; IFS= read -r b; printf "%s\\n" "$#" "$1" "$a|$b"; printf "no end"; exit 3'
        )
        self.start(work=Script((program, "{name}"), {"name": fields.LINE, "pin": fields.LINE}, "{pin}\n{name}\n"))
        answer = client.ask("work", name="{pin} $(id) '; x", pin="\udcff à")
        self.assertEqual(
            (answer.code, answer.lines), (3, ["1", "{pin} $(id) '; x", "\udcff à|{pin} $(id) '; x", "no end"])
        )

    def test_the_lines_come_while_it_works(self) -> None:
        go_on = self.room / "go"
        self.start(
            work=Script(
                (self.program(f"echo first; until [ -e {go_on} ]; do sleep 0.02; done; echo last"),), seconds=20
            )
        )
        answer = client.ask("work", on_line=lambda line: go_on.touch())
        self.assertEqual((answer.code, answer.lines), (0, ["first", "last"]))

    def test_a_program_left_behind_is_not_waited_for(self) -> None:
        self.start(work=Script((self.program("sleep 30 & echo done"),), seconds=20))
        start = time.monotonic()
        self.assertEqual(client.ask("work").lines, ["done"])
        self.assertLess(time.monotonic() - start, 10)

    def test_at_its_limit_it_is_stopped_and_may_put_things_back(self) -> None:
        self.start(
            work=Script(
                (self.program(f'trap "touch {self.room}/back; exit" TERM; echo on; sleep 30 & wait'),), seconds=1
            )
        )
        answer = client.ask("work")
        self.assertEqual((answer.code, answer.lines, (self.room / "back").exists()), (TOO_LONG, ["on"], True))

    def test_a_program_that_never_stops_writing_is_stopped_at_its_limit(self) -> None:
        self.start(work=Script((self.program("while :; do echo y; done"),), seconds=1))
        start = time.monotonic()
        self.assertEqual(client.ask("work").code, TOO_LONG)
        self.assertLess(time.monotonic() - start, 10)

    def test_the_events_of_the_session_take_no_name_of_a_script(self) -> None:
        for name, given in (
            ("script.session", {"user": "ann", "computer": "vm1", "name": "x"}),
            ("script.end", {"code": "0", "name": "x"}),
            ("script.end", {"code": "1;id"}),
        ):
            self.assertIsNotNone(fields.wrong(OPERATIONS[name].fields, given), given)
        for name in ("script.session", "script.end"):
            self.assertEqual(OPERATIONS[name].words[1], "scripts")

    def test_the_kiosk_gone_the_work_ends_all_the_same(self) -> None:
        end = self.room / "end"
        self.start(work=Script((self.program(f"for i in 1 2 3 4 5; do echo $i; sleep 0.1; done; touch {end}"),)))
        with socket.socket(socket.AF_UNIX) as c:
            c.connect(str(wire.SOCKET))
            c.sendall(b'{"do": "work"}\n')
        limit = time.monotonic() + 10
        while not end.exists() and time.monotonic() < limit:
            time.sleep(0.05)
        self.assertTrue(end.exists())

    def test_no_more_works_at_once_than_the_limit(self) -> None:
        started: list[int] = []
        all_busy, full, one_more = threading.Event(), threading.Event(), threading.Event()
        done = threading.Semaphore(0)

        def held(given: object, caller: object) -> object:
            started.append(1)
            if len(started) == 16:
                all_busy.set()
            if len(started) == 17:
                one_more.set()
            self.assertTrue(done.acquire(timeout=20))
            return 0
            yield

        made = self.start(work=Function(held, {}), kiosk=ME)
        take = made.free.acquire

        def acquire() -> None:
            if not take(blocking=False):
                full.set()
                take()

        made.free.acquire = acquire  # type: ignore[method-assign, assignment]
        askers = [threading.Thread(target=client.ask, args=("work",), daemon=True) for _ in range(17)]
        for asker in askers:
            asker.start()
        self.assertTrue(all_busy.wait(10))
        self.assertTrue(full.wait(10), "the request past the limit found a place")
        self.assertFalse(one_more.is_set())
        done.release()
        self.assertTrue(one_more.wait(10), "the request past the limit starts when a place is free")
        done.release(16)
        for asker in askers:
            asker.join(10)

    def test_who_asks(self) -> None:
        who = self.program('echo "${SUDO_UID-none}:${SUDO_GID-none}"')
        made = self.start(kiosk=ME, work=Script((who,)))
        self.assertEqual(client.ask("work").lines, [f"{ME}:77"])
        made.kiosk = account(OTHER)
        with mock.patch.object(server, "caller_of", return_value=0):
            self.assertEqual(client.ask("work").lines, ["none:none"])
        with mock.patch.object(server, "caller_of", return_value=ME + 1):
            self.assertIn("account", self.refused("work"))

    def test_only_what_is_in_the_list_with_all_its_fields(self) -> None:
        ran = self.room / "ran"
        self.start(work=Script((self.program(f"touch {ran}"),), {"a": fields.LINE}))
        self.assertIn("operation", self.refused("other"))
        self.assertIn("operation", self.refused("__class__"))
        for given in ({}, {"a": "x", "b": "y"}, {"a": 1}, {"a": "two\nlines"}, {"a": "x" * 1025}, {"a": "\0"}):
            self.assertIn("field", self.refused("work", **given))
        self.assertFalse(ran.exists())

    def test_what_is_not_a_request(self) -> None:
        self.start()
        for sent in (
            b"[]\n",
            b"nothing\n",
            b"{" * 200000 + b"\n",
            b'{"do": ["x"]}\n',
            b'{"do": "x", "with": 3}\n',
            b"\xff\n",
        ):
            with socket.socket(socket.AF_UNIX) as c:
                c.connect(str(wire.SOCKET))
                try:
                    c.sendall(sent)
                except BrokenPipeError:
                    pass
                with c.makefile("rb") as f:
                    try:
                        self.assertIn(b"refused", f.readline(), sent[:20])
                    except ConnectionResetError:
                        pass  # too long: the answer may be lost with the rest of what was sent

    def test_one_that_says_nothing_does_not_hold_the_others(self) -> None:
        self.start(work=Script(("/bin/true",)))
        with socket.socket(socket.AF_UNIX) as silent, mock.patch.object(server, "ASK", 0.3):
            silent.connect(str(wire.SOCKET))
            self.assertEqual(client.ask("work").code, 0)
            with silent.makefile("rb") as f:
                self.assertIn(b"refused", f.readline())

    def test_one_that_says_little_at_a_time_does_not_hold_the_others(self) -> None:
        self.start()
        with socket.socket(socket.AF_UNIX) as slow, mock.patch.object(server, "ASK", 0.3):
            slow.connect(str(wire.SOCKET))
            slow.settimeout(0.1)
            answer, end = b"", time.monotonic() + 5
            while not answer and time.monotonic() < end:
                with contextlib.suppress(BrokenPipeError):
                    slow.send(b" ")
                with contextlib.suppress(TimeoutError):
                    answer = slow.recv(100)
        self.assertIn(b"refused", answer)

    def test_a_broken_work_does_not_end_the_service_nor_tell_what_it_held(self) -> None:
        self.start(bad=Function(broken, {}), missing=Script((str(self.room / "none"),)), good=Script(("/bin/true",)))
        for name, error in (("bad", "RuntimeError"), ("missing", "FileNotFoundError")):
            self.assertIn("error", self.refused(name))
            self.assertEqual(self.said.pop(), f"otrd: {name} failed ({error})")
        self.assertEqual(client.ask("good").code, 0)

    def test_without_the_service(self) -> None:
        self.listener.close()
        self.assertIn("pin.check", self.refused("pin.check", pin=""))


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
        def much(given: object, caller: object) -> object:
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
        for file in (operations.save.paths.HOME / "otr").rglob("*.py"):
            for call in ast.walk(ast.parse(file.read_text(encoding="utf-8"))):
                if not (isinstance(call, ast.Call) and ast.unparse(call.func) in ("client.ask", "client.request")):
                    continue
                first = call.args[0]
                for name in (first.body, first.orelse) if isinstance(first, ast.IfExp) else (first,):
                    if isinstance(name, ast.Constant):
                        asked += 1
                        given = {word.arg for word in call.keywords} - {"on_line"}
                        self.assertIn(name.value, OPERATIONS, file.name)
                        if None not in {word.arg for word in call.keywords}:  # not **typed
                            self.assertEqual(given, set(OPERATIONS[name.value].fields), f"{file.name}: {name.value}")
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
            asked.append((given, device.from_kiosk, heal))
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
        for bad in ({}, {"title": "a"}, {"TITLE": "a\nSSH=on"}, {"TITLE": 1}, {"A=B": ""}, []):
            self.assertFalse(fields.settings(bad), bad)
