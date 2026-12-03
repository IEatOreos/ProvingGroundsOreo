"""(custom, Nov 30) A Falcon pilot keeps circling its gunners' man FALCON_CIRCLE_HOLD s past its last tick on him (brain/bot.py
drive). The owner: "sometimes when the bots are flying the falcon, they will start spiniing in circles for a long time";
"also feel like the falcon gunners arent very efficient". Live Forge World 20261129-004457: the pilot's man came and
went tick by tick, the hover side on to him and the flight to its trip took turns 470 times a minute, its heading swung
90-180 deg each time (up to 2.4 turns in 15 s on the spot), and the gunners' men stayed 24-40 u off (the side guns fire
within 30 u).

Run: python -m unittest discover -s tools -p test_falcon_circle_hold.py
"""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import brain.bot as B                                      # noqa: E402
from brain.bot import Belief                               # noqa: E402
from brain.core import Action, PlayerState, Snapshot, Vec  # noqa: E402
from test_h4_pickup_board import Flat, make                # noqa: E402


class Sky(Flat):
    """Open air: flown straight, nothing learned, every level 6-12 u."""
    air_heights = None

    def air_levels(s):
        return (6.0, 12.0)

    def fly_way(s, a, b, *k):
        return b


def modes(seen_every=2, hold=None, n=40, kind="falcon", gone_at=None):
    """The pilot's steering (its att) tick by tick, its gunners' man in sight every `seen_every` ticks."""
    saved = B.FALCON_CIRCLE_HOLD
    if hold is not None:
        B.FALCON_CIRCLE_HOLD = hold
    try:
        b = make("reach_test", tier="top")
        b._terrain = Sky()
        b.seat, b.drive_to, b.air_heights = "driver", Vec(-40, 0, 10), lambda T: (6.0, 12.0)
        v = dict(handle=30, kind=kind, pos=(0.0, 0.0, 10.0), fwd=(1.0, 0.0, 0.0), up=(0.0, 0.0, 1.0), occupied=True,
                 team=0, riders=2, gunner=True, turrets=[], manned=[])
        me = PlayerState(0, 0, "me", Vec(0, 0, 10), weapon="dmr", weapons=["dmr"], vehicle=30)
        crew = PlayerState(2, 0, "g", Vec(0, 0, 10), vehicle=30, gunner_seat=True)
        out = []
        for i in range(n):
            now = 10 + i / 30
            him = PlayerState(1, 1, "him", Vec(20, 0, 0), weapon="dmr", weapons=["dmr"],
                              alive=gone_at is None or i < gone_at)
            b.per.beliefs[1] = Belief(him.pos, Vec(), now, i % seen_every == 0, "eyes")
            b.per.recognized = set(getattr(b.per, "recognized", set())) | {1}
            b.drive(now, 1 / 30, me, Snapshot(now, [me, crew, him], vehicles=[v], mode="slayer"), Action(),
                    lambda a, c, **k: c)
            out.append((b.att or [None])[0])
        return out
    finally:
        B.FALCON_CIRCLE_HOLD = saved


class CircleHold(unittest.TestCase):
    def test_a_flickering_man_is_circled_throughout(self):
        self.assertEqual(set(modes()), {"circle"})

    def test_without_the_hold_it_flips(self):
        got = modes(hold=0.0)
        self.assertIn("path", got)
        self.assertIn("circle", got)

    def test_the_hold_ends(self):
        got = modes(seen_every=1000, n=120)          # (seen once, at the first tick: 2 s on him, then the trip)
        self.assertEqual(got[0], "circle")
        self.assertEqual(got[-1], "path")
        self.assertTrue(all(m == "circle" for m in got[:55]), got[:60])

    def test_not_for_a_dead_man(self):
        got = modes(seen_every=1000, n=20, gone_at=5)
        self.assertEqual(got[-1], "path")


if __name__ == "__main__":
    unittest.main()
