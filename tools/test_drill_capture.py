"""(custom, Dec 2) tools/drill_capture.py's summary on made-up rows: a Banshee ride with one flip and health lost, a man
on foot shooting at it (his magazine going down) level and while it flips."""
import math
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import drill_capture as D  # noqa: E402

BANSHEE = 777


def rows():
    """10 s at 60 Hz. Player 0 on foot at the origin aiming at the Banshee; player 1 flies it 20 u off, flipping
    (its up z under 0) from 4.0 to 5.0 s. Shots at 2.0, 3.0 (level) and 4.5 s (flipping); the Banshee loses health
    0.1 s after the 2.0 s and 4.5 s shots."""
    out, mag = [], 15
    for k in range(600):
        t = k / 60.0
        bx, by, bz = 20.0, t * 2.0, 8.0
        upz = -0.9 if 4.0 <= t < 5.0 else 0.98
        left = 1.0 - 0.1 * (t >= 2.1) - 0.1 * (t >= 4.6)
        if any(abs(t - s) < 1e-9 for s in (2.0, 3.0, 4.5)):
            mag -= 1
        aim = [bx, by, bz - 1.6]
        n = math.sqrt(sum(c * c for c in aim))
        p0 = [0, 0, [0.0, 0.0, 1.6], [c / n for c in aim], 1.0, 1.0, "dmr", [mag, 30], -1]
        p1 = [1, 1, [bx, by, bz], [0.0, 1.0, 0.0], 1.0, 1.0, "none", None, BANSHEE]
        out.append(dict(t=t, p=[p0, p1], v={str(BANSHEE): [[bx, by, bz], [0.0, 1.0, 0.0], [0.0, 0.0, upz], left]}))
    return out


class DrillSummaryTests(unittest.TestCase):
    def test_the_ride(self):
        r = D.analyse(rows())["rides"][BANSHEE]
        self.assertEqual(r["rider"], 1)
        self.assertEqual(r["flips"], 1)
        self.assertAlmostEqual(r["flip_s"], 1.0, delta=0.05)
        self.assertEqual(r["hits_taken"], 2)
        self.assertAlmostEqual(r["health_lost"], 0.2, places=3)
        self.assertAlmostEqual(r["speed"], 2.0, delta=0.05)

    def test_the_shots_and_hits_level_and_flipping(self):
        s = D.analyse(rows())["shooters"][0]
        self.assertEqual(s["shots"], 3)
        self.assertEqual(s["at_vehicle"], 3)
        self.assertEqual(s["hits"], 2)
        self.assertEqual((s["level"], s["level_hits"]), (2, 1))
        self.assertEqual((s["tipped"], s["tipped_hits"]), (1, 1))

    def test_a_reload_is_not_a_shot(self):
        ds = rows()
        for d in ds[300:]:
            d["p"][0][7] = [d["p"][0][7][0] + 5, 25]                # (the magazine refilled at 5 s: up, not down)
        self.assertEqual(D.analyse(ds)["shooters"][0]["shots"], 3)


if __name__ == "__main__":
    unittest.main()
