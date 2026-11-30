"""(custom, Nov 28) Tempest's two middle man cannons, one in front of each base (maps/reach_dlc_medium/owner_rides.json).
The owner: "make the bot take the gravity lift if they choose ... the middle lane", the two middle cannons only, not the
side ones; "The both land on the hill, but both hills are still faster"; taken "When its quicker while carrying flag, or
if they want to get to the hot spot on the hill"; Tempest only. Nobody had ridden them (lidar.json: one simulator ride of
red's, 7 u to the ground), and the map's solved rides are read for gravity lifts alone (maps.map_lift_rides). Their
throw is high: ~5 u on in 3.4-4.9 s (tools/lidar_rides.py), past the 1 s by the flat Bot.ride_cannon would wait, so the
file gives its seconds aloft ("flight_s")."""
import os
import random
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from brain import maps                         # noqa: E402
from brain.core import Vec                     # noqa: E402

TEMPEST = "reach_dlc_medium"
HAVE = os.path.exists(os.path.join(maps.ROOT, TEMPEST, "heightmap.npz"))
RED_PAD, BLUE_PAD = Vec(0.0, 18.73, 5.25), Vec(0.0, -18.73, 5.25)


class FlightTimeTests(unittest.TestCase):
    def links(self, **extra):
        rides = [dict(name="Cannon", kind="cannon", take_off=[0.0, 0.0, 5.0], land=[0.0, 4.0, 7.0], **extra)]
        with mock.patch.object(maps, "owner_rides", lambda nm: rides):
            return maps.owner_ride_links(["x"])

    def test_flight_time_kept_the_cost_by_the_flat(self):
        k, = self.links(flight_s=5.0)
        self.assertEqual((k["launch"], k["air_s"], k["flight_s"]), (1, 1.0, 5.0))

    def test_none_or_bad_flight_time_left_out(self):
        for extra in ({}, dict(flight_s="5"), dict(flight_s=0), dict(flight_s=-2.0)):
            k, = self.links(**extra)
            self.assertNotIn("flight_s", k, extra)

    def test_the_bot_waits_out_the_flight(self):
        from brain.bot import Bot
        from brain.profiles import make_profile
        from brain.terrain import JumpVec
        b = Bot(0, 0, make_profile("top", "rusher", random.Random(3)), {"name": "h4_test"}, random.Random(5))
        hj = [(0, 1, dict(take_off=[0.0, 0.0, 5.0], land=[0.0, 4.0, 7.0], launch=1, air_s=1.0, flight_s=5.0), 3.25),
              (2, 3, dict(take_off=[9.0, 0.0, 5.0], land=[25.0, 0.0, 5.0], launch=1, air_s=2.13), 5.8)]
        b.T = lambda: mock.Mock(hjumps=hj)
        self.assertEqual(b.cannon_of(JumpVec(0.0, 4.0, 7.0, 0.0, 0.0)), 5.0)
        self.assertEqual(b.cannon_of(JumpVec(25.0, 0.0, 5.0, 9.0, 0.0)), 2.13)    # none given: by the flat, as before


class TempestDataTests(unittest.TestCase):
    def test_the_two_middle_cannons_only(self):
        rides = maps.owner_rides(TEMPEST)
        self.assertEqual([r["kind"] for r in rides], ["cannon", "cannon"])
        feats = maps.read_json(os.path.join(maps.ROOT, TEMPEST, "features.json"))["features"]
        pads = [f["pos"] for f in feats if f.get("kind") == "launcher"]
        for r in rides:
            near = [p for p in pads if (Vec(*p) - Vec(*r["take_off"])).flat() < maps.OWNER_PAD_SAME]
            self.assertEqual(len(near), 1, r["name"])           # its own cannon's marker (no second pad)
            self.assertLess(abs(near[0][0]), 0.1, r["name"])    # a middle one, not a side one (x +-18.3)
            self.assertLess(abs(r["land"][1]), abs(r["take_off"][1]), r["name"])   # thrown toward the middle
            self.assertGreater(r["flight_s"], 3.0, r["name"])


@unittest.skipUnless(HAVE, "Tempest's map data not here")
class TempestNavTests(unittest.TestCase):
    def test_up_the_hill_by_the_cannon(self):
        from brain.terrain import JumpVec
        T = maps.terrain(maps.get_map(TEMPEST))
        for pad, hill in ((RED_PAD, Vec(0.0, 14.85, 6.9)), (BLUE_PAD, Vec(0.0, -14.85, 6.9))):
            n = T.nav(pad + Vec(0.3, 0.0, 0.0), hill, jump=True, human=True)
            self.assertIsInstance(n, JumpVec, pad)
            self.assertEqual((n.sx, n.sy), (pad.x, pad.y))

    def bot(self, m, T, roll):
        from brain.bot import Bot
        from brain.profiles import make_profile
        b = Bot(0, 0, make_profile("strong", "rusher", random.Random(3)), m, random.Random(5))
        b._terrain, b.notes, b.now = T, [], 0.0
        b.T = lambda: T
        b.rng.random = lambda: roll
        return b

    def test_down_the_middle_on_the_lift_chance(self):
        """The owner: "Have it be a chance like our normal chance to take a lift is" (Bot.lift_detour, LIFT_P): to mid,
        and a carrier's run home, by the cannon on a won roll; on a lost one the nav's own way (walking under the hill)."""
        from brain.bot import LIFT_P
        from brain.core import PlayerState
        m = maps.get_map(TEMPEST)
        T = maps.terrain(m)
        red_flag, blue_flag, mid = Vec(0.01, 33.22, 4.37), Vec(0.01, -33.18, 4.36), Vec(0.01, 0.02, 4.93)
        for a, g, pad in ((red_flag, mid, RED_PAD), (blue_flag, mid, BLUE_PAD), (blue_flag, red_flag, BLUE_PAD),
                          (red_flag, blue_flag, RED_PAD)):
            b = self.bot(m, T, 0.0)
            take = b.lift_detour(PlayerState(0, 0, "bot", a), g)
            self.assertIsNotNone(take, (a, g))
            self.assertLess((take - pad).flat(), 0.2, (a, g))
            self.assertEqual(b.via_lift[5], 5.0)                    # its flight time, not the flat's 1 s
            self.assertIs(b.lift_detour(PlayerState(0, 0, "bot", take), g), True)
            self.assertEqual(b.cannon_ride[3], 5.0)
            self.assertIsNone(self.bot(m, T, LIFT_P).lift_detour(PlayerState(0, 0, "bot", a), g), (a, g))


if __name__ == "__main__":
    unittest.main()
