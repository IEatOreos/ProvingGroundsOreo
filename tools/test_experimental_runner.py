"""(custom, Dec 4) Experimental as a runner (brain/experimental_runner.py, version 2 from the owner's guide,
docs/RUNNER_SURVIVAL_GUIDE.md): he hunts it, it never shoots, it learns to live as long as possible. Off unless
user/experimental_runner.on exists (RUNNER)."""
import math
import random
import sys
import tempfile
import unittest
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools"))

from brain import experimental_runner as R  # noqa: E402
from brain.bot import Belief  # noqa: E402
from brain.core import Action, PlayerState, Vec  # noqa: E402
import test_demon_recharge as tdr  # noqa: E402

H = tdr.RechargeTests()
HIDDEN, OPEN, NEAR_HIM = (1.0, 0.0, 0.0), (6.0, 3.0, 0.0), (9.0, 0.0, 0.0)
FAR_HIDDEN = (-12.0, 0.0, 0.0)             # 16 u off, behind the wall


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.was = (R.RUNNER, R.SAVE, R.STORE_DIR, R._STORE)
        R.RUNNER, R.SAVE, R.STORE_DIR, R._STORE = True, False, self.tmp.name, None

    def tearDown(self):
        R.RUNNER, R.SAVE, R.STORE_DIR, R._STORE = self.was
        self.tmp.cleanup()

    def on_him(self, tier="experimental", shield=1.0, him=Vec(10, 0, 0), seen=True, spots=(HIDDEN, OPEN, NEAR_HIM)):
        """The bot at x = 4, a man at `him` (x = 10: its side of the wall at x = 2.5, in its view); cover spots."""
        b, me, foe, snap = H.setup(tier=tier, shield=shield, dot=him)
        b.per.beliefs[1] = Belief(him, Vec(), 50.0, seen, "eyes" if seen else "radar")
        if seen:
            b.per.recognized.add(1)
        b.per.visible_enemies = (lambda: [1]) if seen else (lambda: [])
        b.per.hurt_at = 40.0
        b._terrain.cover_spots = np.array([list(p) + [1.0, 0.0] for p in spots])
        b.rng = random.Random(1)
        R.runner_tick(b, me, 49.9)
        return b, me, foe, snap


def decide(b, me, snap, t):
    snap.t = t
    b.per.beliefs[1].t = t
    b.notes = []
    R.runner_tick(b, me, t)
    return b.decide(t, me, snap)


class GoalTests(Base):
    def test_in_his_view_it_breaks_his_line(self):
        b, me, foe, snap = self.on_him()
        chose = decide(b, me, snap, 50.0)
        self.assertEqual(chose, (R.GOAL, Vec(*HIDDEN)), b.last_scores)
        self.assertEqual(b.last_scores, {chose: R.RUN_SCORE})
        self.assertEqual(b._run["mode"], "break")

    def test_off_it_fights(self):
        R.RUNNER = False
        b, me, foe, snap = self.on_him()
        self.assertEqual(decide(b, me, snap, 50.0)[0], "fight")

    def test_noble_fights_with_it_on(self):
        b, me, foe, snap = self.on_him(tier="noble")
        self.assertEqual(decide(b, me, snap, 50.0)[0], "fight")

    def test_no_spot_he_sees_or_by_him(self):
        b, me, foe, snap = self.on_him(spots=(OPEN, NEAR_HIM))
        chose = decide(b, me, snap, 50.0)
        self.assertEqual(chose[0], R.GOAL)
        self.assertNotIn(chose[1], (Vec(*OPEN), Vec(*NEAR_HIM)))

    def test_his_dot_pushes_it_moves_on_far(self):
        b, me, foe, snap = self.on_him(seen=False, spots=(HIDDEN, FAR_HIDDEN))
        b.per.beliefs[1] = Belief(Vec(14, 0, 0), Vec(), 50.0, False, "radar")
        decide(b, me, snap, 50.0)
        b.per.beliefs[1] = Belief(Vec(11, 0, 0), Vec(-2, 0, 0), 51.0, False, "radar")   # (3 u nearer in 1 s)
        chose = decide(b, me, snap, 51.0)
        self.assertEqual(b._run["mode"], "relocate")
        self.assertEqual(chose, (R.GOAL, Vec(*FAR_HIDDEN)))

    def test_his_dot_holds_it_stays(self):
        b, me, foe, snap = self.on_him(seen=False, spots=(HIDDEN, FAR_HIDDEN))
        b.per.beliefs[1] = Belief(Vec(14, 0, 0), Vec(), 50.0, False, "radar")
        first = decide(b, me, snap, 50.0)
        self.assertEqual(b._run["mode"], "rest")
        self.assertEqual(decide(b, me, snap, 52.0), first)

    def test_seen_on_its_spot_it_moves_on(self):
        b, me, foe, snap = self.on_him()
        decide(b, me, snap, 50.0)
        b._run["spot"] = Vec(me.pos.x, me.pos.y, me.pos.z)     # (on a spot that read hidden: he still sees it)
        chose = decide(b, me, snap, 50.2)
        self.assertNotEqual(chose[1], me.pos)
        self.assertTrue(any((p - me.pos).flat() < 0.01 for _, p in b._run["bad"]))

    def test_not_where_he_saw_it(self):
        b, me, foe, snap = self.on_him(seen=False, spots=(FAR_HIDDEN, (-12.0, 6.0, 0.0)))
        b._run["seen_at"] = [(49.0, Vec(*FAR_HIDDEN))]
        spot, why = R.pick(b, 50.0, me, [], "relocate", b._run["seen_at"], rng=random.Random(2))
        self.assertEqual(spot, Vec(-12.0, 6.0, 0.0))


