"""(custom, Dec 2, the owner: "The power shot is shooting a banshee bomb at the almost exact moment you flip but right
after, while the flip is beginning and the momentum pushes the bomb alot faster", "you backflip while holding boost ...
on the reatreat would be ideal") A Reach Banshee pilot's trick (Action.trick, maps/_inputs/reach.json "trick": +0x08
bit 20, decoded from logs/boost_capture_reach_20261202-160108): the power shot (the backflip pressed, its bomb
AIR_POWER_DELAY on: Bot.air_snap_bomb, Bot.fuel_rod "flip") and the way out's boosted backflip (Bot.air_pass)."""
import json
import math
import os
import sys
import unittest
from unittest import mock
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import brain.bot as B  # noqa: E402
from brain.bot import Belief  # noqa: E402
from brain.core import Action, Vec, angles_to  # noqa: E402
from test_banshee_bomb_riders import setup  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]


def ready(can_trick=True, up=None):
    """A kept bomb ready, the nose on him 15 u off, on him 0.5 s already (past the settle)."""
    b, me, snap, act = setup(Vec(-12.0, 0.0, 0.0))
    b.seat_since, b.bomb_sel = 40.0, 45.0
    b.air_run = ["in", 1, 49.0, math.pi]
    b.can_trick = can_trick
    o = me.pos + Vec(0, 0, 0.62)
    to = Vec(-12.0, 0.0, 0.0) - o
    n = to.length()
    snap.vehicles[0]["fwd"] = (to.x / n, to.y / n, to.z / n)
    if up is not None:
        snap.vehicles[0]["up"] = up
    b.rel_on = {1: [49.5, 49.97, None]}
    b.air_ceiling = lambda *a: math.inf                          # (open sky: the test world's roof is 0.7 u over it)
    return b, me, snap, act


