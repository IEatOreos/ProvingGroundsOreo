"""(custom, Nov 28) Bot.detour: no side zone for a flag carrier, and a side zone the bot is already past (nearer the goal
than the zone is) is dropped. The owner's Tempest report 20261128-174410, "Bot had their fglag in our base, decided to
run it back to middle": the carrier took Mid as its side zone at (13.9, -2.9), rode our Warthog to (7.24, 13.0) by our
base, 21 u off home, and walked back toward Mid (the ride skips detour, so the zone was still set) and died there.

Run: python -m unittest discover -s tools -p test_carrier_detour.py
"""
import os
import random
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from brain.core import PlayerState, Vec                             # noqa: E402

TEMPEST = "reach_dlc_medium"
HOME = Vec(0.013, 33.215, 4.371)        # our flag (team 0)
PICKUP = Vec(13.9, -2.91, 2.81)         # where the carrier planned its way home
DROPPED = Vec(7.24, 13.0, 5.78)         # where the Warthog left it


@unittest.skipUnless(os.path.isdir(ROOT / "maps" / TEMPEST), "no Tempest map data")
class CarrierDetour(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from brain.maps import get_map
        cls.m = get_map(TEMPEST)
        zones = {getattr(z, "name", ""): z.center for z in cls.m["zones"].zones}
        if "Mid" not in zones:
            raise unittest.SkipTest("no Mid zone in this map's data")
        cls.mid = zones["Mid"]

    def bot(self, seed=5):
        from brain.bot import Bot
        from brain.profiles import make_profile
        # a Rusher detours every long trip (want 1.0): the case, every seed
        return Bot(0, 0, make_profile("top", "rusher", random.Random(3)), self.m, random.Random(seed))

    def test_a_walker_still_takes_a_side_zone(self):
        b = self.bot()
        got = b.detour(10.0, PlayerState(0, 0, "bot", PICKUP), "objective", HOME)
        self.assertNotEqual(got, HOME)                  # (the rule as it was, for bots without the flag)
        self.assertLess((got - HOME).flat(), (PICKUP - HOME).flat())

    def test_a_carrier_goes_home_by_no_side_zone(self):
        for seed in range(20):
            b = self.bot(seed)
            me = PlayerState(0, 0, "bot", PICKUP, has_flag=True)
            self.assertEqual(b.detour(10.0, me, "objective", HOME), HOME)
            self.assertIsNone(b.detour_pt)

    def test_picking_the_flag_up_drops_the_side_zone_it_had(self):
        b = self.bot()
        b.detour(10.0, PlayerState(0, 0, "bot", PICKUP), "objective", HOME)
        b.detour_pt = self.mid
        me = PlayerState(0, 0, "bot", PICKUP, has_flag=True)
        self.assertEqual(b.detour(11.0, me, "objective", HOME), HOME)

    def test_a_side_zone_behind_it_after_a_ride_is_dropped(self):
        b = self.bot()
        b.detour(10.0, PlayerState(0, 0, "bot", PICKUP), "objective", HOME)
        b.detour_pt = self.mid                          # the report's pick (Mid, 57 degrees off the way home)
        self.assertEqual(b.detour(10.5, PlayerState(0, 0, "bot", PICKUP), "objective", HOME), self.mid)
        # out of the ride by our base: nearer home than Mid is
        self.assertEqual(b.detour(18.0, PlayerState(0, 0, "bot", DROPPED), "objective", HOME), HOME)
        self.assertIsNone(b.detour_pt)
        # and no new side zone for the same trip (the goal's key is kept)
        self.assertEqual(b.detour(18.5, PlayerState(0, 0, "bot", DROPPED), "objective", HOME), HOME)

    def test_a_side_zone_still_ahead_is_kept(self):
        b = self.bot()
        b.detour(10.0, PlayerState(0, 0, "bot", PICKUP), "objective", HOME)
        b.detour_pt = self.mid
        halfway = PICKUP + (self.mid - PICKUP) * 0.5    # walking to it, still farther from home than it is
        self.assertEqual(b.detour(12.0, PlayerState(0, 0, "bot", halfway), "objective", HOME), self.mid)


if __name__ == "__main__":
    unittest.main()