class OpenGround:
    """No walls: every spot hidden from him (los False), straight routes unless bent."""

    def __init__(s, spots, bend=None):
        s.cover_spots = np.array([list(p) + [1.0, 0.0] for p in spots])
        s.bend = bend

    def los(s, a, b, mode=None):
        return False

    def path_ahead(s, a, b, n=80, **kw):
        if s.bend is not None:
            return [a + s.bend * (0.25 * (i + 1)) for i in range(n)]
        d = b - a
        u = d.norm()
        return [a + u * (0.25 * (i + 1)) for i in range(min(n, int(d.flat() / 0.25)))]

    def walkable(s, p):
        return True


class AwayTests(Base):
    """(v6) The owner at 8:16: "it decided to turn around and walk to me instead of moving away from me"."""

    def test_straight_away_over_a_farther_spot_on_his_side(self):
        b, me, foe, snap = self.on_him()
        past_him = Vec(12.0, 6.5, 0.0)                              # (6.5 u past him: "farther from him than it")
        away = Vec(-4.0, 0.0, 0.0)
        b._terrain = OpenGround([(12.0, 6.5, 0.0), (-4.0, 0.0, 0.0)])
        spot, why = R.pick(b, 50.0, me, [(Vec(10, 0, 0), Vec(10, 0, 0))], "relocate", rng=random.Random(1))
        self.assertEqual(spot, away)

    def test_a_route_that_bends_toward_him_is_not_taken(self):
        him = Vec(10.0, 0.0, 0.0)
        bent = OpenGround([], bend=Vec(1.0, 0.0, 0.0))             # (its first steps east, at him)
        self.assertFalse(R._route_away(bent, Vec(4.0, 0.0, 0.0), Vec(-4.0, 0.0, 0.0), him))
        self.assertTrue(R._route_away(OpenGround([]), Vec(4.0, 0.0, 0.0), Vec(-4.0, 0.0, 0.0), him))

    def test_walking_at_him_drops_the_spot(self):
        b, me, foe, snap = self.on_him(seen=False, spots=(HIDDEN, FAR_HIDDEN))
        b.per.beliefs[1] = Belief(Vec(10, 0, 0), Vec(), 50.0, False, "radar")
        first = decide(b, me, snap, 50.0)[1]
        me.pos = Vec(5.5, 0.0, 0.0)                                 # (1.5 u at him in 0.6 s)
        b.per.beliefs[1] = Belief(Vec(10, 0, 0), Vec(), 50.6, False, "radar")
        decide(b, me, snap, 50.6)
        self.assertTrue(any((p - first).flat() < 0.01 for _, p in b._run["bad"]))


class SeeAll(OpenGround):
    def los(s, a, b, mode=None):
        return True


