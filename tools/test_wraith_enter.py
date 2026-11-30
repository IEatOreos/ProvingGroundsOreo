"""(custom, Nov 29) A Reach Wraith is entered from beside its hull (brain/vehicles.py REACH_PRESS_R, Bot.plan's "vehicle"
goal). The owner: "My last breakpoint game the wraith wasnt being used". Live Breakpoint 20261129-151502: bots sent to
the Wraith stopped 2.56-2.6 u from its middle and never pressed Use (2.2 u); native seats within 3 u across.

Run: python -m unittest discover -s tools -p test_wraith_enter.py
"""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from brain.core import PlayerState, Snapshot, Vec         # noqa: E402
from test_h4_pickup_board import make                     # noqa: E402

MID = (3.72, 30.76, -9.3)            # the live Wraith's spot


def presses(at, kind="wraith", game="reach_test", fwd=None):
    """The (seat, turret) asked for on each Use press, standing at `at` (the live stop) 2 s, the facing not read."""
    b = make(game)
    b.order.role = "drive"
    b.route_lead = lambda me, p: None
    b.move_to = lambda me, p, act, nav: None       # (standing where the hull stopped it)
    v = dict(handle=30, kind=kind, pos=MID, fwd=fwd, up=(0.0, 0.0, 1.0), occupied=False, team=-1, riders=0,
             gunner=False, turrets=[], manned=[])
    me = PlayerState(0, 0, "me", Vec(*at), weapon="dmr", weapons=["dmr"])
    out = set()
    for i in range(60):
        now = 10.0 + i / 30
        b.goal, b.next_decide, b.vehicle_until = ("vehicle", 30), now + 99.0, now + 99.0
        act = b.plan(now, 1 / 30, Snapshot(now, [me], vehicles=[v]), lambda a, c: True, lambda a, c, **k: c, [])
        if act.action:
            out.add((act.seat, act.turret))
    return out


class WraithEnter(unittest.TestCase):
    def test_from_where_the_bots_stopped(self):
        self.assertEqual(presses((6.06, 29.62, -9.24)), {(0, False)})      # 2.6 u: the driver's seat

    def test_not_from_farther(self):
        self.assertEqual(presses((6.9, 29.62, -9.24)), set())               # 3.4 u

    def test_other_vehicles_keep_2_2(self):
        self.assertEqual(presses((6.06, 29.62, -9.24), kind="ghost"), set())

    def test_other_games_keep_2_2(self):
        self.assertEqual(presses((6.06, 29.62, -9.24), game="h3_test"), set())


if __name__ == "__main__":
    unittest.main()
