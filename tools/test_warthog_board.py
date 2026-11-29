"""(custom, Nov 28) A Reach Warthog is boarded only inside the seat's prompt, on its side, by the owner's seat entries
(tools/seat_entry_recorder.py, logs/seat_entries_20261128-205211: each seat's prompt about 1.0 u from the seat; driver
from the left, passenger from the right, the gun from behind). His: "the distance right now I feel is too far", "if you
hijack from the passenger side, youll enter the warthog if its empty, or rip the passenger out"; bots go for the driver,
the passenger or the gunner (his pick), press within BOARD_PRESS_R (0.9 u) and ask for that side's boarding seat.

Run: python -m unittest discover -s tools -p test_warthog_board.py
"""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from brain import vehicles                                # noqa: E402
from brain.core import PlayerState, Snapshot, Vec         # noqa: E402
from test_h4_pickup_board import make, tick               # noqa: E402

# his nine entries, (ahead, left) of the middle where he stood at each prompt's edge, and the seat it gave
OWNER = [((0.79, 1.00), "driver"), ((-0.09, 1.43), "driver"), ((-0.78, 1.09), "driver"),
         ((0.77, -1.03), "passenger"), ((-0.04, -1.07), "passenger"), ((-0.79, -1.16), "passenger"),
         ((-1.22, -0.89), "gunner"), ((-1.77, 0.06), "gunner"), ((-1.61, 0.81), "gunner")]
HOG = (1.0, 0.0, 0.0)                 # its middle, facing +x: (ahead, left) is (x - 1, y)


def hog(riders=1, gunner=False, fwd=(1.0, 0.0, 0.0)):
    return dict(handle=30, kind="warthog", pos=HOG, fwd=fwd, up=(0.0, 0.0, 1.0), occupied=True, team=1,
                riders=riders, gunner=gunner, turrets=[], manned=[])


class Spots(unittest.TestCase):
    def test_his_entries_name_their_seats(self):
        v = hog()
        for (a, l), seat in OWNER:
            near = vehicles.warthog_nearest(v, (HOG[0] + a, HOG[1] + l))
            self.assertEqual(near[0], seat, (a, l))
            self.assertLess(near[1], 1.1, (a, l))
            self.assertGreater(near[1], 0.6, (a, l))

    def test_the_stand_spot_is_inside_the_press(self):
        v = hog()
        for k in vehicles.WARTHOG_SEATS:
            p = vehicles.warthog_spot(v, k, vehicles.BOARD_STAND)
            self.assertEqual(vehicles.warthog_nearest(v, p)[0], k)
            self.assertLess(vehicles.warthog_nearest(v, p)[1], vehicles.BOARD_PRESS_R)

    def test_who_is_in(self):
        self.assertEqual(vehicles.warthog_taken(dict(riders=1)), ["driver"])
        self.assertEqual(vehicles.warthog_taken(dict(riders=2)), ["driver", "passenger"])
        self.assertEqual(vehicles.warthog_taken(dict(riders=2, gunner=True)), ["driver", "gunner"])
        self.assertEqual(vehicles.warthog_taken(dict(riders=3, gunner=True)), ["driver", "passenger", "gunner"])


class Presses(unittest.TestCase):
    def presses(self, at, v, game="reach_test"):
        """The (seat, turret) asked for on each Use press, standing at (ahead, left) of the middle 2 s."""
        b = make(game)
        me = PlayerState(0, 0, "me", Vec(HOG[0] + at[0], HOG[1] + at[1], 0.0), weapon="dmr", weapons=["dmr"])
        crew = [PlayerState(1 + k, 1, f"him{k}", Vec(*HOG), vehicle=30) for k in range(v["riders"])]
        out = set()
        for i in range(60):
            now = 10.0 + i / 30
            act = tick(b, now, me, Snapshot(now, [me] + crew, vehicles=[v]), ("board", 30))
            if act.action:
                out.add((act.seat, act.turret))
        return out

    def test_two_units_off_its_side_no_press(self):
        self.assertEqual(self.presses((0.0, 2.0), hog()), set())          # (2.0 u from the middle: pressed before)

    def test_at_the_drivers_door_it_takes_the_driver(self):
        self.assertEqual(self.presses((0.0, 1.05), hog()), {(2, False)})  # warthog_b_d

    def test_driver_alone_not_from_the_passenger_side(self):
        self.assertEqual(self.presses((0.0, -1.05), hog()), set())

    def test_a_passenger_from_his_side(self):
        self.assertEqual(self.presses((0.0, -1.05), hog(riders=2)), {(3, False)})   # warthog_b_p

    def test_the_gunner_from_behind(self):
        self.assertEqual(self.presses((-1.5, 0.0), hog(riders=2, gunner=True)), {(1, True)})   # the gun's warthog_b_g

    def test_no_facing_the_old_rule(self):
        got = self.presses((0.0, 2.0), hog(fwd=None))
        self.assertTrue(got)
        self.assertTrue(all(s[0] in vehicles.REACH_BOARD["warthog"] for s in got), got)

    def test_other_games_unchanged(self):
        self.assertEqual(self.presses((0.0, 2.0), hog(), game="h4_test"), {(vehicles.H4_BOARD_SEAT, False)})


class Entering(unittest.TestCase):
    """(the owner: "entering too") an empty Warthog by the same prompt: the seat it wants, on that seat's side."""

    def presses(self, at, role="mid"):
        b = make("reach_test")
        b.order.role = role
        b.route_lead = lambda me, p: None          # (the stand-in level has no path to look along: the view, not the seat)
        v = dict(hog(riders=0), occupied=False, team=-1)
        me = PlayerState(0, 0, "me", Vec(HOG[0] + at[0], HOG[1] + at[1], 0.0), weapon="dmr", weapons=["dmr"])
        out = set()
        for i in range(60):
            now = 10.0 + i / 30
            b.goal, b.next_decide, b.vehicle_until = ("vehicle", 30), now + 99.0, now + 99.0
            act = b.plan(now, 1 / 30, Snapshot(now, [me], vehicles=[v]), lambda a, c: True, lambda a, c, **k: c, [])
            if act.action:
                out.add((act.seat, act.turret))
        return out

    def test_the_drivers_seat_from_its_door(self):
        self.assertEqual(self.presses((0.0, 1.05)), {(0, False)})

    def test_two_units_off_its_side_no_press(self):
        self.assertEqual(self.presses((0.0, 2.0)), set())                 # (pressed before: 2.0 < 2.2 u)

    def test_not_the_driver_from_the_passenger_side(self):
        self.assertEqual(self.presses((0.0, -1.05)), set())

    def test_the_gun_from_behind(self):
        self.assertEqual(self.presses((-1.5, 0.0), role="ride"), {(0, True)})


if __name__ == "__main__":
    unittest.main()
