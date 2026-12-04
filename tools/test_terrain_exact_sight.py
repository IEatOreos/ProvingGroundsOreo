"""(custom, Dec 3) Sight lines judge placed pieces by their exact faces (Terrain._ray, mode "see": _ray_grid level_only,
_pieces_block, _pieces_near). The owner's Asylum 1v1 against Experimental (logs/trace_reach_forge_halo_20261203-193037):
"I can see its head and hes aiming in my general direction"; from a head glitch over a Forge edge he hit it 22 times
before it saw him, every line to his body blocked on the 0.25 u grid. Replayed with this: 18 of the 22 seen (3 before)."""
import random
import sys
import unittest
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from brain.core import Vec  # noqa: E402
from brain.terrain import Terrain  # noqa: E402

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_piece_top_los import IDENT, flat  # noqa: E402


def wall(half):
    """A wall piece across y, 0.5 thick and 0.9 tall, half its length either side of its origin."""
    return [("metal", [-0.25, -half, 0.0, -0.25, half, 0.0, -0.25, half, 0.9, -0.25, -half, 0.9]),
            ("metal", [0.25, -half, 0.0, 0.25, -half, 0.9, 0.25, half, 0.9, 0.25, half, 0.0]),
            ("metal", [-0.25, -half, 0.9, -0.25, half, 0.9, 0.25, half, 0.9, 0.25, -half, 0.9]),
            ("metal", [-0.25, half, 0.0, 0.25, half, 0.0, 0.25, half, 0.9, -0.25, half, 0.9]),
            ("metal", [-0.25, -half, 0.0, -0.25, -half, 0.9, 0.25, -half, 0.9, 0.25, -half, 0.0])]


def built():
    """The wall at x = 10 from y 1.8 to 6.2: its end is 0.2 into the 6.0-6.25 cell, which the grid fills whole."""
    T = flat()
    T.add_faces([((10.0, 4.0, 0.0), IDENT, wall(2.2))])
    return T


def line(T, y, mode):
    return T._ray(Vec(4.0, y, 0.0), Vec(16.0, y, 0.0), 0.4, mode, source_height=0.4)


class ExactSightTests(unittest.TestCase):
    def test_a_line_past_the_walls_end_is_seen(self):
        T = built()
        self.assertTrue(line(T, 6.24, "see"))            # 0.04 u past its real end, in the cell the grid filled

    def test_the_grid_alone_blocked_it(self):
        T = built()
        self.assertFalse(line(T, 6.24, "shot"))          # shots keep the grid
        T.piece_tris = None                              # (as before)
        self.assertFalse(line(T, 6.24, "see"))

    def test_through_the_wall_stays_blocked(self):
        T = built()
        for y in (2.0, 4.0, 6.1):
            self.assertFalse(line(T, y, "see"), y)

    def test_the_levels_own_wall_stays(self):
        T = flat()
        b = int(np.floor((0.4 - T.wall_z0) / T.wall_bin))
        T.walls[24, 38:42, 0] |= np.uint64(1) << np.uint64(b)   # the level's own wall in the 6.0-6.25 row
        T.add_faces([((10.0, 4.0, 0.0), IDENT, wall(2.2))])
        self.assertFalse(line(T, 6.24, "see"))

    def test_a_solid_box_stays(self):
        T = built()
        T.add_blocks([((10.0, 6.2, 0.0), IDENT, (-0.3, -0.1, 0.0), (0.3, 0.1, 0.9), "crate")])
        self.assertFalse(line(T, 6.24, "see"))


class ShotExactTests(unittest.TestCase):
    """(Dec 3, later) The gun's own line (mode "shot_exact", Bot.line_clear) judges pieces by their faces too."""
    def test_the_gun_line_past_the_end(self):
        T = built()
        self.assertTrue(line(T, 6.24, "shot_exact"))
        self.assertFalse(line(T, 6.24, "shot"))          # (grenade arcs, aircraft: the grid)

    def test_through_the_wall_and_the_levels_wall(self):
        T = built()
        self.assertFalse(line(T, 4.0, "shot_exact"))
        T2 = flat()
        b = int(np.floor((0.4 - T2.wall_z0) / T2.wall_bin))
        T2.walls[24, 38:42, 0] |= np.uint64(1) << np.uint64(b)
        T2.add_faces([((10.0, 4.0, 0.0), IDENT, wall(2.2))])
        self.assertFalse(line(T2, 6.24, "shot_exact"))

    def test_glass_still_stops_a_round(self):
        T = built()
        T._through_glass = lambda a, b: True             # (a bullet-proof pane across the line)
        self.assertFalse(line(T, 6.24, "shot_exact"))
        self.assertTrue(line(T, 6.24, "see"))            # (sight passes it)


class IndexTests(unittest.TestCase):
    def test_the_index_misses_no_face_a_line_crosses(self):
        rng = random.Random(7)
        T = flat()
        tris = []
        for _ in range(400):
            c = np.array([rng.uniform(0, 20), rng.uniform(0, 8), rng.uniform(0, 2)])
            tris.append(c + np.array([[rng.uniform(-1.5, 1.5) for _ in range(3)] for _ in range(3)]))
        T._keep_piece_tris(np.array(tris))
        every, seen = T.piece_tris, set()
        for _ in range(500):
            p = np.array([rng.uniform(0, 20), rng.uniform(0, 8), rng.uniform(0, 2)])
            q = np.array([rng.uniform(0, 20), rng.uniform(0, 8), rng.uniform(0, 2)])
            got = T._pieces_block(p, q)
            T.piece_idx_key = None                       # (_pieces_near without its index: every face)
            want = T._pieces_block(p, q)
            T.piece_tris = None
            T._keep_piece_tris(every)                    # (the index back)
            self.assertEqual(got, want, (p, q))
            seen.add(want)
        self.assertEqual(seen, {True, False})


class HookTests(unittest.TestCase):
    def test_sight_and_the_guns_line_only(self):
        import brain.terrain as TM
        self.assertEqual(TM.EXACT_MODES, ("see", "shot_exact"))
        src = (Path(__file__).resolve().parents[1] / "brain" / "terrain.py").read_text(encoding="utf-8")
        self.assertIn('if ok or mode not in EXACT_MODES or getattr(s, "piece_tris", None) is None:', src)
        bot = (Path(__file__).resolve().parents[1] / "brain" / "bot.py").read_text(encoding="utf-8")
        self.assertEqual(bot.count('mode="shot_exact"'), 2)                      # (Bot.line_clear's two)


if __name__ == "__main__":
    unittest.main()
