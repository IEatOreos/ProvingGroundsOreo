"""(custom, Dec 2) Asymmetric Territories and Land Grab's contest split. The owner: "Territories, same rule applies as
Land grab but one team is defense and one team is offense and they take turns attacking and defending"; Red defends
round 1, the sides swap every round, a zone taken is locked as in Land Grab, the attackers score per zone taken, four
rounds, the most zones taken over the match wins. Land Grab: "split it up randomly" (1 or 2 contest a neutral zone the
enemy is taking, the rest keep taking free ones)."""
import random
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from brain.core import PlayerState, Snapshot, Vec           # noqa: E402
from brain.director import Director                         # noqa: E402
from brain.modes import Watch                               # noqa: E402

ZONES = [Vec(0, 0, 0), Vec(20, 0, 0), Vec(40, 0, 0), Vec(60, 0, 0), Vec(80, 0, 0)]
ASYM = dict(style="asymmetric", lock=False, capture=30.0)     # (MCC's TERRITORIES: Capture Lock off, played locked)
OFF = Vec(10, 30, 0)                                           # nowhere near a zone


def watch(rules=ASYM):
    w = Watch.__new__(Watch)
    w.kind = w.mode = "territories"
    w.lay = {"territory": [(z, 3.0, 8) for z in ZONES]}
    w.capture, w.owner, w.held = 30.0, {}, {}
    w.terr_style, w.terr_lock, w.round_total = None, False, None
    w.set_territory_rules(rules)
    return w


def snap(score, players, limit=0, dead=False):
    s = Snapshot(100, [PlayerState(i, t, f"p{i}", pos) for i, (t, pos) in enumerate(players)])
    s.score, s.score_limit, s.score_live = dict(score), limit, limit > 0
    for p in s.players:
        p.alive = not dead
    return s


owners = lambda s: [o for _, _, o in s.obj_zones]


class Sides(unittest.TestCase):
    def test_red_defends_round_one_owning_every_zone(self):
        w = watch()
        s = snap({0: 0, 1: 0}, [(0, OFF), (1, OFF)])
        w.update(None, s, 5.0)
        self.assertEqual(owners(s), [0] * 5)
        self.assertEqual(s.terr_defender, 0)
        self.assertTrue(s.terr_lock)                                 # played locked whatever the variant says

    def test_attackers_take_and_keep(self):
        w = watch()
        s = snap({0: 0, 1: 0}, [(1, ZONES[2]), (0, OFF)])
        w.update(None, s, 10.0)
        w.update(None, s, 41.0)
        self.assertEqual(owners(s), [0, 0, 1, 0, 0])
        s = snap({0: 0, 1: 0}, [(0, ZONES[2]), (1, OFF)])            # the defenders cannot take it back
        w.update(None, s, 42.0)
        w.update(None, s, 90.0)
        self.assertEqual(owners(s), [0, 0, 1, 0, 0])

    def test_sides_swap_once_per_round(self):
        w = watch()
        s = snap({0: 0, 1: 0}, [(1, ZONES[2]), (0, OFF)])
        w.update(None, s, 10.0)
        w.update(None, s, 41.0)
        dead = snap({0: 0, 1: 0}, [(1, ZONES[2]), (0, OFF)], dead=True)
        for t in (300.0, 301.0, 302.0, 303.0):                       # the round change: everyone dead for seconds
            w.update(None, dead, t)
        self.assertEqual(owners(dead), [1] * 5)                      # round 2: Blue defends, owning all again
        self.assertEqual(dead.terr_defender, 1)
        s = snap({0: 0, 1: 0}, [(0, OFF), (1, OFF)])
        w.update(None, s, 310.0)
        for t in (600.0, 601.0):
            w.update(None, dead, t)
        self.assertEqual(dead.terr_defender, 0)                      # round 3: Red again

    def test_pregame_dead_is_not_a_round(self):
        w = watch()
        dead = snap({0: 0, 1: 0}, [(0, OFF), (1, OFF)], dead=True)
        w.update(None, dead, 1.0)
        self.assertEqual(dead.terr_defender, 0)

    def test_captures_from_the_score(self):
        w = watch()
        s = snap({0: 0, 1: 1}, [(1, ZONES[3] + Vec(4, 0, 0)), (0, OFF)], limit=5)
        w.update(None, s, 20.0)
        self.assertEqual(owners(s), [0, 0, 0, 1, 0])                 # Blue scored: the zone its man stands by

    def test_the_wrong_way_round_is_put_right(self):
        """Only the attackers score: Red scoring while taken for the defender means a round was missed."""
        w = watch()
        s = snap({0: 1, 1: 0}, [(0, ZONES[1] + Vec(4, 0, 0)), (1, OFF)], limit=5)
        w.update(None, s, 20.0)
        self.assertEqual(s.terr_defender, 1)
        self.assertEqual(owners(s), [1, 0, 1, 1, 1])

    def test_symmetric_unchanged(self):
        w = watch(dict(style="symmetric", lock=False, capture=5.0))
        s = snap({0: 0, 1: 0}, [(0, ZONES[0])])
        w.update(None, s, 1.0)
        self.assertEqual(owners(s), [-1] * 5)
        self.assertEqual(s.terr_defender, -1)
        self.assertFalse(s.terr_lock)


