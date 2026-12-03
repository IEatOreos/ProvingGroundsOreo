"""(custom, Dec 2) Carrier priority, carry escorts and pack-leader escorts (docs/CARRIER_PRIORITY_ESCORTS_DESIGN.md).
The owner: "Make the lower level bots have priority to carry bomb. or carry the flag if within a medium sized range"
(20 u); "if the enemy flag is pulled and your teammate is carrying it or dies with it, majority of the team becomes
runners or escorts"; "if a bot has the pack trait, and one is the leader, make the leader an escort or runner"."""
import random
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace

sys.path[:0] = [str(Path(__file__).resolve().parents[1]), str(Path(__file__).resolve().parent)]
from brain import profiles                                  # noqa: E402
from brain.scaling import profile as scaling_profile       # noqa: E402
from brain.bot import Bot, Order, CARRY_R, CARRY_YIELD_S   # noqa: E402
from brain.core import FlagState, PlayerState, Snapshot, Vec   # noqa: E402
from test_ctf_defender import RED, BLUE, director           # noqa: E402
from test_legendary_power_fetch import participant          # noqa: E402


def prof(tier):
    return scaling_profile(1.0, "rusher", random.Random(1)) if tier == "scaling" else \
        profiles.make_profile(tier, "rusher", random.Random(1))


def player(pid, team, pos, flag=False, vehicle=-1):
    return PlayerState(pid, team, f"p{pid}", pos, weapon="dmr", weapons=["dmr"], ammo=[45], mag=[15],
                       has_flag=flag, vehicle=vehicle)


class PriorityTests(unittest.TestCase):
    def test_lowest_carries_first(self):
        order = ["average", "strong", "top", "mythic", "demon"]
        ranks = [profiles.carry_priority(prof(t)) for t in order]
        self.assertEqual(ranks, sorted(ranks))
        self.assertEqual(len(set(ranks)), len(ranks))
        for t in ("blind", "tactician", "scaling"):
            self.assertEqual(profiles.carry_priority(prof(t)), profiles.carry_priority(prof("strong")), t)
        self.assertEqual(profiles.carry_priority(prof("noble")), profiles.carry_priority(prof("demon")))
        self.assertIsNone(profiles.carry_priority(prof("novice")))


class DirectorCarrySlotTests(unittest.TestCase):
    def assigned(self, tiers, dists, slots=None):
        d = director()
        entries = [participant(t, x, pid=i) for i, (t, x) in enumerate(zip(tiers, dists))]
        bots = [b for b, _ in entries]
        for b in bots:
            b.order, b.via_left = Order("mid", Vec(50, 0, 0)), []
            b.set_order = lambda order, sure=False, b=b: setattr(b, "order", order)
        d.bots, d.roles = {b.id: b for b in bots}, {}
        d.event = lambda *a: None
        d.enemy_vehicles = lambda *a: []
        d.pick_route = lambda *a, **k: ()
        d.role_slots = lambda *a: slots or [("runner", Vec(), "carry")] + [("mid", Vec(50, 0, 0), "aggression")] * 9
        for name in ("backup_orders", "power_runs", "vehicle_orders", "infantry_patrol_orders", "pair_orders",
                     "ctf_squads", "pack_groups", "kd_orders"):
            setattr(d, name, lambda *a: [])
        snap = Snapshot(100, [p for _, p in entries], flags={}, mode="assault")
        d.assign_roles(100, snap)
        return [b.order.role for b in bots], bots

    def test_in_range_the_lowest_tier_carries_not_the_nearest(self):
        roles, _ = self.assigned(["demon", "top", "average"], [1, 3, 15])
        self.assertEqual(roles, ["mid", "mid", "runner"])
        roles, _ = self.assigned(["demon", "strong", "top"], [1, 18, 2])
        self.assertEqual(roles, ["mid", "runner", "mid"])

    def test_out_of_range_the_nearest_as_before(self):
        # the Normal is past 20 u: the Demon on it carries
        roles, _ = self.assigned(["demon", "average"], [1, CARRY_R + 5])
        self.assertEqual(roles, ["runner", "mid"])

    def test_easy_is_never_given_the_carry(self):
        roles, _ = self.assigned(["demon", "novice"], [5, 1])
        self.assertEqual(roles[0], "runner")

    def test_ranks_shared_with_the_bots(self):
        _, bots = self.assigned(["demon", "average"], [1, 3])
        self.assertEqual(bots[0].carry_ranks[1], profiles.carry_priority(bots[1].p))


def yielder(tier, pid=0):
    b = Bot.__new__(Bot)
    b.id, b.p = pid, prof(tier)
    return b


