"""(custom, Nov 29) Packhunter and KD Warrior: the play layers over a Mythic's, Demon's or Noble's style (brain/profiles.py
roll_squad_style; brain/director.py pack_groups, kd_orders, power_runs; brain/bot.py may_drive, seat_ok, slayer_post).
The owner: "a personality for a noble or demon bot where like to roam together or follow another bot of the same
difficulty, or me", "a KD personality where they only go to hotspots and stay there"; "All clan memebers get
packhunter, all mythics and demons a nobles without a clan have an 80% chance to get packhunter, or a 20% chance to get
KD Warrior"."""
import random
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from brain import profiles  # noqa: E402
from brain.bot import Bot  # noqa: E402
from brain.core import PlayerState, Snapshot, Vec  # noqa: E402
from brain.director import Director, Order, PACK_R  # noqa: E402
from brain.profiles import KD_WARRIOR, PACKHUNTER, make_profile, roll_squad_style  # noqa: E402

SPOTS = [Vec(0, 0, 0), Vec(30, 0, 0), Vec(60, 0, 0)]


def prof(tier, style=None):
    p = make_profile(tier, "rusher", random.Random(1))
    return p if style is None else profiles.replace(p, squad_style=style)


class FakeBot:
    def __init__(s, i, p):
        s.id, s.p, s.order = i, p, Order("free")

    def set_order(s, o, sure=False):
        s.order = o


def director(bots, people=(), mode="slayer", pack_leader=""):
    """bots: [(id, profile, pos)], people: [(id, name, pos)], all on team 0; an enemy far off."""
    d = Director.__new__(Director)
    d.team = d.side = 0
    d.map = {"flags": {}, "positions": list(SPOTS)}
    d.events, d.roles = [], {}
    d.pack_leader = pack_leader
    d.bots = {i: FakeBot(i, p) for i, p, _ in bots}
    players = [PlayerState(i, 0, f"b{i}", q) for i, _, q in bots]
    players += [PlayerState(i, 0, n, q, is_bot=False) for i, n, q in people]
    players.append(PlayerState(99, 1, "them", Vec(500, 0, 0)))
    snap = Snapshot(10.0, players, mode=mode)
    return d, snap


class Roll(unittest.TestCase):
    def test_who_gets_a_layer(self):
        for tier in ("demon", "noble", "mythic"):
            self.assertIn(roll_squad_style(prof(tier), "", random.Random(3)).squad_style, (PACKHUNTER, KD_WARRIOR))
        for tier in ("top", "strong", "average", "novice", "blind", "tactician"):
            self.assertIsNone(roll_squad_style(prof(tier), "", random.Random(3)).squad_style)

    def test_clan_always_packhunter_else_80_20(self):
        rng = random.Random(5)
        self.assertTrue(all(roll_squad_style(prof("demon"), "NBL", rng).squad_style == PACKHUNTER for _ in range(200)))
        got = [roll_squad_style(prof("noble"), "", rng).squad_style for _ in range(2000)]
        self.assertAlmostEqual(got.count(PACKHUNTER) / len(got), 0.8, delta=0.04)

    def test_aim_untouched(self):
        p = prof("demon")
        q = roll_squad_style(p, "", random.Random(1))
        self.assertEqual(profiles.replace(q, squad_style=None), p)


