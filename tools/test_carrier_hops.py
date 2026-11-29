"""(custom, Nov 28) A flag carrier and people's little hops. The owner's Tempest report 20261128-193558, "carrier stuck
with flag not running it": ReaperCarrier stood 24 s on the ledge south of mid (about (-1, -10.5)) and died there. Three
people's hops off that ledge, each about a tie with walking down the step, came and went as the nav's next step; a
carrier lines up behind a hop's run-up (Bot.lineup_point), so it walked back and forth, and each new hop restarted its
run-up clock (the lineup's 4 s, RUNUP_GIVE_UP), so nothing ended it.
Fix 1 (Terrain.nav, safe=True): a carrier walks unless a person's jump beats walking by CARRIER_HOP_SAVE.
Fix 2 (Bot.move_to): a carrier switching between hops a step apart keeps its run-up clock.

Run: python -m unittest discover -s tools -p test_carrier_hops.py
"""
import os
import random
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from brain.core import Action, PlayerState, Vec                     # noqa: E402

TEMPEST = "reach_dlc_medium/variants/v1c6d1b1d"
MID = Vec(-0.0215, -0.0134, 4.928)          # the carrier's way home: by Mid (director, pick_route home=True)
# where it stood, 382-410 s of the trace
SPOTS = [(0.99, -10.6, 5.76), (0.77, -10.16, 5.43), (0.18, -10.21, 5.68), (-0.47, -10.49, 5.65), (-1.04, -10.82, 5.54),
         (-1.62, -10.45, 5.52), (-1.69, -9.79, 5.77), (-1.5, -9.53, 5.57), (-0.35, -11.47, 6.01), (-1.0, -10.53, 5.55)]


@unittest.skipUnless(os.path.isdir(ROOT / "maps" / "reach_dlc_medium" / "variants" / "v1c6d1b1d"), "no Tempest variant")
class CarrierHops(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from brain.maps import get_map, terrain
        cls.m = get_map(TEMPEST)
        cls.T = terrain(cls.m)
        if not getattr(cls.T, "hjumps", None):
            raise unittest.SkipTest("no people's jumps in this map's data")

    def carrier_step(self, p):
        return self.T.nav(Vec(*p), MID, jump=True, human=True, safe=True)

    def test_a_walker_still_takes_the_hops(self):
        # (the case: without people's hops here, no test) a bot without the flag is as it was
        hops = [self.T.nav(Vec(*p), MID, jump=True, human=True) for p in SPOTS]
        self.assertTrue(any(hasattr(h, "sx") for h in hops))

    def test_a_carrier_walks_from_every_spot_it_stood_on(self):
        for p in SPOTS:
            step = self.carrier_step(p)
            self.assertFalse(hasattr(step, "sx"), f"a hop from {p}: {step}")

    def test_a_carrier_walking_on_gets_off_the_ledge(self):
        here = Vec(*SPOTS[0])
        for _ in range(60):
            nxt = self.carrier_step((here.x, here.y, here.z))
            self.assertFalse(hasattr(nxt, "sx"))
            d = Vec(nxt.x - here.x, nxt.y - here.y, 0.0)
            n = d.flat()
            if n < 1e-3:
                break
            here = Vec(here.x + d.x * min(0.5, n) / n, here.y + d.y * min(0.5, n) / n, nxt.z)
            if (here - MID).flat() < 3.0:
                break
        self.assertLess((here - MID).flat(), 3.0)

    def test_the_margin_decides(self):
        # with no margin the hops come back for a carrier too: CARRIER_HOP_SAVE is what keeps it walking
        from brain.terrain import Terrain
        old = Terrain.CARRIER_HOP_SAVE
        try:
            Terrain.CARRIER_HOP_SAVE = -1e9
            self.assertTrue(any(hasattr(self.carrier_step(p), "sx") for p in SPOTS))
        finally:
            Terrain.CARRIER_HOP_SAVE = old

    def test_switching_hops_keeps_the_run_up_clock(self):
        # the live game's next steps there, flipping every few ticks: hops a step apart. Standing still (as it about
        # did), one clock runs on for them all: by the 4 s lineup and RUNUP_GIVE_UP, as for one hop, it goes from here
        from brain.bot import Bot
        from brain.profiles import make_profile
        from brain.terrain import JumpVec
        hops = [JumpVec(1.25, -7.45, 5.18, -0.08, -8.94, -0.61, -9.54),
                JumpVec(1.82, -6.68, 4.93, 0.58, -9.11, 0.22, -9.82),
                JumpVec(1.49, -8.8, 5.22, 0.32, -9.65, -0.33, -10.12)]
        b = Bot(0, 0, make_profile("average", "objector", random.Random(3)), self.m, random.Random(5))
        b._terrain, b.feet_off, b.goal, b.route, b.notes = self.T, 0.0, ("objective", MID), None, []
        me = PlayerState(0, 0, "bot", Vec(-1.0, -10.53, 5.55), has_flag=True)
        k = [0]

        def nav(a, p, **kw):
            k[0] += 1
            return hops[(k[0] // 4) % len(hops)]

        jumped = False
        for n in range(int((Bot.RUNUP_GIVE_UP + 4.0 + 1.0) / 0.1)):
            b.now = 10.0 + n * 0.1
            act = Action()
            b.move_to(me, MID, act, nav)
            jumped |= bool(act.jump) or bool(b.runup_done)
        self.assertTrue(jumped, "lined up for ever")
        self.assertIn("run-up not reached: from here", b.notes)


if __name__ == "__main__":
    unittest.main()