class PowerShotTests(unittest.TestCase):
    @mock.patch.object(B, "AIR_POWER_DELAY", 0.02)          # (the delayed "flip" path: AIR_POWER_DELAY over 0)
    def test_the_flip_first_then_the_bomb(self):
        b, me, snap, act = ready()
        b.air_snap_bomb(50.0, me, act, snap)
        self.assertTrue(act.trick)
        self.assertFalse(act.fire)
        self.assertEqual(act.forward, 1.0)                       # (the stick forward: a backflip, not a roll)
        self.assertEqual(b.rod[0], "flip")
        self.assertIn("air: power shot, the flip first", b.notes)
        a = Action()
        b.fuel_rod(50.0 + 0.034, a)                              # (the next tick: drive's fuel_rod holds fire ...)
        self.assertFalse(a.fire)
        self.assertEqual(b.rod[0], "flip")
        b.air_snap_bomb(50.0 + 0.034, me, a, snap)               # (... the bomb goes after the guards)
        self.assertTrue(a.fire)
        self.assertEqual(b.rod[0], "shot")
        self.assertIn("air: power shot, the bomb away", b.notes)
        a2 = Action()
        b.fuel_rod(50.0 + 0.068, a2)                             # (its shot held as a kept bomb's)
        self.assertTrue(a2.fire)
        a = Action()
        b.air_trick_hold(50.1, a)                                # (still held: AIR_TRICK_HOLD 0.12 s)
        self.assertTrue(a.trick)
        a = Action()
        b.air_trick_hold(50.0 + B.AIR_TRICK_HOLD + 0.01, a)
        self.assertFalse(a.trick)

    def test_a_plain_bomb_without_the_trick_decoded(self):
        b, me, snap, act = ready(can_trick=False)
        b.air_snap_bomb(50.0, me, act, snap)
        self.assertTrue(act.fire)
        self.assertFalse(act.trick)
        self.assertEqual(b.rod[0], "shot")

    def test_a_plain_bomb_when_tipped_or_just_flipped(self):
        b, me, snap, act = ready(up=(0.0, 0.8, 0.6))             # (tipped 53 deg: past AIR_TRICK_UPRIGHT 0.7)
        b.air_snap_bomb(50.0, me, act, snap)
        self.assertTrue(act.fire)
        self.assertFalse(act.trick)
        b, me, snap, act = ready(up=(0.0, 0.6, 0.8))             # (banked 37 deg, turning onto him: a power shot)
        b.air_snap_bomb(50.0, me, act, snap)
        self.assertTrue(act.trick)
        self.assertTrue(act.fire)                                # (Dec 2: its bomb on the flip's own press)
        b, me, snap, act = ready()
        b.trick_last = 49.0                                      # (its last loop not over: AIR_TRICK_EVERY)
        b.air_snap_bomb(50.0, me, act, snap)
        self.assertTrue(act.fire)
        self.assertFalse(act.trick)

    def test_a_plain_bomb_under_a_low_roof_or_near_the_floor(self):
        b, me, snap, act = ready()
        b.air_ceiling = lambda *a: me.pos.z + 1.0                # (1 u of room: under AIR_TRICK_ROOM)
        b.air_snap_bomb(50.0, me, act, snap)
        self.assertTrue(act.fire)
        self.assertFalse(act.trick)
        b, me, snap, act = ready()
        me.pos = Vec(0.0, 0.0, 4.2)                              # (4.2 u over the floor: under AIR_TRICK_FLOOR)
        self.assertFalse(b.air_trick_ok(50.0, me, snap.vehicles[0]))
        b, me, snap, act = ready()
        b.air_ceiling = lambda x, y, *a: me.pos.z + (2.0 if x < -5.0 else 9.0)    # (the roof low 5 u ahead: its
        # loop's path at 6 u/s reaches 9 u)
        self.assertFalse(b.air_trick_ok(50.0, me, snap.vehicles[0]))

    @mock.patch.object(B, "AIR_POWER_DELAY", 0.02)          # (the delayed "flip" path: AIR_POWER_DELAY over 0)
    def test_the_bomb_goes_along_the_view_that_passed(self):
        """(the review, Dec 2) a guard that turned the view on the bomb's tick does not take the bomb with it."""
        b, me, snap, act = ready()
        b.air_snap_bomb(50.0, me, act, snap)
        yaw, pitch = b.rod[2], b.rod[3]
        a = Action()
        a.yaw, a.pitch = yaw + 0.8, 0.5                          # (a guard's turn, after the restore)
        b.air_snap_bomb(50.034, me, a, snap)
        self.assertTrue(a.fire)
        self.assertEqual((a.yaw, a.pitch), (yaw, pitch))

    @mock.patch.object(B, "AIR_POWER_DELAY", 0.02)          # (the delayed "flip" path: AIR_POWER_DELAY over 0)
    def test_a_late_flip_is_given_up_and_the_bomb_kept(self):
        """(the review, Dec 2) drive returning early (evade ...) past the trick's hold: no bomb on an unchecked aim."""
        b, me, snap, act = ready()
        b.air_snap_bomb(50.0, me, act, snap)
        a = Action()
        b.air_snap_bomb(50.0 + B.AIR_TRICK_HOLD + 0.05, me, a, snap)
        self.assertFalse(a.fire)
        self.assertIsNone(b.rod)
        self.assertEqual(b.rod_next, 50.0 + B.AIR_TRICK_HOLD + 0.05)   # (ready again at once)
        self.assertIn("air: power shot given up, the bomb kept", b.notes)

    @mock.patch.object(B, "AIR_POWER_DELAY", 0.02)          # (the delayed "flip" path: AIR_POWER_DELAY over 0)
    def test_a_guard_on_the_stick_ends_the_trick(self):
        b, me, snap, act = ready()
        b.air_snap_bomb(50.0, me, act, snap)
        b.air_rec = (50.0, 51.0, 0.0, 0.0)                       # (a stall recovery from now)
        a = Action()
        a.forward = -1.0
        b.air_snap_bomb(50.034, me, a, snap)
        self.assertFalse(a.trick)
        self.assertEqual(a.forward, -1.0)                        # (the guard's stick)
        self.assertFalse(a.fire)
        self.assertIsNone(b.rod)
        b2, me2, snap2, act2 = ready()
        b2.oob_out = ("down", 51.0, None)                        # (a way out of a kill volume under way)
        self.assertFalse(b2.air_trick_ok(50.0, me2, snap2.vehicles[0]))

    def test_no_trick_with_a_kill_volume_on_its_path(self):
        """(the review, Dec 2) the loop rises AIR_TRICK_RISE: a soft kill box ahead of it, 3 u over the craft, stops it."""
        import numpy as np
        b, me, snap, act = ready()
        T = b._terrain
        T.has_kill_volumes = lambda: True
        T.kill_hit = lambda xs, ys, z, safes=True: np.array([z >= me.pos.z + 2.0 and x < -4.0 for x in xs])
        b.map = b.map or "reach_test"
        self.assertFalse(b.air_trick_ok(50.0, me, snap.vehicles[0]))
        T.kill_hit = lambda xs, ys, z, safes=True: np.zeros(len(xs), bool)
        self.assertTrue(b.air_trick_ok(50.0, me, snap.vehicles[0]))

    @mock.patch.object(B, "AIR_POWER_DELAY", 0.02)          # (the delayed "flip" path: AIR_POWER_DELAY over 0)
    def test_the_view_is_held_through_the_flips_tick(self):
        """rod "flip" counts as a bomb under way (air_pass bomb_up): the run stays on him and its view is kept."""
        b, me, snap, act = ready()
        b.air_snap_bomb(50.0, me, act, snap)
        a = Action()
        a.yaw, a.pitch = angles_to(me.pos + Vec(0, 0, 0.6), Vec(-12.0, 0.0, 0.0))
        b.air_pass(50.034, me, 1, Belief(Vec(-12.0, 0.0, 0.0), Vec(), 50.034, True, "eyes"), Vec(-12.0, 0.0, 0.0), a,
                   snap.vehicles[0])
        self.assertEqual(b.air_run[0], "in")
        self.assertEqual(b.bomb_aim[0], 50.034)


