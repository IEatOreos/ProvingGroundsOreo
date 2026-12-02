"""(custom, Dec 2, the owner's drill match logs/drill_capture_20261202-170149, "Yes, all pilots") A kept-bomb Reach
Banshee pilot of any tier chains backflips crossing the map (drill 1, Bot.air_chain_flip: air_seek and a long run's
way in) and circles its man between bombs (drill 4, Bot.air_orbit: the view on him, the stick sideways, chained flips,
boost only far outside the circle). RB is not decoded and not used."""
import math
import sys
import types
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import brain.bot as B  # noqa: E402
from brain.bot import Belief  # noqa: E402
from brain.core import Action, PlayerState, Snapshot, Vec, angles_to, wrap  # noqa: E402
from test_banshee_bomb_aim import Air, banshee  # noqa: E402
from test_demon_vehicles import bot  # noqa: E402

NOW = 50.0


def setup(foe_at, tier="demon", can_trick=False):
    b = bot(tier, name="reach_test")
    b._terrain = Air()
    b.T = lambda: b._terrain
    b.seat, b.can_cycle, b.veh_kind, b.can_trick = "driver", True, "banshee", can_trick
    b.air_ceiling = lambda *a: math.inf                          # (open sky: the test world's roof is 3 u over it)
    b.rng = types.SimpleNamespace(choice=lambda seq: seq[-1])   # (the circle's first side: +1, yaw + 90 deg)
    me = PlayerState(0, 0, "bot", Vec(0.0, 0.0, 9.0), vel=Vec(-6.0, 0.0, 0.0), yaw=math.pi, vehicle=77, weapon="banshee")
    foe = PlayerState(1, 1, "foe", foe_at, vehicle=-1, weapon="assault_rifle", weapons=["assault_rifle"])
    snap = Snapshot(NOW, [me, foe], vehicles=[banshee()], mode="slayer")
    b.air_snap = snap
    b.per.last_seen[1] = b.per.clear_at[1] = NOW
    act = Action()
    act.yaw, act.pitch = angles_to(me.pos + Vec(0, 0, 0.62), foe.pos)
    return b, me, snap, act


def tick(b, me, snap, act, foe_at, now=NOW, seen=NOW):
    b.air_pass(now, me, 1, Belief(foe_at, Vec(), seen, True, "eyes"), foe_at, act, snap.vehicles[0])
    return act


def circling(foe_at=Vec(-18.0, 0.0, -2.5), run="out", ready_in=2.0, tier="demon", **k):
    """One air_pass tick on man 1, the bomb ready in ready_in s (negative: ready), the run's phase `run`."""
    b, me, snap, act = setup(foe_at, tier, **k)
    b.rod, b.rod_next = None, NOW + ready_in
    b.air_run = [run, 1, NOW - 1.5, math.pi]
    return b, me, snap, tick(b, me, snap, act, foe_at)


