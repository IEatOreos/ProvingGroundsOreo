"""Seat entry recorder (read-only; custom, Nov 28): where the person stands when he gets into a Reach vehicle's seat, in
the vehicle's own frame, to give the bots the game's own enter / hijack reach and side. The owner: "Im going to record the
distance a bot can hijack a vehicle, and the correct side it hijacks from"; a hijack's prompt reaches as far as an enter
prompt, and on a vehicle with more seats the side picks the seat ("if you hijack from the passenger side, youll enter the
warthog if its empty, or rip the passenger out"). Bots now press Use within 1.8 u of the driver's seat point or 2.6 u of
the middle (brain/bot.py, the "board" goal), any side, and ask for the boarding seats in turn (vehicles.REACH_BOARD: a
Warthog's 2 warthog_b_d and 3 warthog_b_p, a second each); native/reach.cpp seats them with no prompt of the game's.

Reads the game about 30 times a second: his position, what he rides (unit +0x14) and the seat (unit +0x336, native's
read). On each entry: the vehicle's place and facing, and where he stood before the enter animation took him: the last
place he stood still 0.25 s or more within 3 s before (walk up slowly, stop when the prompt shows, press), else the last
place on foot. Nothing is written to the game.

  python\\python.exe tools\\seat_entry_recorder.py [--minutes 30] [--player 0]   until Ctrl+C or <out>\\stop.txt
  python\\python.exe tools\\seat_entry_recorder.py --summary logs\\seat_entries_<stamp>

Out: logs/seat_entries_<stamp>/entries.jsonl (one line an entry) and summary.txt (per vehicle and seat: entries, the
farthest and the median reach from the middle, ahead / left of the middle, the side)."""
import argparse
import collections
import json
import math
import os
import statistics
import struct
import sys
import time

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, ROOT)

HZ = 30.0
SEAT_AT = 0x336          # unit: its seat index (int16), native/reach.cpp
PARENT_AT = 0x14         # unit / object: what it rides (a handle, NONE on foot)
NONE = 0xFFFFFFFF
BACK_S = 3.0             # s of his trail kept: where he stood before an entry is looked for in it
STILL_V, STILL_S = 0.4, 0.25   # u/s, s: standing still this slow this long (he stops when the prompt shows)
SIDE_U = 0.3             # u: this far left / right of the middle's line ahead is that side


def seat_names():
    """{vehicle name: {seat index: (seat name, kind)}} from maps/_shapes/reach_seats.json, {} without it."""
    p = os.path.join(ROOT, "maps", "_shapes", "reach_seats.json")
    try:
        with open(p, encoding="utf-8") as f:
            d = json.load(f)
    except (OSError, ValueError):
        return {}
    return {k: {int(r[0]): (r[1], r[2]) for r in v} for k, v in d.items() if isinstance(v, list)}


def frame(spot, vpos, fwd):
    """(ahead, left, up, flat distance) of spot from the vehicle's middle in its own frame (fwd flattened; left is
    90 degrees counter-clockwise of it, z up). fwd None or flat: (None, None, up, distance)."""
    dx, dy, dz = spot[0] - vpos[0], spot[1] - vpos[1], spot[2] - vpos[2]
    d = math.hypot(dx, dy)
    if not fwd or math.hypot(fwd[0], fwd[1]) < 0.1:
        return None, None, dz, d
    n = math.hypot(fwd[0], fwd[1])
    fx, fy = fwd[0] / n, fwd[1] / n
    return dx * fx + dy * fy, -dx * fy + dy * fx, dz, d


def side_of(ahead, left):
    if ahead is None:
        return "?"
    if left > SIDE_U:
        return "left"
    if left < -SIDE_U:
        return "right"
    return "front" if ahead > 0 else "back"


