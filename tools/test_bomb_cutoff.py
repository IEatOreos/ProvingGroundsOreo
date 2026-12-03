"""(custom, Dec 2) Neutral Bomb and Multi Bomb: an enemy carrying a bomb gets cut-offs on his way to our plant site, or
one bot onto the site when nobody beats him anywhere (brain/director.py Director.bomb_cutoffs, cut_offs, mode_slots;
BOMB_CUTOFFS). The owner, Spire Neutral Bomb: "me and my friend got two good quick pushes with bomb because no one was
at their base. Now I dont want a dedicated defender, but I want bots off spawn to either do a bomb check"; "Yes, build
it". One Bomb's defending side keeps its defenders; the bomb dropped or ours, everyone attacks as before.

Run: python -m unittest discover -s tools -p test_bomb_cutoff.py
"""
import random
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace

sys.path[:0] = [str(Path(__file__).resolve().parents[1]), str(Path(__file__).resolve().parent)]
from brain import director as D                              # noqa: E402
from brain.core import PlayerState, Snapshot, Vec            # noqa: E402
from test_ctf_cutoff import Grid, bot, line                  # noqa: E402

OURS, THEIRS = Vec(5, 15, 0), Vec(75, 15, 0)                 # our plant site (they plant on it), theirs
HIM = Vec(40, 15, 0)                                         # their carrier, on his way west to ours


def director(ids, state="even"):
    d = D.Director.__new__(D.Director)
    d.team = d.side = 0
    d.map = dict(name="reach_50_panopticon", points=dict(mid=Vec(40, 15, 0)))
    d.posture = SimpleNamespace(state=state)
    d.spread = lambda p, k, r: p
    d.overlooks = lambda p, n: [p] * n
    d.guard_spots = lambda p, n: [p] * n
    d.bots = {i: bot(i) for i in ids}
    d._T = Grid()
    d.routes = []
    d.carrier_routes = lambda c, goal, alts=True: d.routes.append((c.pos, goal, alts)) or [line(c.pos, goal)]
    d._cuts = {}
    return d


def scene(mates, carrier=True, team=8, goals=None, armed=None):
    """Ours (team 0) at mates {id: pos}; their carrier (id 9) at HIM with the bomb (team: 8 Neutral Bomb's, 1 a Multi
    Bomb's own), or it lying there."""
    players = [PlayerState(i, 0, f"a{i}", p) for i, p in mates.items()]
    players.append(PlayerState(9, 1, "him", HIM, has_flag=carrier))
    s = Snapshot(100, players)
    s.mode, s.time_left = "assault", 300.0
    s.obj_items = [dict(pos=HIM, carrier=9 if carrier else None, team=team, armed=armed)]
    s.obj_goals = {0: [OURS], 1: [THEIRS]} if goals is None else goals
    return s


def roles(slots, role):
    return [sl for sl in slots if sl[0] == role]


class BombCutoff(unittest.TestCase):
    def test_a_bot_off_spawn_cuts_him_off_on_his_way_to_our_site(self):
        d = director([1, 2])
        slots = d.mode_slots(100, scene({1: Vec(12, 8, 0), 2: Vec(70, 15, 0)}), 4)
        cut = roles(slots, "cutoff")
        self.assertEqual([sl[2] for sl in cut], [("bot", 1)])      # the one near home, not the one in their base
        self.assertLess(cut[0][1].x, HIM.x)                         # ahead of him, toward our site
        self.assertEqual(len(roles(slots, "hunter")), 2)            # the chase as before
        self.assertEqual(d.routes[0][1:], (OURS, False))            # his shortest way to our site only

    def test_two_at_most(self):
        d = director([1, 2, 3])
        slots = d.mode_slots(100, scene({1: Vec(12, 8, 0), 2: Vec(14, 22, 0), 3: Vec(10, 15, 0)}), 5)
        self.assertEqual(len(roles(slots, "cutoff")), 2)

    def test_nobody_in_time_one_onto_the_site(self):
        d = director([1, 2])
        s = scene({1: Vec(60, 5, 0), 2: Vec(70, 15, 0)})            # all of ours behind him
        slots = d.mode_slots(100, s, 4)
        self.assertEqual(roles(slots, "cutoff"), [])
        site = [sl for sl in roles(slots, "defender") if (sl[1] - OURS).flat() < 1.0]
        self.assertEqual([sl[2] for sl in site], [("bot", 1)])     # the nearest to the site

    def test_multi_bomb_too(self):
        d = director([1])
        slots = d.mode_slots(100, scene({1: Vec(12, 8, 0)}, team=1), 3)
        self.assertEqual([sl[2] for sl in roles(slots, "cutoff")], [("bot", 1)])

    def test_the_bomb_dropped_nobody_back(self):
        d = director([1])
        d._cuts = {1: Vec(20, 15, 0)}
        slots = d.mode_slots(100, scene({1: Vec(12, 8, 0)}, carrier=False), 3)
        self.assertEqual(roles(slots, "cutoff"), [])
        self.assertFalse([sl for sl in roles(slots, "defender") if (sl[1] - OURS).flat() < 1.0])
        self.assertEqual(d._cuts, {})

    def test_one_bomb_defence_as_before(self):
        d = director([1])
        slots = d.mode_slots(100, scene({1: Vec(12, 8, 0)}, goals={0: [OURS]}), 4)
        self.assertEqual(roles(slots, "cutoff"), [])
        self.assertEqual(len([sl for sl in roles(slots, "defender") if sl[1] == OURS]), 2)

    def test_switch_off(self):
        old = D.BOMB_CUTOFFS
        D.BOMB_CUTOFFS = 0
        try:
            slots = director([1]).mode_slots(100, scene({1: Vec(12, 8, 0)}), 3)
        finally:
            D.BOMB_CUTOFFS = old
        self.assertEqual(roles(slots, "cutoff"), [])
        self.assertFalse([sl for sl in roles(slots, "defender") if (sl[1] - OURS).flat() < 1.0])

    def test_assign_roles_gives_the_cut_to_that_bot(self):
        # (the slot's ("bot", id) fit, the CTF cut-off's: that bot first, its point kept as its _cuts)
        d = director([1])
        slots = d.mode_slots(100, scene({1: Vec(12, 8, 0)}), 1)
        self.assertEqual(slots[0][0], "cutoff")


if __name__ == "__main__":
    unittest.main()
