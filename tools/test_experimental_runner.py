"""(custom, Dec 4) Experimental as a runner (brain/experimental_runner.py): the owner hunts it, it never shoots, it
learns to live as long as possible. Off unless user/experimental_runner.on exists (RUNNER)."""
import random
import sys
import tempfile
import unittest
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools"))

from brain import experimental_runner as R  # noqa: E402
from brain.bot import Belief  # noqa: E402
from brain.core import Action, PlayerState, Vec  # noqa: E402
import test_demon_recharge as tdr  # noqa: E402

H = tdr.RechargeTests()
HIDDEN, OPEN, NEAR_HIM = (1.0, 0.0, 0.0), (6.0, 3.0, 0.0), (9.0, 0.0, 0.0)


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.was = (R.RUNNER, R.SAVE, R.STORE_DIR, R._STORE)
        R.RUNNER, R.SAVE, R.STORE_DIR, R._STORE = True, False, self.tmp.name, None

    def tearDown(self):
        R.RUNNER, R.SAVE, R.STORE_DIR, R._STORE = self.was
        self.tmp.cleanup()

    def on_him(self, tier="experimental", shield=1.0):
        """The bot at x = 4, a man at x = 10 on its side of the wall (x = 2.5) in its view; cover spots: one behind the
        wall (hidden from him), one he sees, one by him."""
        b, me, foe, snap = H.setup(tier=tier, shield=shield, dot=Vec(10, 0, 0))
        b.per.beliefs[1] = Belief(Vec(10, 0, 0), Vec(), 50.0, True, "eyes")
        b.per.recognized.add(1)
        b.per.visible_enemies = lambda: [1]
        b.per.hurt_at = 40.0
        b._terrain.cover_spots = np.array([list(HIDDEN) + [1.0, 0.0], list(OPEN) + [1.0, 0.0],
                                           list(NEAR_HIM) + [1.0, 0.0]])
        b.rng = random.Random(1)
        return b, me, foe, snap


def decide(b, me, snap, t):
    snap.t = t
    b.per.beliefs[1].t = t
    b.notes = []
    return b.decide(t, me, snap)


class GoalTests(Base):
    def test_in_his_view_it_runs_behind_cover(self):
        b, me, foe, snap = self.on_him()
        chose = decide(b, me, snap, 50.0)
        self.assertEqual(chose, ("retreat", Vec(*HIDDEN)), b.last_scores)
        self.assertEqual(b.last_scores, {chose: R.RUN_SCORE})

    def test_off_it_fights(self):
        R.RUNNER = False
        b, me, foe, snap = self.on_him()
        self.assertEqual(decide(b, me, snap, 50.0)[0], "fight")

    def test_noble_fights_with_it_on(self):
        b, me, foe, snap = self.on_him(tier="noble")
        self.assertEqual(decide(b, me, snap, 50.0)[0], "fight")

    def test_no_spot_he_sees_or_by_him(self):
        b, me, foe, snap = self.on_him()
        b._terrain.cover_spots = np.array([list(OPEN) + [1.0, 0.0], list(NEAR_HIM) + [1.0, 0.0]])
        chose = decide(b, me, snap, 50.0)
        self.assertEqual(chose[0], "retreat")
        self.assertNotIn(chose[1], (Vec(*OPEN), Vec(*NEAR_HIM)))   # (break_point or away instead)


class ActTests(Base):
    def test_never_a_shot_grenade_or_melee(self):
        b, me, foe, snap = self.on_him()
        b.goal = ("retreat", Vec(1.0, 0.0, 0.0))
        act = Action(fire=True, grenade=True, melee=True, zoom=1)
        R.runner_act(b, me, act)
        self.assertFalse(act.fire or act.grenade or act.melee)
        self.assertEqual(act.zoom, 0)

    def test_crouched_on_its_spot(self):
        b, me, foe, snap = self.on_him()
        b.goal = ("retreat", me.pos)
        act = Action(forward=1.0)
        R.runner_act(b, me, act)
        self.assertTrue(act.crouch)

    def test_abilities(self):
        b, me, foe, snap = self.on_him()
        b.goal = ("retreat", Vec(1.0, 0.0, 0.0))
        self.assertEqual(R.runner_ability(b, "sprint", me, {})[0], "sprint")
        b.goal = ("retreat", me.pos)
        self.assertIs(R.runner_ability(b, "sprint", me, {}), False)       # (on its spot: still)
        self.assertEqual(R.runner_ability(b, "active_camo", me, {"push_at": Vec(10, 0, 0), "seen": []})[0],
                         "active_camo")
        self.assertEqual(R.runner_ability(b, "hologram", me, {"seen": [foe]})[2], foe.pos)
        self.assertIsNone(R.runner_ability(b, "armor_lock", me, {}))      # (the usual rules)
        R.RUNNER = False
        self.assertIsNone(R.runner_ability(b, "sprint", me, {}))


class LearnTests(Base):
    def test_seconds_death_and_a_life(self):
        b, me, foe, snap = self.on_him()
        for i in range(11):
            R.runner_tick(b, me, 100.0 + 0.5 * i)
        dead = PlayerState(0, 0, "me", me.pos)
        dead.alive = False
        R.runner_tick(b, dead, 106.0)
        lay = R._layout(b)
        s, d = lay["cells"][R.cell_key(me.pos)]
        self.assertAlmostEqual(s, 5.0, places=1)
        self.assertEqual(d, 1)
        self.assertEqual(lay["lives"], [6.0])
        self.assertGreater(R.danger(lay, me.pos), R.danger(lay, Vec(40, 40, 0)))

    def test_an_escape_and_a_failed_one(self):
        b, me, foe, snap = self.on_him()
        R.runner_tick(b, me, 50.0)
        decide(b, me, snap, 50.0)                               # spotted: an escape to the hidden spot starts
        key = R.cell_key(Vec(*HIDDEN))
        R.runner_tick(b, me, 50.5)
        R.runner_tick(b, me, 50.0 + R.RUN_ESCAPED_S + 0.1)
        self.assertEqual(R._layout(b)["escapes"][key], [1, 1])
        self.assertGreater(R.escape_rate(R._layout(b), Vec(*HIDDEN)), 0.5)

    def test_saved_only_when_on(self):
        b, me, foe, snap = self.on_him()
        R.runner_tick(b, me, 1.0)
        R.runner_tick(b, me, 40.0)
        self.assertFalse((Path(R.STORE_DIR) / R.RUNNER_FILE).exists())
        R.SAVE = True
        R.runner_tick(b, me, 80.0)
        self.assertTrue((Path(R.STORE_DIR) / R.RUNNER_FILE).exists())


class HookTests(unittest.TestCase):
    def test_hooks(self):
        bot = (ROOT / "brain" / "bot.py").read_text(encoding="utf-8")
        eq = (ROOT / "brain" / "equipment.py").read_text(encoding="utf-8")
        self.assertIn("experimental_runner.runner_tick(s, me0, now)", bot)
        self.assertIn("experimental_runner.runner_act(s, me, act)", bot)
        self.assertLess(bot.index("experimental.one_shot_out("), bot.index("experimental_runner.runner_scores("))
        self.assertIn("run = experimental_runner.runner_ability(bot, k, me, x)", eq)


if __name__ == "__main__":
    unittest.main()