class Packhunter(unittest.TestCase):
    def test_follows_the_nearest_top_bot_in_range(self):
        d, snap = director([(1, prof("demon", PACKHUNTER), Vec(0, 0, 0)), (2, prof("noble", PACKHUNTER), Vec(10, 0, 0)),
                            (3, prof("demon", PACKHUNTER), Vec(PACK_R + 30, 0, 0))])
        got = d.pack_groups(10.0, snap, list(d.bots.values()))
        self.assertEqual(d.packs, {1: 2})                   # (2 leads now; 3 has nobody in range)
        self.assertEqual([b.id for b in got], [1])
        o = d.bots[1].order
        self.assertEqual((o.role, o.target, d.roles[1]), ("escort", 2, "escort"))
        self.assertTrue(any(e[1] == "pack" for e in d.events))

    def test_never_two_following_each_other(self):
        d, snap = director([(1, prof("demon", PACKHUNTER), Vec(0, 0, 0)), (2, prof("demon", PACKHUNTER), Vec(3, 0, 0))])
        for t in (10.0, 12.0, 14.0):
            d.pack_groups(t, snap, list(d.bots.values()))
            self.assertEqual(len(d.packs), 1)
            f, l = next(iter(d.packs.items()))
            self.assertNotIn(l, d.packs)

    def test_cap_of_three(self):
        bots = [(1, prof("noble", PACKHUNTER), Vec(0, 0, 0))] + \
               [(i, prof("demon", PACKHUNTER), Vec(i, 1, 0)) for i in (2, 3, 4, 5)]
        d, snap = director(bots, people=[(50, "Owner", Vec(1, 0, 0))])
        d.pack_groups(10.0, snap, list(d.bots.values()))
        leaders = list(d.packs.values())
        self.assertTrue(all(leaders.count(l) <= 2 for l in leaders))

    def test_the_owner_by_name(self):
        bots = [(1, prof("demon", PACKHUNTER), Vec(0, 0, 0))]
        d, snap = director(bots, people=[(50, "Friend", Vec(2, 0, 0)), (51, "Owner", Vec(6, 0, 0))], pack_leader="owner")
        d.pack_groups(10.0, snap, list(d.bots.values()))
        self.assertEqual(d.packs, {1: 51})
        d, snap = director(bots, people=[(50, "Friend", Vec(2, 0, 0))], pack_leader="owner")
        d.pack_groups(10.0, snap, list(d.bots.values()))
        self.assertEqual(d.packs, {})                       # (named: a friend is no leader)
        d, snap = director(bots, people=[(50, "Friend", Vec(2, 0, 0))])
        d.pack_groups(10.0, snap, list(d.bots.values()))
        self.assertEqual(d.packs, {1: 50})                  # (no name set: any person on the team)

    def test_dropped_when_the_leader_dies_or_is_far(self):
        d, snap = director([(1, prof("demon", PACKHUNTER), Vec(0, 0, 0)), (2, prof("demon"), Vec(5, 0, 0))])
        d.pack_groups(10.0, snap, list(d.bots.values()))
        self.assertEqual(d.packs, {1: 2})
        snap.player(2).alive = False
        self.assertEqual(d.pack_groups(12.0, snap, list(d.bots.values())), [])
        self.assertEqual(d.packs, {})
        snap.player(2).alive = True
        d.pack_groups(14.0, snap, list(d.bots.values()))
        snap.player(2).pos = Vec(45, 0, 0)                  # (past SQUAD_KEEP_R)
        d.pack_groups(16.0, snap, list(d.bots.values()))
        self.assertEqual(d.packs, {})

    def test_not_in_ffa_firefight_nor_a_kd_leader(self):
        d, snap = director([(1, prof("demon", PACKHUNTER), Vec(0, 0, 0)), (2, prof("demon"), Vec(5, 0, 0))])
        d.ffa = True
        self.assertEqual(d.pack_groups(10.0, snap, list(d.bots.values())), [])
        d, snap = director([(1, prof("demon", PACKHUNTER), Vec(0, 0, 0)), (2, prof("demon"), Vec(5, 0, 0))],
                           mode="firefight")
        self.assertEqual(d.pack_groups(10.0, snap, list(d.bots.values())), [])
        d, snap = director([(1, prof("demon", PACKHUNTER), Vec(0, 0, 0)), (2, prof("demon", KD_WARRIOR), Vec(5, 0, 0))])
        self.assertEqual(d.pack_groups(10.0, snap, list(d.bots.values())), [])

    def test_no_demon_pair_with_a_layer(self):
        d, snap = director([(1, prof("demon", PACKHUNTER), Vec(0, 0, 0)), (2, prof("demon", KD_WARRIOR), Vec(5, 0, 0))])
        self.assertEqual(d.demon_pairs(list(d.bots.values())), [])
        d, snap = director([(1, prof("demon"), Vec(0, 0, 0)), (2, prof("demon"), Vec(5, 0, 0))])
        self.assertEqual(len(d.demon_pairs(list(d.bots.values()))), 1)     # (no layer: paired as before)