class OpenTests(Base):
    """(v8) The owner: "keep it away from open areas ... Have it always try to have an exit plan"."""

    def setUp(self):
        super().setUp()
        self.open_was = dict(R._OPEN)
        R._OPEN.clear()

    def tearDown(self):
        R._OPEN.clear()
        R._OPEN.update(self.open_was)
        super().tearDown()

    def test_openness_shut_in_open_kept_and_budgeted(self):
        self.assertEqual(R._openness(OpenGround([]), "t", Vec(0, 0, 0)), 0.0)
        self.assertEqual(R._openness(SeeAll([]), "t", Vec(10, 10, 0)), 1.0)
        self.assertEqual(R._openness(OpenGround([]), "t", Vec(10.5, 10.5, 0)), 1.0)    # (the same square: kept)
        self.assertEqual(R._openness(SeeAll([]), "t", Vec(40, 40, 0), {"left": 0}), R.RUN_OPEN_PRIOR)

    def test_exits(self):
        ring = [(6.0, 0.0, 0.0), (0.0, 6.0, 0.0), (-6.0, 0.0, 0.0), (0.0, -6.0, 0.0)]
        cs = OpenGround(ring).cover_spots
        self.assertEqual(R._exits(cs, Vec(0, 0, 0)), 0.5)                              # (4 of 8 directions)
        self.assertEqual(R._exits(OpenGround(ring[:1]).cover_spots, Vec(0, 0, 0)), 0.125)

    def test_the_less_open_spot_and_route(self):
        b, me, foe, snap = self.on_him()
        b._terrain = OpenGround([(-6.0, 6.0, 0.0), (-6.0, -6.0, 0.0)])
        orig = R._openness
        R._openness = lambda T, lay, p, budget=None: 0.9 if p.y > 0.5 else 0.0
        self.addCleanup(setattr, R, "_openness", orig)
        spot, why = R.pick(b, 50.0, me, [(Vec(10, 0, 0), Vec(10, 0, 0))], "relocate", rng=random.Random(1), weak=True)
        self.assertEqual(spot, Vec(-6.0, -6.0, 0.0))

    def test_moving_on_means_leaving(self):
        b, me, foe, snap = self.on_him()
        b._terrain = OpenGround([(1.0, 0.0, 0.0)])                                     # (only 3 u off)
        spot, why = R.pick(b, 50.0, me, [(Vec(10, 0, 0), Vec(10, 0, 0))], "relocate", rng=random.Random(1))
        self.assertEqual(why, "away")
        self.assertGreater((spot - Vec(10, 0, 0)).flat(), (me.pos - Vec(10, 0, 0)).flat())
        b._terrain = OpenGround([(1.0, 0.0, 0.0), (-8.0, 0.0, 0.0)])
        spot, why = R.pick(b, 50.0, me, [(Vec(10, 0, 0), Vec(10, 0, 0))], "relocate", rng=random.Random(1))
        self.assertEqual(spot, Vec(-8.0, 0.0, 0.0))

    def test_the_away_walk_takes_the_least_open_way(self):
        b, me, foe, snap = self.on_him()
        b._terrain = OpenGround([])
        orig = R._openness
        R._openness = lambda T, lay, p, budget=None: 0.9 if p.y > -1.0 else 0.0
        self.addCleanup(setattr, R, "_openness", orig)
        spot, why = R.pick(b, 50.0, me, [(Vec(10, 0, 0), Vec(10, 0, 0))], "relocate", rng=random.Random(1))
        self.assertEqual(why, "away")
        self.assertLess(spot.y, -1.0)                                                  # (off the open line)
        self.assertGreater(R._away_cos(me.pos, spot, Vec(10, 0, 0)), 0.4)


class GridGround(OpenGround):
    """OpenGround with a walk grid (lwalk / lz, 0.25 u cells from 0, 0: one floor at z 0 over 8 x 8 u) and a line seen
    only from x < 3 (some squares open, some shut)."""

    def __init__(s, spots):
        super().__init__(spots)
        s.x0 = s.y0 = 0.0
        s.cell = 0.25
        s.lz = np.zeros((1, 32, 32))
        s.lwalk = np.ones((1, 32, 32), bool)
        s.walls = np.zeros((32, 32, 1), np.uint64)

    def los(s, a, b, mode=None):
        return a.x < 3.0

    def nav_z(s, x, y, z=None):
        return 0.0 if 0.0 <= x < 8.0 and 0.0 <= y < 8.0 else None


