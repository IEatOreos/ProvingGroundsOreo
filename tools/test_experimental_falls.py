"""(custom, Dec 3) Experimental's fall memory (brain/experimental.py): from the owner's Noble vs Demon 1v1 on Asylum, where
Noble walked into the kill volume under the south edge 4 times on the way to the director's Slayer post."""
import random
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from brain import experimental as X  # noqa: E402
from brain.core import Vec  # noqa: E402
from brain.profiles import make_profile  # noqa: E402
from brain.bot import Bot  # noqa: E402

ASYLUM = "reach_forge_halo/variants/v8e4a8930"
POST = Vec(59.58, 200.64, 59.27)          # the director's Slayer post all four falls walked to


class Me:
    def __init__(s, pos, alive=True, shield=1.0, health=1.0):
        s.pos, s.alive, s.shield, s.health, s.vehicle = pos, alive, shield, health, -1


class FakeBot:
    _goal_key = staticmethod(Bot._goal_key)

    def __init__(s, tier, layout=ASYLUM):
        s.p = make_profile(tier, "rusher", random.Random(1))
        s.map = {"name": layout}
        s.notes = []

    def note(s, msg):
        s.notes.append(msg)


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.was = (X.STORE_DIR, X.SAVE, X._FALLS)
        X.STORE_DIR, X.SAVE, X._FALLS = self.tmp.name, True, None

    def tearDown(self):
        X.STORE_DIR, X.SAVE, X._FALLS = self.was
        self.tmp.cleanup()


class SeedTests(Base):
    def test_hazards_experimental_only(self):
        haz = X.fall_hazards(FakeBot("experimental"), Me(Vec(70, 210, 59.4)), 1.0)
        self.assertEqual(len(haz), 4)
        self.assertTrue(all(h[3] == X.FALL_HAZARD_R for h in haz))
        self.assertEqual(X.fall_hazards(FakeBot("noble"), Me(Vec(70, 210, 59.4)), 1.0), ())
        self.assertEqual(X.fall_hazards(FakeBot("demon"), Me(Vec(70, 210, 59.4)), 1.0), ())
        self.assertEqual(X.fall_hazards(FakeBot("experimental", "reach_forge_halo/variants/vother"),
                                        Me(Vec(70, 210, 59.4)), 1.0), ())

    def test_post_banned_with_its_alt_cells(self):
        b = FakeBot("experimental")
        far = Vec(62.06, 210.6, 61.34)                    # the owner's spot up on the platform: kept
        scores = {("objective", POST): 2.0, ("item", Vec(64.0, 201.5, 59.9)): 1.0, ("objective", far): 1.0,
                  ("fight", 2): 3.0}
        X.ban_fall_goals(b, 10.0, scores)
        bans = b.goal_ban
        self.assertGreater(bans[Bot._goal_key(("objective", POST))], 10.0)
        self.assertGreater(bans[Bot._goal_key(("item", Vec(64.0, 201.5, 59.9)))], 10.0)
        self.assertNotIn(Bot._goal_key(("objective", far)), bans)
        self.assertGreater(bans.get(("objective", 61, 201), 0.0), 10.0)   # alt_post's search cells by the edge too
        self.assertEqual(bans.get(("objective", 63, 206), 0.0), 0.0)     # the floor north of it stays open
        nb = FakeBot("noble")
        X.ban_fall_goals(nb, 10.0, dict(scores))
        self.assertFalse(getattr(nb, "goal_ban", {}))