class YieldTests(unittest.TestCase):
    def setUp(self):
        self.flag = Vec(100, 0, 0)

    def snap(self, mates, me_at=Vec(98, 0, 0)):
        me = player(0, 0, me_at)
        flags = {0: FlagState(0, RED, RED), 1: FlagState(1, BLUE, self.flag)}
        return Snapshot(100, [me] + mates, flags=flags, mode="ctf"), me

    def ranks(self, **tiers):
        return {int(k[1:]): profiles.carry_priority(prof(t)) for k, t in tiers.items()}

    def test_yields_to_a_lower_bot_in_range(self):
        b = yielder("demon")
        b.carry_ranks = self.ranks(p0="demon", p1="average")
        snap, me = self.snap([player(1, 0, Vec(90, 0, 0))])
        self.assertEqual(Bot.carry_spot(me, snap), self.flag)
        self.assertTrue(b.carry_yield(100, me, snap, self.flag))

    def test_no_yield_without_a_lower_bot_in_range(self):
        b = yielder("demon")
        b.carry_ranks = self.ranks(p0="demon", p1="average", p2="demon")
        for mate in (player(1, 0, Vec(100 - CARRY_R - 2, 0, 0)),          # too far
                     player(1, 0, Vec(95, 0, 0), vehicle=5),               # in a vehicle
                     player(1, 1, Vec(95, 0, 0)),                          # the other team
                     player(2, 0, Vec(95, 0, 0)),                          # the same tier
                     player(3, 0, Vec(95, 0, 0))):                         # a person (no rank)
            b.yield_at = None
            snap, me = self.snap([mate])
            self.assertFalse(b.carry_yield(100, me, snap, self.flag), mate)
        dead = player(1, 0, Vec(95, 0, 0))
        dead.alive = False
        snap, me = self.snap([dead])
        self.assertFalse(b.carry_yield(100, me, snap, self.flag))

    def test_easy_never_yields_and_is_never_yielded_to(self):
        b = yielder("novice")
        b.carry_ranks = self.ranks(p0="novice", p1="average")
        snap, me = self.snap([player(1, 0, Vec(95, 0, 0))])
        self.assertFalse(b.carry_yield(100, me, snap, self.flag))
        b = yielder("demon")
        b.carry_ranks = self.ranks(p0="demon", p1="novice")
        self.assertFalse(b.carry_yield(100, me, snap, self.flag))

    def test_the_yield_ends_after_its_time(self):
        b = yielder("top")
        b.carry_ranks = self.ranks(p0="top", p1="strong")
        snap, me = self.snap([player(1, 0, Vec(95, 0, 0))])
        self.assertTrue(b.carry_yield(100, me, snap, self.flag))
        self.assertTrue(b.carry_yield(100 + CARRY_YIELD_S - 0.5, me, snap, self.flag))
        self.assertFalse(b.carry_yield(100 + CARRY_YIELD_S + 0.5, me, snap, self.flag))
        # a new pickup somewhere else: a new yield
        self.assertTrue(b.carry_yield(200, me, snap, self.flag + Vec(0, 3, 0)))

    def test_far_from_it_no_yield_and_no_clock(self):
        b = yielder("top")
        b.carry_ranks = self.ranks(p0="top", p1="strong")
        snap, me = self.snap([player(1, 0, Vec(95, 0, 0))], me_at=Vec(40, 0, 0))
        self.assertFalse(b.carry_yield(100, me, snap, self.flag))
        self.assertIsNone(getattr(b, "yield_at", None))

    def test_carry_spot(self):
        snap, me = self.snap([])
        snap.flags[1].state = "carried"
        self.assertIsNone(Bot.carry_spot(me, snap))
        bomb = Vec(10, 0, 0)
        a = Snapshot(1, [me], mode="assault", obj_items=[{"pos": bomb, "carrier": None}])
        self.assertEqual(Bot.carry_spot(me, a), bomb)
        a.obj_items[0]["armed"] = 0           # armed: a disarm, not a carry
        self.assertIsNone(Bot.carry_spot(me, a))
        inv = Snapshot(1, [me], mode="invasion", inv_attackers=0, inv_core=bomb)
        self.assertEqual(Bot.carry_spot(me, inv), bomb)
        inv.inv_armed = True
        self.assertIsNone(Bot.carry_spot(me, inv))


def carrying(n, carrier_id=99, ours="home", bots=()):
    car = player(carrier_id, 0, Vec(60, 0, 0), flag=True)
    flags = {0: FlagState(0, RED, RED if ours == "home" else Vec(70, 0, 0), ours, carrier=7 if ours == "carried" else -1),
             1: FlagState(1, BLUE, Vec(60, 0, 0), "carried", carrier=carrier_id)}
    mates = [player(10 + i, 0, Vec(i, 0, 0)) for i in range(n - 1)]
    return Snapshot(100, [car] + mates, flags=flags, mode="ctf")


