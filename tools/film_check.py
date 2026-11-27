"""Film check (custom, Nov 27): where a Halo: Reach Theater film stops matching its match.

The owner's films of bot matches drop to MCC's menu ("film isn't available") a second or two after the Spartans
spawn. A film re-runs the match tick by tick; the bots' input comes from botcore's own recording (native/film.cpp),
so any tick a bot gets other input, or a player stands elsewhere, the film goes another way and MCC drops it.

botcore (native/reach.cpp hr_film_check) writes, for the first 5400 ticks of every Reach match and of every viewing of
a film, one line a tick, just before the game's players update:

    <tick> <action mask> <player>:<unit>:<x>,<y>,<z>:<action hash> ...    (positions as float bits, all hex)

to %LOCALAPPDATA%\\ProjectProvingGrounds\\films\\check\\<film key> match|film <time>.txt. This lines a film's file up
with its match's (the same key) and names the first tick and the players that differ.

    python -I film_check.py                  the newest film viewing against its match
    python -I film_check.py FILM [MATCH]     those files (no MATCH: the newest match with FILM's key)
    python -I film_check.py --list           the check files, newest first
"""
import glob
import os
import re
import struct
import sys

CHECK_DIR = os.path.join(os.environ.get("LOCALAPPDATA", ""), "ProjectProvingGrounds", "films", "check")
NAME = re.compile(r"^([0-9a-f]{16}) (match|film) (\d{8}-\d{6})\.txt$")


def parse(text):
    """{"key", "kind", "netbots", "ticks": {tick: (mask, {player: (unit, (x, y, z bits), action hash)})}, "order"}."""
    out = {"key": None, "kind": None, "netbots": None, "ticks": {}, "order": []}
    for line in text.splitlines():
        f = line.split()
        if not f:
            continue
        if f[0] == "filmcheck":
            after = lambda w: f[f.index(w) + 1] if w in f[:-1] else None   # "filmcheck 1 key K film netbots N"
            out["key"], out["netbots"] = after("key"), after("netbots")
            out["kind"] = "film" if "film" in f else "match" if "match" in f else None
            continue
        try:
            tick, mask = int(f[0]), int(f[1], 16)
            players = {}
            for p in f[2:]:
                i, unit, pos, ah = p.split(":")
                players[int(i)] = (int(unit, 16), tuple(int(v, 16) for v in pos.split(",")), int(ah, 16))
        except ValueError:
            continue                                   # (a line cut short when MCC closed)
        if tick not in out["ticks"]:
            out["order"].append(tick)
        out["ticks"][tick] = (mask, players)
    return out


def _f(bits):
    return struct.unpack("<f", struct.pack("<I", bits))[0]


def _dist(a, b):
    return sum((_f(x) - _f(y)) ** 2 for x, y in zip(a, b)) ** 0.5


def tick_diffs(m, f):
    """What differs at one tick between the match's (mask, players) and the film's: [(player or None, what)]."""
    out = []
    (mm, mp), (fm, fp) = m, f
    for i in sorted(set(mp) | set(fp)):
        if i not in fp:
            out.append((i, "in the match, not in the film"))
            continue
        if i not in mp:
            out.append((i, "in the film, not in the match"))
            continue
        (mu, mpos, ma), (fu, fpos, fa) = mp[i], fp[i]
        if mu != fu:
            out.append((i, "another unit (match %08x, film %08x)" % (mu, fu)))
        elif mpos != fpos:
            out.append((i, "stands %.3f elsewhere (match %s, film %s)" % (
                _dist(mpos, fpos), " ".join("%.3f" % _f(v) for v in mpos), " ".join("%.3f" % _f(v) for v in fpos))))
        if (mm >> i & 1) != (fm >> i & 1):
            out.append((i, "given input in the %s only" % ("match" if mm >> i & 1 else "film")))
        elif ma != fa:
            out.append((i, "other input (action hash match %08x, film %08x)" % (ma, fa)))
    return out


def compare(match, film, more=5):
    """{"same_to", "first", "diffs", "later", "film_end", "match_end", "common"}: the last tick both agree on before
    the first that differs (None: they differ from the first common tick), that tick and its differences, the next
    `more` differing ticks, and the last tick each file has."""
    common = [t for t in film["order"] if t in match["ticks"]]
    res = {"same_to": None, "first": None, "diffs": [], "later": [], "common": len(common),
           "film_end": film["order"][-1] if film["order"] else None,
           "match_end": match["order"][-1] if match["order"] else None}
    for t in common:
        d = tick_diffs(match["ticks"][t], film["ticks"][t])
        if not d:
            if res["first"] is None:
                res["same_to"] = t
            continue
        if res["first"] is None:
            res["first"], res["diffs"] = t, d
        elif len(res["later"]) < more:
            res["later"].append((t, d))
        else:
            break
    return res


def report(match, film, res):
    who = lambda i: "the person (player 0)" if i == 0 else "player %d" % i
    lines = ["Film check, key %s (netbots %s in the match)" % (film["key"], match["netbots"])]
    if not res["common"]:
        return lines + ["The two files share no tick: not the same match, or a file is empty."]
    if res["first"] is None:
        lines.append("Match and film agree on every tick both have (%d ticks, to tick %s)." % (res["common"], res["film_end"]))
        if res["film_end"] is not None and res["match_end"] is not None and res["film_end"] < res["match_end"]:
            lines.append("The film's file ends at tick %s, the match's at %s: the film stopped there with nothing "
                         "different before it (the cause is outside what is checked: positions, units, input)."
                         % (res["film_end"], res["match_end"]))
        return lines
    lines.append("Same to tick %s. First difference at tick %d:" % (res["same_to"], res["first"]))
    lines += ["  %s: %s" % (who(i), w) for i, w in res["diffs"]]
    for t, d in res["later"]:
        lines.append("then tick %d: %s" % (t, "; ".join("%s %s" % (who(i), w) for i, w in d)))
    lines.append("The film's file ends at tick %s (the match's at %s)." % (res["film_end"], res["match_end"]))
    return lines


def check_files():
    """[(path, key, kind, stamp)], newest first."""
    out = []
    for p in glob.glob(os.path.join(CHECK_DIR, "*.txt")):
        m = NAME.match(os.path.basename(p))
        if m:
            out.append((p, m.group(1), m.group(2), m.group(3)))
    return sorted(out, key=lambda e: e[3], reverse=True)


def _read(path):
    with open(path, encoding="utf-8", errors="replace") as fh:
        return parse(fh.read())


def main(argv):
    files = check_files()
    if argv[:1] == ["--list"]:
        for p, key, kind, stamp in files:
            print("%s  %-5s  %s" % (stamp, kind, key))
        return 0
    film_path = argv[0] if argv else next((p for p, k, kind, s in files if kind == "film"), None)
    if not film_path:
        print("No film check file yet in %s: watch a film of a bot match in Theater first." % CHECK_DIR)
        return 1
    film = _read(film_path)
    key = film["key"] or (NAME.match(os.path.basename(film_path)) or [None, None])[1]
    match_path = argv[1] if len(argv) > 1 else next((p for p, k, kind, s in files if kind == "match" and k == key), None)
    if not match_path:
        print("No match check file with the key %s: the match was played before this check existed, or was pruned." % key)
        return 1
    match = _read(match_path)
    print("film:  %s\nmatch: %s" % (film_path, match_path))
    print("\n".join(report(match, film, compare(match, film))))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
