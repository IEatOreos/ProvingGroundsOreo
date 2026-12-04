"""(custom, Dec 3) Experimental change 2 (brain/experimental.py enemy_acc): an enemy bot of its own calibre read at that
bot's own pace in its fight odds, from the owner's Experimental vs Noble 1v1 on Asylum, where a Noble read at 0.52 of
the pace made every fight one or two DMR shots down look won and the odds break-off never came."""
import random
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools"))

from brain import experimental as X, odds  # noqa: E402
from brain import bot as botmod  # noqa: E402
from brain.bot import Bot, ODDS_BREAK_SCORE  # noqa: E402
from brain.core import PlayerState, Snapshot, Vec  # noqa: E402
from brain.profiles import make_profile  # noqa: E402
from test_demon_odds import OpenWall, see  # noqa: E402

MAP = "reach_test"


def prof(tier):
    return make_profile(tier, "rusher", random.Random(1))


class B:
    def __init__(s, tier):
        s.p = prof(tier)


class PaceTests(unittest.TestCase):
    def test_its_calibre_at_its_own_pace(self):
        exp = B("experimental")
        for tier, want in (("noble", 1.0), ("demon", 1.0), ("experimental", 1.0), ("mythic", 0.9)):
            with self.subTest(tier=tier):
                self.assertEqual(X.enemy_acc(exp, prof(tier), 0.52, "reach"), want)

    def test_everyone_else_as_before(self):
        exp = B("experimental")
        self.assertEqual(X.enemy_acc(exp, prof("top"), 0.44, "reach"), 0.44)       # Legendary: REACH_ACC's
        self.assertEqual(X.enemy_acc(exp, prof("novice"), 0.17, "reach"), 0.17)
        self.assertEqual(X.enemy_acc(exp, None, 0.8, "reach"), 0.8)                # a person
        self.assertEqual(X.enemy_acc(exp, prof("noble"), 0.15, "h4"), 0.15)        # not Reach
        for tier in ("noble", "demon"):                                            # not Experimental
            self.assertEqual(X.enemy_acc(B(tier), prof("noble"), 0.52, "reach"), 0.52)


def bot(tier):
    botmod.TEAM_EYES.clear()
    botmod.TEAM_SIGHTINGS.clear()
    b = Bot(0, 0, prof(tier), {"name": MAP}, random.Random(5))
    b.notes = []
    b._terrain = OpenWall(0.3)                       # a wall's edge 0.3 u behind it: cover in reach
    me = PlayerState(0, 0, "me", Vec(0.0, 0.0, 0.0), weapon="dmr", weapons=["dmr"], ammo=[45], mag=[15], is_bot=True)
    me.shield, me.health = 0.25, 1.0                  # three DMR rounds down
    return b, me


class RuleTests(unittest.TestCase):
    def tearDown(self):
        botmod.BOT_PROFILES.clear()

    def run_rule(self, tier, x=-13.0):
        b, me = bot(tier)
        him = PlayerState(1, 1, "noble", Vec(x, 0.0, 0.0), weapon="dmr", weapons=["dmr"], ammo=[45], mag=[15],
                          yaw=0.0, is_bot=True)
        him.shield, him.health = 0.75, 1.0
        botmod.BOT_PROFILES[(MAP, 1)] = prof("noble")
        snap = Snapshot(50.0, [me, him], mode="slayer")
        see(b, him)
        scores = {("fight", 1): 2.9}
        b.demon_odds_rules(50.0, me, snap, scores, [1])
        return b, scores

    def test_experimental_breaks_off_from_a_noble_it_is_losing_to(self):
        b, scores = self.run_rule("experimental")
        self.assertLess(b.last_odds, botmod.ODDS_BREAK)
        self.assertEqual([v for k, v in scores.items() if k[0] == "retreat"], [ODDS_BREAK_SCORE])
        self.assertTrue(any("break off" in n for n in b.notes))

    def test_noble_in_its_place_reads_it_won_and_fights_on(self):
        b, scores = self.run_rule("noble")
        self.assertGreaterEqual(b.last_odds, botmod.ODDS_BREAK)
        self.assertFalse([k for k in scores if k[0] == "retreat"])

    def test_change_3_undone_it_fights_it_out_within_8_u(self):
        # (Dec 3: change 3, breaking off down to 4 u, died 4 of 5 break-offs in the owner's third game: undone)
        b, scores = self.run_rule("experimental", x=-6.0)
        self.assertFalse([k for k in scores if k[0] == "retreat"])
        self.assertTrue(any("fight it out" in n for n in b.notes))
        self.assertFalse(hasattr(X, "break_close_r"))

    def test_no_chase_of_a_full_equal_out_of_sight(self):
        b, me = bot("experimental")
        me.shield = 1.0
        him = PlayerState(1, 1, "noble", Vec(-12.0, 0.0, 0.0), weapon="dmr", weapons=["dmr"], is_bot=True)
        botmod.BOT_PROFILES[(MAP, 1)] = prof("noble")
        b.per.beliefs[1] = botmod.Belief(him.pos, Vec(), 49.5, False, "eyes")
        snap = Snapshot(50.0, [me, him], mode="slayer")
        self.assertFalse(b.chase_ok(50.0, me, snap, 1))
        him.shield = 0.0                                                     # hurt: it goes after him
        self.assertTrue(b.chase_ok(50.0, me, snap, 1))


class HookTests(unittest.TestCase):
    def test_bot_reads_it(self):
        src = (ROOT / "brain" / "bot.py").read_text(encoding="utf-8")
        self.assertIn("return experimental.enemy_acc(s, prof, odds_model.acc_of(e, prof, s.game), s.game)", src)
        self.assertIn("            elif close <= BREAK_CLOSE_R:", src)
        self.assertIn("or not st[\"spots\"] or experimental.spots_off(s)", src)


class SpotTests(unittest.TestCase):
    """4. No spot walks for Experimental (Bot.noble_spot)."""

    def test_only_experimental(self):
        self.assertTrue(X.spots_off(B("experimental")))
        for tier in ("noble", "demon", "mythic", "top"):
            self.assertFalse(X.spots_off(B(tier)))

    def test_no_spot_taken_with_a_hunt_on_top(self):
        b, me = bot("experimental")
        me.shield = 1.0
        b.noble_hold = {"spot": Vec(1.0, 1.0, 0.0)}
        b.lore = lambda: (_ for _ in ()).throw(AssertionError("the map memory is not read"))
        scores = {("hunt", Vec(-10.0, 0.0, 0.0)): 3.2}
        b.noble_spot(50.0, me, Snapshot(50.0, [me], mode="slayer"), scores, [])
        self.assertEqual(scores, {("hunt", Vec(-10.0, 0.0, 0.0)): 3.2})
        self.assertIsNone(b.noble_hold)


if __name__ == "__main__":
    unittest.main()