class DrillBombTests(unittest.TestCase):
    """(custom, Dec 2, the owner's drill match logs/drill_capture_20261202-170149: 47 bombs tracked in flight) The bomb
    on the flip's own press (AIR_POWER_DELAY 0), its line no more than AIR_BOMB_CONE off the craft's nose, its speed the
    measured 19.4 + 0.73 x the craft's along its line."""

    def test_the_power_shot_bomb_goes_on_the_flips_press(self):
        self.assertEqual(B.AIR_POWER_DELAY, 0.0)
        b, me, snap, act = ready()
        b.air_snap_bomb(50.0, me, act, snap)
        self.assertTrue(act.trick)
        self.assertTrue(act.fire)
        self.assertEqual(b.rod[0], "shot")
        self.assertIn("air: power shot, the bomb with the flip's press", b.notes)

    def test_the_bombs_line_stops_at_the_noses_cone(self):
        L = B.Bot.bomb_line((1.0, 0.0, 0.0), 0.0, math.radians(-15.0))      # (15 deg under the nose: the view's)
        self.assertAlmostEqual(math.degrees(math.asin(L[2])), -15.0, places=4)
        L = B.Bot.bomb_line((1.0, 0.0, 0.0), 0.0, math.radians(-40.0))      # (40 deg under: 21.1 deg, the cone)
        self.assertAlmostEqual(math.degrees(math.asin(L[2])), -21.1, places=4)
        self.assertEqual(B.Bot.bomb_line(None, 0.0, -0.5)[2], math.sin(-0.5))

    def test_a_bomb_whose_line_goes_long_is_held(self):
        """The nose 35 deg over the view on him (the flip's nose risen): its line lands long, held; 15 deg: it goes."""
        for over, want in ((35.0, False), (15.0, True)):
            b, me, snap, act = ready(can_trick=False)
            o = me.pos + Vec(0, 0, 0.62)
            ya, pa = angles_to(o, Vec(-12.0, 0.0, 0.0))
            p = pa + math.radians(over)
            snap.vehicles[0]["fwd"] = (math.cos(p) * math.cos(ya), math.cos(p) * math.sin(ya), math.sin(p))
            act.yaw, act.pitch = ya, pa
            b.air_snap_bomb(50.0, me, act, snap)
            self.assertEqual(act.fire, want, over)
            if not want:
                # (either cone: this line's, or the man-off-the-nose check beside it, bomb_off_cone)
                self.assertTrue({"air: bomb held, its line past the nose's cone",
                                 "air: bomb held, him outside the bomb's cone"} & set(b.notes), b.notes)

    def test_one_cone_check_in_the_release(self):
        """(custom, Dec 2) bomb_release's one cone check is bomb_off_cone (30 deg from the muzzle): the nose 24 deg over
        the view on him goes, 29.5 deg is held. The bomb's own line (bomb_line) is not checked here again."""
        for over, want in ((24.0, True), (29.5, False)):
            b, me, snap, act = ready(can_trick=False)
            o = me.pos + Vec(0, 0, 0.62)
            ya, pa = angles_to(o, Vec(-12.0, 0.0, 0.0))
            p = pa + math.radians(over)
            snap.vehicles[0]["fwd"] = (math.cos(p) * math.cos(ya), math.cos(p) * math.sin(ya), math.sin(p))
            act.yaw, act.pitch = ya, pa
            b.air_snap_bomb(50.0, me, act, snap)
            self.assertEqual(act.fire, want, (over, b.notes))
            if not want:                                         # (with the view on him the two checks meet near 29 deg)
                self.assertTrue({"air: bomb held, its line past the nose's cone",
                                 "air: bomb held, him outside the bomb's cone"} & set(b.notes), b.notes)

    def test_the_bombs_speed_and_its_lead(self):
        self.assertAlmostEqual(B.Bot.bomb_speed(0.0), 19.4 - 2.0)
        self.assertAlmostEqual(B.Bot.bomb_speed(10.0), 19.4 + 7.3 - 2.0)
        self.assertEqual(B.Bot.bomb_speed(-30.0), B.REACH_BOMB_MIN_V)      # (flying away from him)
        b, me, snap, act = ready()
        o = me.pos + Vec(0, 0, 0.62)
        feet = Vec(-12.0, 0.0, 0.0)
        b.air_vel_last = Vec(-8.0, 0.0, 0.0)                                  # (flying at him 8 u/s, mostly along)
        d = math.dist((o.x, o.y, o.z), (feet.x, feet.y, feet.z))
        along = 8.0 * 12.0 / d
        p = b.bomb_lead(o, feet, Vec(0.0, 2.0, 0.0))
        self.assertAlmostEqual(p.y, 2.0 * (d / B.Bot.bomb_speed(along) + 0.05), places=6)
        self.assertLess(p.y, 2.0 * (d / B.REACH_BOMB_SPEED + 0.05))         # (a shorter lead than the flat 20 u/s)

    @mock.patch.object(B, "AIR_POWER_DELAY", 0.02)
    def test_a_delayed_flip_whose_nose_rose_past_the_cone_is_given_up(self):
        b, me, snap, act = ready()
        b.air_snap_bomb(50.0, me, act, snap)
        self.assertEqual(b.rod[0], "flip")
        o = me.pos + Vec(0, 0, 0.62)
        ya, pa = angles_to(o, Vec(-12.0, 0.0, 0.0))
        p = pa + math.radians(40.0)                                          # (the flip's nose up 40 deg over the view)
        snap.vehicles[0]["fwd"] = (math.cos(p) * math.cos(ya), math.cos(p) * math.sin(ya), math.sin(p))
        a = Action()
        b.air_snap_bomb(50.034, me, a, snap)
        self.assertFalse(a.fire)
        self.assertIsNone(b.rod)
        self.assertIn("air: power shot given up, the bomb kept", b.notes)