class FactsTests(Base):
    """(Dec 5, fix 4) The layout's facts made before the match: the same openness, cover and exits a pick would measure,
    filed by the terrain's shape and read at the match's start."""

    def setUp(self):
        super().setUp()
        self.open_was, self.facts_was, self.dir_was = dict(R._OPEN), dict(R._FACTS), R.FACTS_DIR
        R._OPEN.clear()
        R._FACTS.clear()
        R.FACTS_DIR = self.tmp.name

    def tearDown(self):
        R._OPEN.clear()
        R._OPEN.update(self.open_was)
        R._FACTS.clear()
        R._FACTS.update(self.facts_was)
        R.FACTS_DIR = self.dir_was
        super().tearDown()

    def ground(self):
        return GridGround([(1.0, 1.0, 0.0), (6.5, 6.5, 0.0), (1.5, 6.0, 0.0)])

    def test_facts_are_what_a_pick_measures(self):
        T = self.ground()
        f = R.build_facts(T)
        cs = T.cover_spots
        for k in range(len(cs)):
            spot = Vec(*cs[k, :3])
            self.assertEqual(f["dense"][k], int((np.hypot(cs[:, 0] - spot.x, cs[:, 1] - spot.y) < R.RUN_DENSE_R).sum()))
            self.assertEqual(f["exits"][k], R._exits(cs, spot))
            self.assertEqual(f["open"][R._open_square(spot)], R._open_at(T, spot))   # (its cover spot's own square)
        self.assertEqual(len(f["open"]), 16)               # (8 x 8 u of floor: 4 x 4 squares of 2 u)
        self.assertEqual(f["open"][(3, 3, 0)], R._open_at(T, Vec(6.5, 6.5, 0.0)))
        self.assertIn((2, 0, 0), f["open"])                # (no cover spot there: measured at its middle cell)

    def test_filed_and_read_by_shape(self):
        T = self.ground()
        R.save_facts(T)
        f = R.load_facts(T, "lay")
        self.assertIsNotNone(f)
        self.assertEqual(R._OPEN[("lay", 3, 3, 0)], f["open"][(3, 3, 0)])
        self.assertEqual(R._openness(T, "lay", Vec(6.9, 6.9, 0.0), {"left": 0}), f["open"][(3, 3, 0)])   # (no budget used)
        other = self.ground()
        other.cover_spots = other.cover_spots + 0.5        # (another layout's shape)
        self.assertNotEqual(R.geometry_key(T), R.geometry_key(other))
        self.assertIsNone(R.load_facts(other, "lay2"))
        self.assertEqual(R.geometry_key(T), R.geometry_key(self.ground()))

    def test_other_measures_are_not_read(self):
        T = self.ground()
        f = R.build_facts(T)
        f["consts"] = ("old",)
        R.save_facts(T, f)
        self.assertIsNone(R.load_facts(T, "lay"))

    def test_pick_with_facts_picks_the_same(self):
        b, me, foe, snap = self.on_him()
        b._terrain = GridGround([(-6.0, 6.0, 0.0), (-6.0, -6.0, 0.0), (-8.0, 1.0, 0.0)])
        threat = [(Vec(10, 0, 0), Vec(10, 0, 0))]
        plain = R.pick(b, 50.0, me, threat, "relocate", rng=random.Random(1))
        R._FACTS[id(b._terrain)] = R.build_facts(b._terrain)
        R._OPEN.clear()
        self.assertEqual(R.pick(b, 50.0, me, threat, "relocate", rng=random.Random(1)), plain)

