"""(custom, Dec 3) Experimental change 8 (brain/experimental.py team_reading): its team play (Bot.team_play: instant trades,
third party, one-shot callouts) reads a Noble as before change 2; its own fights keep reading him at its own pace. From
the owner's 4v4 Experimental vs Noble on Asylum: Experimental's trades 9.8 a thousand thinks to Noble's 58.6."""
import random
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools"))

from brain import bot as botmod, experimental as X  # noqa: E402
from brain.core import PlayerState, Snapshot, Vec  # noqa: E402
from brain.profiles import make_profile  # noqa: E402
from test_demon_odds import demon, man, see  # noqa: E402

MAP = "reach_test"


def scene():
    """An Experimental with a DMR; its mate killed a moment ago by a full Noble 12 u off, in its sight."""
    botmod.TEAM_ATTACKERS.clear()
    botmod.BOT_PROFILES.clear()
    b, me = demon("experimental", game_map=MAP, wall=None)
    me.weapon, me.weapons, me.ammo, me.mag = "dmr", ["dmr"], [45], [15]
    mate = PlayerState(5, 0, "mate", Vec(-4.0, 2.0, 0.0), weapon="dmr", weapons=["dmr"])
    killer = man(1, -12.0, weapon="dmr")
    botmod.BOT_PROFILES[(MAP, 1)] = make_profile("noble", "rusher", random.Random(1))
    see(b, killer)
    b.team_play(49.9, me, Snapshot(49.9, [me, mate, killer], mode="slayer"), {}, [1])   # (the mate alive)
    botmod.TEAM_ATTACKERS[(MAP, 0)] = {5: (1, 49.8, mate.pos)}
    mate.alive = False
    return b, me, Snapshot(50.0, [me, mate, killer], mode="slayer")


class TeamReadingTests(unittest.TestCase):
    def tearDown(self):
        botmod.TEAM_ATTACKERS.clear()
        botmod.BOT_PROFILES.clear()

    def test_the_trade_with_the_team_reading(self):
        b, me, snap = scene()
        scores = {}
        with X.team_reading(b):
            b.team_play(50.0, me, snap, scores, [1])
        self.assertEqual(scores.get(("fight", 1)), botmod.TRADE_SCORE)

    def test_none_at_its_own_pace(self):
        b, me, snap = scene()
        scores = {}
        b.team_play(50.0, me, snap, scores, [1])               # (change 2's reading: it would not kill him first)
        self.assertNotIn(("fight", 1), scores)

    def test_the_reading_is_only_inside(self):
        b, me, snap = scene()
        noble = botmod.BOT_PROFILES[(MAP, 1)]
        self.assertEqual(X.enemy_acc(b, noble, 0.52, "reach"), 1.0)
        with X.team_reading(b):
            self.assertEqual(X.enemy_acc(b, noble, 0.52, "reach"), 0.52)
        self.assertEqual(X.enemy_acc(b, noble, 0.52, "reach"), 1.0)


class HookTests(unittest.TestCase):
    def test_both_team_play_calls(self):
        src = (ROOT / "brain" / "bot.py").read_text(encoding="utf-8")
        self.assertEqual(src.count("with experimental.team_reading(s):"), 2)
        self.assertEqual(src.count("s.team_play(now, me, snap, scores, seen)"), 2)


if __name__ == "__main__":
    unittest.main()
