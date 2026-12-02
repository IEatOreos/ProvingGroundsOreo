"""(custom, Dec 2, the owner approved the drill plans: "Yes, all pilots") A kept-bomb Reach Banshee pilot under a man's
fire flips (Bot.air_evade): a backflip through Power shot's trick (air_trick_start "evade", air_trick_ok) at most every
AIR_EVADE_EVERY while hit lately or aimed at by a man with a precision gun, never ahead of its bomb."""
import math
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import brain.bot as B  # noqa: E402
from brain.bot import Belief  # noqa: E402
from brain.core import Action, Vec, angles_to, eye  # noqa: E402
from test_banshee_bomb_riders import setup  # noqa: E402


def pilot(foe_at=Vec(-30.0, 0.0, 0.0)):
    """A kept-bomb pilot at (0, 0, 9), the trick decoded, open sky; its man 30 u off (past the bomb's reach), the bomb
    recharging."""
    b, me, snap, act = setup(foe_at)
    b.seat_since, b.bomb_sel = 40.0, 45.0
    b.can_trick = True
    b.air_ceiling = lambda *a: math.inf
    b.air_run = ["in", 1, 49.0, math.pi]
    b.rod, b.rod_next = None, 99.0
    v = snap.vehicles[0]
    v["pos"], v["left"] = (0.0, 0.0, 9.0), 1.0
    bel = Belief(foe_at, Vec(), 50.0, True, "eyes")
    return b, me, snap, act, v, bel


def tick(b, me, v, bel, now, left=None):
    if left is not None:
        v["left"] = left
    act = Action()
    flipped = b.air_evade(now, me, v, 1, bel, act)
    return flipped, act


class EvadeTests(unittest.TestCase):
    def test_hit_it_flips(self):
        b, me, snap, act, v, bel = pilot()
        self.assertFalse(tick(b, me, v, bel, 50.0)[0])                   # (no hit yet)
        flipped, a = tick(b, me, v, bel, 50.1, left=0.9735)             # (one DMR hit: 0.0265 of the craft)
        self.assertTrue(flipped)
        self.assertTrue(a.trick)
        self.assertEqual(b.trick_kind, "evade")
        self.assertIn("air: under fire, a backflip", b.notes)

    def test_a_flip_every_2_1_s_while_hit(self):
        b, me, snap, act, v, bel = pilot()
        tick(b, me, v, bel, 50.0)
        self.assertTrue(tick(b, me, v, bel, 50.1, left=0.97)[0])
        self.assertFalse(tick(b, me, v, bel, 51.1, left=0.94)[0])       # (1 s on: too soon)
        self.assertTrue(tick(b, me, v, bel, 50.1 + B.AIR_EVADE_EVERY + 0.05, left=0.91)[0])

    def test_under_fire_is_readable(self):
        b, me, snap, act, v, bel = pilot()
        tick(b, me, v, bel, 50.0)
        self.assertFalse(b.air_under_fire(50.0))
        tick(b, me, v, bel, 50.1, left=0.97)
        self.assertTrue(b.air_under_fire(50.1))
        self.assertTrue(b.air_under_fire(50.25))                         # (a tick or two on)
        tick(b, me, v, bel, 50.1 + B.AIR_EVADE_HOT_S + 0.2)
        self.assertFalse(b.air_under_fire(50.1 + B.AIR_EVADE_HOT_S + 0.2))

    def test_no_flip_once_the_fire_stops(self):
        b, me, snap, act, v, bel = pilot()
        tick(b, me, v, bel, 50.0)
        self.assertTrue(tick(b, me, v, bel, 50.1, left=0.97)[0])
        self.assertFalse(tick(b, me, v, bel, 50.1 + B.AIR_EVADE_HOT_S + 0.2)[0])   # (unhurt since: no flip)

    def test_the_pilots_shield_counts_too(self):
        b, me, snap, act, v, bel = pilot()
        tick(b, me, v, bel, 50.0)
        me.shield -= 0.031                                              # (a DMR hit's share of the pilot's shield)
        self.assertTrue(tick(b, me, v, bel, 50.1)[0])

    def test_its_bomb_first(self):
        for setup_ in ("rod", "look", "ready"):
            b, me, snap, act, v, bel = pilot(Vec(-12.0, 0.0, 0.0))       # (15 u off: in the bomb's reach)
            tick(b, me, v, bel, 50.0)
            if setup_ == "rod":
                b.rod = ["flip", 50.05]                                  # (a power shot under way)
            elif setup_ == "look":
                b.rel_on = {1: [49.8, 50.05, None]}                      # (bomb_release's look on him)
            else:
                b.rod_next, b.air_bomb_on = 0.0, 1                       # (the bomb ready, its man in reach)
            self.assertFalse(tick(b, me, v, bel, 50.1, left=0.97)[0], setup_)

    def test_aimed_at_by_a_man_with_a_dmr(self):
        b, me, snap, act, v, bel = pilot()
        foe = snap.player(1)
        foe.weapon = "dmr"
        foe.yaw, foe.pitch = angles_to(eye(foe), Vec(0.0, 0.0, 9.0))
        b.per.beliefs[1] = Belief(foe.pos, Vec(), 50.0, True, "eyes")
        b.per.recognized.add(1)
        self.assertTrue(tick(b, me, v, bel, 50.0)[0])                   # (no hit yet: his aim on it)
        b, me, snap, act, v, bel = pilot()
        foe = snap.player(1)
        foe.weapon = "dmr"
        foe.yaw, foe.pitch = angles_to(eye(foe), Vec(0.0, 8.0, 9.0))    # (8 u off its middle)
        b.per.beliefs[1] = Belief(foe.pos, Vec(), 50.0, True, "eyes")
        b.per.recognized.add(1)
        self.assertFalse(tick(b, me, v, bel, 50.0)[0])

    def test_not_without_the_trick_or_room(self):
        b, me, snap, act, v, bel = pilot()
        b.can_trick = False
        tick(b, me, v, bel, 50.0)
        self.assertFalse(tick(b, me, v, bel, 50.1, left=0.97)[0])
        b, me, snap, act, v, bel = pilot()
        b.air_ceiling = lambda *a: me.pos.z + 3.0                       # (a roof 3 u over it: no room for the loop)
        tick(b, me, v, bel, 50.0)
        self.assertFalse(tick(b, me, v, bel, 50.1, left=0.97)[0])


if __name__ == "__main__":
    unittest.main()
