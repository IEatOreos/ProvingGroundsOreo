"""(custom, Dec 2) Breakpoint (reach_dlc_invasion): bot rounds stop at the Blue rockets building's sloped glass.

Its west wall is a slope of no-break glass ("dlc_m60_glass_panel_no_break_ice_cave", wall_kinds.json window_floor) up to
a glass roof (x -22.75 to -14, y -1 to 3). The chest line from outside was blocked, but the line to the head slid in
under the rising slope without crossing any one cell's level (Terrain._ray's floor test), so the bots fired at the man
inside: 161 of 7912 bot shots in live 20261202-203331. The owner: "They shoot through blue building on breakpoint the
glass window they cant". Terrain._glass_decks puts that glass in Terrain._slides_under for shot (and solid) lines;
sight still passes it.

Needs the installed map pack (heightmap.npz): prints SKIP without it.
Run: python -m unittest discover -s tools -p test_breakpoint_glass.py
"""
import sys
import unittest
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from brain.core import Vec          # noqa: E402

HEIGHTMAP = ROOT / "maps" / "reach_dlc_invasion" / "heightmap.npz"
VARIANT = "reach_dlc_invasion/variants/veae7463a"     # (the live match's: hr_breakpoint_inv_default_v2.mvar)

# (bot outside to the west, the owner inside under the glass), feet, from the live trace
THROUGH = [
    (Vec(-33.19, 4.5, -2.2), Vec(-16.15, -2.55, -3.71)),    # t 133.7, StaticApricot
    (Vec(-31.25, 3.83, -3.11), Vec(-14.03, 1.82, -3.5)),    # t 130.1, Pinx34hurd (Demon)
    (Vec(-32.44, 4.18, -1.49), Vec(-16.19, -0.52, -3.7)),   # t 131.9, MangoRevolver
    (Vec(-44.6, -10.1, 0.8), Vec(-18.1, 0.5, -3.1)),        # t 82.4, RebelScout from the blue base's top
]
# lines that cross no glass: as before
CLEAR = [
    (Vec(-30.32, 4.84, -3.5), Vec(-3.37, 18.9, -0.91)),     # t 134.5, NinjaInJeans to the far side
    (Vec(-20.79, -2.36, -3.7), Vec(-16.18, -2.82, -3.7)),   # t 135.4, DonutViolence inside the building with him
]


def head(T, a, b, mode):
    return T.target_parts(a, b, 0.62, 0.40, 0.62, mode=mode)[1]


@unittest.skipUnless(HEIGHTMAP.exists(), "SKIP: no Breakpoint heightmap (map pack not installed)")
class BreakpointGlassTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from brain import maps
        cls.T = maps.terrain(maps.load_map(VARIANT))

    def test_no_round_through_the_glass(self):
        for a, b in THROUGH:
            self.assertFalse(self.T.shot_los(a, b), f"{a} -> {b}")
            self.assertFalse(head(self.T, a, b, "shot"), f"{a} -> {b}")

    def test_it_slid_under_before(self):
        saved = self.T._glass_decks
        self.T._glass_decks = lambda fl, j, i: np.zeros(fl.shape, bool)
        try:
            self.assertTrue(all(self.T.shot_los(a, b) for a, b in THROUGH))
        finally:
            self.T._glass_decks = saved

    def test_still_seen_through_it(self):
        saved = self.T._glass_decks
        self.T._glass_decks = lambda fl, j, i: np.zeros(fl.shape, bool)
        try:
            before = [self.T.sees(a, b) for a, b in THROUGH]
        finally:
            self.T._glass_decks = saved
        self.assertEqual([self.T.sees(a, b) for a, b in THROUGH], before)
        self.assertTrue(any(before))

    def test_other_lines_as_before(self):
        for a, b in CLEAR:
            self.assertTrue(self.T.shot_los(a, b), f"{a} -> {b}")


if __name__ == "__main__":
    unittest.main(verbosity=2)
