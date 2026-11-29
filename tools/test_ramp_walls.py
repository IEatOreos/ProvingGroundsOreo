"""(custom, Nov 28) The wall-ahead step-around (Bot.redirect, blocked_way) reads a ramp the bot walks up as floor, not a
wall: Terrain.clearance(follow=True) climbs the floor (FOLLOW_RISE a sample) under both its rays. The owner's Highlands
report 20261128-194320, "Bots get stuck on the ramp beside me": the ramps rise about 0.55 u a unit (the spawn ramp's toe
0.3 u in its first 0.25 u), the chest ray (0.4 u over the feet, held at the foot's height) and the waist ray (climbing
0.2 u a sample at most) both hit the ramp itself 0.25 u ahead, and bots were stepped round onto the ramps' sides: three
runners 20 s at the spawn ramp beside him, bot 14 at the foot of the enemy base's ramp up to the flag (563 s).

Run: python -m unittest discover -s tools -p test_ramp_walls.py
"""
import math
import os
import random
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from brain.core import Action, PlayerState, Vec                    # noqa: E402

HIGHLANDS = "reach_trainingpreserve/variants/v71260b1a"
FLAG = Vec(37.2, 14.1, 6.45)                    # the enemy flag, up top (its goal)
# (where it stood, the nav's next point there), from the trace
ENEMY_RAMP = (Vec(35.4, 15.85, 4.55), Vec(35.25, 16.62, 4.9))
SPAWN_RAMP = (Vec(-30.39, -24.92, 1.79), Vec(-31.7, -25.9, 2.6))
SIDE = (Vec(-30.0, -24.6, 1.75), Vec(-32.7, -25.9, 3.4))   # from beside the spawn ramp, across its side: a real edge


@unittest.skipUnless(os.path.exists(ROOT / "maps" / "reach_trainingpreserve" / "heightmap.npz"), "no Highlands level data")
class RampWalls(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from brain.maps import get_map, terrain
        cls.m = get_map(HIGHLANDS)
        cls.T = terrain(cls.m)

    @staticmethod
    def way(case):
        p, q = case
        return math.atan2(q.y - p.y, q.x - p.x)

    def test_the_ramps_read_as_walls_held_at_the_foot(self):
        from brain.bot import Bot
        for case in (ENEMY_RAMP, SPAWN_RAMP):       # (the case: without it, no test)
            self.assertLess(self.T.clearance(case[0], self.way(case), 1.5), Bot.REDIRECT_D)

    def test_following_the_floor_the_ramps_are_clear(self):
        for case in (ENEMY_RAMP, SPAWN_RAMP):
            self.assertGreaterEqual(self.T.clearance(case[0], self.way(case), 1.5, follow=True), 1.2)

    def test_a_ramps_side_is_still_a_wall(self):
        self.assertLess(self.T.clearance(SIDE[0], self.way(SIDE), 1.5, follow=True), 1.5)

    def walk(self, case):
        from brain.bot import Bot
        from brain.profiles import make_profile
        p, q = case
        b = Bot(0, 0, make_profile("top", "rusher", random.Random(3)), self.m, random.Random(5))
        b._terrain, b.feet_off, b.goal, b.route, b.notes = self.T, 0.0, ("objective", FLAG), None, []
        me = PlayerState(0, 0, "bot", p)
        look = self.way(case) + 1.2                 # its eyes elsewhere (watching a man), as there
        act = Action(yaw=look, pitch=0.0)
        act.forward, act.strafe = math.cos(self.way(case) - look), math.sin(self.way(case) - look)
        b.wp, b.nav_cmd, b.att = q, (act.forward, act.strafe), ("watch", "#11 eyes", 37.4, 23.1)
        before = (act.forward, act.strafe)
        b.redirect(10.0, me, act)
        return b, before, (act.forward, act.strafe)

    def test_up_the_ramp_it_walks_on(self):
        for case in (ENEMY_RAMP, SPAWN_RAMP):
            b, before, after = self.walk(case)
            self.assertEqual(after, before)
            self.assertNotIn("wall ahead: stepping around", b.notes)

    def test_up_the_ramp_no_wall_in_the_way(self):
        from brain.bot import Bot
        for case in (ENEMY_RAMP, SPAWN_RAMP):
            b = Bot(0, 0, __import__("brain.profiles", fromlist=["make_profile"]).make_profile(
                "top", "rusher", random.Random(3)), self.m, random.Random(5))
            b._terrain, b.feet_off = self.T, 0.0
            self.assertIsNone(b.blocked_way(self.T, PlayerState(0, 0, "bot", case[0]), type("S", (), {"vehicles": []})(),
                                            self.way(case)))
        self.assertTrue(Bot.REDIRECT_D > 0)


if __name__ == "__main__":
    unittest.main()
