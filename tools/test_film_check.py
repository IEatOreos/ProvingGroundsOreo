"""tools/film_check.py: a film's tick-by-tick check lined up with its match's."""
import os
import struct
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import film_check  # noqa: E402


def bits(v):
    return "%08x" % struct.unpack("<I", struct.pack("<f", v))[0]


def line(tick, mask, players):
    return "%d %04x" % (tick, mask) + "".join(
        " %d:%08x:%s,%s,%s:%08x" % (i, u, bits(x), bits(y), bits(z), ah) for i, u, (x, y, z), ah in players)


def text(kind, lines):
    return "filmcheck 1 key 00000000b8f89201 %s netbots 5\n" % kind + "\n".join(lines) + "\n"


P0 = (0, 0xE3DD0164, (1.5, 20.0, 5.6), 0x11111111)
P5 = (5, 0xE4000187, (-1.5, 22.1, 4.8), 0x55555555)


class FilmCheckTest(unittest.TestCase):
    def test_a_file_is_read_tick_by_tick(self):
        f = film_check.parse(text("film", [line(0, 0x21, [P0, P5]), "17 00"]))   # (a line cut short: skipped)
        self.assertEqual((f["kind"], f["key"], f["netbots"]), ("film", "00000000b8f89201", "5"))
        self.assertEqual(f["order"], [0, 17])
        mask, players = f["ticks"][0]
        self.assertEqual(mask, 0x21)
        self.assertEqual(players[5][0], 0xE4000187)
        self.assertEqual(f["ticks"][17], (0, {}))

    def test_the_first_tick_a_bot_gets_other_input_is_named(self):
        m = film_check.parse(text("match", [line(t, 0x21, [P0, P5]) for t in range(10)]))
        other = (5, P5[1], P5[2], 0x99999999)
        f = film_check.parse(text("film", [line(t, 0x21, [P0, P5 if t < 6 else other]) for t in range(8)]))
        r = film_check.compare(m, f)
        self.assertEqual((r["same_to"], r["first"]), (5, 6))
        self.assertEqual(len(r["diffs"]), 1)
        self.assertEqual(r["diffs"][0][0], 5)
        self.assertIn("other input", r["diffs"][0][1])
        self.assertEqual([t for t, d in r["later"]], [7])
        self.assertEqual((r["film_end"], r["match_end"]), (7, 9))
        out = "\n".join(film_check.report(m, f, r))
        self.assertIn("First difference at tick 6", out)
        self.assertIn("player 5", out)

    def test_a_player_standing_elsewhere_says_how_far(self):
        m = film_check.parse(text("match", [line(3, 1, [P0])]))
        f = film_check.parse(text("film", [line(3, 1, [(0, P0[1], (1.5, 20.0, 6.6), P0[3])])]))
        d = film_check.compare(m, f)["diffs"]
        self.assertEqual(d[0][0], 0)
        self.assertIn("stands 1.000 elsewhere", d[0][1])

    def test_input_given_in_one_only_and_a_missing_player(self):
        m = film_check.parse(text("match", [line(4, 0x21, [P0, P5])]))
        f = film_check.parse(text("film", [line(4, 0x01, [P0])]))
        whats = [w for i, w in film_check.compare(m, f)["diffs"]]
        self.assertEqual(whats, ["in the match, not in the film"])
        f = film_check.parse(text("film", [line(4, 0x01, [P0, P5])]))
        whats = [w for i, w in film_check.compare(m, f)["diffs"]]
        self.assertEqual(whats, ["given input in the match only"])

    def test_a_film_that_stops_with_nothing_different_says_so(self):
        m = film_check.parse(text("match", [line(t, 1, [P0]) for t in range(10)]))
        f = film_check.parse(text("film", [line(t, 1, [P0]) for t in range(4)]))
        r = film_check.compare(m, f)
        self.assertIsNone(r["first"])
        out = "\n".join(film_check.report(m, f, r))
        self.assertIn("agree on every tick", out)
        self.assertIn("ends at tick 3", out)


if __name__ == "__main__":
    unittest.main()
