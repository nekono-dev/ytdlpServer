"""スマートフォンの指の操作を、マウスの操作へ直す変換(services/windows/src/touch_to_mouse.py)。"""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "services/windows/src"))
from touch_to_mouse import TouchToMouse  # noqa: E402


class TouchToMouseTest(unittest.TestCase):
    def setUp(self) -> None:
        self.t = TouchToMouse()

    def send(self, phase: str, *points: tuple[float, float]) -> list[dict]:
        return self.t.convert({"type": "touch", "phase": phase,
                               "points": [{"id": i, "x": x, "y": y} for i, (x, y) in enumerate(points)]})

    def test_tap_is_a_click_where_the_finger_landed(self) -> None:
        self.assertEqual(self.send("start", (50, 60)) + self.send("move", (54, 63)), [])
        calls = self.send("end")
        self.assertEqual([c.get("phase", c["type"]) for c in calls], ["move", "down", "wait", "up"])
        self.assertEqual({(c["x"], c["y"]) for c in calls if c["type"] == "mouse"}, {(50.0, 60.0)})
        self.assertLessEqual(calls[2]["seconds"], 0.3)

    def test_drag_scrolls_by_the_same_distance_without_click(self) -> None:
        self.send("start", (200, 500))
        calls = [c for y in (495, 470, 400) for c in self.send("move", (190, y))]
        self.assertEqual({c["type"] for c in calls}, {"wheel"})
        self.assertEqual((sum(c["dx"] for c in calls), sum(c["dy"] for c in calls)), (10, 100))
        self.assertEqual(self.send("end"), [])

    def test_two_fingers_and_cancel_do_nothing(self) -> None:
        self.send("start", (10, 10))
        self.assertEqual(self.send("move", (10, 10), (90, 90)) + self.send("end"), [])
        self.send("start", (10, 10))
        self.assertEqual(self.send("cancel") + self.send("end") + self.send("move", (50, 50)), [])


if __name__ == "__main__":
    unittest.main()
