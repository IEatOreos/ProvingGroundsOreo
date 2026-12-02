"""(custom, Nov 25) A Reach Banshee's bomb goes on a man in a vehicle too, and a selected bomb still goes close in.
Live Spire 20261125-175509: two pilots, 91 s of flying, 18 runs, no bomb; the run's man rode a vehicle on 12 of them
and Bot.bomb_lined / air_snap_bomb counted men on foot only."""
import math
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import brain.bot as B  # noqa: E402
from brain.bot import AIR_BOMB_NEAR  # noqa: E402
from brain.core import Action, PlayerState, Snapshot, Vec, angles_to  # noqa: E402
from test_banshee_bomb_aim import Air, banshee  # noqa: E402
from test_demon_vehicles import bot  # noqa: E402


def setup(foe_at, foe_vehicle=-1):
    b = bot("demon", name="reach_test")
    b._terrain = Air()
    b.T = lambda: b._terrain
    b.seat, b.can_cycle, b.veh_kind = "driver", True, "banshee"
    me = PlayerState(0, 0, "bot", Vec(0.0, 0.0, 9.0), vel=Vec(-6.0, 0.0, 0.0), vehicle=77, weapon="banshee")
    foe = PlayerState(1, 1, "foe", foe_at, vehicle=foe_vehicle, weapon="assault_rifle", weapons=["assault_rifle"])
    vehicles = [banshee()] + ([dict(handle=foe_vehicle, kind="warthog", pos=(foe_at.x, foe_at.y, foe_at.z), occupied=True, team=1,
                                    riders=1, turrets=[], manned=[])] if foe_vehicle != -1 else [])
    snap = Snapshot(50.0, [me, foe], vehicles=vehicles, mode="slayer")
    b.air_snap = snap
    b.per.last_seen[1] = b.per.clear_at[1] = 50.0
    act = Action()
    act.yaw, act.pitch = angles_to(me.pos + Vec(0, 0, 0.62), foe.pos)
    return b, me, snap, act


class BombRiderTests(unittest.TestCase):
    def test_lined_on_a_man_in_a_vehicle(self):
        b, me, snap, act = setup(Vec(-8.0, 0.0, 0.0), foe_vehicle=88)
        self.assertTrue(b.bomb_lined(act))

    def test_lined_close_in(self):
        b, me, snap, act = setup(Vec(-1.0, 0.0, 9.0 - (AIR_BOMB_NEAR + 1.0)))
        self.assertTrue(b.bomb_lined(act))

    def test_not_lined_off_him(self):
        b, me, snap, act = setup(Vec(-8.0, 0.0, 0.0), foe_vehicle=88)
        act.yaw += math.radians(40.0)
        self.assertFalse(b.bomb_lined(act))

    def test_snap_bomb_on_a_man_in_a_vehicle(self):
        b, me, snap, act = setup(Vec(-8.0, 0.0, 0.0), foe_vehicle=88)
        b.air_snap_bomb(50.0, me, act, snap)
        self.assertIsNotNone(b.rod)
        self.assertTrue(act.cycle)


