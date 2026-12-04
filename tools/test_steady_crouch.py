"""(custom, Dec 4) tools/live_bots.py steady_crouch: a Reach bot's crouch changes only after two thinks wanting it and
stays down STEADY_HOLD_S once down, so the brain's one-think crouches never reach the game; Reach is in BOT_CROUCH."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import live_bots as lb  # noqa: E402

DT = 1 / 30.0      # the brain thinks about 30 times a second (trace rows 0.034 s apart)


def run(wants):
    st, out = {}, []
    for k, w in enumerate(wants):
        out.append(lb.steady_crouch(st, k * DT, w))
    return out


class SteadyCrouchTests(unittest.TestCase):
    def test_one_think_wants_never_crouch(self):
        self.assertFalse(any(run([False, True, False, False, True, False, True, False] * 10)))

    def test_a_held_want_crouches_one_think_late_and_holds(self):
        out = run([False] * 3 + [True] * 30 + [False] * 30)
        self.assertEqual(out.index(True), 4)                   # the second think wanting it
        down = out.count(True)
        self.assertGreaterEqual(down * DT, 30 * DT)            # up again one think after the want ends, not before
        self.assertEqual(out[33], True)
        self.assertEqual(out[34], False)

    def test_a_short_crouch_is_held_the_minimum(self):
        out = run([True, True, True] + [False] * 30)           # wanted 3 thinks (0.1 s)
        self.assertGreaterEqual(out.count(True) * DT, lb.STEADY_HOLD_S - DT)
        self.assertFalse(out[-1])

    def test_a_gap_of_one_think_keeps_it_down(self):
        out = run([True] * 10 + [False] + [True] * 10 + [False] * 15)
        self.assertTrue(all(out[1:21]))                        # the one-think gap did not stand it up

    def test_reach_crouches(self):
        self.assertIn("reach", lb.BOT_CROUCH)
        self.assertIn("reach", lb.STEADY_GAMES)
        self.assertIn(("reach", "crouch", 8, 1, False), lb.decoded_buttons("reach"))


if __name__ == "__main__":
    unittest.main()
