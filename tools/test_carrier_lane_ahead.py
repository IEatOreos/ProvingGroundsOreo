"""(custom, Nov 29) A flag carrier's lane home is one between it and home (brain/director.py Director.ahead_of, pick_route).
The owner: "I just want diffrernt lanes to be used. Not always the fastest lane. I just dont want them tracking back
towards a waypoint when the flag is already near base". Live Refinery Multi Flag 20261129-211902: a carrier 55 u of
walking from home was sent by a lane point 241 u away, by mid, and carried the flag toward their base.

Run: python -m unittest discover -s tools -p test_carrier_lane_ahead.py
"""
import collections
import math
import random
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from brain.core import Vec                                  # noqa: E402
from brain.director import Director                         # noqa: E402

HOME = Vec(0, 0, 0)


class Walks:
    """A stand-in level: the walk between two places is their flat distance, except to TOWER (WALK_UP extra: its only
    way up is far round)."""
    TOWER, WALK_UP = Vec(5, 10, 12), 200.0

    def _node(s, p):
        return (round(p.x, 2), round(p.y, 2), round(p.z, 2))

    def _field(s, goal, *a):
        g = goal

        class F:
            def __getitem__(f, n):
                q = Vec(*n)
                d = math.hypot(q.x - g.x, q.y - g.y)
                tower = (g - s.TOWER).flat() < 0.1 or (q - s.TOWER).flat() < 0.1
                return d + (s.WALK_UP if tower else 0.0)
        return F()


def director(lanes, sneak=()):
    d = Director.__new__(Director)
    d.map = dict(lanes=lanes, sneak={0: [list(r) for r in sneak], 1: []}, flags={0: HOME, 1: Vec(0, 100, 0)})
    d.side, d.team, d.threat, d.rng = 0, 0, {}, random.Random(1)
    d.zones = SimpleNamespace(name=lambda p: "z")
    d._T = Walks()
    return d


def picks(d, at, routes=1.0, n=60):
    b = SimpleNamespace(p=SimpleNamespace(routes=routes, personality="flanker"))
    return collections.Counter(d.pick_route(0.0, b, [], home=True, at=at, goal=HOME) for _ in range(n))


LANES = [Vec(-20, 50, 0), Vec(0, 50, 0), Vec(20, 50, 0), Walks.TOWER]


class AheadOf(unittest.TestCase):
    def test_near_home_straight_in(self):
        # (the live case: every lane is behind the carrier or a long way round)
        self.assertEqual(picks(director(LANES), Vec(-5, 20, 0)), {(): 60})

    def test_from_their_stand_the_lanes_still_vary(self):
        got = picks(director(LANES), Vec(0, 100, 0))
        self.assertGreaterEqual(len(got), 3, got)                       # (not always the same, not always the fastest)
        self.assertNotIn((Walks.TOWER,), got)                           # (the tower: 200 u round, never)
        self.assertNotIn((), got)

    def test_a_sneak_route_joined_at_its_first_point_ahead(self):
        route = [Vec(0, 10, 0), Vec(10, 40, 0), Vec(10, 70, 0), Vec(0, 95, 0)]   # (red's base to their flag)
        got = picks(director([], sneak=[route]), Vec(10, 55, 0))
        self.assertEqual(got, {(Vec(10, 40, 0), Vec(0, 10, 0)): 60})    # (run backwards: 70 and 95 are behind it)

    def test_the_way_out_unchanged(self):
        d = director(LANES)
        b = SimpleNamespace(p=SimpleNamespace(routes=1.0, personality="flanker"))
        got = {d.pick_route(0.0, b, []) for _ in range(60)}
        self.assertIn((Walks.TOWER,), got)                               # (a runner out: as before)


if __name__ == "__main__":
    unittest.main()
