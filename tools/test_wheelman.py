"""(custom, Nov 13) The Wheelman play style: always goes for a vehicle, a Warthog first, first in line for the team's
wheels and from farther, keeps its vehicle at a trip's end. The owner: "a personality that always wants to drive
warthogs ... call it wheelman", Demon and Easy kept as they are (no Demon at a Warthog's, Mongoose's or Ghost's wheel;
Easy never drives a person on a gun)."""
import random
import sys
import unittest
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "tools")]
from brain import profiles                                  # noqa: E402
from brain.bot import WHEEL_SEEK_R, Bot, Order              # noqa: E402
from brain.core import Action, PlayerState, Snapshot, Vec  # noqa: E402
from brain.director import Director                        # noqa: E402
import botctl                                              # noqa: E402

MAP = dict(name="h4_test", flags={0: Vec(100, 0, 0), 1: Vec(200, 0, 0)}, points={"mid": Vec(80, 0, 0)})


def bot(i, tier, style="wheelman"):
    b = Bot(i, 0, profiles.make_profile(tier, style, random.Random(i)), MAP)
    b.order = Order("mid", Vec(80, 0, 0))
    b.set_order = lambda order, b=b, **kw: setattr(b, "order", order)
    return b


def veh(h, kind, x, occupied=False, riders=0):
    return dict(handle=h, kind=kind, pos=(x, 0, 0), occupied=occupied, team=0, riders=riders, fwd=(1, 0, 0))


class ProfileTests(unittest.TestCase):
    def test_style(self):
        self.assertTrue(profiles.wheelman(profiles.make_profile("average", "wheelman", random.Random(1))))
        self.assertFalse(profiles.wheelman(profiles.make_profile("average", "flanker", random.Random(1))))
        p = lambda t: profiles.driver_priority(profiles.make_profile(t, "wheelman", random.Random(1)))
        for t in ("novice", "average", "strong", "top", "blind", "tactician"):
            self.assertEqual(p(t), -1, t)
        self.assertIsNone(p("demon"))
        self.assertEqual(profiles.driver_priority(profiles.make_profile("average", "rusher", random.Random(1))), 0)

    def test_no_demon_wheelman(self):
        # (Nov 14, owner: "bots that dont drive passenger vehicles cannot get wheelman") a Demon asked to be one is a
        # Flanker (the Wheelman's on-foot traits); every other difficulty keeps it
        d = profiles.make_profile("demon", "wheelman", random.Random(1))
        self.assertFalse(profiles.wheelman(d))
        self.assertEqual(d.personality, "flanker")
        # (Nov 18, owner: "Give mythic the same ruleset as demons") Mythic, like Demon, plays a Wheelman as a Flanker
        m = profiles.make_profile("mythic", "wheelman", random.Random(1))
        self.assertFalse(profiles.wheelman(m))
        self.assertEqual(m.personality, "flanker")
        self.assertIsNone(profiles.driver_priority(m))
        for t in ("novice", "average", "strong", "top", "blind", "tactician"):
            self.assertTrue(profiles.wheelman(profiles.make_profile(t, "wheelman", random.Random(1))), t)
        header = (ROOT / "native" / "bots_panel.h").read_text(encoding="utf-8", errors="replace")
        self.assertIn("#define HB_STYLE_WHEELMAN 7", header)
        # (Nov 20: Noble, a Demon; Dec 3: Experimental, Noble's base) the rule over two lines: its words, spaces aside
        self.assertIn("return !((tier == HB_TIER_DEMON || tier == HB_TIER_MYTHIC || tier == HB_TIER_NOBLE || "
                      "tier == HB_TIER_EXPERIMENTAL) && style == HB_STYLE_WHEELMAN);", " ".join(header.split()))

    def test_menus_and_not_dealt_to_any(self):
        self.assertEqual(botctl.STYLE_KEYS[-2:], ("wheelman", "any"))
        panel = (ROOT / "native" / "bots_panel.cpp").read_text(encoding="utf-8", errors="replace")
        self.assertIn('"sniper",\n                                            "wheelman", "any" };', panel)
        self.assertIn('"Wheelman", "Any style" };', panel)
        header = (ROOT / "native" / "bots_panel.h").read_text(encoding="utf-8", errors="replace")
        self.assertIn("#define HB_STYLE_ANY 8", header)
        self.assertIn("#define HB_STYLES 9", header)
        play = (ROOT / "tools" / "play.py").read_text(encoding="utf-8", errors="replace")
        self.assertIn('"rusher,flanker,camper,objector,spammer,grudger,sniper"', play)
        self.assertNotIn("wheelman", play)


