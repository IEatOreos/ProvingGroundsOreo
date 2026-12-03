"""(custom, Nov 30) Reach, every tier: a precision gun on its last magazine at half or under, or empty, sends a bot for a
loose precision gun within 40 u (brain/bot.py precision_low, rearm_point, precision_low_score). The owner: "when they
run out of DMR ammo, they will hold their assault rifle out and not shoot from long range ... I would rather them seek
out another precision weapon, or ... pick up DMR ammo off the ground"; "All tiers, and any precision weapon within 40u,
50% or lower in their last mag". Live Forge Halo 20261129-201955: an empty DMR carried 66-147 s.

Run: python -m unittest discover -s tools -p test_precision_refill.py
"""
import random
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import brain.bot as botmod                                   # noqa: E402
from brain.bot import Bot                                    # noqa: E402
from brain.core import PlayerState, Snapshot, Vec            # noqa: E402
from brain.profiles import make_profile                      # noqa: E402

TIERS = ("novice", "average", "strong", "top")


def bot_for(tier="top", game_map="reach_test"):
    rng = random.Random(7)
    b = Bot(0, 0, make_profile(tier, "rusher", rng), {"name": game_map}, rng)
    b.notes = []
    return b


def holding(dmr_total, dmr_mag, other="assault_rifle", other_rounds=(200, 32)):
    return PlayerState(0, 0, "me", Vec(0, 0, 0), weapon=other, weapons=["dmr", other],
                       ammo=[dmr_total, other_rounds[0]], mag=[dmr_mag, other_rounds[1]])


def rearm(me, guns, tier="top", game_map="reach_test"):
    b = bot_for(tier, game_map)
    return b.rearm_point(me, Snapshot(10.0, [me], ground_weapons=guns)), b


class PrecisionLow(unittest.TestCase):
    def test_last_mag_half_or_under(self):
        b = bot_for()
        self.assertTrue(b.precision_low(holding(0, 0)))                  # (empty)
        self.assertTrue(b.precision_low(holding(7, 7)))                  # (7 of 15, no reserve)
        self.assertFalse(b.precision_low(holding(8, 8)))                 # (over half)
        self.assertFalse(b.precision_low(holding(22, 7)))                # (a magazine in reserve)
        self.assertFalse(b.precision_low(holding(-1, -1)))               # (not known)

    def test_every_precision_gun_carried_must_be_low(self):
        b = bot_for()
        me = holding(5, 5, other="needle_rifle", other_rounds=(21, 21))
        self.assertFalse(b.precision_low(me))                            # (the Needle Rifle is full)
        me = holding(5, 5, other="needle_rifle", other_rounds=(9, 9))
        self.assertTrue(b.precision_low(me))
        me = PlayerState(0, 0, "me", Vec(), weapon="assault_rifle", weapons=["assault_rifle", "plasma_pistol"],
                         ammo=[100, -1], mag=[32, -1])
        self.assertFalse(b.precision_low(me))                            # (no precision gun)

    def test_reach_only(self):
        self.assertFalse(bot_for(game_map="h3_test").precision_low(holding(0, 0)))


class Refill(unittest.TestCase):
    def test_every_tier_goes_for_a_dropped_dmr_35_u_off(self):
        q = Vec(35, 0, 0)
        for tier in TIERS:
            with self.subTest(tier=tier):
                got, b = rearm(holding(0, 0), [("dmr", q)], tier)
                self.assertEqual(got, q)
                self.assertEqual(b.pickup_gun, (q, "dmr"))

    def test_any_precision_gun_not_the_nearer_ar(self):
        q = Vec(20, 0, 0)
        for gun in ("needle_rifle", "magnum", "sniper", "dmr"):
            with self.subTest(gun=gun):
                got, _ = rearm(holding(6, 6), [("assault_rifle", Vec(3, 0, 0)), (gun, q)])
                self.assertEqual(got, q)

    def test_not_past_40_u_not_for_a_non_precision_gun(self):
        self.assertIsNone(rearm(holding(0, 0), [("dmr", Vec(41, 0, 0))])[0])
        self.assertIsNone(rearm(holding(4, 4), [("plasma_rifle", Vec(5, 0, 0))])[0])

    def test_a_full_enough_dmr_as_before(self):
        self.assertIsNone(rearm(holding(8, 8), [("dmr", Vec(10, 0, 0))])[0])
        self.assertIsNone(rearm(holding(30, 15), [("dmr", Vec(10, 0, 0))])[0])

    def test_other_games_as_before(self):
        self.assertIsNone(rearm(holding(0, 0), [("dmr", Vec(20, 0, 0))], game_map="h3_test")[0])


class Score(unittest.TestCase):
    def score(self, me, man_at=None):
        b = bot_for()
        seen = []
        if man_at is not None:
            b.per.beliefs = {1: SimpleNamespace(pos=Vec(*man_at))}
            seen = [1]
        return b.precision_low_score(me, seen)

    def test_no_man_in_sight_goes_now(self):
        self.assertEqual(self.score(holding(6, 6)), botmod.MAIN_DRY_SCORE)
        self.assertEqual(self.score(holding(0, 0)), botmod.MAIN_DRY_SCORE)

    def test_rounds_left_shoots_the_man_in_sight_first(self):
        self.assertEqual(self.score(holding(6, 6), (50, 0, 0)), 0.9)

    def test_empty_goes_from_a_far_man_not_a_close_one(self):
        self.assertEqual(self.score(holding(0, 0), (50, 0, 0)), botmod.MAIN_DRY_SCORE)
        self.assertEqual(self.score(holding(0, 0), (8, 0, 0)), 0.9)


if __name__ == "__main__":
    unittest.main()
