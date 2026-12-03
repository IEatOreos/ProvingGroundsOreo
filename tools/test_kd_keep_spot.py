"""(custom, Nov 30) A KD Warrior that made 3 kills or more at its hot spot in a life goes back to it after dying there
(brain/director.py KD_KEEP_KILLS, track_events' kill credit, kd_orders). The owner: "any bot that picks a hot spot
stays until it dies, and then will choose another. Lets make it to where if a bot in a hotspot got 3 or more kills at
that spot it will go back".

Run: python -m unittest discover -s tools -p test_kd_keep_spot.py
"""
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from brain.core import Vec                                          # noqa: E402
from brain.profiles import KD_WARRIOR                               # noqa: E402
from test_squad_styles import SPOTS, director, prof                 # noqa: E402


def kd_at_spot():
    d, snap = director([(1, prof("demon", KD_WARRIOR), Vec(30, 0, 0))])
    b = d.bots[1]
    b.goal, b.per = ("free", None), SimpleNamespace(beliefs={})
    d.alive_was, d.died_at, d.match, d.phase = {}, {}, {"samples": []}, "opening"
    d.zones = SimpleNamespace(name=lambda p: "z")
    d.track_objective = lambda now, snap: None
    d.match_phase = lambda now, snap: "opening"
    d.kd_orders(10.0, snap, list(d.bots.values()))
    d.track_events(10.0, snap)
    return d, snap, b


def kill(d, snap, b, t, at=None):
    """The enemy (99) goes down while b fights him, b standing at `at`; then he is back."""
    if at is not None:
        snap.player(1).pos = at
    b.goal = ("fight", 99)
    snap.player(99).alive = False
    d.track_events(t, snap)
    snap.player(99).alive = True
    d.track_events(t + 0.1, snap)
    b.goal = ("free", None)


def die_and_respawn(d, snap, t):
    snap.player(1).alive = False
    d.track_events(t, snap)
    d.kd_orders(t, snap, [])
    snap.player(1).alive, snap.player(1).pos = True, Vec(31, 0, 0)
    d.track_events(t + 2, snap)
    d.kd_orders(t + 2, snap, list(d.bots.values()))


class KeepSpot(unittest.TestCase):
    def test_three_kills_there_back_to_it(self):
        d, snap, b = kd_at_spot()
        self.assertEqual(b.order.point, SPOTS[1])
        for k in range(3):
            kill(d, snap, b, 11.0 + k)
        die_and_respawn(d, snap, 20.0)
        self.assertEqual(b.order.point, SPOTS[1])
        self.assertTrue(any("back to it" in e[2] for e in d.events))

    def test_two_kills_another_spot(self):
        d, snap, b = kd_at_spot()
        for k in range(2):
            kill(d, snap, b, 11.0 + k)
        die_and_respawn(d, snap, 20.0)
        self.assertNotEqual(b.order.point, SPOTS[1])

    def test_kills_away_from_its_spot_not_counted(self):
        d, snap, b = kd_at_spot()
        for k in range(3):
            kill(d, snap, b, 11.0 + k, at=Vec(45, 0, 0))                # (15 u off its spot)
        snap.player(1).pos = Vec(30, 0, 0)
        die_and_respawn(d, snap, 20.0)
        self.assertNotEqual(b.order.point, SPOTS[1])

    def test_each_life_earns_it_again(self):
        d, snap, b = kd_at_spot()
        for k in range(3):
            kill(d, snap, b, 11.0 + k)
        die_and_respawn(d, snap, 20.0)                                  # (back: the count starts again)
        snap.player(1).pos = Vec(30, 0, 0)
        kill(d, snap, b, 25.0)
        die_and_respawn(d, snap, 30.0)
        self.assertNotEqual(b.order.point, SPOTS[1])


if __name__ == "__main__":
    unittest.main()