class OrbitTests(unittest.TestCase):
    def test_round_him_while_the_bomb_recharges(self):
        b, me, snap, a = circling()
        self.assertEqual(b.att[0], "orbit")
        self.assertIn("air: circling him, the bomb recharging", b.notes)
        ya, pa = angles_to(me.pos + Vec(0, 0, 0.62), Vec(-18.0, 0.0, -2.5))
        self.assertAlmostEqual(wrap(a.yaw - ya), 0.0, places=6)    # (the view on him the whole way round)
        self.assertAlmostEqual(a.pitch, pa, places=6)
        self.assertEqual(a.strafe, 1.0)                          # (the stick carries it round)
        self.assertFalse(a.fire)                                 # (the trigger is the kept bomb's)
        self.assertEqual(b.air_run[0], "in")                     # (its end is the dive on him)

    def test_the_way_outs_boosted_flip_first(self):
        b, me, snap, act = setup(Vec(-18.0, 0.0, -2.5))
        b.rod, b.rod_next, b.air_run = None, NOW + 2.0, ["out", 1, NOW - 0.5, math.pi]
        tick(b, me, snap, act, Vec(-18.0, 0.0, -2.5))
        self.assertEqual(b.att[0], "pass")                       # (AIR_ORBIT_OUT_AFTER: not yet)

    def test_every_tier_circles(self):
        for tier in ("novice", "average", "strong", "top", "mythic", "demon", "noble"):
            with self.subTest(tier=tier):
                self.assertEqual(circling(tier=tier)[0].att[0], "orbit")

    def test_the_radius_held_by_the_throttle(self):
        far = circling(Vec(-26.0, 0.0, -2.5))[3]
        self.assertGreater(far.forward, 0.9)                     # (8.5 u out: in at full)
        near = circling(Vec(-15.0, 0.0, -2.5), run="out")[3]
        self.assertLess(near.forward, 0.0)                       # (2.5 u in: back off)

    def test_no_circle_with_the_bomb_ready_and_a_line(self):
        b, me, snap, a = circling(ready_in=-1.0)
        self.assertNotEqual(b.att[0], "orbit")
        self.assertIsNone(getattr(b, "air_orbit_st", None))

    def test_ready_without_a_line_circles_for_one_a_while(self):
        b, me, snap, act = setup(Vec(-18.0, 0.0, -2.5))
        b.rod, b.rod_next = None, NOW - 1.0
        b.air_line_clear = lambda *a: False
        b.air_run = ["out", 1, NOW - 1.5, math.pi]
        tick(b, me, snap, act, Vec(-18.0, 0.0, -2.5))
        self.assertIn("air: circling him, for a line", b.notes)
        b.air_orbit_line = (1, NOW - B.AIR_ORBIT_LINE_MAX_S - 0.5)
        b.notes.clear()
        tick(b, me, snap, Action(), Vec(-18.0, 0.0, -2.5))
        self.assertNotEqual(b.att[0], "orbit")                   # (then over the top to him, as before)

    def test_not_for_a_cycled_bomb_a_stale_man_or_one_too_far(self):
        self.assertEqual(circling()[0].att[0], "orbit")          # (control: this one circles)
        b, me, snap, act = setup(Vec(-18.0, 0.0, -2.5))
        b.can_cycle = False
        b.rod, b.rod_next, b.air_run = None, NOW + 2.0, ["out", 1, NOW - 1.5, math.pi]
        tick(b, me, snap, act, Vec(-18.0, 0.0, -2.5))
        self.assertNotEqual(b.att[0], "orbit")
        b, me, snap, act = setup(Vec(-18.0, 0.0, -2.5))
        b.rod, b.rod_next, b.air_run = None, NOW + 2.0, ["out", 1, NOW - 1.5, math.pi]
        tick(b, me, snap, act, Vec(-18.0, 0.0, -2.5), seen=NOW - B.AIR_ORBIT_FRESH - 0.5)
        self.assertNotEqual(b.att[0], "orbit")
        self.assertNotEqual(circling(Vec(-35.0, 0.0, -2.5))[0].att[0], "orbit")

    def test_entry_and_how_near_it_keeps_circling(self):
        self.assertNotEqual(circling(Vec(-10.0, 0.0, -2.5), run="in")[0].att[0], "orbit")  # (a run that near: on in)
        b, me, snap, act = setup(Vec(-8.0, 0.0, -2.5))
        b.rod, b.rod_next, b.air_run = None, NOW + 2.0, ["in", 1, NOW - 0.5, math.pi]
        b.air_orbit_st = (1, NOW - 1.0, 1.0, NOW - 1.0)          # (already round him)
        tick(b, me, snap, act, Vec(-8.0, 0.0, -2.5))
        self.assertEqual(b.att[0], "orbit")
        b.air_orbit_st = (1, NOW - 1.0, 1.0, NOW - 1.0)
        tick(b, me, snap, Action(), Vec(-5.0, 0.0, -2.5))
        self.assertNotEqual(b.att[0], "orbit")                   # (under AIR_ORBIT_NEAR)

    def test_a_shut_side_turns_it_the_other_way(self):
        foe = Vec(-18.0, 0.0, -2.5)
        b, me, snap, act = setup(foe)
        b.rod, b.rod_next, b.air_run = None, NOW + 2.0, ["out", 1, NOW - 1.5, math.pi]
        b._terrain.fly_clear = lambda *a, **k: 50.0
        ya = angles_to(me.pos + Vec(0, 0, 0.62), foe)[0]
        b.fly_probe = lambda T, p, yaw, far, *a, **k: 0.0 if abs(wrap(yaw - (ya + math.pi / 2))) < 0.1 else 50.0
        tick(b, me, snap, act, foe)
        self.assertEqual(act.strafe, -1.0)
        self.assertIn("air: circling the other way, that side shut", b.notes)
        b, me, snap, act = setup(foe)
        b.rod, b.rod_next, b.air_run = None, NOW + 2.0, ["out", 1, NOW - 1.5, math.pi]
        b._terrain.fly_clear = lambda *a, **k: 0.0
        b.fly_probe = lambda *a, **k: 0.0
        tick(b, me, snap, act, foe)
        self.assertNotEqual(b.att[0], "orbit")
        self.assertIn("air: no room to circle him", b.notes)

    def test_chained_flips_round_him(self):
        b, me, snap, a = circling(Vec(-18.0, 0.0, -2.5), can_trick=True)
        self.assertTrue(a.trick)
        self.assertIn("air: circling him, a backflip", b.notes)
        a2 = Action()
        b.air_pass(NOW + 1.0, me, 1, Belief(Vec(-18.0, 0.0, -2.5), Vec(), NOW + 1.0, True, "eyes"),
                   Vec(-18.0, 0.0, -2.5), a2, snap.vehicles[0])
        self.assertFalse(a2.trick)                               # (the next one AIR_CHAIN_EVERY on)
        hi = circling(Vec(-18.0, 0.0, -5.0), can_trick=True)[3]  # (2.5 u over its height: no climb more)
        self.assertFalse(hi.trick)

    def test_boost_only_well_outside_the_circle(self):
        b, me, snap, act = setup(Vec(-29.0, 0.0, -2.5))
        b.boost_open = lambda *a: True
        b.rod, b.rod_next, b.air_run = None, NOW + 2.0, ["out", 1, NOW - 1.5, math.pi]
        tick(b, me, snap, act, Vec(-29.0, 0.0, -2.5))
        self.assertTrue(act.fire2)
        b, me, snap, act = setup(Vec(-20.0, 0.0, -2.5))
        b.boost_open = lambda *a: True
        b.rod, b.rod_next, b.air_run = None, NOW + 2.0, ["out", 1, NOW - 1.5, math.pi]
        tick(b, me, snap, act, Vec(-20.0, 0.0, -2.5))
        self.assertFalse(act.fire2)