class PlanTests(Base):
    """(Dec 5, fix 1) Planning off the reflex path: routine picks run by the planner between passes, the spot's check
    against his lines every RUN_SPOT_CHECK_S, the break when seen and an exposed spot at once."""

    def setUp(self):
        super().setUp()
        self.plan_was = R.PLAN
        R.PLAN = R.Planner()

    def tearDown(self):
        R.PLAN = self.plan_was
        super().tearDown()

    def test_steps_give_the_same_pick(self):
        b, me, foe, snap = self.on_him(seen=False, spots=(HIDDEN, FAR_HIDDEN, (-12.0, 6.0, 0.0)))
        th = [(Vec(11, 0, 0), Vec(9, 0, 0))]
        was = dict(R._OPEN)
        self.addCleanup(lambda: (R._OPEN.clear(), R._OPEN.update(was)))
        R._OPEN.clear()
        at_once = R.pick(b, 50.0, me, th, "relocate", rng=random.Random(4))
        R._OPEN.clear()                              # (as the first pick found it: its openness budget the same)
        R.PLAN.submit(b.id, "relocate", 50.0, R.pick_steps(b, 50.0, me, th, "relocate", rng=random.Random(4)))
        for _ in range(100):
            R.PLAN.run(0.0)                          # (one step a call)
        self.assertEqual(R.PLAN.take(b.id, "relocate", 50.1)[:2], at_once)

    def test_planner_keeps_to_its_time_and_order(self):
        ticks = iter(range(1000))
        p = R.Planner(clock=lambda: next(ticks) * 0.001)       # (1 ms a look at the clock)
        ran = []

        def job(name, n):
            for i in range(n):
                ran.append(name)
                yield
            return (Vec(), name)
        p.submit("a", "rest", 2.0, job("a", 5))
        p.submit("b", "rest", 1.0, job("b", 5))      # (asked first: run first)
        p.run(0.0025)                                # (steps until 2.5 ms are spent: 1, 2 and 3 ms)
        self.assertEqual(ran, ["b", "b", "b"])
        self.assertEqual(sorted(p.pending()), ["a", "b"])
        for _ in range(20):
            p.run(0.0)
        self.assertEqual(p.take("b", "rest", 2.0)[:2], (Vec(), "b"))
        self.assertIsNone(p.take("a", "relocate", 2.0))   # (another mode's answer: dropped)
        self.assertNotIn("a", p.jobs)

    def test_old_or_other_life_answers_are_dropped(self):
        p = R.Planner()

        def done():
            return (Vec(1, 1, 0), "rest")
            yield
        p.submit(1, "rest", 10.0, done(), born=5.0)
        p.run(0.0)
        self.assertIsNone(p.take(1, "rest", 10.0 + R.RUN_PLAN_MAX_S + 0.1, born=5.0))
        p.submit(1, "rest", 10.0, done(), born=5.0)
        p.run(0.0)
        self.assertIsNone(p.take(1, "rest", 10.5, born=7.0))
        p.submit(1, "rest", 10.0, done(), born=5.0)
        p.run(0.0)
        self.assertEqual(p.take(1, "rest", 10.5, born=5.0)[:2], (Vec(1, 1, 0), "rest"))

    def test_a_routine_move_on_is_planned_and_taken(self):
        b, me, foe, snap = self.on_him(seen=False, spots=(HIDDEN, FAR_HIDDEN))
        b.per.beliefs[1] = Belief(Vec(14, 0, 0), Vec(), 50.0, False, "radar")
        decide(b, me, snap, 50.0)                         # (no spot yet: at once)
        self.assertEqual(R.PLAN.jobs, {})
        b._run["spot"] = Vec(*HIDDEN)                       # (resting by the near spot, 3 u off)
        b.per.beliefs[1] = Belief(Vec(11, 0, 0), Vec(-2, 0, 0), 51.0, False, "radar")   # (he pushes: relocate)
        self.assertEqual(decide(b, me, snap, 51.0), (R.GOAL, Vec(*HIDDEN)))   # (its spot kept while it is planned)
        self.assertEqual(R.PLAN.pending(), [b.id])
        for _ in range(100):
            R.PLAN.run(0.0)
        self.assertEqual(b._run["spot"], Vec(*HIDDEN))
        chose = decide(b, me, snap, 51.1)                 # (the next think takes the answer)
        self.assertEqual(b._run["mode"], "relocate")
        self.assertEqual(chose, (R.GOAL, Vec(*FAR_HIDDEN)))
        self.assertTrue(any("planned in" in n for n in b.notes), b.notes)

    def test_seen_it_breaks_at_once(self):
        b, me, foe, snap = self.on_him()
        self.assertEqual(decide(b, me, snap, 50.0), (R.GOAL, Vec(*HIDDEN)))
        self.assertEqual(R.PLAN.jobs, {})

    def test_its_spot_is_checked_at_its_own_pace(self):
        st, calls = {}, []
        orig = R._open_to
        R._open_to = lambda T, spot, pts: calls.append(spot) or False
        self.addCleanup(setattr, R, "_open_to", orig)
        spot, pts = Vec(1, 0, 0), [Vec(9, 0, 0)]
        R._spot_open(st, None, spot, pts, 10.0)
        R._spot_open(st, None, spot, pts, 10.0 + R.RUN_SPOT_CHECK_S * 0.9)
        self.assertEqual(len(calls), 1)
        R._spot_open(st, None, spot, pts, 10.0 + R.RUN_SPOT_CHECK_S * 1.1)
        self.assertEqual(len(calls), 2)
        R._spot_open(st, None, Vec(2, 0, 0), pts, 10.0 + R.RUN_SPOT_CHECK_S * 1.2)    # (a new spot: at once)
        R._spot_open(st, None, Vec(2, 0, 0), pts + [Vec(0, 9, 0)], 10.0 + R.RUN_SPOT_CHECK_S * 1.3)   # (a new man)
        self.assertEqual(len(calls), 4)

    def test_an_exposed_spot_is_left_at_once(self):
        b, me, foe, snap = self.on_him(seen=False, spots=(HIDDEN, FAR_HIDDEN))
        b.per.beliefs[1] = Belief(Vec(14, 0, 0), Vec(), 50.0, False, "radar")
        decide(b, me, snap, 50.0)
        b._run["spot"] = Vec(*OPEN)                         # (a spot in his line: urgent)
        b._run.pop("open_chk", None)
        chose = decide(b, me, snap, 50.05)
        self.assertNotEqual(chose[1], Vec(*OPEN))
        self.assertEqual(R.PLAN.jobs, {})

