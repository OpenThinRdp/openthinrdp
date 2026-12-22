"""The switch to networkd and back: every path, with a machine that does nothing but note what is asked of it."""
import unittest

from otr.net import migrate
from otr.net.migrate import Reach

ALL = Reach(True, True, frozenset({"fs:445"}))


class Fake:
    def __init__(self, record: str = "", *, old: bool = True, version: str = "0.5.0", before: Reach = ALL, after: Reach = ALL,
                 problem: str = "", lacking: str = "") -> None:
        self.lacking = lacking
        self.kept, self.old, self.version, self.problem = record, old, version, problem
        self.answers = [before, after]
        self.done: list[str] = []
        self.said: list[str] = []

    def record(self) -> str:
        return self.kept

    def keep(self, record: str) -> None:
        self.kept = record

    def event(self, text: str) -> None:
        self.said.append(text)

    def has_old(self) -> bool:
        return self.old

    def older(self, version: str) -> bool:
        return self.version < version

    def reach(self, wanted: Reach | None) -> Reach:
        return self.answers.pop(0)

    def prepare(self) -> str:
        return self.lacking

    def to_new(self) -> str:
        self.done.append(f"new ({self.kept or 'nothing kept'})")
        return self.problem

    def to_old(self) -> None:
        self.done.append("old")


class Boot(unittest.TestCase):
    def test_every_start(self) -> None:
        tried, back = "new (trying 0.5.0)", "old"
        for name, machine, done, record in (
            ("switched", Fake(), [tried], "new 0.5.0"),
            ("no network now: nothing touched", Fake(before=Reach()), [], ""),
            ("new one has no address", Fake(after=Reach()), [tried, back], "failed 0.5.0 no address, the gateway does not answer, fs:445 not reached"),
            ("a server lost", Fake(after=Reach(True, True)), [tried, back], "failed 0.5.0 fs:445 not reached"),
            ("a package not to be had: tried again at the next start", Fake(lacking="systemd-resolved: no Internet"), [], ""),
            ("could not start", Fake(problem="networkd did not start"), [tried, back], "failed 0.5.0 networkd did not start"),
            ("no gateway before, none wanted", Fake(before=Reach(True), after=Reach(True)), [tried], "new 0.5.0"),
            ("cut off in the middle", Fake("trying 0.5.0"), [back], "failed 0.5.0 it was cut off before it was checked"),
            ("failed with this version", Fake("failed 0.5.0 why"), [], "failed 0.5.0 why"),
            ("failed with another one", Fake("failed 0.4.9 why"), [tried], "new 0.5.0"),
            ("made for networkd", Fake(old=False), ["new (nothing kept)"], "new 0.5.0"),
            ("already switched", Fake("new 0.5.0"), [], "new 0.5.0"),
            ("a later version", Fake("new 0.5.0", version="0.6.0"), [], "new 0.5.0"),
            ("an older one", Fake("new 0.5.0", version="0.4.7"), [back], ""),
            ("an older one, ifupdown gone", Fake("new 0.5.0", version="0.4.7", old=False), [], "new 0.5.0"),
        ):
            with self.subTest(name):
                migrate.boot(machine)
                self.assertEqual((machine.done, machine.kept), (done, record))

    def test_recover_only_undoes_a_switch_left_in_the_middle(self) -> None:
        for record, done in (("trying 0.5.0", ["old"]), ("new 0.5.0", []), ("failed 0.5.0 x", []), ("", [])):
            with self.subTest(record):
                machine = Fake(record)
                migrate.recover(machine)
                self.assertEqual(machine.done, done)


if __name__ == "__main__":
    unittest.main()
