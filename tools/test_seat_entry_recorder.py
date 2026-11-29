"""tools/seat_entry_recorder.py offline: the vehicle frame, where he stood before an entry, one entry per getting in, and
the summary. Run: python -m unittest discover -s tools -p test_seat_entry_recorder.py"""
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import seat_entry_recorder as R                                      # noqa: E402

HOG = (10.0, 20.0, 1.0)        # a Warthog's middle, facing +x
FWD, UP = (1.0, 0.0, 0.0), (0.0, 0.0, 1.0)


def hog(h):
    return (h, "warthog", HOG, FWD, UP, False) if h == 7 else None


def walk(rec, t, frm, to, secs):
    """He walks frm -> to in secs at 30 Hz; the last tick's time."""
    n = int(secs * 30)
    for k in range(1, n + 1):
        f = k / n
        rec.feed(t + k / 30, tuple(a + (b - a) * f for a, b in zip(frm, to)), None, None, hog)
    return t + n / 30


class Frame(unittest.TestCase):
    def test_left_of_a_car_facing_east(self):
        ahead, left, up, d = R.frame((10.3, 21.2, 1.0), HOG, FWD)
        self.assertAlmostEqual(ahead, 0.3)
        self.assertAlmostEqual(left, 1.2)
        self.assertEqual(R.side_of(ahead, left), "left")

    def test_turned_round(self):
        ahead, left, _, _ = R.frame((8.0, 20.0, 1.0), HOG, (-1.0, 0.0, 0.0))
        self.assertAlmostEqual(ahead, 2.0)
        self.assertEqual(R.side_of(ahead, left), "front")

    def test_no_facing(self):
        self.assertEqual(R.frame((11.0, 20.0, 1.0), HOG, None)[:2], (None, None))
        self.assertEqual(R.side_of(None, None), "?")


class Entries(unittest.TestCase):
    def test_stood_at_the_prompt_then_in(self):
        rec = R.Recorder(names={"warthog": {0: ("warthog_d", "driver")}})
        t = walk(rec, 0.0, (10.0, 25.0, 1.0), (10.2, 21.3, 1.0), 2.0)        # up to its left side
        for k in range(1, 16):                                               # stops 0.5 s at the prompt
            rec.feed(t + k / 30, (10.2, 21.3, 1.0), None, None, hog)
        t += 0.5
        self.assertIsNone(rec.feed(t + 0.1, (10.1, 20.8, 1.2), None, None, hog))   # the enter animation
        e = rec.feed(t + 0.2, (10.0, 20.4, 1.4), 7, 0, hog)
        self.assertIsNotNone(e)
        self.assertEqual((e["vehicle"], e["seat"], e["seat_name"], e["how"], e["side"]), ("warthog", 0, "warthog_d", "stood", "left"))
        self.assertAlmostEqual(e["dist"], 1.315, places=2)
        self.assertIsNone(rec.feed(t + 0.3, (10.0, 20.4, 1.4), 7, 0, hog))  # still in: no second entry

    def test_walked_straight_in(self):
        rec = R.Recorder(names={})
        t = walk(rec, 0.0, (10.0, 14.0, 1.0), (10.0, 18.8, 1.0), 2.0)        # up to its right side, never stopping
        e = rec.feed(t + 1 / 30, (10.0, 19.6, 1.4), 7, 1, hog)
        self.assertEqual((e["how"], e["side"], e["seat_name"]), ("moving", "right", "?"))
        self.assertAlmostEqual(e["dist"], 1.2, places=2)

    def test_out_and_in_again_is_a_second_entry(self):
        rec = R.Recorder(names={})
        t = walk(rec, 0.0, (10.0, 25.0, 1.0), (10.0, 21.5, 1.0), 1.0)
        self.assertIsNotNone(rec.feed(t + 0.1, (10.0, 20.5, 1.4), 7, 0, hog))
        t = walk(rec, t + 0.1, (10.0, 21.5, 1.0), (10.0, 22.0, 1.0), 1.0)    # out
        self.assertIsNotNone(rec.feed(t + 0.1, (10.0, 20.5, 1.4), 7, 0, hog))

    def test_the_real_seat_names(self):
        names = R.seat_names()
        if "warthog" not in names:
            self.skipTest("no maps/_shapes/reach_seats.json")
        self.assertEqual(names["warthog"][0][0], "warthog_d")
        self.assertEqual(names["warthog"][1][0], "warthog_p")

    def test_summary(self):
        with tempfile.TemporaryDirectory() as d:
            rec = R.Recorder(names={})
            t = walk(rec, 0.0, (10.0, 25.0, 1.0), (10.0, 21.5, 1.0), 1.0)
            e = rec.feed(t + 0.1, (10.0, 20.5, 1.4), 7, 0, hog)
            with open(os.path.join(d, "entries.jsonl"), "w", encoding="utf-8") as f:
                f.write(R.json.dumps(e) + "\n")
            text = R.summary(d)
            self.assertIn("warthog seat 0", text)
            self.assertIn("farthest 1.50 u", text)
            self.assertTrue(os.path.exists(os.path.join(d, "summary.txt")))


if __name__ == "__main__":
    unittest.main()