class Scene:
    def director(self, team=0):
        d = Director.__new__(Director)
        d.team = d.side = team
        d.map = dict(points={"mid": Vec(40, 30, 0)})
        d.posture = SimpleNamespace(state="even")
        d.rng = random.Random(3)
        d.spread = lambda p, k, r: p
        d.overlooks = lambda p, n: []
        d.slayer_slots = lambda now, snap, n: [("slayer", None, "aggression")]
        return d

    def scene(self, zone_owners, defender=-1, players=None, lock=True):
        s = snap({0: 0, 1: 0}, players or [(0, Vec(0, -5, 0)), (1, Vec(80, -5, 0))])
        s.mode, s.terr_lock, s.terr_defender = "territories", lock, defender
        s.obj_zones = [(z, 3.0, o) for z, o in zip(ZONES, zone_owners)]
        return s


class Plan(Scene, unittest.TestCase):
    def test_defenders_stand_in_every_zone_still_theirs(self):
        slots = self.director(0).mode_slots(0.0, self.scene([0, 1, 0, 0, 1], defender=0), 8)
        pts = [(p.x, p.y) for role, p, _ in slots if role == "defender"]
        self.assertEqual(set(pts), {(0, 0), (40, 0), (60, 0)})       # not the two the attackers took
        self.assertEqual(len(pts), 4)                                # one each, one more on the hottest

    def test_attackers_go_at_the_defenders_zones_only(self):
        slots = self.director(1).mode_slots(0.0, self.scene([0, 1, 0, 0, 1], defender=0), 8)
        pts = {(p.x, p.y) for role, p, _ in slots if role == "defender"}
        self.assertTrue(pts and pts <= {(0, 0), (40, 0), (60, 0)}, pts)

    def test_all_taken_plays_slayer(self):
        for team in (0, 1):
            self.assertEqual(self.director(team).mode_slots(0.0, self.scene([1] * 5, defender=0), 8),
                             [("slayer", None, "aggression")])

    def test_easy_bots_objective(self):
        sc = self.scene([1, 1, 0, 1, 0], defender=0)
        self.assertEqual(self.director(1).straight_objective(sc), ZONES[2])   # attacking: theirs nearest mid
        self.assertEqual(self.director(0).straight_objective(sc), ZONES[2])   # defending: ours nearest mid
        self.assertEqual(self.director(1).straight_objective(self.scene([1] * 5, defender=0)), Vec(40, 30, 0))


class LandGrabContest(Scene, unittest.TestCase):
    def taking(self, where):
        return self.scene([-1] * 5, players=[(0, Vec(0, -5, 0)), (1, where)])

    def test_one_or_two_go_to_stop_a_capture(self):
        d = self.director(0)
        sc = self.taking(ZONES[4])
        slots = d.mode_slots(0.0, sc, 8)
        at = [r for r, p, _ in slots if r == "defender" and (p.x, p.y) == (80, 0)]
        k = d.lg_contest[(80, 0)]
        self.assertIn(k, (1, 2))
        self.assertGreaterEqual(len(at), k)
        for _ in range(20):                                          # kept while it lasts: no new draw each tick
            d.mode_slots(0.0, sc, 8)
            self.assertEqual(d.lg_contest[(80, 0)], k)
        d.mode_slots(0.0, self.taking(OFF), 8)
        self.assertEqual(d.lg_contest, {})                           # he left: over

    def test_both_counts_are_drawn(self):
        seen = set()
        for seed in range(20):
            d = self.director(0)
            d.rng = random.Random(seed)
            d.mode_slots(0.0, self.taking(ZONES[4]), 8)
            seen.add(d.lg_contest[(80, 0)])
        self.assertEqual(seen, {1, 2})

    def test_small_teams_do_not_split(self):
        d = self.director(0)
        slots = d.mode_slots(0.0, self.taking(ZONES[4]), 3)
        self.assertFalse(getattr(d, "lg_contest", None))
        self.assertEqual(len([r for r, _, _ in slots if r == "defender"]), 2)

    def test_not_in_asymmetric_or_3_plot(self):
        d = self.director(1)
        d.mode_slots(0.0, self.scene([0] * 5, defender=0, players=[(0, ZONES[4]), (1, OFF)]), 8)
        self.assertFalse(getattr(d, "lg_contest", None))
        d.mode_slots(0.0, self.scene([-1] * 5, lock=False, players=[(1, ZONES[4]), (0, OFF)]), 8)
        self.assertFalse(getattr(d, "lg_contest", None))


if __name__ == "__main__":
    unittest.main()