class ActTests(Base):
    def old_rules(self):
        """(v9) the runner as it was before shooting back (RUN_SHOOT_BACK off): these tests keep that behaviour"""
        R.RUN_SHOOT_BACK, was = False, R.RUN_SHOOT_BACK
        self.addCleanup(setattr, R, "RUN_SHOOT_BACK", was)

    def test_never_a_shot_or_melee(self):
        self.old_rules()
        b, me, foe, snap = self.on_him()
        b.goal = (R.GOAL, Vec(1.0, 0.0, 0.0))
        act = Action(fire=True, grenade=True, melee=True, zoom=1)
        R.runner_act(b, me, act, 50.0, snap)
        self.assertFalse(act.fire or act.grenade or act.melee)
        self.assertEqual(act.zoom, 0)

    def test_no_grenade_while_it_runs(self):
        # (v7, the owner: "Remove or turn off the grenade while running away")
        self.assertFalse(R.RUN_NADES)
        b, me, foe, snap = self.on_him()
        decide(b, me, snap, 50.0)
        b.per.visible_enemies = lambda: []
        b.per.beliefs[1] = Belief(Vec(10, 0, 0), Vec(), 50.5, False, "radar")
        b.per.attacker_id = None
        decide(b, me, snap, 50.5)                                   # his line broken
        for t in (50.5, 50.62, 51.0):
            act = Action(forward=1.0, yaw=math.pi, grenade=True)
            R.runner_act(b, me, act, t, snap)
            self.assertFalse(act.grenade)
            self.assertNotEqual(act.pitch, R.RUN_NADE_PITCH)

    def test_a_grenade_between_as_it_breaks_his_line(self):
        R.RUN_NADES, was = True, R.RUN_NADES                        # (the toss, if turned back on)
        self.addCleanup(setattr, R, "RUN_NADES", was)
        b, me, foe, snap = self.on_him()
        decide(b, me, snap, 50.0)                                   # seen
        b.per.visible_enemies = lambda: []
        b.per.beliefs[1] = Belief(Vec(10, 0, 0), Vec(), 50.5, False, "radar")
        b.per.attacker_id = None
        decide(b, me, snap, 50.5)                                   # his line broken
        act = Action(forward=1.0, yaw=math.pi)
        R.runner_act(b, me, act, 50.5, snap)
        self.assertFalse(act.grenade)                               # (turning to him first)
        self.assertAlmostEqual(act.yaw, 0.0)
        self.assertEqual(act.pitch, R.RUN_NADE_PITCH)
        self.assertAlmostEqual(act.forward, -1.0, places=6)         # (still walking the same way)
        act = Action(forward=1.0, yaw=math.pi)
        R.runner_act(b, me, act, 50.5 + R.RUN_NADE_TURN, snap)
        self.assertTrue(act.grenade)
        act = Action(yaw=math.pi)
        R.runner_act(b, me, act, 51.0, snap)
        self.assertFalse(act.grenade)                               # (one only)

    def test_head_down_with_its_back_to_him(self):
        self.old_rules()
        b, me, foe, snap = self.on_him()
        b.goal = (R.GOAL, Vec(-10.0, 0.0, 0.0))
        act = Action(yaw=math.pi, pitch=0.0)                        # (running west, he is east)
        R.runner_act(b, me, act, 50.0, snap)
        self.assertEqual(act.pitch, R.RUN_LOOK_DOWN)
        act = Action(yaw=0.0, pitch=0.0)                            # (facing him)
        R.runner_act(b, me, act, 50.0, snap)
        self.assertEqual(act.pitch, 0.0)

    def test_crouched_on_its_spot_and_not_on_the_run(self):
        self.old_rules()
        b, me, foe, snap = self.on_him()
        b.goal = (R.GOAL, me.pos)
        act = Action(forward=1.0)
        R.runner_act(b, me, act, 50.0, snap)
        self.assertTrue(act.crouch)
        b.goal = (R.GOAL, Vec(-10.0, 0.0, 0.0))
        b._run["last_seen"] = 50.0
        act = Action(forward=1.0, crouch=True)
        R.runner_act(b, me, act, 50.0, snap)
        self.assertFalse(act.crouch)                                # (seen just now: run, not crawl)
        b._run["last_seen"] = 40.0
        act = Action(forward=1.0)
        R.runner_act(b, me, act, 50.0, snap)
        self.assertTrue(act.crouch)                                 # (unseen, he is near, thin cover: crouch-walk)

    def test_in_his_sight_it_never_slows_or_crouches(self):
        b, me, foe, snap = self.on_him()
        b.goal = (R.GOAL, me.pos)
        b._run["last_seen"] = 50.0
        act = Action(forward=1.0)
        R.runner_act(b, me, act, 50.2, snap)
        self.assertFalse(act.crouch)
        self.assertEqual(act.forward, 1.0)

    def test_in_his_sight_it_turns_its_back_and_runs(self):
        self.old_rules()
        b, me, foe, snap = self.on_him()
        b.goal = (R.GOAL, Vec(-10.0, 0.0, 0.0))
        b._run["last_seen"] = 50.0
        yaw, f, st = 0.0, -1.0, 0.0                                  # (a retreat in view: aim on him, walking back)
        for i in range(8):
            act = Action(yaw=yaw, forward=f, strafe=st)
            R.runner_act(b, me, act, 50.1, snap)
            world = act.yaw + math.atan2(act.strafe, act.forward)
            self.assertAlmostEqual(math.cos(world), -1.0, places=6)  # (always walking west, away from him)
            self.assertLessEqual(abs((act.yaw - yaw + math.pi) % (2 * math.pi) - math.pi), R.RUN_TURN_STEP + 1e-9)
            yaw, f, st = act.yaw, act.forward, act.strafe
        self.assertAlmostEqual(abs(yaw), math.pi, places=6)
        self.assertAlmostEqual(f, 1.0, places=6)                    # (facing the run: full ahead)
        self.assertEqual(st, 0.0)
        self.assertEqual(act.pitch, R.RUN_LOOK_DOWN)                # (its back to him: head down)

    def test_abilities(self):
        self.old_rules()
        b, me, foe, snap = self.on_him()
        b._run["last_seen"] = 50.0
        b._run["t"] = 50.2
        b.goal = (R.GOAL, Vec(1.0, 0.0, 0.0))
        self.assertEqual(R.runner_ability(b, "sprint", me, {"seen": [foe]})[0], "sprint")
        self.assertEqual(R.runner_ability(b, "evade", me, {"seen": [foe]})[1:3], ("dash", Vec(1.0, 0.0, 0.0)))
        self.assertEqual(R.runner_ability(b, "hologram", me, {"seen": [foe]})[2], foe.pos)
        self.assertIs(R.runner_ability(b, "armor_lock", me, {"seen": [foe]}), False)
        self.assertEqual(R.runner_ability(b, "armor_lock", me, {"nade": Vec(4.5, 0, 0)})[0], "armor_lock")
        b.goal = (R.GOAL, me.pos)
        self.assertIs(R.runner_ability(b, "sprint", me, {}), False)               # (on its spot: still)
        b._run["t"] = 52.0                                                          # (his line broken 2 s ago)
        self.assertEqual(R.runner_ability(b, "active_camo", me, {"push_at": Vec(10, 0, 0), "seen": []})[0],
                         "active_camo")
        self.assertIsNone(R.runner_ability(b, "drop_shield", me, {}))             # (the usual rules)
        R.RUNNER = False
        self.assertIsNone(R.runner_ability(b, "sprint", me, {}))


