"""(custom, Nov 29) Assault: everyone attacks (brain/director.py ASSAULT_ALL_ATTACK, Director.mode_slots). The owner: "I want
no defenders unless its the last minute and were ahead. I want everyone attacking". A goal of theirs to plant on
(Neutral Bomb, Multi Bomb): no defender on our goal, the last minute ahead still holds it, their bomb planted on ours
still draws all to disarm it; One Bomb's defending side keeps its defenders.

Run: python -m unittest discover -s tools -p test_assault_all_attack.py
"""
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from brain import director as D                              # noqa: E402
from brain.core import PlayerState, Snapshot, Vec            # noqa: E402

OURS, THEIRS = Vec(0, 30, 0), Vec(0, -30, 0)                 # our goal (they plant on it), theirs


def director(state="even"):
    d = D.Director.__new__(D.Director)
    d.team = d.side = 0
    d.map = dict(name="reach_dlc_medium", points=dict(mid=Vec(0, 0, 0)))
    d.posture = SimpleNamespace(state=state)
    d.spread = lambda p, k, r: p
    d.overlooks = lambda p, n: [p] * n
    d.guard_spots = lambda p, n: [p] * n
    d.bots = {}                  # (custom, Dec 2: no bot of ours to cut their carrier off: test_bomb_cutoff has those)
    d.terrain = lambda: (_ for _ in ()).throw(RuntimeError("no nav here"))
    return d


def scene(carrier=None, armed=None, goals=None):
    players = [PlayerState(i, 0, f"a{i}", Vec(0, 25 - i, 0)) for i in range(7)]
    players += [PlayerState(7 + i, 1, f"d{i}", Vec(0, -25 + i, 0)) for i in range(7)]
    bomb = Vec(0, 0, 0)
    if carrier is not None:
        players[carrier].has_flag = True
        bomb = players[carrier].pos
    s = Snapshot(100, players)
    s.mode, s.time_left = "assault", 300.0
    s.obj_items = [dict(pos=bomb if armed is None else OURS, carrier=carrier, team=8, armed=armed)]
    s.obj_goals = {0: [OURS], 1: [THEIRS]} if goals is None else goals
    return s


def at_ours(slots):
    return sum(1 for r, p, f in slots if r == "defender" and (p - OURS).flat() < 1.0)


class AllAttack(unittest.TestCase):
    def test_no_defender_with_the_bomb_loose(self):
        self.assertEqual(at_ours(director().mode_slots(100, scene(), 7)), 0)

    def test_no_defender_while_ours_carries(self):
        self.assertEqual(at_ours(director().mode_slots(100, scene(carrier=0), 7)), 0)

    def test_no_defender_while_theirs_carries(self):
        self.assertEqual(at_ours(director().mode_slots(100, scene(carrier=7), 7)), 0)

    def test_the_last_minute_ahead_holds(self):
        self.assertGreaterEqual(at_ours(director("hide_and_hold").mode_slots(100, scene(), 7)), 2)

    def test_their_plant_still_disarmed(self):
        self.assertGreaterEqual(at_ours(director().mode_slots(100, scene(armed=1), 7)), 6)

    def test_one_bomb_defence_keeps_its_defenders(self):
        # (nothing of theirs to plant on: we defend)
        self.assertEqual(at_ours(director().mode_slots(100, scene(goals={0: [OURS]}), 7)), 2)

    def test_switch_off_the_old_two(self):
        D.ASSAULT_ALL_ATTACK = False
        try:
            self.assertEqual(at_ours(director().mode_slots(100, scene(), 7)), 2)
        finally:
            D.ASSAULT_ALL_ATTACK = True


if __name__ == "__main__":
    unittest.main()
