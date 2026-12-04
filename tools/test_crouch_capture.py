"""(custom, Dec 4) tools/crouch_capture.py's summary: the bit held for each ~2 s crouch stands out from one that is on
all the time (left out), one tapped now and then, and one held once for long; his crouch-walk reads slower than his walk."""
import struct
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import crouch_capture as cc  # noqa: E402


def act(*bits):
    b = bytearray(cc.ACT_N)
    for off, bit in bits:
        w = struct.unpack_from("<Q", b, off)[0] | (1 << bit)
        struct.pack_into("<Q", b, off, w)
    return bytes(b).hex()


class SummaryTests(unittest.TestCase):
    def rows(self):
        out, t = [], 0.0
        for k in range(8):                                # 8 crouches, 4 s a round, 60 ticks a second
            for j in range(60 * 4):
                t = k * 4 + j / 60.0
                on = [(0x40, 16)]                         # on every tick (a bit that rides on everything)
                if 30 <= j < 150:
                    on.append((0x08, 0))                  # the crouch, held 2 s
                if k in (2, 5) and j in (200, 201):
                    on.append((0x30, 3))                  # tapped twice, away from the crouches
                out.append(dict(t=t, act=act(*on), pos=[0.0, 0.0, 0.0]))
        x = 0.0
        for j in range(60 * 10):                          # then 5 s crouch-walking at 1.5 u/s, 5 s walking at 3 u/s
            t = 32 + j / 60.0
            crouched = j < 300
            x += (1.5 if crouched else 3.0) / 60.0
            on = [(0x40, 16), (0x20, 5)] + ([(0x08, 0)] if crouched else [])   # +0x20: held the whole walk
            out.append(dict(t=t, act=act(*on), pos=[round(x, 3), 0.0, 0.0]))
        return out

    def test_the_crouch_bit_first(self):
        cands, n = cc.analyse(self.rows())
        self.assertEqual(n, 8 * 240 + 600)
        top = cands[0]
        self.assertEqual(top[0], "+0x08 bit 0")
        self.assertEqual(top[1:4], (8, 0, 1))              # 8 holds of 2 s; the 5 s crouch-walk is the one longer
        self.assertAlmostEqual(top[5], 2.0, places=1)
        self.assertNotIn("+0x40 bit 16", [c[0] for c in cands])   # on the whole capture: never pressed
        tap = next(c for c in cands if c[0] == "+0x30 bit 3")
        self.assertEqual(tap[1:3], (0, 2))

    def test_taps_beat_the_stick_floats(self):
        # the first live capture: crouch tapped (0.15 s) far more than held, while the throttle float's bits (+0x20)
        # came and went for 1-2 s with his walking: the floats are left out, the tapped bit ranks first
        out = []
        for j in range(60 * 20):
            t = j / 60.0
            on = []
            if j % 30 < 9:
                on.append((0x08, 0))                      # a 0.15 s tap twice a second
            if (j // 90) % 2:
                on += [(0x20, b) for b in (24, 25, 26, 27, 28, 29)]   # 1.0 strafe for 1.5 s, off for 1.5 s
            if j >= 880:
                on.append((0x28, 8))                      # on once, to the end
            out.append(dict(t=t, act=act(*on), pos=None))
        cands, _ = cc.analyse(out)
        self.assertEqual(cands[0][0], "+0x08 bit 0")
        self.assertFalse(any(c[0].startswith("+0x20") for c in cands))
        self.assertIn("+0x28 bit 8", [c[0] for c in cands])

    def test_crouch_walk_slower(self):
        v_on, v_off = cc.speeds(self.rows(), "+0x08 bit 0")
        self.assertAlmostEqual(v_on, 1.5, delta=0.2)
        self.assertAlmostEqual(v_off, 3.0, delta=0.3)

    def test_empty(self):
        self.assertEqual(cc.analyse([]), ([], 0))


if __name__ == "__main__":
    unittest.main()
