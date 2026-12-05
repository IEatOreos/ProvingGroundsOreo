"""(custom, Dec 5: fix 3 of the owner's 4v4) The faster pieces of a sight line (brain/terrain.py _clip_u, _wall_bit's
plain indexing, _inner_steps) give what the slower ones gave. Checked as well on 60,000 lines a 4v4's runners and men
asked (logs/trace_reach_forge_halo_20261205-005340, replayed): none differed, 68 -> 47 us a line."""
import sys
import unittest
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from brain import terrain as TM  # noqa: E402


class Grid:
    y0, x0, cell, h, w = -3.0, 5.0, 0.25, 40, 60
    wall_z0, wall_bin = 10.0, 0.25
    _ij = TM.Terrain._ij
    _wall_bit = TM.Terrain._wall_bit


def wall_bit_before(s, walls, z):
    b = np.floor((z - s.wall_z0) / s.wall_bin).astype(np.int64)
    inside = (b >= 0) & (b < 64 * walls.shape[-1])
    bc = np.clip(b, 0, 64 * walls.shape[-1] - 1)
    word = np.take_along_axis(walls, (bc >> 6)[..., None], axis=-1)[..., 0]
    return inside & ((np.right_shift(word, (bc & 63).astype(np.uint64)) & np.uint64(1)) != 0)


class FastRay(unittest.TestCase):
    def setUp(self):
        self.rng = np.random.default_rng(5)

    def test_ij_as_clip(self):
        g = Grid()
        x = self.rng.uniform(-20, 40, 500)
        y = self.rng.uniform(-20, 40, 500)
        j, i = g._ij(x, y)
        self.assertTrue(np.array_equal(j, np.clip(((y - g.y0) / g.cell).astype(int), 0, g.h - 1)))
        self.assertTrue(np.array_equal(i, np.clip(((x - g.x0) / g.cell).astype(int), 0, g.w - 1)))
        j0, i0 = g._ij(np.asarray(1.3), np.asarray(-50.0))       # (one point, off the grid)
        self.assertEqual((int(j0), int(i0)), (int(np.clip(int((-50.0 + 3.0) / 0.25), 0, 39)), 0))

    def test_wall_bit_as_before(self):
        g = Grid()
        for words in (1, 3, 6):
            walls = self.rng.integers(0, 2 ** 63, (200, words), dtype=np.uint64)
            z = self.rng.uniform(5.0, 10.0 + 64 * words * 0.25 + 5.0, 200)    # (heights below and above the bins too)
            self.assertTrue(np.array_equal(g._wall_bit(walls, z), wall_bit_before(g, walls, z)))
            walls3 = self.rng.integers(0, 2 ** 63, (4, 50, words), dtype=np.uint64)   # (other shapes: as before)
            z3 = self.rng.uniform(5.0, 30.0, (4, 50))
            self.assertTrue(np.array_equal(g._wall_bit(walls3, z3), wall_bit_before(g, walls3, z3)))

    def test_inner_steps(self):
        for n in (3, 4, 17, 250):
            t = TM._inner_steps(n)
            self.assertTrue(np.array_equal(t, np.linspace(0.0, 1.0, n)[1:-1]))
            self.assertIs(TM._inner_steps(n), t)
            self.assertFalse(t.flags.writeable)                 # (kept: nobody may change it)


if __name__ == "__main__":
    unittest.main()