class BombHeldTests(unittest.TestCase):
    """(custom, Nov 25) Live Spire 20261125-183823: the bomb selected 14-18 u out, the run over 0.3 s later 4-6 u flat
    from him, "off him before the shot, the bomb kept" (406.0, 414.6, 476.3 s)."""

    def run_state(self, rod, height=12.0):
        b, me, snap, act = setup(Vec(-4.0, 0.0, 0.0))            # 4 u flat: inside PASS_OVER
        me.pos = Vec(0.0, 0.0, height)
        me.yaw = math.pi
        b.air_terrain = lambda: b._terrain
        b.air_run, b.rod, b.rod_next = ["in", 1, 49.0, math.pi], rod, 99.0
        from brain.bot import Belief
        bel = Belief(Vec(-4.0, 0.0, 0.0), Vec(), 50.0, True, "eyes")
        b.per.beliefs[1] = bel
        act.yaw, act.pitch = angles_to(me.pos, bel.pos)
        b.air_pass(50.0, me, 1, bel, bel.pos, act, banshee())
        return b, act

    def test_the_run_stays_on_him_while_the_bomb_comes_up(self):
        b, act = self.run_state(["to", 49.9])
        self.assertEqual(b.air_run[0], "in")
        self.assertEqual(b.bomb_aim[0], 50.0)
        self.assertLess(act.pitch, -0.5)                         # (the nose still down on him)

    def test_no_bomb_ready_and_the_run_is_over(self):
        b, act = self.run_state(None)                            # (rod_next 99: recharging)
        self.assertEqual(b.air_run[0], "out")

    def test_high_over_him_with_the_bomb_ready_it_dives_on(self):
        """Live Spire 20261125-193322 at 427.1 s: 6 u flat and 19 u over its man, a line, no bomb, the run over."""
        b, me, snap, act = setup(Vec(-5.0, 0.0, 0.0))
        me.pos, me.yaw = Vec(0.0, 0.0, 19.0), math.pi
        b.air_terrain = lambda: b._terrain
        b.air_run, b.rod, b.rod_next = ["in", 1, 49.0, math.pi], None, 0.0
        from brain.bot import Belief
        bel = Belief(Vec(-5.0, 0.0, 0.0), Vec(), 50.0, True, "eyes")
        b.per.beliefs[1] = bel
        act.yaw, act.pitch = angles_to(me.pos, bel.pos)
        b.air_pass(50.0, me, 1, bel, bel.pos, act, banshee())
        self.assertEqual(b.air_run[0], "in")
        self.assertLess(act.pitch, -1.0)                         # (the nose down on him)
        me.pos = Vec(0.0, 0.0, 7.0)                              # low over him: the old rule, the run over
        b.air_run = ["in", 1, 49.0, math.pi]
        b.air_pass(50.0, me, 1, bel, bel.pos, act, banshee())
        self.assertEqual(b.air_run[0], "out")

    def test_not_held_into_the_ground(self):
        b, act = self.run_state(["to", 49.9], height=3.0)
        self.assertEqual(b.air_run[0], "out")

    def test_selected_early_on_the_way_in(self):
        b, me, snap, act = setup(Vec(-12.0, 0.0, -7.0))          # 21.5 u off: past the bomb's 18 u
        me.vel = Vec(-9.0, 0.0, -12.0)                           # closing 15 u/s
        act.yaw, act.pitch = angles_to(me.pos + Vec(0, 0, 0.62), Vec(-12.0, 0.0, -7.0))
        b.air_snap_bomb(50.0, me, act, snap)
        self.assertIsNotNone(b.rod)
        b2, me2, snap2, act2 = setup(Vec(-12.0, 0.0, -7.0))
        me2.vel = Vec(0.0, 0.0, 0.0)                             # not closing: not yet
        act2.yaw, act2.pitch = act.yaw, act.pitch
        b2.air_snap_bomb(50.0, me2, act2, snap2)
        self.assertIsNone(getattr(b2, "rod", None))


class KeptViewTests(unittest.TestCase):
    """(custom, Nov 29) Live Breakneck 20261129-144004: the kept bomb ready, the man at 6-18 u, the view turned off him by
    the wall / near guards after the run aimed it (13 s of bot 7's ride, 6 s of bot 6's): bomb_aim held it only for a
    bomb being selected (rod "to"), never for the kept one."""

    def ride(self, foe_x, now=50.0, sel=45.0):
        b, me, snap, act = setup(Vec(foe_x, 0.0, 0.0))
        me.yaw = math.pi
        b.air_terrain = lambda: b._terrain
        b.air_line_clear = lambda *a: True
        b.seat_since, b.bomb_sel = 40.0, sel
        b.air_run, b.rod, b.rod_next = ["in", 1, now - 2.0, math.pi], None, 0.0
        from brain.bot import Belief
        bel = Belief(Vec(foe_x, 0.0, 0.0), Vec(), now, True, "eyes")
        b.per.beliefs[1] = bel
        act.yaw, act.pitch = angles_to(me.pos, bel.pos)
        b.air_pass(now, me, 1, bel, bel.pos, act, banshee())
        return b, me, act

    def test_held_in_reach(self):
        b, me, act = self.ride(-10.0)                            # 13.5 u
        self.assertEqual(b.bomb_aim[0], 50.0)
        self.assertEqual(b.bomb_aim[3], "kept")

    def test_not_past_reach_or_unselected(self):
        b, me, act = self.ride(-20.0)                            # 21.9 u
        self.assertNotEqual(getattr(b, "bomb_aim", (None,))[0], 50.0)
        b, me, act = self.ride(-10.0, sel=None)                  # (not selected yet)
        self.assertNotEqual(getattr(b, "bomb_aim", (None,))[0], 50.0)

    def test_a_second_at_most_then_the_guards(self):
        b, me, act = self.ride(-10.0)
        self.assertTrue(b.kept_bomb_aim(50.9, me, 1, b.per.beliefs[1], 9.0))
        self.assertFalse(b.kept_bomb_aim(51.2, me, 1, b.per.beliefs[1], 9.0))      # past AIR_BOMB_AIM_KEEP_S
        self.assertFalse(b.kept_bomb_aim(52.4, me, 1, b.per.beliefs[1], 9.0))      # resting
        self.assertTrue(b.kept_bomb_aim(52.6, me, 1, b.per.beliefs[1], 9.0))       # a new window
        self.assertFalse(b.kept_bomb_aim(52.7, me, 1, b.per.beliefs[1], 3.0))      # under AIR_BOMB_HOLD_H


