"""The window manager of the kiosk, on an X of its own with two monitors, with programs that open windows (wm_client.py)
and real keys and clicks (XTEST)."""

import unittest
from pathlib import Path

from wm_room import WindowManagerRoom, run, until


class WindowManager(WindowManagerRoom):
    def test_keys_go_to_who_arrives_and_back_when_it_leaves(self) -> None:
        self.open("one")
        self.open("two")
        self.open("three")
        self.tell("destroy", "three")
        self.wait_keys("two")
        self.tell("destroy", "two")
        self.wait_keys("one")

    def test_a_click_gives_the_keys_and_reaches_the_program(self) -> None:
        self.open("left", at=[50, 100], size=[300, 200])
        self.open("right", at=[600, 100], size=[300, 200])
        self.lines.said.clear()
        x, y, width, height = self.geometry("left")
        self.click(x + width // 2, y + height // 2)
        self.lines.wait("click left")
        self.wait_keys("left")

    def test_a_click_brings_to_the_front(self) -> None:
        self.open("under", at=[50, 100], size=[500, 400])
        self.open("over", at=[300, 100], size=[500, 400])
        x, y, width, height = self.geometry("under")
        over = self.geometry("over")
        self.assertLess(over[0], x + width - 20, "the windows do not overlap")
        self.click(x + 10, y + height - 10)
        self.wait_keys("under")
        self.lines.said.clear()
        self.click(over[0] + 10, y + height - 10)
        self.lines.wait("click under")

    def test_the_keys_a_program_takes_by_itself_come_back_with_a_click(self) -> None:
        """FreeRDP does when the pointer enters it: the manager follows, and a click gives them to another again."""
        self.open("first", at=[50, 100], size=[300, 200])
        self.open("second", at=[600, 100], size=[300, 200])
        run("xdotool", "windowfocus", "--sync", str(self.ids["first"]))
        self.wait_keys("first")
        x, y, width, height = self.geometry("second")
        self.click(x + width // 2, y + height // 2)
        self.wait_keys("second")

    def test_a_dialog_stays_above_its_window(self) -> None:
        self.open("main", at=[100, 100], size=[600, 500])
        self.open("ask", parent="main", modal=True, size=[200, 150])
        self.wait_keys("ask")
        x, y, width, _height = self.geometry("ask")
        parent = self.geometry("main")
        self.assertTrue(parent[0] < x and x + width < parent[0] + parent[2], "not over its window")
        self.click(parent[0] + 10, parent[1] + 10)
        self.done()
        self.lines.said.clear()
        self.click(x + 10, y + 10)
        self.lines.wait("click ask")
        self.wait_keys("ask")
        self.tell("destroy", "ask")
        self.wait_keys("main")

    def test_the_background_never_takes_the_keys_from_a_program(self) -> None:
        self.open("session", at=[100, 100], size=[500, 400])
        self.open("background", below=True, decorated=False, at=[0, 0], size=[1280, 800])
        self.tell("fullscreen", "background")
        self.tell("present", "background")
        self.done()
        self.assertEqual(self.typed_into(), "session")
        self.tell("destroy", "session")
        self.wait_keys("background")

    def test_full_screen_over_its_monitor_and_over_all(self) -> None:
        self.open("one", at=[1400, 100], size=[500, 400])
        self.tell("fullscreen", "one")
        self.wait_geometry("one", 1280, 0, 1280, 800)
        self.assertEqual(self.extents("one"), ["0", "0", "0", "0"])
        self.tell("unfullscreen", "one")
        until(lambda: self.geometry("one")[2:] == (500, 400), "not back to its size")
        self.tell("all_monitors", "one")  # _NET_WM_FULLSCREEN_MONITORS
        self.wait_geometry("one", 0, 0, 2560, 800)

    def test_full_screen_follows_the_monitors(self) -> None:
        self.addCleanup(self.monitors, 1280, 1280)
        self.open("one", at=[100, 100], size=[500, 400])
        self.tell("fullscreen", "one")
        self.wait_geometry("one", 0, 0, 1280, 800)
        self.monitors(2560)
        self.wait_geometry("one", 0, 0, 2560, 800)
        self.monitors(1536, 1024)
        self.wait_geometry("one", 0, 0, 1536, 800)

    def test_one_without_a_title_bar_comes_back_from_a_monitor_taken_away(self) -> None:
        self.addCleanup(self.monitors, 1280, 1280)
        self.open("plain", decorated=False, at=[1600, 100], size=[400, 300])
        self.monitors(1280)
        until(lambda: self.geometry("plain")[0] + 400 <= 1280, "left on the monitor that is gone")

    def test_maximized_under_its_title_bar(self) -> None:
        self.open("one", at=[100, 100], size=[500, 400])
        self.tell("maximize", "one")
        until(lambda: self.geometry("one")[2] >= 1278, "not maximized")
        top = int(self.extents("one")[2])
        self.assertGreater(top, 0)
        self.assertGreaterEqual(self.geometry("one")[1], top)

    def test_no_title_bar_for_one_that_draws_its_own(self) -> None:
        self.open("plain", decorated=False, at=[100, 100], size=[400, 300])
        self.assertEqual(self.extents("plain"), ["0", "0", "0", "0"])
        self.assertEqual(self.geometry("plain"), (100, 100, 400, 300))

    def test_the_title_bar_moves_and_closes(self) -> None:
        self.open("one", at=[200, 200], size=[400, 300])
        x, y, width, height = self.geometry("one")
        middle, _, left = self.bar("one")
        run("xdotool", "mousemove", str(left + 60), str(middle), "mousedown", "1")
        run("xdotool", "mousemove", str(left + 80), str(middle + 10))
        run("xdotool", "mousemove", str(left + 160), str(middle + 50))
        run("xdotool", "mouseup", "1")
        self.wait_geometry("one", x + 100, y + 50, width, height)
        middle, close, _ = self.bar("one")
        self.click(close, middle)
        self.lines.wait("delete one")

    def test_a_program_that_ignores_close_stays(self) -> None:
        self.open("stubborn", ignore_close=True, at=[200, 200], size=[400, 300])
        middle, close, _ = self.bar("stubborn")
        self.click(close, middle)
        self.lines.wait("delete stubborn")
        self.wait_keys("stubborn")

    def test_no_key_and_no_wheel_is_taken(self) -> None:
        self.open("one", at=[100, 100], size=[500, 400])
        for keys in ("alt+Tab", "alt+F4", "ctrl+alt+Right", "super", "alt+space", "ctrl+alt+Delete"):
            self.lines.said.clear()
            run("xdotool", "key", keys)
            self.lines.wait(f"key one {'Delete' if keys.endswith('Delete') else ''}")
        x, y, *_ = self.geometry("one")
        for button, held in ((4, ""), (5, "alt")):
            self.lines.said.clear()
            run(
                "xdotool",
                *(["keydown", held] if held else []),
                "mousemove",
                str(x + 20),
                str(y + 20),
                "click",
                str(button),
            )
            self.lines.wait("wheel one")
            if held:
                run("xdotool", "keyup", held)

    def test_a_wish_to_be_minimized_is_not_granted(self) -> None:
        self.open("one")
        self.tell("iconify", "one")
        self.done()
        self.assertIn("IsViewable", run("xwininfo", "-id", str(self.ids["one"])))
        self.assertEqual(self.typed_into(), "one")

    def test_a_title_changed_and_the_list_of_windows(self) -> None:
        number = self.open("one")
        listed = lambda: run("xprop", "-root", "_NET_CLIENT_LIST")
        until(lambda: f"0x{number:x}" in listed(), "not in the list")
        self.tell("set_title", "one", "renamed")
        self.done()
        self.tell("destroy", "one")
        until(lambda: f"0x{number:x}" not in listed(), "still in the list")

    def test_windows_that_vanish_and_many_of_them_cost_nothing(self) -> None:
        status = Path(f"/proc/{self.wm.pid}/status")
        memory = lambda: int(status.read_text().split("VmRSS:")[1].split()[0])
        for _ in range(2):  # the first round fills the caches of GTK and of the fonts
            self.tell("churn", "brief", 100)
            self.lines.wait("churned", 60)
        before = memory()
        self.tell("churn", "brief", 200)
        self.lines.wait("churned", 120)
        until(lambda: memory() - before < 3000, "KB kept after 200 windows")
        self.open("after")


if __name__ == "__main__":
    unittest.main()