class PickTests(unittest.TestCase):
    def pick(self, tier, vs, me_at=0.0, players=()):
        b = bot(0, tier)
        me = PlayerState(0, 0, "bot", Vec(me_at, 0, 0))
        snap = Snapshot(100, [me, *players], vehicles=vs, mode="slayer")
        v = b.wheel_pick(100, me, snap)
        return v and v["handle"]

    def test_warthog_first(self):
        self.assertEqual(self.pick("average", [veh(1, "ghost", 10), veh(2, "warthog", 30), veh(3, "mongoose", 5)]), 2)
        self.assertEqual(self.pick("average", [veh(1, "banshee", 10), veh(2, "scorpion", 30)]), 2)   # ground first
        self.assertEqual(self.pick("average", [veh(3, "mongoose", 5)]), 3)

    def test_range_and_taken(self):
        self.assertIsNone(self.pick("average", [veh(2, "warthog", WHEEL_SEEK_R + 5)]))
        self.assertEqual(self.pick("average", [veh(2, "warthog", WHEEL_SEEK_R - 5)]), 2)
        self.assertIsNone(self.pick("average", [veh(2, "warthog", 10, occupied=True, riders=1)]))

    def test_demon_skips_warthog_mongoose_ghost(self):   # (Nov 14: no Demon Wheelman; may_drive still rules a pick)
        vs = [veh(1, "warthog", 5), veh(2, "mongoose", 6), veh(3, "ghost", 7), veh(4, "scorpion", 40)]
        self.assertEqual(self.pick("demon", vs), 4)
        self.assertIsNone(self.pick("demon", vs[:3]))

    def test_wheel_with_a_person_on_the_gun_not_easy(self):
        you = PlayerState(5, 0, "you", Vec(20, 0, 0), vehicle=2)
        you.is_bot, you.gunner_seat = False, True
        vs = [veh(2, "warthog", 20, occupied=True, riders=1)]
        self.assertEqual(self.pick("average", vs, players=[you]), 2)
        self.assertIsNone(self.pick("novice", vs, players=[you]))


class CrewTests(unittest.TestCase):
    def scene(self, specs, kind="warthog"):
        bots = [bot(i, t, st) for i, (t, st, _) in enumerate(specs)]
        players = {b.id: PlayerState(b.id, 0, f"b{b.id}", Vec(x, 0, 0)) for b, (_, _, x) in zip(bots, specs)}
        snap = Snapshot(100, list(players.values()), vehicles=[veh(10, kind, 0)], mode="slayer")
        d = Director.__new__(Director)
        d.team = d.side = 0
        d.map, d.bots, d.roles = MAP, {b.id: b for b in bots}, {b.id: "mid" for b in bots}
        d.event = lambda *args: None
        d.enemy_vehicles = lambda *args: []
        d.crew_orders(100, snap, players, bots)
        return bots

    def test_wheelman_before_a_nearer_normal(self):
        bots = self.scene([("average", "rusher", 3.0), ("top", "wheelman", 30.0)])
        self.assertEqual(bots[1].order.role, "drive")
        self.assertNotEqual(bots[0].order.role, "drive")

    def test_from_farther(self):
        self.assertEqual(self.scene([("average", "wheelman", 60.0)])[0].order.role, "drive")
        self.assertNotEqual(self.scene([("average", "rusher", 60.0)])[0].order.role, "drive")

    def test_demon_wheelman_not_sent_to_a_warthog(self):
        self.assertNotEqual(self.scene([("demon", "wheelman", 5.0)])[0].order.role, "drive")


def seated_scene(specs, mode="ctf", carrier_at=None):
    """Bots at the wheels of Warthogs: specs [(tier, style, x)]; carrier_at: our carrier bot on foot there."""
    bots, players, vs = [], {}, []
    for i, (t, st, x) in enumerate(specs):
        b = bot(i, t, st)
        b.seat = "driver"
        bots.append(b)
        players[i] = PlayerState(i, 0, f"b{i}", Vec(x, 0, 0), vehicle=20 + i)
        vs.append(dict(veh(20 + i, "warthog", x, occupied=True, riders=1)))
    if carrier_at is not None:
        cb = bot(9, "average", "rusher")
        cp = PlayerState(9, 0, "carrier", carrier_at)
        cp.has_flag = True
        bots.append(cb)
        players[9] = cp
    snap = Snapshot(100, list(players.values()), vehicles=vs, mode=mode)
    d = Director.__new__(Director)
    d.team = d.side = 0
    d.map, d.bots, d.roles = MAP, {b.id: b for b in bots}, {b.id: "mid" for b in bots}
    d.event = lambda *args: None
    d.carry_point = lambda snap: Vec(200, 0, 0)
    d.gunner_pickup = lambda *a, **k: None
    return d, bots, players, snap


