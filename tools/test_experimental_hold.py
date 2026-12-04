"""(custom, Dec 3) Experimental change 5 (brain/experimental.py dot_hold, recharge_hit): from the owner's fourth
Experimental vs Noble 1v1 on Asylum. With its shield full and its top choice a hunt on a man known near, it waits where
it stands for him (DOT_HOLD_S at most) instead of walking at his dot; and hurt, out of his sight, its cover hold starts
without the first second's wait after a hit ("none of them hid in cover until full health")."""
import random
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools"))

from brain import experimental as X  # noqa: E402
from brain.bot import DEMON_RECHARGE_HIT, DEMON_RECHARGE_SCORE, PEEK_WAIT_SCORE  # noqa: E402
from brain.core import Vec  # noqa: E402
from brain.profiles import make_profile  # noqa: E402
import test_demon_recharge as tdr  # noqa: E402

H = tdr.RechargeTests()


def decide(b, me, snap, t):
    return H.decide(b, me, snap, t)


class DotHoldTests(unittest.TestCase):
    def test_waits_for_him_instead_of_walking_at_his_dot(self):
        b, me, foe, snap = H.setup(tier="experimental", shield=1.0)      # his dot 13 u off, behind the wall
        chose = decide(b, me, snap, 50.0)
        self.assertEqual(chose, ("retreat", me.pos), b.last_scores)
        self.assertEqual(b.last_scores[chose], PEEK_WAIT_SCORE)
        self.assertFalse([k for k in b.last_scores if k[0] == "hunt"], b.last_scores)
        self.assertTrue(any("holding for him" in n for n in b.notes))

    def test_noble_still_hunts_the_dot(self):
        b, me, foe, snap = H.setup(tier="noble", shield=1.0)
        self.assertEqual(decide(b, me, snap, 50.0)[0], "hunt")

    def test_after_the_wait_it_hunts(self):
        b, me, foe, snap = H.setup(tier="experimental", shield=1.0)
        decide(b, me, snap, 50.0)
        self.assertEqual(decide(b, me, snap, 50.0 + X.DOT_HOLD_S - 0.5)[0], "retreat")
        self.assertEqual(decide(b, me, snap, 50.0 + X.DOT_HOLD_S + 0.1)[0], "hunt")

    def test_a_hurt_man_is_hunted_at_once(self):
        b, me, foe, snap = H.setup(tier="experimental", shield=1.0)
        foe.shield = 0.25
        self.assertEqual(decide(b, me, snap, 50.0)[0], "hunt")

    def test_a_man_right_on_it_is_turned_on(self):
        b, me, foe, snap = H.setup(tier="experimental", shield=1.0, dot=Vec(-0.5, 0, 0))   # 4.5 u: stand_ground's
        self.assertEqual(decide(b, me, snap, 50.0)[0], "hunt")


class TeamTests(unittest.TestCase):
    """9. No dot hold while a teammate within TEAM_FIGHT_R fights (his two 4v4s after change 8)."""

    def mate(self, snap, at, fighting=True, t=50.0):
        from brain.core import PlayerState
        m = PlayerState(9, 0, "mate", at, weapon="dmr", weapons=["dmr"])
        snap.players.append(m)
        return {9: (t, 1 if fighting else None)}

    def test_a_mate_fighting_near_no_hold(self):
        b, me, foe, snap = H.setup(tier="experimental", shield=1.0)
        fights = self.mate(snap, Vec(10.0, 5.0, 0.0))
        scores = {("hunt", foe.pos): 3.24}
        X.dot_hold(b, 50.0, me, snap, scores, [], 0.95, 3.45, 6.0, fights)
        self.assertEqual(scores, {("hunt", foe.pos): 3.24})

    def test_a_mate_far_idle_or_stale_holds(self):
        for at, fighting, t in ((Vec(40.0, 0.0, 0.0), True, 50.0), (Vec(10.0, 5.0, 0.0), False, 50.0),
                                (Vec(10.0, 5.0, 0.0), True, 48.0)):
            with self.subTest(at=at, fighting=fighting, t=t):
                b, me, foe, snap = H.setup(tier="experimental", shield=1.0)
                fights = self.mate(snap, at, fighting, t)
                scores = {("hunt", foe.pos): 3.24}
                X.dot_hold(b, 50.0, me, snap, scores, [], 0.95, 3.45, 6.0, fights)
                self.assertIn(("retreat", me.pos), scores)

    def test_bot_passes_its_teams_fights(self):
        src = (ROOT / "brain" / "bot.py").read_text(encoding="utf-8")
        self.assertIn('TEAM_TARGETS.get(((s.map or {}).get("name"), me.team)))', src)


class RechargeTests5(unittest.TestCase):
    def test_cover_hold_right_after_a_hit(self):
        for tier, want in (("experimental", "retreat"), ("noble", "hunt")):
            with self.subTest(tier=tier):
                b, me, foe, snap = H.setup(tier=tier, shield=0.5)
                b.per.hurt_at = 50.2                                       # hit 0.4 s before the second think
                decide(b, me, snap, 50.0)
                chose = decide(b, me, snap, 50.6)
                self.assertEqual(chose[0], want, b.last_scores)
                if want == "retreat":
                    self.assertEqual(b.last_scores[chose], DEMON_RECHARGE_SCORE)

    def test_recharge_hit_only_experimental(self):
        self.assertEqual(X.recharge_hit(H.setup(tier="experimental")[0], DEMON_RECHARGE_HIT), 0.0)
        for tier in ("noble", "demon", "mythic"):
            self.assertEqual(X.recharge_hit(H.setup(tier=tier)[0], DEMON_RECHARGE_HIT), DEMON_RECHARGE_HIT)


class HookTests(unittest.TestCase):
    def test_bot_calls_them(self):
        src = (ROOT / "brain" / "bot.py").read_text(encoding="utf-8")
        self.assertIn("if now - hurt < experimental.recharge_hit(s, DEMON_RECHARGE_HIT):", src)
        self.assertIn("experimental.dot_hold(s, now, me, snap, scores, seen, DEMON_FULL, PEEK_WAIT_SCORE, DEMON_STAND_R,",
                      src)
        self.assertLess(src.index("s.take_space(now, me, snap, scores, seen)"), src.index("experimental.dot_hold("))


if __name__ == "__main__":
    unittest.main()
