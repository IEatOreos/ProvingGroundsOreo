"""(custom, Nov 29, the owner: "The maps that are more congested theyre pretty bad on") A kept-bomb Reach Banshee pilot's
way out of a run is the owner's own on every map (Bot.air_pass: AIR_BOMBER_EXTEND 13 u flat / AIR_BOMBER_OUT_S 3.5 s,
Boneyard's vehicles.CLEARANCE_MAP), not PASS_EXTEND 22 u / PASS_OUT_S 6 s. Live Forge World 20261129-004457: 11.4 of
the 12.9 s its pilots spent opening past the bomb's 18 u were on the way out."""
import math
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from brain.bot import AIR_BOMBER_EXTEND, AIR_BOMBER_OUT_S, PASS_EXTEND, PASS_OUT_S, Belief  # noqa: E402
from brain.core import Vec, angles_to  # noqa: E402
from test_banshee_owner_bombs import pilot  # noqa: E402
from test_demon_vehicles import Act  # noqa: E402


def way_out(out_for, kept=True, game="reach_test", now=50.0):
    """One air_pass tick on the way out of a run on man 1 (at the origin, 14 u flat off), out out_for s; the run's
    phase after it."""
    b, me = pilot(game, Vec(14.0, 0, 7.0))
    b.can_cycle = kept
    b.air_run = ["out", 1, now - out_for, 0.0]
    b.rod, b.rod_next = None, now - 1.0
    act = Act(*angles_to(me.pos + Vec(0, 0, 0.6), Vec(0, 0, 0)))
    b.air_pass(now, me, 1, Belief(Vec(0, 0, 0), Vec(), now, True, "eyes"), Vec(0, 0, 0), act)
    return b.air_run[0]


class WayOutTests(unittest.TestCase):
    def test_the_owners_way_out(self):
        self.assertEqual((AIR_BOMBER_EXTEND, AIR_BOMBER_OUT_S), (13.0, 3.5))
        self.assertLess(AIR_BOMBER_EXTEND, PASS_EXTEND)
        self.assertLess(AIR_BOMBER_OUT_S, PASS_OUT_S)

    def test_a_kept_bomb_turns_back_in_after_3_5_s(self):
        self.assertEqual(way_out(3.0), "out")
        self.assertEqual(way_out(3.7), "in")

    def test_a_cycled_bomb_and_halo4_keep_the_long_way_out(self):
        self.assertEqual(way_out(3.7, kept=False), "out")
        self.assertEqual(way_out(3.7, game="h4_test"), "out")
        self.assertEqual(way_out(PASS_OUT_S + 0.2, kept=False), "in")


if __name__ == "__main__":
    unittest.main()