class CarrierRideTests(unittest.TestCase):
    """(Nov 13, the owner: "always go pick up flag carriers or objective") a Wheelman first for our carrier, from
    farther, first for the getaway ride, and to the objective when nothing is carried."""

    def ferry(self, specs):
        d, bots, players, snap = seated_scene(specs, carrier_at=Vec(0, 0, 0))
        d.ferry_orders(100, snap, bots, players)
        return [b.order.role for b in bots[:len(specs)]]

    def test_carrier_pickup_wheelman_first_and_from_farther(self):
        self.assertEqual(self.ferry([("average", "rusher", 20.0), ("average", "wheelman", 60.0)]), ["mid", "ferry"])
        self.assertEqual(self.ferry([("average", "rusher", 20.0), ("average", "wheelman", 80.0)]), ["ferry", "mid"])
        self.assertEqual(self.ferry([("average", "wheelman", 60.0)]), ["ferry"])
        self.assertEqual(self.ferry([("average", "rusher", 60.0)]), ["mid"])

    def jobs(self, specs, mode="ctf", park=Vec(-80, 0, 0)):
        d, bots, players, snap = seated_scene(specs, mode=mode)
        d.getaway_park = lambda snap, at: park
        d.vehicle_jobs(100, snap, bots, players)
        return bots

    def test_getaway_ride_goes_to_the_wheelman(self):
        bots = self.jobs([("average", "rusher", 10.0), ("strong", "wheelman", 30.0)])
        self.assertEqual((bots[0].vjob, bots[1].vjob), (None, "getaway"))
        bots = self.jobs([("average", "rusher", 10.0), ("strong", "flanker", 30.0)])
        self.assertEqual((bots[0].vjob, bots[1].vjob), ("getaway", None))   # (as before: the first free driver)

    def search(self, tier="average", style="wheelman", mate=None, person=None, mode="slayer"):
        """A driver alone at a Warthog's wheel at x 0; a teammate bot on foot at mate, a person of ours at person."""
        d, bots, players, snap = seated_scene([(tier, style, 0.0)], mode=mode)
        del d.gunner_pickup                                    # (the real one)
        if mate is not None:
            m = bot(5, "average", "rusher")
            m.order = Order("mid", mate + Vec(3, 0, 0))          # (his objective 3 u off: no trip worth a ride)
            players[5] = PlayerState(5, 0, "mate", mate)
            bots.append(m)
            d.bots[5], d.roles[5] = m, "mid"
        if person is not None:
            snap.players.append(PlayerState(7, 0, "owner", person, is_bot=False))
        snap.players = [p for p in snap.players if p.id not in players] + list(players.values())
        d.getaway_park = lambda snap, at: None
        d.vehicle_jobs(100, snap, bots, players)
        return bots[0], d, bots, players, snap

    def test_searches_for_a_rider_anywhere(self):
        b = self.search(mate=Vec(150, 0, 0))[0]
        self.assertEqual((b.vjob, b.drive_to), ("pickup", Vec(150, 0, 0)))
        b = self.search(person=Vec(-120, 0, 0))[0]
        self.assertEqual((b.vjob, b.drive_to), ("pickup", Vec(-120, 0, 0)))
        b = self.search(mate=Vec(150, 0, 0), person=Vec(-40, 0, 0))[0]
        self.assertEqual(b.drive_to, Vec(-40, 0, 0))                          # (the nearest)

    def test_not_others_easy_not_for_a_person_nobody_patrols(self):
        self.assertNotEqual(self.search(style="rusher", mate=Vec(150, 0, 0))[0].vjob, "pickup")
        self.assertIsNone(self.search(tier="novice", person=Vec(-40, 0, 0))[0].vjob)
        self.assertEqual(self.search(tier="novice", mate=Vec(150, 0, 0))[0].vjob, "pickup")
        self.assertIsNone(self.search()[0].vjob)                              # (nobody: its patrol, Bot.drive)

    def test_calls_him_aboard_whatever_his_trip(self):
        for style, want in (("wheelman", ("ride", "board")), ("rusher", ("mid",))):
            b, d, bots, players, snap = self.search(style=style, mate=Vec(5, 0, 0))
            d.carrying = False
            d.report = lambda *a, **k: None                    # (the "Get in" callout: no zones here)
            d.rider_calls(100, snap, bots, players)
            self.assertIn(bots[1].order.role, want, style)


