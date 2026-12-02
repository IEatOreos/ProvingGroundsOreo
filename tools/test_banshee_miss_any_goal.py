"""(custom, Dec 2) A bot's DMR press at a man flying a Banshee rolls its tier's miss (brain/banshee_miss.py) whatever its
goal: by its aim line (aimed_banshee) when neither its shot part nor a fight goal names him. Live Renegade
20261201-195932 and Forge World 20261129-004457 / 20261201-203310: about a quarter of the DMR presses at a Banshee pilot
came under another goal (Normal's all 34) and none could miss."""
import math
import random
import sys
import types
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from brain import banshee_miss as BM  # noqa: E402
from brain.core import Action, PlayerState, Snapshot, Vec, angles_to, eye  # noqa: E402
from brain.profiles import make_profile  # noqa: E402


def scene(tier, goal=("objective", None), pilot_team=1, seed=1):
    bot = types.SimpleNamespace(p=make_profile(tier, "rusher", random.Random(3)), rng=random.Random(seed), notes=[],
                                goal=goal, shot_part=None)
    me = PlayerState(0, 0, "b", Vec(), weapon="dmr", yaw=0.0)
    pilot = PlayerState(1, pilot_team, "e", Vec(20, 0, 5), vehicle=77)
    snap = Snapshot(10.0, [me, pilot], vehicles=[dict(handle=77, kind="banshee", pos=(20.0, 0.0, 5.0),
                                                      up=(0.0, 0.0, 1.0))])
    return bot, me, snap


def rate(bot, me, snap, off_deg=0.0, n=2000):
    missed = 0
    for k in range(n):
        y, p = angles_to(eye(me), Vec(20, 0, 5))
        missed += BM.apply(bot, 10.0 + k * 0.4, me, snap, Action(fire=True, yaw=y + math.radians(off_deg), pitch=p))
        BM.apply(bot, 10.2 + k * 0.4, me, snap, Action(fire=False))
    return missed / n


class AnyGoalTests(unittest.TestCase):
    def test_a_press_at_the_banshee_under_another_goal_rolls_its_miss(self):
        for goal in (("objective", None), ("item", None), ("hunt", 1), ("retreat", None), ("patrol", None)):
            self.assertAlmostEqual(rate(*scene("average", goal)), 0.35, delta=0.04, msg=str(goal))
        self.assertAlmostEqual(rate(*scene("novice")), 0.5, delta=0.04)
        self.assertEqual(rate(*scene("demon")), 0.0)                     # (Demon: only while it flips, as before)

    def test_a_press_aimed_elsewhere_or_at_our_own_banshee_does_not(self):
        self.assertEqual(rate(*scene("novice"), off_deg=10.0), 0.0)     # (3.5 u off its middle at 20 u)
        self.assertEqual(rate(*scene("novice", pilot_team=0)), 0.0)

    def test_the_aim_line_finds_the_banshee(self):
        bot, me, snap = scene("average")
        y, p = angles_to(eye(me), Vec(20, 0, 5))
        got = BM.aimed_banshee(me, snap, Action(yaw=y, pitch=p))
        self.assertIsNotNone(got)
        self.assertEqual(got[0].id, 1)
        self.assertIsNone(BM.aimed_banshee(me, snap, Action(yaw=y + math.pi, pitch=-p)))   # (behind the eye)


if __name__ == "__main__":
    unittest.main()
