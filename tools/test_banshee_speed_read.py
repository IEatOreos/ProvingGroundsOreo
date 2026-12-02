"""(custom, Dec 1) A Reach Banshee pilot's bomb reads speeds over the game's own time: its own from its places
(Bot.air_vel), a man on foot's from the game-time read (game_vel: vel_t, as Noble's lead_ray). The plain read (vel) took
every read gap for 1/30 s. Live Renegade 20261201-195932: the pilots' vel read over 12 u/s on 18% of their rows, their
places on 1%, and all 70 "air: bomb held, too fast" holds came at 3-9 u/s."""
import math
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import brain.bot as B  # noqa: E402
from brain.bot import game_vel  # noqa: E402
from brain.core import PlayerState, Vec, angles_to  # noqa: E402
from test_banshee_bomb_riders import setup  # noqa: E402

# read gaps of the live loop (s): 34 ms median, 77 ms long, 0 a re-read of the same game tick
GAPS = (0.034, 0.077, 0.0, 0.034, 0.034, 0.077, 0.0, 0.034)


def fly(b, me, speed, t0=50.0):
    """The pilot flying -x at speed u/s, read at GAPS; me.vel as the live loop gives it (its move x 30). Returns now."""
    t, game_t = t0, t0
    for g in GAPS:
        step = round(g / (1 / 30)) / 30 if g else 0.0        # (whole game ticks between the reads)
        game_t += step
        me.pos = me.pos + Vec(-speed * step, 0.0, 0.0)
        me.vel = Vec(-speed * step * 30.0, 0.0, 0.0)
        t += g if g else 0.001
        b.air_vel(t, me)
    return t


class SpeedReadTests(unittest.TestCase):
    def test_own_speed_from_its_places(self):
        b, me, snap, act = setup(Vec(-12.0, 0.0, 0.0))
        now = fly(b, me, 7.0)
        self.assertAlmostEqual(b.air_vel(now, me).length(), 7.0, delta=1.5)
        me.vel = Vec()                                           # (a re-read of the same tick: the read says 0)
        self.assertAlmostEqual(b.air_vel(now + 0.001, me).length(), 7.0, delta=1.5)

    def test_no_too_fast_hold_on_a_read_gap(self):
        """7 u/s with the last read after a 77 ms gap (vel reads 2.3x): the bomb goes; really 14 u/s: held."""
        for speed, want in ((7.0, True), (14.0, False)):
            b, me, snap, act = setup(Vec(-12.0, 0.0, 0.0))
            b.seat_since, b.bomb_sel = 40.0, 45.0
            b.air_run = ["in", 1, 49.0, math.pi]
            now = fly(b, me, speed)
            me.vel = Vec(-speed * 2.3, 0.0, 0.0)
            o = me.pos + Vec(0, 0, 0.62)
            act.yaw, act.pitch = angles_to(o, Vec(-12.0, 0.0, 0.0))
            to = Vec(-12.0, 0.0, 0.0) - o
            n = to.length()
            snap.vehicles[0]["fwd"] = (to.x / n, to.y / n, to.z / n)
            b.per.clear_at[1] = b.per.last_seen[1] = now
            b.rel_on = {1: [now - 0.5, now - 0.03, None]}          # (on him 0.5 s: past the settle)
            b.air_snap_bomb(now, me, act, snap)
            self.assertEqual(act.fire, want, speed)
            if not want:
                self.assertIn("air: bomb held, too fast", b.notes)

    def test_a_gap_starts_its_places_again(self):
        b, me, snap, act = setup(Vec(-12.0, 0.0, 0.0))
        fly(b, me, 7.0)
        me.pos = me.pos + Vec(-30.0, 0.0, 0.0)                   # (60 s later, somewhere else)
        me.vel = Vec(-5.0, 0.0, 0.0)
        self.assertEqual(b.air_vel(110.0, me), me.vel)           # (no history yet: the read)

    def test_game_vel_on_foot_and_riding(self):
        p = PlayerState(1, 1, "foe", Vec(), vel=Vec(9.0, 0.0, 0.0))
        self.assertEqual(game_vel(p), p.vel)                     # (no game-time read)
        p.vel_t = Vec(4.0, 0.0, 0.0)
        self.assertEqual(game_vel(p), Vec(4.0, 0.0, 0.0))
        p.vehicle = 77                                           # a rider: his biped's vel_t does not follow it
        self.assertEqual(game_vel(p), p.vel)

    def test_the_bomb_leads_by_his_game_time_walk(self):
        b, me, snap, act = setup(Vec(-12.0, 0.0, 0.0))
        foe = snap.player(1)
        foe.vel, foe.vel_t = Vec(0.0, 4.6, 0.0), Vec(0.0, 2.0, 0.0)     # (a 77 ms read gap: 2.3x his walk)
        o = me.pos + Vec(0, 0, 0.62)
        t = math.dist((o.x, o.y, o.z), (foe.pos.x, foe.pos.y, foe.pos.z)) / B.Bot.bomb_speed(0.0) + 0.05
        led = b.bomb_lead(o, foe.pos, game_vel(foe))
        self.assertAlmostEqual(led.y, 2.0 * t, places=6)          # (1.6 u, not the 3 u cap the read gives)


if __name__ == "__main__":
    unittest.main()