class LearnTests(Base):
    def test_seconds_death_and_a_life(self):
        b, me, foe, snap = self.on_him()
        R._STORE = None
        b.__dict__.pop("_run")
        for i in range(11):
            R.runner_tick(b, me, 100.0 + 0.5 * i)
        dead = PlayerState(0, 0, "me", me.pos)
        dead.alive = False
        R.runner_tick(b, dead, 106.0)
        lay = R._layout(b)
        s, d = lay["cells"][R.cell_key(me.pos)]
        self.assertAlmostEqual(s, 5.0, places=1)
        self.assertEqual(d, 1)
        self.assertEqual(lay["lives"], [5.0])                       # (born to its last tick alive)
        self.assertGreater(R.danger(lay, me.pos), R.danger(lay, Vec(40, 40, 0)))

    def test_an_escape(self):
        b, me, foe, snap = self.on_him()
        decide(b, me, snap, 50.0)                               # spotted: an escape to the hidden spot starts
        key = R.cell_key(Vec(*HIDDEN))
        t = 50.5
        while t < 50.0 + R.RUN_ESCAPED_S + 0.1:
            R.runner_tick(b, me, t)
            t += 0.5
        R.runner_tick(b, me, t)
        self.assertEqual(R._layout(b)["escapes"][key], [1, 1])

    def test_a_death_by_a_gap_or_a_respawn(self):
        b, me, foe, snap = self.on_him()
        decide(b, me, snap, 50.0)                               # an escape starts
        R.runner_tick(b, me, 50.5)
        R.runner_tick(b, me, 55.0)                              # (no ticks while dead: 4.5 s later, alive)
        lay = R._layout(b)
        self.assertEqual(lay["cells"][R.cell_key(me.pos)][1], 1)
        self.assertEqual(lay["escapes"][R.cell_key(Vec(*HIDDEN))], [1, 0])
        self.assertEqual(len(lay["lives"]), 1)
        R.runner_tick(b, me, 55.5)
        away = PlayerState(0, 0, "me", Vec(40.0, 0.0, 0.0))
        R.runner_tick(b, away, 55.6)                            # (a jump to a spawn between two ticks)
        self.assertEqual(len(lay["lives"]), 2)

    def test_saved_only_when_on(self):
        b, me, foe, snap = self.on_him()
        R.runner_tick(b, me, 50.0)
        R.runner_tick(b, me, 90.0)
        self.assertFalse((Path(R.STORE_DIR) / R.RUNNER_FILE).exists())
        R.SAVE = True
        R.runner_tick(b, me, 130.0)
        self.assertTrue((Path(R.STORE_DIR) / R.RUNNER_FILE).exists())


