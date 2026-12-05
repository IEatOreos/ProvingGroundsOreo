"""(custom, Nov 28) A lift chosen (Bot.lift_detour, s.via_lift) is kept through a short fight: while the bot fights, falls
back or hunts a man (LIFT_KEEP_GOALS) for up to LIFT_KEEP_S, its clock stopped, and taken again after it with no new
roll. The owner's Highlands report 20261128-194320, "they barely go up. Even though there is a gravity lift": in 11 of 13
attackers' lift trips traced a fight, retreat, hunt or boarding came within about 5 s and the choice was dropped.

Run: python -m unittest discover -s tools -p test_lift_keep.py
"""
import os
import random
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from brain.core import PlayerState, Vec                             # noqa: E402

HIGHLANDS = "reach_trainingpreserve/variants/v71260b1a"
TAKE = Vec(37.9, 16.7, 2.6)          # the enemy base's lift, its take-off (a person's ride)
LAND = Vec(34.8, 16.2, 6.4)
FLAG = Vec(37.2, 14.1, 6.45)         # its goal, up top
HERE = Vec(41.0, 15.2, 2.9)          # bot 2 at 31.9 s, under the base
FOE = Vec(42.0, 15.7, 2.8)


# (Dec 5) the heightmap, not the folder: the release gate's git-archive copy has the folder without the map pack
@unittest.skipUnless((ROOT / "maps" / "reach_trainingpreserve" / "heightmap.npz").exists(), "no Highlands map data")
class LiftKept(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from brain.maps import get_map
        cls.m = get_map(HIGHLANDS)

    def bot(self, now=10.0):
        from brain.bot import Bot
        from brain.profiles import make_profile
        b = Bot(0, 0, make_profile("average", "rusher", random.Random(3)), self.m, random.Random(5))
        b.goal, b.now = ("objective", FLAG), now
        b.via_lift = (TAKE, TAKE, LAND, FLAG, now + 5.0, None)      # chosen now, 5 s to reach its take-off
        return b

    def at(self, b, t, pos=HERE, goal=None, point=FLAG):
        b.now = t
        if goal is not None:
            b.goal = goal
        return b.lift_detour(PlayerState(0, 0, "bot", pos), point)

    def test_on_its_way_it_walks_to_the_take_off(self):
        b = self.bot()
        self.assertEqual(self.at(b, 10.0), TAKE)

    def test_a_short_fight_keeps_it_and_stops_its_clock(self):
        b = self.bot()
        self.at(b, 10.0)
        for t in (10.5, 12.0, 14.0, 16.0):                          # 6 s on a man, past the 5 s it had
            self.assertIsNone(self.at(b, t, goal=("fight", 4), point=FOE))
            self.assertIsNotNone(b.via_lift)
        self.assertEqual(self.at(b, 16.5, goal=("objective", FLAG)), TAKE)   # back on it: the lift, no new roll
        self.assertGreater(b.via_lift[4], 16.5)

    def test_a_fight_that_never_walks_here_keeps_it_too(self):
        b = self.bot()
        self.at(b, 10.0)
        self.assertEqual(self.at(b, 16.0), TAKE)                    # 6 s with no call (the fight's own moves)
        self.assertGreater(b.via_lift[4], 16.0)

    def test_a_long_fight_drops_it(self):
        from brain.bot import LIFT_KEEP_S
        b = self.bot()
        self.at(b, 10.0)
        self.at(b, 10.5, goal=("fight", 4), point=FOE)
        self.at(b, 10.5 + LIFT_KEEP_S + 0.5, point=FOE)
        self.assertIsNone(b.via_lift)

    def test_a_respawn_at_home_drops_it(self):
        b = self.bot()
        self.at(b, 10.0)
        self.at(b, 15.0, pos=Vec(-34.3, -25.7, 1.8))                # 5 s later, back at its own base
        self.assertIsNone(b.via_lift)

    def test_another_goal_drops_it_as_before(self):
        b = self.bot()
        self.at(b, 10.0)
        self.at(b, 10.5, goal=("item", Vec(30.0, 0.0, 2.0)), point=Vec(30.0, 0.0, 2.0))
        self.assertIsNone(b.via_lift)


if __name__ == "__main__":
    unittest.main()
