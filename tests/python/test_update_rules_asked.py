"""What a device does when it looks for an update: a whole check, from a management folder or a stand-in for GitHub."""

from otr import files, paths
from otr.updates import check, work
from recorder import stand_in
from world import World


class Asked(World):
    """Check for updates, pressed on the device: what is answered."""

    def answer(self) -> str:
        paths.UPDATE_ASKED.touch()
        check.check()
        self.assertFalse(paths.UPDATE_ASKED.exists())
        return files.value(paths.UPDATE_ANSWER)

    def test_what_is_answered(self) -> None:
        self.release_of("9")
        self.assertEqual(self.answer(), "started")
        self.release_of("8")
        self.assertIn("up to date: 8", self.answer())

    def test_a_check_that_dies_answers_failed(self) -> None:
        self.patch(check.Updater, "run", lambda _: (_ for _ in ()).throw(OSError("disk")))
        with self.assertRaises(OSError):
            self.answer()
        self.assertEqual(files.value(paths.UPDATE_ANSWER), "failed")

    def test_the_last_status_when_the_check_has_nothing_to_say(self) -> None:
        work.say("as before")
        self.patch(check.Updater, "run", lambda _: (_ for _ in ()).throw(check.Ends))
        self.assertEqual(self.answer(), "as before")

    def test_a_folder_check_does_not_answer_the_person(self) -> None:
        paths.UPDATE_ASKED.touch()
        self.shared()
        self.assertTrue(paths.UPDATE_ASKED.exists())
        self.assertFalse(paths.UPDATE_ANSWER.exists())

    def test_nothing_while_an_update_is_installing_or_another_check_runs(self) -> None:
        self.release_of("9")
        self.updating = stand_in(40)
        self.assertEqual(self.check(), "")
        self.updating = None
        with files.locked(self.work / "check.lock", 0):
            self.assertEqual(self.check(), "")
        self.assertEqual((self.asked_hub, self.installed()), ([], []))


class NotKnown(World):
    def test_what_is_missing_is_tried_again_also_with_nothing_published(self) -> None:
        self.assertEqual(self.shared(), "no update published in the management folder")
        self.assertEqual(self.retried, 1)