class ChainTests(unittest.TestCase):
    def crossing(self, left=60.0, over=0.0, yaw=math.pi, last=-99.0, can_trick=True, tier="demon"):
        b, me, snap, act = setup(Vec(-80.0, 0.0, 0.0), tier, can_trick=can_trick)
        b.trick_last = last
        act.yaw, act.pitch = yaw, 0.0
        return b, me, act, b.air_chain_flip(NOW, me, snap.vehicles[0], act, left, over)

    def test_a_chained_backflip_on_a_long_straight_leg(self):
        for tier in ("novice", "top", "demon", "noble"):
            with self.subTest(tier=tier):
                b, me, act, ok = self.crossing(tier=tier)
                self.assertTrue(ok)
                self.assertTrue(act.trick)
                self.assertEqual(act.forward, 1.0)
                self.assertEqual(b.trick_kind, "chain")
                self.assertIn("air: crossing, a chained backflip", b.notes)

    def test_not_short_turning_too_soon_or_undecoded(self):
        self.assertFalse(self.crossing(left=B.AIR_CHAIN_LEG - 1.0)[3])
        self.assertFalse(self.crossing(yaw=math.pi + math.radians(35.0))[3])
        self.assertFalse(self.crossing(last=NOW - 1.5)[3])
        self.assertTrue(self.crossing(last=NOW - B.AIR_CHAIN_EVERY - 0.01)[3])
        self.assertFalse(self.crossing(can_trick=False)[3])

    def test_not_with_a_man_near(self):
        b, me, snap, act = setup(Vec(-80.0, 0.0, 0.0), can_trick=True)
        b.per.beliefs[1] = Belief(Vec(-15.0, 0.0, 0.0), Vec(), NOW, True, "eyes")
        act.yaw = math.pi
        self.assertFalse(b.air_chain_flip(NOW, me, snap.vehicles[0], act, 60.0))

    def test_the_evade_first(self):
        b, me, snap, act = setup(Vec(-80.0, 0.0, 0.0), can_trick=True)
        b.evade_hot_seen = NOW                                   # (Bot.air_under_fire: the evade's flips first)
        act.yaw = math.pi
        self.assertFalse(b.air_chain_flip(NOW, me, snap.vehicles[0], act, 60.0))

    def test_the_nose_down_between_flips_when_high(self):
        b, me, act, ok = self.crossing(over=4.0, last=NOW - 1.0)
        self.assertFalse(ok)
        self.assertEqual(act.pitch, B.AIR_CHAIN_DIVE)
        b, me, act, ok = self.crossing(over=1.0, last=NOW - 1.0)
        self.assertEqual(act.pitch, 0.0)

    def test_a_long_run_in_chains_flips(self):
        foe = Vec(-60.0, 0.0, 0.0)
        b, me, snap, act = setup(foe, can_trick=True)
        b.rod, b.rod_next, b.air_run = None, NOW - 1.0, ["in", 1, NOW - 2.0, math.pi]
        tick(b, me, snap, act, foe)
        self.assertEqual(b.att[0], "run")
        self.assertTrue(act.trick)
        self.assertIn("air: crossing, a chained backflip", b.notes)
        b, me, snap, act = setup(Vec(-30.0, 0.0, 0.0), can_trick=True)
        b.rod, b.rod_next, b.air_run = None, NOW - 1.0, ["in", 1, NOW - 2.0, math.pi]
        tick(b, me, snap, act, Vec(-30.0, 0.0, 0.0))
        self.assertNotIn("air: crossing, a chained backflip", b.notes)


if __name__ == "__main__":
    unittest.main()
