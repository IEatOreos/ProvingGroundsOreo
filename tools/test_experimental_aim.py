"""(custom, Dec 3) Experimental change 7 (brain/experimental.py head_first, close_dot_look): from the owner's 1v1 against it
on Asylum (his 11-6). Its rounds at his head hit 84%, at its chest point 44% (23% under 6 u), its part flipping head /
chest 21-38 times a minute of fighting; and a radar dot within 6 u was watched round its corner, not him."""
import random
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from brain import experimental as X  # noqa: E402
from brain.core import Vec  # noqa: E402
from brain.profiles import make_profile  # noqa: E402


class B:
    def __init__(s, tier):
        s.p = make_profile(tier, "rusher", random.Random(1))


class HeadFirstTests(unittest.TestCase):
    def test_the_head_while_its_line_is_clear(self):
        b = B("experimental")
        self.assertTrue(X.head_first(b, 50.0, 1, False, True))      # (a learned or tried chest: the head)
        self.assertFalse(X.head_first(b, 50.0, 1, False, False))     # (no line to the head: the chest)

    def test_a_dry_head_keeps_its_flip(self):
        b = B("experimental")
        b.part_flip = (1, False, 51.0)                                # (Bot.dry_part: the chest till 51 s)
        self.assertFalse(X.head_first(b, 50.0, 1, False, True))
        self.assertTrue(X.head_first(b, 51.5, 1, False, True))
        self.assertTrue(X.head_first(b, 50.0, 2, False, True))       # (another man)

    def test_every_other_bot_as_given(self):
        for tier in ("noble", "demon", "mythic"):
            self.assertFalse(X.head_first(B(tier), 50.0, 1, False, True))


class CloseDotTests(unittest.TestCase):
    def test_a_near_dot_straight_on(self):
        b, g = B("experimental"), Vec(3.0, 0.0, 10.0)
        for how in ("way", "corner", "spot"):
            self.assertEqual(X.close_dot_look(b, None, how, 3.0, g), Vec(3.0, 0.0, 10.0 + X.NEAR_DOT_H))

    def test_as_before(self):
        g = Vec(3.0, 0.0, 10.0)
        self.assertIsNone(X.close_dot_look(B("experimental"), None, "way", X.NEAR_DOT_R + 0.1, g))   # (farther)
        self.assertIsNone(X.close_dot_look(B("experimental"), None, "open", 3.0, g))                 # (in the open)
        self.assertIsNone(X.close_dot_look(B("experimental"), None, "way", 3.0, None))
        self.assertIsNone(X.close_dot_look(B("noble"), None, "way", 3.0, g))


class OpenerTests(unittest.TestCase):
    """11. No planned opener miss for Experimental (Bot.noble_opener_miss); Noble keeps its."""

    def test_only_experimental(self):
        self.assertTrue(X.opener_true(B("experimental")))
        for tier in ("noble", "demon"):
            self.assertFalse(X.opener_true(B(tier)))

    def test_the_miss_is_not_asked(self):
        src = (ROOT / "brain" / "bot.py").read_text(encoding="utf-8")
        i = src.index("and me.weapon in NOBLE_MISS_GUNS")
        self.assertIn("and not experimental.opener_true(s)):", src[i:i + 200])
        self.assertLess(i, src.index("miss = s.noble_opener_miss(now, me, target, tid, head)"))


class HookTests(unittest.TestCase):
    def test_bot_calls_them(self):
        src = (ROOT / "brain" / "bot.py").read_text(encoding="utf-8")
        self.assertIn("head = experimental.head_first(s, now, tid, head, head_clear)", src)
        self.assertLess(src.index("head = noble.part("), src.index("experimental.head_first("))
        self.assertLess(src.index("experimental.head_first("), src.index("s.shot_part = (tid, head)"))
        self.assertIn("near = experimental.close_dot_look(s, me, how, d, guessed.get(k))", src)


if __name__ == "__main__":
    unittest.main()