class ShadowTests(Base):
    """(v5) Fighting Experimental scores survive in the shadow: in its think flags, never acted on."""

    def test_one_shot_against_a_full_man_it_would_survive(self):
        R.RUNNER = False
        b, me, foe, snap = self.on_him(shield=0.0)
        chose = decide(b, me, snap, 50.0)
        f = b.last_flags
        self.assertNotEqual(chose[0], R.GOAL)                        # (observed only: it does as its rules say)
        self.assertEqual((f["sv_mine"], f["sv_his"]), (0.0, 1.0))
        self.assertGreaterEqual(f["survive"], 4.0)                   # (2 + 1 + 1 one shot)
        self.assertIn("sv_top", f)

    def test_full_against_a_hurt_man_it_would_not(self):
        R.RUNNER = False
        b, me, foe, snap = self.on_him(shield=1.0)
        foe.shield = 0.2
        decide(b, me, snap, 50.0)
        self.assertLess(b.last_flags["survive"], 1.0)
        self.assertFalse(b.last_flags["sv_top"])

    def test_not_for_the_runner_or_noble(self):
        b, me, foe, snap = self.on_him()                             # (the switch on: it runs, no shadow)
        decide(b, me, snap, 50.0)
        self.assertNotIn("survive", b.last_flags)
        R.RUNNER = False
        b, me, foe, snap = self.on_him(tier="noble")
        decide(b, me, snap, 50.0)
        self.assertNotIn("survive", b.last_flags)


class HookTests(unittest.TestCase):
    def test_hooks(self):
        bot = (ROOT / "brain" / "bot.py").read_text(encoding="utf-8")
        eq = (ROOT / "brain" / "equipment.py").read_text(encoding="utf-8")
        self.assertIn("experimental_runner.runner_tick(s, me0, now)", bot)
        self.assertIn("experimental_runner.runner_act(s, me, act, now, snap)", bot)
        self.assertLess(bot.index("experimental.one_shot_out("), bot.index("experimental_runner.runner_scores("))
        self.assertIn("run = experimental_runner.runner_ability(bot, k, me, x)", eq)
        self.assertIn("experimental_runner.shadow_survive(s, now, me, snap, scores, seen)", bot)
        self.assertLess(bot.index("        s.last_flags = dict("), bot.index("experimental_runner.shadow_survive("))
        self.assertIn('elif kind in ("retreat", "survive"):', bot)
        self.assertIn('pre = kind not in ("retreat", "survive") and s.prenade(', bot)
        live = (ROOT / "tools" / "live_bots.py").read_text(encoding="utf-8")
        self.assertIn("experimental_runner.RUNNER = experimental_runner.switch_on()", live)

    def test_off_unless_the_brain_sets_it(self):
        import importlib
        fresh = importlib.reload(R)
        try:
            self.assertFalse(fresh.RUNNER)                      # (the owner's file is the live brain's to read)
        finally:
            importlib.reload(R)



class ShootBackTests(Base):
    """(v9, the owner: "Turn on their ability to shoot back now") in his view it shoots back on its way."""

    def test_on_by_default(self):
        self.assertTrue(R.RUN_SHOOT_BACK)

    def test_in_his_view_its_trigger_stays(self):
        b, me, foe, snap = self.on_him()
        b.goal = (R.GOAL, Vec(-10.0, 0.0, 0.0))
        b._run["last_seen"] = 50.0
        act = Action(yaw=0.0, forward=-1.0, fire=True, melee=True, grenade=True, sprint=True, crouch=True)
        R.runner_act(b, me, act, 50.1, snap)
        self.assertTrue(act.fire and act.melee)
        self.assertFalse(act.grenade or act.sprint or act.crouch)      # (no grenade while it runs; the gun up)
        self.assertEqual(act.yaw, 0.0)                                 # (faced to him, not its back)
        self.assertEqual(act.forward, -1.0)                            # (its walk as Bot.act made it)

    def test_out_of_his_view_it_runs_as_before(self):
        b, me, foe, snap = self.on_him()
        b.goal = (R.GOAL, Vec(-10.0, 0.0, 0.0))
        b.per.visible_enemies = lambda: []
        act = Action(yaw=0.0, forward=-1.0, fire=True)
        R.runner_act(b, me, act, 50.1, snap)
        self.assertFalse(act.fire)

    def test_no_sprint_while_it_shoots_back(self):
        b, me, foe, snap = self.on_him()
        b._run["last_seen"], b._run["t"] = 50.0, 50.2
        b.goal = (R.GOAL, Vec(1.0, 0.0, 0.0))
        self.assertIs(R.runner_ability(b, "sprint", me, {"seen": [foe]}), False)
        b.per.visible_enemies = lambda: []
        self.assertEqual(R.runner_ability(b, "sprint", me, {"seen": [foe]})[0], "sprint")

    def test_not_a_runner_not_at_all(self):
        R.RUNNER, was = False, R.RUNNER
        self.addCleanup(setattr, R, "RUNNER", was)
        b, me, foe, snap = self.on_him()
        b.goal = (R.GOAL, Vec(-10.0, 0.0, 0.0))
        self.assertFalse(R.shoots_back(b))

    def test_bot_walks_it_as_a_retreat_in_view(self):
        src = (Path(__file__).resolve().parents[1] / "brain" / "bot.py").read_text(encoding="utf-8")
        self.assertIn('elif (kind == "retreat" or (kind == "survive" and experimental_runner.shoots_back(s))) '
                      'and s.per.visible_enemies():', src)


if __name__ == "__main__":
    unittest.main()
