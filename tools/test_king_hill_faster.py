"""(custom, Nov 30) King of the Hill: the bot posted on the hill reroutes a stalled way (brain/bot.py hill_objective,
headway, way_ahead, reroute, reroute_hazards), skips the team's power runs and has no run left standing on a given-up
gun (brain/director.py hill_scorer, power_runs; Bot.drop_fetch_at), and the watch spots stay within KING_WATCH_R.
The owner: "Fix the unreachable hill, Theyre all reachable ... Just make them get their guns faster, and get to the
hill faster. They stall making decisions"; "the teammates should still be in the vincintity". Live Reflection
20261130-195130.

Run: python -m unittest discover -s tools -p test_king_hill_faster.py
"""
import random
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from brain import bot as B                              # noqa: E402
from brain import director as D                         # noqa: E402
from brain.bot import Bot, Order                        # noqa: E402
from brain.core import PlayerState, Snapshot, Vec       # noqa: E402
from brain.director import Director                     # noqa: E402
from brain.profiles import make_profile                 # noqa: E402

HILL = Vec(-27.2, -181.5, 245.3)
AHEAD = Vec(-24.1, -189.3, 242.2)        # (the failing way's point 14 steps on)


class Field:
    """A stand-in level: no headway on any way (the cost never drops), the way ahead ends at AHEAD."""
    hjumps = ()

    def field_from(s, *a, **k):
        raise RuntimeError("no nav here")            # (headway falls back to the straight line)

    def path_ahead(s, a, b, n=80, **k):
        return [a, AHEAD]


def scene(role="defender", post=HILL, mode="king"):
    b = Bot(6, 1, make_profile("top", "camper", random.Random(1)), {"name": "reach_test"}, random.Random(2))
    b._terrain = Field()
    b.order = Order(role, post)
    me = PlayerState(6, 1, "m", Vec(-20.5, -188.5, 242.8))
    snap = Snapshot(100, [me], mode=mode, hill=HILL, hill_r=1.5)
    b.wp = Vec(-18.9, -187.3, 242.8)        # (the flickering waypoint: on the good way, the ramp)
    b.notes = []
    return b, me, snap


def stall(b, me, snap, goal, t0=100.0, secs=7.0):
    for i in range(int(secs * 10) + 1):
        b.headway(t0 + i * 0.1, me, goal, snap)


class HillReroute(unittest.TestCase):
    def test_the_hill_scorer_reroutes_round_the_failing_way(self):
        b, me, snap = scene()
        stall(b, me, snap, ("objective", HILL))
        self.assertFalse(getattr(b, "goal_ban", {}))
        self.assertEqual(b.reroute_hazards(108.0), ((AHEAD.x, AHEAD.y, AHEAD.z, B.REROUTE_R),))   # (not the ramp's wp)
        self.assertTrue(any("another way in" in n for n in b.notes))

    def test_the_spots_go_with_the_hill(self):
        b, me, snap = scene()
        stall(b, me, snap, ("objective", HILL))
        b.order = Order("defender", Vec(-39.2, -174.7, 245.0))         # (the hill moved)
        self.assertEqual(b.reroute_hazards(108.0), ())

    def test_others_as_before(self):
        b, me, snap = scene(role="mid", post=Vec(-30.0, -178.0, 245.0))   # (a watcher sent to the hill: nothing)
        stall(b, me, snap, ("objective", HILL))
        self.assertFalse(getattr(b, "goal_ban", {}))
        self.assertEqual(b.reroute_hazards(108.0), ())
        b, me, snap = scene(mode="ctf")
        stall(b, me, snap, ("objective", HILL))
        self.assertTrue(b.goal_ban)                                      # (no hill: a post given up, as before)

    def test_hill_objective(self):
        b, me, snap = scene()
        self.assertTrue(b.hill_objective(("objective", HILL), snap))
        self.assertFalse(b.hill_objective(("item", HILL), snap))
        self.assertFalse(b.hill_objective(("objective", HILL), Snapshot(100, [me], mode="slayer")))


def fetcher(role, post, pos=Vec(5, 0, 0)):
    prof = make_profile("strong", "rusher", random.Random(1))
    return SimpleNamespace(id=0, p=prof, urgent=lambda *a: False, pressing=lambda *a: False,
                           order=Order(role, post), fetch=None), PlayerState(0, 0, "me", pos, weapon="assault_rifle",
                                                                             weapons=["assault_rifle", "magnum"])


def runs(bot, me, hill=Vec(20, 0, 0), mode="king"):
    d = Director.__new__(Director)
    d.map = {"items": [{"kind": "weapon", "name": "rockets", "value": 1.0, "pos": Vec(50, 50, 0)}]}
    d.bots, d.item_up = {0: bot}, {}
    d.power_runs(100.0, Snapshot(100.0, [me], mode=mode, hill=hill, hill_r=1.5,
                                 ground_weapons=[("rockets", Vec(0, 0, 0))]))
    return bot.fetch


class PowerRuns(unittest.TestCase):
    def test_the_hill_scorer_is_not_sent(self):
        bot, me = fetcher("defender", Vec(20, 0, 0))
        self.assertIsNone(runs(bot, me))

    def test_a_watcher_still_is(self):
        bot, me = fetcher("mid", Vec(26, 0, 0))
        self.assertIsNotNone(runs(bot, me))

    def test_a_scorer_running_already_is_called_back(self):
        bot, me = fetcher("defender", Vec(20, 0, 0))
        bot.fetch = (Vec(0, 0, 0), "rockets", 120.0)
        self.assertIsNone(runs(bot, me))

    def test_not_back_to_a_spot_it_gave_up(self):
        bot, me = fetcher("mid", Vec(26, 0, 0))
        bot.rearm_skip = {(0, 0): 130.0}
        self.assertIsNone(runs(bot, me))

    def test_other_modes_as_before(self):
        bot, me = fetcher("defender", Vec(20, 0, 0))
        self.assertIsNotNone(runs(bot, me, mode="ctf"))


class DropFetch(unittest.TestCase):
    def test_a_run_ends_with_its_spot(self):
        b, me, snap = scene()
        b.fetch = (Vec(-33.0, -176.2, 245.3), "sniper", 130.0)
        b.drop_fetch_at(110.0, Vec(-32.97, -176.25, 245.3))
        self.assertIsNone(b.fetch)
        self.assertEqual(b.next_decide, 110.0)

    def test_another_spot_keeps_it(self):
        b, me, snap = scene()
        b.fetch = (Vec(-33.0, -176.2, 245.3), "sniper", 130.0)
        b.drop_fetch_at(110.0, Vec(-25.0, -182.0, 247.3))
        self.assertIsNotNone(b.fetch)


class Watchers(unittest.TestCase):
    def test_king_watch_spots_within_10_u(self):
        d = Director.__new__(Director)
        T = SimpleNamespace(los=lambda a, c: True)
        d.terrain = lambda: T
        d.positions = lambda: [Vec(14, 0, 0), Vec(0, 8, 0), Vec(0, -15, 0)]
        d.spread = lambda p, k, r: Vec(p.x + r, p.y + k, p.z)
        got = d.overlooks(Vec(0, 0, 0), 3, D.KING_WATCH_R)
        self.assertTrue(all(q.flat() <= D.KING_WATCH_R for q in got), got)
        self.assertIn(Vec(0, 8, 0), got)
        self.assertIn(Vec(14, 0, 0), d.overlooks(Vec(0, 0, 0), 3))          # (Oddball's: 16 u as before)


if __name__ == "__main__":
    unittest.main()