class KDWarrior(unittest.TestCase):
    def test_holds_the_nearest_free_hot_spot(self):
        d, snap = director([(1, prof("demon", KD_WARRIOR), Vec(28, 0, 0)), (2, prof("noble", KD_WARRIOR), Vec(31, 0, 0))])
        got = d.kd_orders(10.0, snap, list(d.bots.values()))
        self.assertEqual(len(got), 2)
        self.assertEqual((d.bots[1].order.role, d.bots[1].order.point), ("mid", SPOTS[1]))
        self.assertNotEqual(d.bots[2].order.point, SPOTS[1])             # (never two on one spot)

    def test_dead_at_its_spot_another_one(self):
        d, snap = director([(1, prof("demon", KD_WARRIOR), Vec(30, 0, 0))])
        d.kd_orders(10.0, snap, list(d.bots.values()))
        self.assertEqual(d.bots[1].order.point, SPOTS[1])
        snap.player(1).alive = False
        d.kd_orders(12.0, snap, [])
        snap.player(1).alive, snap.player(1).pos = True, Vec(31, 0, 0)  # (respawned by it)
        d.kd_orders(14.0, snap, list(d.bots.values()))
        self.assertNotEqual(d.bots[1].order.point, SPOTS[1])

    def test_dead_away_from_it_back_to_it(self):
        d, snap = director([(1, prof("demon", KD_WARRIOR), Vec(30, 0, 0))])
        d.kd_orders(10.0, snap, list(d.bots.values()))
        snap.player(1).pos = Vec(50, 20, 0)
        d.kd_orders(12.0, snap, list(d.bots.values()))
        snap.player(1).alive = False
        d.kd_orders(14.0, snap, [])
        snap.player(1).alive = True
        d.kd_orders(16.0, snap, list(d.bots.values()))
        self.assertEqual(d.bots[1].order.point, SPOTS[1])

    def test_escort_at_most(self):
        d, snap = director([(1, prof("demon", KD_WARRIOR), Vec(30, 0, 0)), (2, prof("strong"), Vec(40, 0, 0))])
        snap.player(2).has_flag = True
        d.kd_orders(10.0, snap, list(d.bots.values()))
        self.assertEqual((d.bots[1].order.role, d.bots[1].order.target), ("escort", 2))
        snap.player(2).pos = Vec(80, 0, 0)                               # (too far: back to its spot)
        d.kd_orders(12.0, snap, list(d.bots.values()))
        self.assertEqual(d.bots[1].order.role, "mid")

    def test_no_blitz(self):
        d, snap = director([(1, prof("demon", KD_WARRIOR), Vec(30, 0, 0)), (2, prof("demon"), Vec(40, 0, 0))])
        self.assertEqual([b.id for b in d.blitz_team(snap)], [2])

    def test_its_seats(self):
        b = Bot.__new__(Bot)
        b.p = prof("demon", KD_WARRIOR)
        snap = Snapshot(1.0, [], mode="slayer")
        self.assertTrue(b.may_drive({"kind": "scorpion"}, snap))
        for k in ("warthog", "mongoose", "ghost", "banshee", "warthog_gauss"):
            self.assertFalse(b.may_drive({"kind": k}, snap), k)
        self.assertTrue(b.seat_ok({"kind": "warthog_gauss"}, "ride"))
        for k, seat in (("warthog", "ride"), ("warthog_gauss", "board"), ("falcon", "ride"), ("mongoose", "board")):
            self.assertFalse(b.seat_ok({"kind": k}, seat, True), (k, seat))
        self.assertLess(profiles.gunner_priority(b.p), profiles.gunner_priority(prof("demon")))

    def test_its_post_every_mode(self):
        b = Bot.__new__(Bot)
        b.p, b.order = prof("demon", KD_WARRIOR), Order("mid", SPOTS[2])
        for mode in ("ctf", "slayer", "king"):
            self.assertEqual(b.slayer_post(Snapshot(1.0, [], mode=mode)), SPOTS[2])
        b.p = prof("demon", PACKHUNTER)
        self.assertIsNone(b.slayer_post(Snapshot(1.0, [], mode="ctf")))


if __name__ == "__main__":
    unittest.main()
