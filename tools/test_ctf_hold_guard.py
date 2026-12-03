"""(custom, Nov 28) CTF's standoff at a hold spot. The owner: "if the flag carrier is at a flag hold position the team
will stop escorting and go back to playing normal"; asked: the rest get our flag back, "1 guard never a Noble Demon or
mythic", and the same when a person holds it. His Tempest Multi Flag (20261128-175137): both carriers sat at their hold
spots 60 u apart for 5 minutes, 4 of blue's other 6 bots within 6 u of theirs: a Demon its one escort, and its two Easy
bots running at their flag "where it is" (Director.straight_objective), in our own carrier's hands."""
import random
import sys
import unittest
from pathlib import Path

sys.path[:0] = [str(Path(__file__).resolve().parents[1]), str(Path(__file__).resolve().parent)]
from brain import profiles                                  # noqa: E402
from brain.bot import Order                                 # noqa: E402
from brain.core import FlagState, PlayerState, Snapshot, Vec   # noqa: E402
from brain.director import CARRY_MAJORITY, HOLD_AT_R, Director   # noqa: E402
from test_ctf_defender import RED, BLUE, director           # noqa: E402

HOLD = Vec(-5, 0, 0)             # our base's second hold (director(): holds[0][1:]), the post a carrier waits at


def player(pid, team, pos, flag=False):
    return PlayerState(pid, team, f"p{pid}", pos, weapon="dmr", weapons=["dmr"], ammo=[45], mag=[15], has_flag=flag)


def standoff(carrier_pos, carrier_id=99, ours_out=True):
    """Their flag in our carrier's hands at carrier_pos; ours carried by their man 7 (or home)."""
    car = player(carrier_id, 0, carrier_pos, flag=True)
    foe = player(7, 1, Vec(90, 0, 0), flag=ours_out)
    flags = {0: FlagState(0, RED, Vec(90, 0, 0) if ours_out else RED, "carried" if ours_out else "home",
                          carrier=7 if ours_out else -1),
             1: FlagState(1, BLUE, carrier_pos, "carried", carrier=carrier_id)}
    return Snapshot(100, [car, foe], flags=flags, mode="ctf"), car


def escorts(slots):
    return [sl for sl in slots if sl[0] == "escort"]


class HoldSlotsTests(unittest.TestCase):
    def test_at_the_hold_spot_one_guard_the_rest_hunt(self):
        for n in (2, 4, 6, 8):
            snap, _ = standoff(HOLD + Vec(2, 0, 0))
            slots = director().role_slots(100, snap, n)
            self.assertEqual([sl[2] for sl in escorts(slots)], ["guard"], n)
            self.assertGreaterEqual(sum(1 for sl in slots if sl[0] in ("hunter", "cutoff")), n - 1, n)

    def test_a_person_carrying_at_the_hold_spot_too(self):
        """The carrier is a person (no bot of ours has the flag): the same, one guard and the rest hunt."""
        snap, _ = standoff(RED + Vec(1, 1, 0), carrier_id=0)
        slots = director().role_slots(100, snap, 6)
        self.assertEqual(len(escorts(slots)), 1)
        self.assertEqual(escorts(slots)[0][2], "guard")

    def test_on_the_way_home_unchanged(self):
        """Still running home (30 u out): the standoff's escort as before, picked as before."""
        snap, _ = standoff(Vec(30, 0, 0))
        slots = director().role_slots(100, snap, 6)
        self.assertEqual([sl[2] for sl in escorts(slots)], ["aggression"])

    def test_no_standoff_no_guard(self):
        """Our flag home: no standoff, the carry play's escorts: since Dec 2 (carrier priority escorts) picked as
        "carry_escort", stronger first, while CARRY_MAJORITY is on; "aggression" as before with it off."""
        snap, _ = standoff(HOLD, ours_out=False)
        slots = director().role_slots(100, snap, 6)
        fit = "carry_escort" if CARRY_MAJORITY else "aggression"
        self.assertTrue(all(sl[2] == fit for sl in escorts(slots)))
        self.assertGreater(len(escorts(slots)), 1)

    def test_at_hold_spot_radius(self):
        d = director()
        snap, car = standoff(HOLD + Vec(HOLD_AT_R - 0.5, 0, 0))
        self.assertTrue(d.at_hold_spot(snap, car))
        snap, car = standoff(Vec(40, 0, 0))
        self.assertFalse(d.at_hold_spot(snap, car))


class GuardPickTests(unittest.TestCase):
    def assigned(self, tiers):
        """Bots of these tiers by the carrier's hold spot, one guard slot then hunters: each bot's role."""
        d = director()
        snap, car = standoff(HOLD)
        bots, players = [], []
        for i, t in enumerate(tiers, start=1):
            prof = profiles.make_profile(t, "rusher", random.Random(i))
            b = type("B", (), {})()
            b.id, b.p = i, prof
            b.urgent = b.pressing = lambda *a: False
            b.order, b.via_left = Order("mid", Vec(50, 0, 0)), []
            b.set_order = lambda order, sure=False, b=b: setattr(b, "order", order)
            bots.append(b)
            players.append(player(i, 0, HOLD + Vec(0, i, 0)))
        d.bots, d.roles = {b.id: b for b in bots}, {}
        d.event = lambda *a: None
        d.enemy_vehicles = lambda *a: []
        d.role_slots = lambda *a: [("escort", HOLD, "guard")] + [("hunter", Vec(90, 0, 0), "aggression")] * len(bots)
        for name in ("backup_orders", "power_runs", "vehicle_orders", "rider_calls", "ferry_orders", "vehicle_jobs",
                     "ctf_squads", "infantry_patrol_orders", "pair_orders"):
            setattr(d, name, lambda *a: None)
        snap = Snapshot(100, [car] + players + [p for p in snap.players if p.id == 7], flags=snap.flags, mode="ctf")
        d.assign_roles(100, snap)
        return [b.order.role for b in bots]

    def test_never_noble_demon_or_mythic(self):
        # the Demon, Noble and Mythic stand nearest; the Heroic guards
        self.assertEqual(self.assigned(["demon", "noble", "mythic", "strong"]), ["hunter", "hunter", "hunter", "escort"])

    def test_the_lowest_difficulty_first(self):
        self.assertEqual(self.assigned(["top", "average", "strong"]), ["hunter", "escort", "hunter"])

    def test_only_demons_left_no_guard(self):
        self.assertEqual(self.assigned(["demon", "noble", "mythic"]), ["hunter", "hunter", "hunter"])


class EasyBotsTests(unittest.TestCase):
    def test_easy_goes_for_our_flag_not_our_carrier(self):
        d = director()
        snap, _ = standoff(HOLD)
        self.assertEqual(d.straight_objective(snap), Vec(90, 0, 0))

    def test_easy_still_goes_for_their_flag_otherwise(self):
        d = director()
        snap, _ = standoff(HOLD)
        snap.flags[1] = FlagState(1, BLUE, BLUE)              # their flag home again, ours still out
        snap.players = [p for p in snap.players if not (p.team == 0 and p.has_flag)]
        self.assertEqual(d.straight_objective(snap), BLUE)


if __name__ == "__main__":
    unittest.main()