class NoBoostNearTests(unittest.TestCase):
    """(custom, Nov 25) Live Spire 20261125-193322: the boost let off 0.03 s before the bomb's press on 9 of 15 bombs,
    none of those a kill."""

    def boost_at(self, flat):
        b, me, snap, act = setup(Vec(-flat, 0.0, 0.0))
        me.pos, me.yaw = Vec(0.0, 0.0, 9.0), math.pi
        b.air_terrain = lambda: b._terrain
        b.boost_open = lambda *a: True
        b.air_run, b.rod, b.rod_next = ["in", 1, 49.0, math.pi], None, 99.0
        from brain.bot import Belief
        bel = Belief(Vec(-flat, 0.0, 0.0), Vec(), 50.0, True, "eyes")
        b.per.beliefs[1] = bel
        act.yaw, act.pitch = angles_to(me.pos, bel.pos)
        b.air_pass(50.0, me, 1, bel, bel.pos, act, banshee())
        return act.fire2

    def test_boosted_in_from_far_only(self):
        self.assertTrue(self.boost_at(40.0))
        self.assertFalse(self.boost_at(20.0))


class BombKeptTests(unittest.TestCase):
    """(custom, Nov 25, the owner: "Make it to where the bomb is always selected?") One cycle press after boarding,
    then the trigger alone."""

    @staticmethod
    def nose_on(snap, me, foe_at):
        to = foe_at - (me.pos + Vec(0, 0, 0.62))
        n = to.length()
        snap.vehicles[0]["fwd"] = (to.x / n, to.y / n, to.z / n)

    @staticmethod
    def aim_on(b, me, act, snap, t0=50.0, secs=0.8):
        """The view kept on him from t0 for secs, 0.1 s a tick (Bot.bomb_release's AIR_REL_AIM_S hold, Nov 26)."""
        t = t0
        while t <= t0 + secs + 1e-9 and not act.fire:
            b.per.clear_at[1] = b.per.last_seen[1] = t
            b.air_snap_bomb(t, me, act, snap)
            t += 0.1

    def test_from_anywhere_in_the_bombs_reach(self):
        # (Nov 26: the craft's own nose on him too, Bot.bomb_release; the nose off him holds it, test below)
        b, me, snap, act = setup(Vec(-12.0, 0.0, 0.0))           # 15 u: in the bomb's reach
        b.seat_since, b.bomb_sel = 40.0, 45.0
        self.nose_on(snap, me, Vec(-12.0, 0.0, 0.0))
        self.aim_on(b, me, act, snap)
        self.assertTrue(act.fire)
        b, me, snap, act = setup(Vec(-18.0, 0.0, 0.0))           # 20 u: past it
        b.seat_since, b.bomb_sel = 40.0, 45.0
        self.nose_on(snap, me, Vec(-18.0, 0.0, 0.0))
        self.aim_on(b, me, act, snap)
        self.assertFalse(act.fire)

    def test_a_quarter_second_settle_with_the_nose_on_him(self):
        """(custom, Nov 29, the owner: "Why do they hesitate") The Nov 26 0.5 s settle came out (live Breakneck
        20261129-144004: looks of 0.27-0.47 s); (Dec 1, "they seemed to miss more") AIR_REL_SETTLE_S 0.25 s is back: 73
        live bombs, on him under 0.25 s 0 kills of 13, 0.25 s or more 19 of 60."""
        b, me, snap, act = setup(Vec(-12.0, 0.0, 0.0))
        b.seat_since, b.bomb_sel = 40.0, 45.0
        self.nose_on(snap, me, Vec(-12.0, 0.0, 0.0))
        b.air_snap_bomb(50.0, me, act, snap)                     # the first tick on him: held
        self.assertFalse(act.fire)
        self.assertIn("air: bomb held, the aim settling on him", b.notes)
        self.aim_on(b, me, act, snap, t0=50.1, secs=0.3)
        self.assertTrue(act.fire)

    def test_a_swinging_view_holds_it(self):
        """(custom, Dec 1) The view turning AIR_REL_TURN_MAX (60 deg/s) or more: held, until AIR_REL_HOLD_MAX on him
        (73 live bombs replayed: with the settle it drops 15 bombs and no kill)."""
        self.assertAlmostEqual(math.degrees(B.AIR_REL_TURN_MAX), 60.0)
        b, me, snap, act = setup(Vec(-12.0, 0.0, 0.0))
        b.seat_since, b.bomb_sel = 40.0, 45.0
        self.nose_on(snap, me, Vec(-12.0, 0.0, 0.0))
        b.rel_on = {1: [49.5, 49.95, None]}                      # (on him 0.5 s already)
        ya = act.yaw
        b.air_view_hist = [(49.8, ya - math.radians(20.0), act.pitch)]   # (20 deg in 0.2 s: 100 deg/s)
        b.air_snap_bomb(50.0, me, act, snap)
        self.assertFalse(act.fire)
        self.assertIn("air: bomb held, the view still swinging", b.notes)
        b.air_view_hist = [(49.8, ya - math.radians(2.0), act.pitch)]    # (8 deg/s)
        b.per.clear_at[1] = b.per.last_seen[1] = 50.05
        b.air_snap_bomb(50.05, me, act, snap)
        self.assertTrue(act.fire)

    def test_the_nose_off_him_holds_it(self):
        """(Nov 26) Bot.bomb_release: the view on his feet but the craft's nose ~0.7 rad off him to the side: no bomb
        yet. Round 1 sim (reconstructed nose): releases more than 0.6 rad off killed 3 of 52 and 2 of 60."""
        b, me, snap, act = setup(Vec(-12.0, 0.0, 0.0))
        b.seat_since, b.bomb_sel = 40.0, 45.0
        snap.vehicles[0]["fwd"] = (-0.77, 0.64, -0.6)            # (~40 deg off him left/right, nose down)
        self.aim_on(b, me, act, snap, secs=0.6)                  # (past the Dec 1 settle)
        self.assertFalse(act.fire)
        # (Dec 2: that far off, the bomb's own cone holds it first, Bot.bomb_off_cone)
        self.assertIn("air: bomb held, him outside the bomb's cone", b.notes)

    def test_a_man_outside_the_bombs_cone_holds_it(self):
        """(custom, Dec 2) The bomb leaves within about 21 deg of the nose (the owner's drill): a man more than
        AIR_BOMB_CONE (30 deg) off the nose from its muzzle is not bombed (170 bot bombs: 0 kills of 16 past 30 deg);
        25 deg off, it goes."""
        self.assertAlmostEqual(math.degrees(B.AIR_BOMB_CONE), 30.0)
        foe = Vec(-12.0, 0.0, 0.0)
        for deg_up, want in ((35.0, False), (25.0, True)):
            b, me, snap, act = setup(foe)
            b.seat_since, b.bomb_sel = 40.0, 45.0
            b.air_run = ["in", 1, 49.0, math.pi]
            mz = me.pos + Vec(0, 0, 0)
            to = foe - mz
            down = math.atan2(-to.z, math.hypot(to.x, to.y))           # (the man ~37 deg under the craft)
            p = -down + math.radians(deg_up)                           # (the nose deg_up over the line to him)
            snap.vehicles[0]["fwd"] = (-math.cos(p), 0.0, math.sin(p))
            self.aim_on(b, me, act, snap, secs=1.5)
            self.assertEqual(act.fire, want, deg_up)
            if not want:
                self.assertIn("air: bomb held, him outside the bomb's cone", b.notes)

    def test_the_body_above_the_view_still_bombs(self):
        """(Nov 26, live traces) A Reach Banshee's body sits 15-25 deg above the view: on him left/right, the bomb goes."""
        b, me, snap, act = setup(Vec(-12.0, 0.0, 0.0))           # (the view ~37 deg down on him)
        b.seat_since, b.bomb_sel = 40.0, 45.0
        snap.vehicles[0]["fwd"] = (-0.94, 0.0, -0.34)            # (the body ~20 deg down: 17 deg above the view)
        self.aim_on(b, me, act, snap)
        self.assertTrue(act.fire)

    @staticmethod
    def nose_off(snap, deg):
        a = math.pi + math.radians(deg)
        snap.vehicles[0]["fwd"] = (0.94 * math.cos(a), 0.94 * math.sin(a), -0.34)

    @staticmethod
    def on_run(deg):
        """15 u from him (the view ~39 deg down), the run diving on him, the nose deg off him left/right."""
        b, me, snap, act = setup(Vec(-12.0, 0.0, 0.0))
        b.seat_since, b.bomb_sel = 40.0, 45.0
        b.air_run = ["in", 1, 49.0, math.pi]
        BombKeptTests.nose_off(snap, deg)
        return b, me, snap, act

    @staticmethod
    def fired_at(b, me, act, snap, t0=50.0, secs=1.5, kept_from=None):
        """The view on him from t0, 0.1 s a tick; kept_from: the view kept through the guards from then
        (Bot.kept_bomb_aim's bomb_aim). Returns the tick it bombed, or None."""
        t = t0
        while t <= t0 + secs + 1e-9:
            b.per.clear_at[1] = b.per.last_seen[1] = t
            if kept_from is not None:
                b.bomb_aim, b.bomb_aim_on = (t, act.yaw, act.pitch, "kept"), (1, kept_from)
            b.air_snap_bomb(t, me, act, snap)
            if act.fire:
                return round(t, 2)
            t += 0.1
        return None

    def test_the_nose_within_5_deg_bombs_once_settled(self):
        """(Nov 26, live Boneyard 20:03) The nose under 5 deg off him killed 5 of 6 bombs, 5-15 deg 0 of 5. (Dec 1) Its
        bomb goes after the AIR_REL_SETTLE_S look: the first 0.1 s tick from 0.25 s."""
        b, me, snap, act = self.on_run(3.0)
        self.assertEqual(self.fired_at(b, me, act, snap), 50.3)

    def test_past_5_deg_it_waits_then_bombs_at_the_looks_last_chance(self):
        """(custom, Nov 29, the owner: "keep the 5 degree rule, but make it to where they shoot anyway") Past 5 deg the
        bomb waits, then goes at the look's last chance with the nose within r (11 deg at 15 u, scaled by cos(pitch))."""
        b, me, snap, act = self.on_run(8.0)                      # (8 deg: 6 deg scaled, inside r)
        when = self.fired_at(b, me, act, snap)
        self.assertEqual(when, 50.0 + B.AIR_REL_LAST_S)          # a short look (the view not kept): 0.3 s
        self.assertIn("air: bomb held, the aim settling on him", b.notes)
        self.assertIn("air: bomb, last chance: a short look", b.notes)
        b, me, snap, act = self.on_run(8.0)                      # the view kept through the guards: its whole look
        when = self.fired_at(b, me, act, snap, kept_from=50.0)
        self.assertEqual(B.AIR_BOMB_AIM_KEEP_S - B.AIR_REL_LAST_EARLY, 0.85)
        self.assertEqual(when, 50.9)                             # (the first 0.1 s tick from 0.85 s on)
        self.assertIn("air: bomb, last chance: the held look ends", b.notes)

    def test_a_man_the_run_is_not_on_is_bombed_once_settled(self):
        """(custom, Nov 29) Under the view with the run not on him (its view moves on): its last chance is now, after
        the AIR_REL_SETTLE_S look (Dec 1)."""
        b, me, snap, act = self.on_run(8.0)
        b.air_run = None
        self.assertEqual(self.fired_at(b, me, act, snap), 50.3)
        self.assertIn("air: bomb, last chance: he leaves the line", b.notes)

    def test_far_off_only_after_a_second_and_never_past_17_deg(self):
        b, me, snap, act = self.on_run(20.0)                     # (16 deg scaled: past r, inside AIR_REL_NOSE_LOOSE)
        self.assertEqual(self.fired_at(b, me, act, snap), 50.0 + B.AIR_REL_HOLD_MAX)
        self.assertIn("air: bomb, last chance: a second on him", b.notes)
        b, me, snap, act = self.on_run(30.0)                     # (23 deg scaled: held)
        self.assertIsNone(self.fired_at(b, me, act, snap))

    def test_the_lead_is_his_walk_over_the_bombs_flight(self):
        """(Nov 26) Bot.bomb_lead: the owner's 12 bomb kills led the man a median 0.59 s of his walk (the bomb's flight)."""
        b, me, snap, act = setup(Vec(-12.0, 0.0, 0.0))
        o = me.pos + Vec(0, 0, 0.62)
        feet = Vec(-12.0, 0.0, 0.0)
        self.assertEqual(b.bomb_lead(o, feet, Vec()), feet)                       # standing: his feet
        p = b.bomb_lead(o, feet, Vec(0.0, 2.0, 0.0))                             # walking 2 u/s across
        t = math.dist((o.x, o.y, o.z), (feet.x, feet.y, feet.z)) / B.Bot.bomb_speed(0.0) + 0.05   # (Dec 2: measured)
        self.assertAlmostEqual(p.y, 2.0 * t, places=6)
        self.assertEqual((p.x, p.z), (feet.x, feet.z))
        p = b.bomb_lead(o, feet, Vec(0.0, 40.0, 0.0))                            # (a vehicle's speed: capped)
        self.assertAlmostEqual(p.y, B.AIR_BOMB_LEAD_CAP)
        b.game = "h3"
        self.assertEqual(b.bomb_lead(o, feet, Vec(0.0, 2.0, 0.0)), feet)         # (Reach's Banshee pilot only)

    def test_a_walking_man_is_bombed_where_he_will_be(self):
        b, me, snap, act = setup(Vec(-12.0, 0.0, 0.0))
        b.seat_since, b.bomb_sel = 40.0, 45.0
        foe = snap.player(1)
        foe.vel = Vec(0.0, 2.5, 0.0)
        led = b.bomb_lead(me.pos + Vec(0, 0, 0.62), foe.pos, foe.vel)
        act.yaw, act.pitch = angles_to(me.pos + Vec(0, 0, 0.62), led)
        self.nose_on(snap, me, led)
        self.aim_on(b, me, act, snap)
        self.assertTrue(act.fire)

    def test_a_climbing_nose_holds_it(self):
        b, me, snap, act = setup(Vec(-12.0, 0.0, 0.0))
        b.seat_since, b.bomb_sel = 40.0, 45.0
        snap.vehicles[0]["fwd"] = (-0.94, 0.0, 0.34)             # (the body 20 deg up)
        b.air_snap_bomb(50.0, me, act, snap)
        self.assertFalse(act.fire)
        self.assertIn("air: bomb held, the nose climbing", b.notes)

    def test_selected_once_then_the_shot_at_once(self):
        b, me, snap, act = setup(Vec(-6.0, 0.0, 0.0))
        self.nose_on(snap, me, Vec(-6.0, 0.0, 0.0))
        b.seat_since, b.bomb_sel = 40.0, None
        a = Action()
        b.fuel_rod(50.0, a)                                      # nothing to bomb yet: the bomb selected
        self.assertTrue(a.cycle)
        self.assertEqual(b.bomb_sel, 50.0)
        a = Action()
        b.fuel_rod(50.5, a)
        self.assertFalse(a.cycle)                                # (not pressed again)
        self.aim_on(b, me, act, snap, t0=51.0)                   # a man under the nose: its shot once the aim holds
        self.assertTrue(act.fire)
        self.assertFalse(act.cycle)
        self.assertEqual(b.rod[0], "shot")
        a = Action()
        b.fuel_rod(52.0, a)                                      # the shot over: still selected, no cycle back
        self.assertFalse(a.cycle)
        self.assertIsNone(b.rod)
        self.assertEqual(b.bomb_sel, 50.0)

    def test_the_recharge_is_waited_out(self):
        b, me, snap, act = setup(Vec(-8.0, 0.0, 0.0))
        b.seat_since, b.bomb_sel, b.rod_next = 40.0, 45.0, 52.0
        b.air_snap_bomb(50.0, me, act, snap)
        self.assertFalse(act.fire)


if __name__ == "__main__":
    unittest.main()