def dropped(n):
    flags = {0: FlagState(0, RED, RED), 1: FlagState(1, BLUE, Vec(70, 0, 0), "dropped")}
    return Snapshot(100, [player(10 + i, 0, Vec(i, 0, 0)) for i in range(n)], flags=flags, mode="ctf")


def count(slots, role):
    return sum(1 for sl in slots if sl[0] == role)


class EscortCountTests(unittest.TestCase):
    def test_carrying_majority_escorts(self):
        # (a person carrying: every bot can escort) team of n: carrier + escorts = more than half, at least as before
        for n, esc in ((4, 2), (6, 3), (8, 4), (10, 5), (12, 6)):
            slots = director().role_slots(100, carrying(n), n)
            self.assertEqual(count(slots, "escort"), esc, n)
            self.assertEqual(count(slots, "screen"), 1, n)

    def test_carrying_escort_fit(self):
        slots = director().role_slots(100, carrying(8), 8)
        self.assertEqual({sl[2] for sl in slots if sl[0] == "escort"}, {"carry_escort"})

    def test_dropped_majority_runners_and_escorts(self):
        for n, total in ((4, 3), (6, 4), (8, 5), (10, 6)):
            slots = director().role_slots(100, dropped(n), n)
            self.assertGreaterEqual(count(slots, "escort"), 2, n)
            self.assertEqual(count(slots, "runner") + count(slots, "escort"), max(total, count(slots, "runner") + 2), n)
            self.assertEqual({sl[2] for sl in slots if sl[0] == "runner"}, {"carry"})
            self.assertEqual({sl[2] for sl in slots if sl[0] == "escort"}, {"carry_escort"})

    def test_home_flag_run_unchanged_counts(self):
        flags = {0: FlagState(0, RED, RED), 1: FlagState(1, BLUE, BLUE)}
        snap = Snapshot(100, [player(10 + i, 0, Vec(i, 0, 0)) for i in range(8)], flags=flags, mode="ctf")
        slots = director().role_slots(100, snap, 8)
        self.assertEqual(count(slots, "escort"), 2)
        self.assertEqual({sl[2] for sl in slots if sl[0] == "escort"}, {"high_tier"})

    def test_standoff_unchanged(self):
        """Both flags out: everyone but one escort gets ours back (the owner's #3)."""
        snap = carrying(8, ours="carried")
        snap.players.append(player(7, 1, Vec(70, 0, 0), flag=True))
        slots = director().role_slots(100, snap, 8)
        self.assertEqual(count(slots, "escort"), 1)
        self.assertEqual([sl[2] for sl in slots if sl[0] == "escort"], ["aggression"])


class EscortPickTests(unittest.TestCase):
    def assigned(self, tiers, dists, fit, packs=None):
        d = director()
        entries = [participant(t, x, pid=i) for i, (t, x) in enumerate(zip(tiers, dists))]
        bots = [b for b, _ in entries]
        for b in bots:
            b.order, b.via_left = Order("mid", Vec(50, 0, 0)), []
            b.set_order = lambda order, sure=False, b=b: setattr(b, "order", order)
        d.bots, d.roles = {b.id: b for b in bots}, {}
        d.packs = packs or {}
        d.event = lambda *a: None
        d.role_slots = lambda *a: [("escort", Vec(), fit)] + [("mid", Vec(50, 0, 0), "aggression")] * 9
        for name in ("backup_orders", "power_runs", "vehicle_orders", "infantry_patrol_orders", "pair_orders",
                     "ctf_squads", "pack_groups", "kd_orders"):
            setattr(d, name, lambda *a: [])
        snap = Snapshot(100, [p for _, p in entries], flags={}, mode="ctf")
        d.assign_roles(100, snap)
        return [b.order.role for b in bots]

    def test_a_stronger_bot_escorts_at_the_same_distance(self):
        self.assertEqual(self.assigned(["average", "demon"], [5, 5], "carry_escort"), ["mid", "escort"])
        self.assertEqual(self.assigned(["average", "demon"], [5, 5], "high_tier"), ["mid", "escort"])

    def test_distance_still_counts(self):
        self.assertEqual(self.assigned(["average", "demon"], [2, 60], "carry_escort"), ["escort", "mid"])

    def test_a_pack_leader_escorts_first(self):
        # bot 1 (a Mythic, far) leads bot 9's pack: it takes the escort, so its followers come along
        roles = self.assigned(["demon", "mythic"], [2, 60], "carry_escort", packs={9: 1})
        self.assertEqual(roles, ["mid", "escort"])
        # the home run's escorts: no pack-leader rule
        roles = self.assigned(["demon", "mythic"], [2, 60], "high_tier", packs={9: 1})
        self.assertEqual(roles, ["escort", "mid"])


if __name__ == "__main__":
    unittest.main()