def stood_spot(trail, t_in):
    """Where he stood before getting in: (pos, how) from trail [(t, pos, on_foot)], oldest first, up to t_in: the end
    of the last stretch on foot STILL_S or longer under STILL_V within BACK_S ("stood"), else the last place on foot
    ("moving"), else None."""
    foot = [(t, p) for t, p, on in trail if on and t_in - BACK_S <= t <= t_in]
    if not foot:
        return None
    end, start = None, None
    for k in range(len(foot) - 1, 0, -1):
        (t1, p1), (t0, p0) = foot[k], foot[k - 1]
        v = math.dist(p1[:2], p0[:2]) / max(t1 - t0, 1e-3)
        if v < STILL_V:
            if end is None:
                end = k
            start = k - 1
            if foot[end][0] - foot[start][0] >= STILL_S:
                return foot[end][1], "stood"
        else:
            end = start = None
    return foot[-1][1], "moving"


class Recorder:
    """The entry logic, fed one sample a tick (kept apart from the reads, for tools/test_seat_entry_recorder.py)."""

    def __init__(s, names=None):
        s.trail = collections.deque()
        s.rode = None             # (vehicle, seat) he was in last tick, None on foot
        s.names = names if names is not None else seat_names()

    def feed(s, t, pos, rides, seat, vehicle_of):
        """One tick: pos his place, rides the handle he rides (None on foot), seat its index; vehicle_of(handle) ->
        (top vehicle handle, name, pos, fwd, up, turret) for what he rides. An entry dict when he got in this tick."""
        on_foot = rides is None
        s.trail.append((t, pos, on_foot))
        while s.trail and s.trail[0][0] < t - BACK_S - 0.5:
            s.trail.popleft()
        now = None if on_foot else (rides, seat)
        got_in = now is not None and s.rode is None
        s.rode = now
        if not got_in:
            return None
        info = vehicle_of(rides)
        if info is None:
            return None
        top, name, vpos, fwd, up, turret = info
        st = stood_spot(list(s.trail)[:-1], t)
        if st is None:
            return None
        spot, how = st
        ahead, left, dz, d = frame(spot, vpos, fwd)
        seat_name = s.names.get(name, {}).get(seat, ("?", "?"))[0] if not turret else "gun"
        return dict(t=round(t, 2), vehicle=name, seat=seat, seat_name=seat_name, turret=turret,
                    spot=[round(c, 3) for c in spot], how=how, vpos=[round(c, 3) for c in vpos],
                    fwd=[round(c, 3) for c in fwd] if fwd else None, up=[round(c, 3) for c in up] if up else None,
                    ahead=None if ahead is None else round(ahead, 3), left=None if left is None else round(left, 3),
                    dz=round(dz, 3), dist=round(d, 3), side=side_of(ahead, left))


def describe(e):
    where = "?" if e["ahead"] is None else f"{e['ahead']:+.2f} ahead, {e['left']:+.2f} left"
    return (f"{e['t']:7.1f}s  {e['vehicle']} seat {e['seat']} ({e['seat_name']}): {e['dist']:.2f} u from its middle, "
            f"{e['side']} side ({where}, {e['dz']:+.2f} up), {e['how']}")