class RetreatFlipTests(unittest.TestCase):
    # (the man 40 u off: past AIR_ORBIT_MAX_R 30, where the Movement session's orbit circles him instead of a way out)
    def out(self, out_for, now=50.0, can_trick=True):
        b, me, snap, act = setup(Vec(-40.0, 0.0, 0.0))
        b.seat_since, b.bomb_sel, b.can_trick = 40.0, 45.0, can_trick
        b.rod, b.rod_next = None, now + 1.0
        b.boost_open = lambda *a: True
        b.air_ceiling = lambda *a: math.inf
        b.air_run = ["out", 1, now - out_for, 0.0]
        a = Action()
        b.air_pass(now, me, 1, Belief(Vec(-40.0, 0.0, 0.0), Vec(), now, True, "eyes"), Vec(-40.0, 0.0, 0.0), a,
                   snap.vehicles[0])
        return b, me, snap, a

    def test_a_boosted_backflip_once_a_way_out(self):
        b, me, snap, a = self.out(0.2)
        self.assertFalse(a.trick)                                # (not yet: AIR_RETREAT_FLIP_AFTER)
        b, me, snap, a = self.out(0.6)
        self.assertTrue(a.trick)
        self.assertTrue(a.fire2)                                 # (the boost held through it)
        self.assertIn("air: way out, a boosted backflip", b.notes)
        a = Action()
        b.air_pass(52.5, me, 1, Belief(Vec(-40.0, 0.0, 0.0), Vec(), 52.5, True, "eyes"), Vec(-40.0, 0.0, 0.0), a,
                   snap.vehicles[0])
        self.assertFalse(a.trick)                                # (once a way out)

    def test_none_without_the_trick_decoded(self):
        self.assertFalse(self.out(0.6, can_trick=False)[3].trick)


class TrickButtonTests(unittest.TestCase):
    def test_decoded_and_sent(self):
        d = json.load(open(ROOT / "maps" / "_inputs" / "reach.json"))
        self.assertEqual([(e["off"], e["mask"], e["press"]) for e in d["trick"]], [(8, 1 << 20, False)])
        import botctl
        import live_bots
        self.assertEqual(botctl.BTN["trick"], 1 << 29)
        self.assertIn(("reach", "trick", 8, 1 << 20, False), live_bots.decoded_buttons("reach"))
        a = Action()
        a.trick = True
        self.assertTrue(live_bots.buttons(a) & botctl.BTN["trick"])
        self.assertFalse(live_bots.buttons(Action()) & botctl.BTN["trick"])
        # (bit 29: no other action field uses it; HB_TARGET_SHIFT's 5 bits end at 28)
        a = Action()
        a.lunge_at, a.vertical, a.seat = 15, -1.0, 15
        self.assertFalse(live_bots.buttons(a) & botctl.BTN["trick"])


if __name__ == "__main__":
    unittest.main()
