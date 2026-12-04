"""(custom, Dec 3) Experimental change 6 (brain/experimental.py one_shot_out): one shot with a man on it, it walks out
of his sight instead of fighting on. From the owner's Experimental vs Noble 1v1 on Asylum (Noble 14-6): its shield gone
with Noble on it, it fought on 10 of 11 times and died 9, no kill ("theyre still just pushing when weak")."""
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools"))

from brain import experimental as X  # noqa: E402
from brain.bot import Belief  # noqa: E402
from brain.core import Vec  # noqa: E402
import test_demon_recharge as tdr  # noqa: E402

H = tdr.RechargeTests()


def on_him(tier, shield=0.0, at=Vec(10, 0, 0)):
    """The bot at x = 4, its shield `shield`, a man at `at` on its side of the wall (x = 2.5) in its view, aiming at
    it; behind the wall (x < 2.5) he cannot see."""
    b, me, foe, snap = H.setup(tier=tier, shield=shield, dot=at)
    b.per.beliefs[1] = Belief(at, Vec(), 50.0, True, "eyes")
    b.per.recognized.add(1)
    b.per.visible_enemies = lambda: [1]
    b.per.hurt_at = 49.8
    b.per.attacker_id, b.per.attacker_t = 1, 49.8
    foe.shield = 1.0
    return b, me, foe, snap


def decide(b, me, snap, t):
    snap.t = t
    b.per.beliefs[1].t = t
    b.notes = []
    return b.decide(t, me, snap)


class OneShotTests(unittest.TestCase):
    def test_one_shot_it_walks_out_of_his_sight(self):
        b, me, foe, snap = on_him("experimental")
        chose = decide(b, me, snap, 50.0)
        self.assertEqual(chose[0], "retreat", b.last_scores)
        self.assertLess(chose[1].x, 2.5)                       # behind the wall from him
        self.assertFalse([k for k in b.last_scores if k[0] in ("fight", "hunt")], b.last_scores)
        self.assertTrue(any("one shot" in n for n in b.notes))

    def test_the_painted_cover_first(self):
        import numpy as np
        b, me, foe, snap = on_him("experimental")
        b._terrain.cover_spots = np.array([[2.0, 0.5, 0.0, 1.0, 0.0]])   # behind the wall, facing him
        chose = decide(b, me, snap, 50.0)
        self.assertEqual(chose, ("retreat", Vec(2.0, 0.5, 0.0)), b.last_scores)

    def test_noble_fights_on(self):
        b, me, foe, snap = on_him("noble")
        self.assertEqual(decide(b, me, snap, 50.0)[0], "fight")

    def test_at_arms_length_it_swings(self):
        b, me, foe, snap = on_him("experimental", at=Vec(5.2, 0, 0))
        self.assertEqual(decide(b, me, snap, 50.0)[0], "fight")

    def test_with_shield_it_fights(self):
        b, me, foe, snap = on_him("experimental", shield=0.8)
        self.assertEqual(decide(b, me, snap, 50.0)[0], "fight")

    def test_kept_until_its_shield_is_back(self):
        b, me, foe, snap = on_him("experimental")
        decide(b, me, snap, 50.0)
        me.shield = 0.3                                        # refilling, still in his sight
        self.assertEqual(decide(b, me, snap, 50.5)[0], "retreat")
        me.shield = X.OUT_SHIELD
        self.assertIsNone(X.one_shot_out(b, 51.0, me, snap, {("fight", 1): 3.0}, [1], 0.05, 1.25, 3.6) or None)
        self.assertIsNone(b._exp_out)


class HookTests(unittest.TestCase):
    def test_bot_calls_it(self):
        src = (ROOT / "brain" / "bot.py").read_text(encoding="utf-8")
        i = src.index("experimental.dot_hold(")
        self.assertIn("experimental.one_shot_out(s, now, me, snap, scores, seen, odds_model.ONE_SHOT, s.melee_r(), "
                      "ODDS_BREAK_SCORE)", src[i:i + 400])


if __name__ == "__main__":
    unittest.main()