class LearnTests(Base):
    def life(self, b, zs, hurt_at=None, t0=100.0):
        """A walk east to west along y 202 at 0.25 s a step with these heights, then death."""
        t = t0
        for i, z in enumerate(zs):
            sh = 1.0 if hurt_at is None or i < hurt_at else 0.4
            X.watch(b, Me(Vec(66.0 - 0.3 * i, 205.0, z), shield=sh), t)
            t += 0.25
        X.watch(b, Me(Vec(60.0, 205.0, zs[-1]), alive=False), t)
        return X.falls("reach_forge_halo/variants/vtest")

    def test_learns_a_fall(self):
        b = FakeBot("experimental", "reach_forge_halo/variants/vtest")
        got = self.life(b, [60.0] * 8 + [59.4, 58.5, 57.6, 56.6])
        self.assertEqual(len(got), 1)
        edge, drop = got[0]
        self.assertGreaterEqual(edge.z, 60.0 - 0.8)          # its last read near the top it went off
        self.assertLess(drop.z, edge.z)
        self.assertTrue((Path(X.STORE_DIR) / X.FALLS_FILE).exists())
        self.assertTrue(any("fell" in n for n in b.notes))

    def test_shot_or_small_drop_is_not_a_fall(self):
        b = FakeBot("experimental", "reach_forge_halo/variants/vtest")
        self.assertEqual(self.life(b, [60.0] * 8 + [59.4, 58.5, 57.6, 56.6], hurt_at=9), [])   # shot on the way down
        self.assertEqual(self.life(b, [60.0] * 8 + [59.8, 59.5, 59.3, 59.2], t0=200.0), [])    # a step down, killed
        self.assertEqual(self.life(b, [60.0] * 12, t0=300.0), [])                              # killed on the floor

    def test_respawn_without_a_dead_tick(self):
        b = FakeBot("experimental", "reach_forge_halo/variants/vtest")
        t = 100.0
        for i, z in enumerate([60.0] * 8 + [59.4, 58.5, 57.6, 56.6]):
            X.watch(b, Me(Vec(66.0 - 0.3 * i, 205.0, z)), t)
            t += 0.25
        X.watch(b, Me(Vec(20.0, 160.0, 40.0)), t + 4.0)           # next seen alive at its spawn
        self.assertEqual(len(X.falls("reach_forge_halo/variants/vtest")), 1)

    def test_a_man_on_it_is_no_fall(self):
        # (Dec 3, his 4v4 at 424 s: a Noble's melee as it dropped off a platform was learned as a fall)
        from types import SimpleNamespace
        from brain.bot import Belief
        b = FakeBot("experimental", "reach_forge_halo/variants/vtest")
        b.per = SimpleNamespace(beliefs={7: Belief(Vec(63.5, 205.0, 58.0), Vec(), 0.0, True, "eyes")})
        t = 100.0
        for i, z in enumerate([60.0] * 8 + [59.4, 58.5, 57.6, 56.6]):
            b.per.beliefs[7].t = t                       # (known all the way down, 2.5 u off at the end)
            X.watch(b, Me(Vec(66.0 - 0.3 * i, 205.0, z)), t)
            t += 0.25
        X.watch(b, Me(Vec(60.0, 205.0, 56.6), alive=False), t)
        self.assertEqual(X.falls("reach_forge_halo/variants/vtest"), [])
        b2 = FakeBot("experimental", "reach_forge_halo/variants/vtest")          # (the same man 20 u off: a fall)
        b2.per = SimpleNamespace(beliefs={7: Belief(Vec(83.0, 205.0, 60.0), Vec(), 0.0, True, "eyes")})
        t = 200.0
        for i, z in enumerate([60.0] * 8 + [59.4, 58.5, 57.6, 56.6]):
            b2.per.beliefs[7].t = t
            X.watch(b2, Me(Vec(66.0 - 0.3 * i, 205.0, z)), t)
            t += 0.25
        X.watch(b2, Me(Vec(60.0, 205.0, 56.6), alive=False), t)
        self.assertEqual(len(X.falls("reach_forge_halo/variants/vtest")), 1)

    def test_no_save_when_off(self):
        X.SAVE = False
        b = FakeBot("experimental", "reach_forge_halo/variants/vtest")
        self.assertEqual(len(self.life(b, [60.0] * 8 + [59.4, 58.5, 57.6, 56.6])), 1)
        self.assertFalse((Path(X.STORE_DIR) / X.FALLS_FILE).exists())


class HookTests(unittest.TestCase):
    def test_bot_calls_them(self):
        src = (ROOT / "brain" / "bot.py").read_text(encoding="utf-8")
        self.assertIn("haz = haz + experimental.fall_hazards(s, me0, now)", src)
        i = src.index("experimental.ban_fall_goals(s, now, scores)")
        self.assertLess(i, src.index('bans = getattr(s, "goal_ban", {})', i))


if __name__ == "__main__":
    unittest.main()