def capture(out_dir, minutes, player):
    from brain import vehicles as V
    from brain.live import LiveReach
    os.makedirs(out_dir, exist_ok=True)
    stop = os.path.join(out_dir, "stop.txt")
    rec, live, start, n, last = Recorder(), None, time.monotonic(), 0, 0.0
    print(f"recording seat entries to {out_dir} (Ctrl+C, {stop} or {minutes} min to stop)", flush=True)
    print("walk up to a seat slowly, stop when its prompt shows, press; get out and do the next one", flush=True)

    def read3(o, at):
        return struct.unpack("<3f", live.g.read(o + at, 12))

    def vehicle_of(h):
        o = live.object(h)
        if not o:
            return None
        par = struct.unpack("<I", live.g.read(o + PARENT_AT, 4))[0]
        turret = par != NONE                        # a gun riding on a vehicle: its seat is the gun's
        top = par if turret else h
        to = live.object(top)
        if not to:
            return None
        name = next((nm for hh, typ, nm, p in live.objects({1}) if hh == top), "unknown")
        kind = V.kind_of(name) or name
        fwd = read3(to, live.POS_AT + 12)
        up = read3(to, live.POS_AT + 24)
        return top, kind, read3(to, live.POS_AT), fwd, up, turret

    with open(os.path.join(out_dir, "entries.jsonl"), "a", encoding="utf-8") as out:
        try:
            while time.monotonic() - start < minutes * 60 and not os.path.exists(stop):
                tick = time.monotonic()
                try:
                    if live is None:
                        live = LiveReach()
                    ps = live.players()
                    me = next((p for p in ps if p.get("index") == player), None)
                    if me is None or me.get("pos") is None:
                        time.sleep(0.2)
                        continue
                    rides = me["vehicle"] if me.get("vehicle", -1) != -1 else None
                    seat = None
                    if rides is not None:
                        o = live.object(me["unit"])
                        seat = struct.unpack("<h", live.g.read(o + SEAT_AT, 2))[0] if o else None
                    e = rec.feed(tick - start, tuple(me["pos"]), rides, seat, vehicle_of)
                    n += 1
                    if e is not None:
                        out.write(json.dumps(e) + "\n")
                        out.flush()
                        print(describe(e), flush=True)
                    elif tick - last > 10.0:
                        last = tick
                        print(f"{tick - start:7.1f}s  {'in a seat' if rides is not None else 'on foot'}, {n} reads",
                              flush=True)
                except Exception as ex:       # the game not up, a map loading, a read racing the game
                    print(f"{time.monotonic() - start:7.1f}s  waiting for the game ({type(ex).__name__}: {ex})", flush=True)
                    live = None
                    time.sleep(1.0)
                    continue
                time.sleep(max(0.0, 1.0 / HZ - (time.monotonic() - tick)))
        except KeyboardInterrupt:
            pass
    print(f"done: {n} reads", flush=True)
    summary(out_dir)


def summary(out_dir):
    """summary.txt from entries.jsonl: per vehicle and seat, entries, the farthest and median reach, ahead / left
    ranges, the sides they came from."""
    p = os.path.join(out_dir, "entries.jsonl")
    es = []
    if os.path.exists(p):
        with open(p, encoding="utf-8") as f:
            for line in f:
                try:
                    es.append(json.loads(line))
                except ValueError:
                    pass
    groups = collections.defaultdict(list)
    for e in es:
        groups[(e["vehicle"], e["seat"], e["seat_name"])].append(e)
    lines = [f"{len(es)} entries in {out_dir}", ""]
    for (veh, seat, nm), g in sorted(groups.items(), key=lambda kv: (kv[0][0], kv[0][1] if kv[0][1] is not None else -1)):
        ds = [e["dist"] for e in g]
        ah = [e["ahead"] for e in g if e["ahead"] is not None]
        lf = [e["left"] for e in g if e["left"] is not None]
        sides = collections.Counter(e["side"] for e in g)
        stood = sum(e["how"] == "stood" for e in g)
        lines.append(f"{veh} seat {seat} ({nm}): {len(g)} entries ({stood} from standing), farthest {max(ds):.2f} u, "
                     f"median {statistics.median(ds):.2f} u from the middle")
        if ah:
            lines.append(f"    ahead {min(ah):+.2f} to {max(ah):+.2f}, left {min(lf):+.2f} to {max(lf):+.2f}; sides "
                         + ", ".join(f"{k} {v}" for k, v in sides.most_common()))
    text = "\n".join(lines) + "\n"
    with open(os.path.join(out_dir, "summary.txt"), "w", encoding="utf-8") as f:
        f.write(text)
    print(text, end="")
    return text


def main():
    ap = argparse.ArgumentParser(description="Records where you stand when you get into a Reach vehicle's seat "
                                             "(read-only). Walk up slowly, stop when the prompt shows, press.")
    ap.add_argument("--minutes", type=float, default=30.0)
    ap.add_argument("--player", type=int, default=0, help="the player's index (0: the first local player)")
    ap.add_argument("--summary", metavar="DIR", help="only write the summary of a recording")
    a = ap.parse_args()
    if a.summary:
        summary(a.summary)
        return
    out = os.path.join(ROOT, "logs", "seat_entries_" + time.strftime("%Y%m%d-%H%M%S"))
    capture(os.path.normpath(out), a.minutes, a.player)


if __name__ == "__main__":
    main()