class WheelDibsTests(unittest.TestCase):
    """(Nov 13, the owner: "Make wheelman get priority for driving warthogs") a Warthog a Wheelman of ours is on his
    way to: nobody else of ours takes its wheel (Director.wheel_dibs_of, Bot.wheel_yield)."""

    def dibs(self, goal_kind="warthog", vehicle=-1, style="wheelman"):
        w = bot(1, "average", style)
        w.goal = ("vehicle", 10)
        snap = Snapshot(100, [PlayerState(1, 0, "w", Vec(30, 0, 0), vehicle=vehicle)],
                        vehicles=[veh(10, goal_kind, 0)], mode="slayer")
        return Director.wheel_dibs_of_bots([w], snap)

    def test_whose_dibs(self):
        self.assertEqual(self.dibs(), {10: 1})
        for kind in ("rwarthog", "gauss", "thog"):
            self.assertEqual(self.dibs(kind), {10: 1}, kind)
        self.assertEqual(self.dibs("ghost"), {})                 # (Warthogs only)
        self.assertEqual(self.dibs(vehicle=11), {})              # (in another vehicle already)
        self.assertEqual(self.dibs(style="rusher"), {})

    def test_who_yields(self):
        b, w = bot(0, "average", "rusher"), bot(1, "average", "wheelman")
        b.wheel_dibs = w.wheel_dibs = {10: 1}
        self.assertTrue(b.wheel_yield(veh(10, "warthog", 0)))
        self.assertFalse(b.wheel_yield(veh(11, "warthog", 0)))
        self.assertFalse(w.wheel_yield(veh(10, "warthog", 0)))
        w2 = bot(2, "average", "wheelman")
        w2.wheel_dibs = {10: 1}
        self.assertFalse(w2.wheel_yield(veh(10, "warthog", 0)))  # (a Wheelman never yields)
        self.assertFalse(bot(3, "average", "rusher").wheel_yield(veh(10, "warthog", 0)))   # (no director: as before)

    def test_a_job_on_it_is_dropped_and_not_given(self):
        b = bot(0, "average", "rusher")
        b.order = Order("drive", Vec(0, 0, 0), target=10)
        players = {0: PlayerState(0, 0, "b0", Vec(3, 0, 0))}
        snap = Snapshot(100, list(players.values()), vehicles=[veh(10, "warthog", 0)], mode="slayer")
        d = Director.__new__(Director)
        d.team = d.side = 0
        d.map, d.bots, d.roles = MAP, {0: b}, {0: "drive"}
        d.event = lambda *args: None
        d.enemy_vehicles = lambda *args: []
        d.crews = {10: (0, 95.0)}                                # (his since 95: kept 30 s, as before)
        b.wheel_dibs = {10: 1}                                   # (a Wheelman, not on this team's foot list, on his way)
        d.crew_orders(100, snap, players, [b])
        self.assertNotIn(10, d.crews)
        b.wheel_dibs = {}
        b.order = Order("mid", Vec(80, 0, 0))
        d.crew_orders(100, snap, players, [b])
        self.assertEqual((b.order.role, b.order.target), ("drive", 10))   # (no Wheelman on his way: as before)

    def test_a_person_on_the_gun_waits_for_the_wheelman(self):
        for dibs, want in (({10: 1}, "mid"), ({}, "drive")):
            b = bot(0, "average", "rusher")
            b.wheel_dibs = dibs
            you = PlayerState(5, 0, "you", Vec(0, 0, 0), vehicle=10)
            you.is_bot, you.gunner_seat = False, True
            players = {0: PlayerState(0, 0, "b0", Vec(5, 0, 0))}
            snap = Snapshot(100, [players[0], you], vehicles=[veh(10, "warthog", 0, occupied=True, riders=1)], mode="slayer")
            d = Director.__new__(Director)
            d.team = d.side = 0
            d.map, d.bots, d.roles = MAP, {0: b}, {0: "mid"}
            d.event = lambda *args: None
            d.wheel_calls(100, snap, [b], players)
            self.assertEqual(b.order.role, want, dibs)


class KeepTests(unittest.TestCase):
    def arrive(self, style):
        b = bot(0, "average", style)
        b.seat, b.seat_for, b.seat_since = "driver", 10, 99.0
        b.drive_to = Vec(2, 0, 0)                     # where it goes: 2 u off, arrived
        b._terrain = SimpleNamespace(vnav=lambda start, goal: goal)
        b.notes = []
        me = PlayerState(0, 0, "bot", Vec(), vehicle=10)
        snap = Snapshot(100, [me], vehicles=[veh(10, "warthog", 0, occupied=True, riders=1)], mode="slayer")
        act = Action()
        b.drive(100, 1 / 30, me, snap, act, lambda a, c: c)
        return b, act

    def test_wheelman_keeps_its_warthog_at_the_trip_end(self):
        b, act = self.arrive("wheelman")
        self.assertFalse(act.action)
        self.assertLessEqual(getattr(b, "exit_until", 0.0), 100)
        self.assertIsNotNone(b.drive_to)
        self.assertNotEqual(b.drive_to, Vec(2, 0, 0))   # on to the next place

    def test_others_get_out(self):
        b, act = self.arrive("rusher")
        self.assertTrue(act.action)
        self.assertGreater(b.exit_until, 100)


if __name__ == "__main__":
    unittest.main(verbosity=2)
