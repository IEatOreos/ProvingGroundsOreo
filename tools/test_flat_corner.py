"""(custom, Dec 2) No path through the corner of a wall drawn as a staircase on level ground (brain/terrain.py
Terrain.flat_corner_rule, _build_nav). The owner's Mt. Lam Lam CTF report 20261202-201916: "The bots get stuck on this
wall on mt lam lam on red base where flag is". Red's flag stands in an ff_bunker_full turned off the grid; its west
wall, one 0.25 u cell thick, read as a gap where two wall cells meet at a corner: 8 bots pushed it 27 times, 166 s.

Needs the Forge World map pack and the Mt. Lam Lam variant: skips without them. Run:
python -m unittest discover -s tools -p test_flat_corner.py
"""
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from brain.core import Vec                                  # noqa: E402

VARIANT = "reach_forge_halo/variants/vc75cf403"             # Mt. Lam Lam
HAVE = (ROOT / "maps" / "reach_forge_halo" / "heightmap.npz").exists() and (ROOT / "maps" / VARIANT).is_dir()

INSIDE = Vec(-26.5, -8.5, 25.3)       # where the bots pushed, inside the bunker
OUTSIDE = Vec(-27.09, -8.15, 25.3)    # the waypoint they pushed for, 0.6 u off through the wall
STAND = Vec(-25.15, -8.32, 25.5)      # red's flag stand
HIS_SPOT = Vec(-28.0, -8.54, 25.55)   # where the owner stood outside it (F9)


@unittest.skipUnless(HAVE, "SKIP: no Forge World heightmap or Mt. Lam Lam variant")
class FlatCorner(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from brain import maps
        cls.T = maps.terrain(maps.load_map(VARIANT))

    def cost(self, frm, to):
        return float(self.T._field(to, False, False, True)[self.T._node(frm)])

    def test_no_way_through_the_bunker_wall(self):
        self.assertGreater(self.cost(INSIDE, OUTSIDE), 3.0)          # (round by its opening: 4.4; through it was 0.8)

    def test_still_out_of_the_bunker_by_its_opening(self):
        self.assertLess(self.cost(STAND, HIS_SPOT), 10.0)             # (6.1 u: out by the opening, not a lid's 400)


if __name__ == "__main__":
    unittest.main()
