"""Two-person drill capture (custom, Dec 2, the owner: "Me and my friend are going to do drills in renegade, Im going to
shoot at his banshee while he flips and he will just be shooting the ground simulating him shooting at enemies while
doing his routes. Can you record both of our gameplay?"). Read-only, from this PC's game memory, with or without bots:
a joined friend is a player in the host's game too (docs/REACH_NETWORK_PLAYERS_2026-11-12.md: the host read both people).
Each game tick (about 60 a second), one line in logs/drill_capture_<stamp>/samples.jsonl.gz:
  t, wall         seconds from the start; the PC's clock (to line up with a match trace)
  act             player 0's raw input (botcore's copy, hb_shared dbg_action), where botcore is loaded: his trigger
  p               every player: [index, team, place xyz, aim xyz, shield, health, gun in hand, [mag, reserve] of it,
                  vehicle handle or -1]. No names (gamertags stay out of recordings, as tools/kill_record.py)
  v               every vehicle someone rides: handle -> [place, nose, up, health left] (tools/boost_capture.py orient,
                  LiveReach.vehicle_left): its speed, flips (up z under 0) and rolls, and the hits it takes
  proj            every projectile in flight [handle, tag, x, y, z] (boost_capture.projectiles); tags: their names
Nothing is written to the game.
  python\\python.exe tools\\drill_capture.py [--minutes 90]    until Ctrl+C, logs/drill_capture_<stamp>/stop.txt, or the time
  python\\python.exe tools\\drill_capture.py --summary logs\\drill_capture_<stamp>
The summary: per vehicle ride, its time, speed, flips (stretches with its up vector's z under 0) and the health it lost;
per person on foot, the shots (his magazine going down) at a ridden vehicle and how many were followed within
HIT_S by that vehicle losing health, with it flipping and level.
"""
import argparse
import collections
import gzip
import json
import math
import os
import struct
import sys
import time

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

HZ = 60.0
FLIP_UP_Z = 0.0       # a vehicle upside down: its up vector's z under this
TIP_UP_Z = 0.5        # ... tipped past 60 degrees (a roll or the start of a flip): under this
HIT_S = 0.35          # s: a shot followed by the vehicle's health going down within this counts as a hit
HIT_MIN = 0.002       # the health drop that counts (its health left is a 0-1 fraction)
AIM_CONE = math.radians(12.0)   # a shot "at" a vehicle: his aim within this of the line to it


def r3(v, k=3):
    return [round(c, k) for c in v] if v is not None else None


def capture(out_dir, minutes):
    from brain.live import LiveReach
    from boost_capture import ACT_N, orient, projectiles
    try:
        import botctl
        m = botctl.shm()
    except Exception:              # (botcore not loaded: no raw input, the places still)
        botctl, m = None, None
    os.makedirs(out_dir, exist_ok=True)
    stop = os.path.join(out_dir, "stop.txt")
    live, start, n, last, seq0 = None, time.monotonic(), 0, 0.0, None
    tags = {}
    print(f"drill capture to {out_dir} (Ctrl+C, {stop} or {minutes:.0f} min to stop)", flush=True)
    with gzip.open(os.path.join(out_dir, "samples.jsonl.gz"), "wt", encoding="utf-8", compresslevel=1) as out:
        out.write(json.dumps(dict(meta=dict(game="reach", raw_input=m is not None, hz=HZ))) + "\n")
        try:
            while time.monotonic() - start < minutes * 60 and not os.path.exists(stop):
                tick = time.monotonic()
                try:
                    if live is None:
                        live = LiveReach()
                        tags.clear()                       # (a new map's tags are not the last one's)
                    act = None
                    if m is not None:
                        seq = struct.unpack_from("<I", m, botctl.OFF_DBG_SEQ)[0]
                        if seq == seq0:                    # (no new game tick yet)
                            time.sleep(0.004)
                            continue
                        seq0 = seq
                        act = bytes(m[botctl.OFF_DBG:botctl.OFF_DBG + ACT_N]).hex()
                    ps, rides = [], {}
                    for d in live.players():
                        if d.get("pos") is None:
                            continue
                        held = d.get("weapon", "none")
                        ws, mags, ammo = d.get("weapons") or [], d.get("mag") or [], d.get("ammo") or []
                        k = ws.index(held) if held in ws else -1
                        rounds = [mags[k], ammo[k]] if 0 <= k < len(mags) and k < len(ammo) else None
                        veh = d.get("vehicle", -1)
                        veh = veh if veh not in (None, -1) else -1
                        ps.append([d["index"], d["team"], r3(d["pos"]), r3(d.get("aim"), 4), round(d["shield"], 3),
                                   round(d["health"], 3), held, rounds, veh])
                        if veh != -1 and veh not in rides:
                            vp, vf, vu = orient(live, veh)
                            try:
                                left = live.vehicle_left(veh)
                                left = round(left, 4) if left is not None and math.isfinite(left) else None
                            except Exception:
                                left = None
                            rides[veh] = [vp, vf, vu, left]
                    row = dict(t=round(tick - start, 4), wall=round(time.time(), 3), p=ps)
                    if act is not None:
                        row["act"] = act
                    if rides:
                        row["v"] = {str(h): v for h, v in rides.items()}
                    proj, new = projectiles(live, tags)
                    if proj:
                        row["proj"] = proj
                    if new:
                        row["tags"] = {str(k): v for k, v in new.items()}
                    out.write(json.dumps(row, separators=(",", ":")) + "\n")
                    n += 1
                    if tick - last > 5.0:
                        last = tick
                        print(f"{tick - start:7.1f}s  players {len(ps)}  riding {len(rides)}  ticks {n}", flush=True)
                    if n % 120 == 0:
                        out.flush()
                except Exception as e:      # the game not up, a map loading, a read racing the game
                    out.write(json.dumps(dict(t=round(time.monotonic() - start, 3), error=f"{type(e).__name__}: {e}")) + "\n")
                    live = None
                    time.sleep(1.0)
                    continue
                time.sleep(max(0.0, 1.0 / HZ - (time.monotonic() - tick)))
        except KeyboardInterrupt:
            pass
    print(f"done: {n} ticks", flush=True)
    summary(out_dir)


def rows(path):
    with gzip.open(os.path.join(path, "samples.jsonl.gz"), "rt", encoding="utf-8") as f:
        try:
            for line in f:
                try:
                    d = json.loads(line)
                except ValueError:
                    return
                if "p" in d:
                    yield d
        except EOFError:
            return


def stretches(ts, flags, min_s=0.05):
    """[(start, end)] of the times flags is True for min_s or more."""
    out, s0 = [], None
    for t, f in zip(ts, flags):
        if f and s0 is None:
            s0 = t
        elif not f and s0 is not None:
            if t - s0 >= min_s:
                out.append((s0, t))
            s0 = None
    if s0 is not None and ts and ts[-1] - s0 >= min_s:
        out.append((s0, ts[-1]))
    return out


def analyse(ds):
    """The summary's numbers from the rows (a list): {"rides": {handle: {...}}, "shooters": {index: {...}}}."""
    veh = collections.defaultdict(lambda: dict(t=[], pos=[], upz=[], left=[], who=None))
    for d in ds:
        riders = {p[8]: p[0] for p in d["p"] if p[8] != -1}
        for h, (vp, vf, vu, left) in (d.get("v") or {}).items():
            if vp is None:
                continue
            v = veh[int(h)]
            v["t"].append(d["t"]); v["pos"].append(vp)
            v["upz"].append(vu[2] if vu else None); v["left"].append(left)
            v["who"] = riders.get(int(h), v["who"])
    rides = {}
    for h, v in veh.items():
        ts = v["t"]
        if len(ts) < 2:
            continue
        dist = sum(math.dist(a, b) for a, b in zip(v["pos"], v["pos"][1:]))
        flips = stretches(ts, [u is not None and u < FLIP_UP_Z for u in v["upz"]])
        tips = stretches(ts, [u is not None and u < TIP_UP_Z for u in v["upz"]])
        lost = [(t, a - b) for t, a, b in zip(ts[1:], v["left"], v["left"][1:])
                if a is not None and b is not None and a - b >= HIT_MIN]
        rides[h] = dict(rider=v["who"], seconds=round(ts[-1] - ts[0], 1), speed=round(dist / max(ts[-1] - ts[0], 1e-6), 2),
                        flips=len(flips), flip_s=round(sum(b - a for a, b in flips), 1), tips=len(tips),
                        hits_taken=len(lost), health_lost=round(sum(x for _, x in lost), 3), _lost=lost, _tips=tips)
    # shots: a person on foot whose magazine of the gun in hand goes down (the same gun), aimed at a ridden vehicle
    shooters = collections.defaultdict(lambda: dict(shots=0, at_vehicle=0, hits=0, tipped=0, tipped_hits=0,
                                                    level=0, level_hits=0, guns=collections.Counter()))
    prev = {}
    for d in ds:
        vs = {int(h): v for h, v in (d.get("v") or {}).items() if v[0] is not None}
        for p in d["p"]:
            idx, gun, rounds, ride = p[0], p[6], p[7], p[8]
            was = prev.get(idx)
            prev[idx] = (gun, rounds)
            if ride != -1 or rounds is None or was is None or was[0] != gun or was[1] is None or rounds[0] >= was[1][0]:
                continue
            s = shooters[idx]
            s["shots"] += 1
            s["guns"][gun] += 1
            aim, eye = p[3], p[2]
            if not aim:
                continue
            best = None
            for h, (vp, vf, vu, left) in vs.items():
                to = [vp[i] - eye[i] for i in range(3)]
                n = math.sqrt(sum(c * c for c in to)) or 1e-6
                na = math.sqrt(sum(c * c for c in aim)) or 1e-6
                ang = math.acos(max(-1.0, min(1.0, sum(a * b for a, b in zip(aim, to)) / (n * na))))
                if ang < AIM_CONE and (best is None or ang < best[0]):
                    best = (ang, h)
            if best is None or best[1] not in rides:
                continue
            ride_ = rides[best[1]]
            s["at_vehicle"] += 1
            hit = any(0.0 <= t - d["t"] <= HIT_S for t, _ in ride_["_lost"])
            s["hits"] += hit
            tipped = any(a - 0.05 <= d["t"] <= b + 0.05 for a, b in ride_["_tips"])
            key = "tipped" if tipped else "level"
            s[key] += 1
            s[key + "_hits"] += hit
    return dict(rides=rides, shooters=shooters)


def summary(path):
    res = analyse(list(rows(path)))
    if not res["rides"] and not res["shooters"]:
        print("no rides or shots recorded")
    for h, r in res["rides"].items():
        print(f"vehicle {h & 0xFFFFFFFF:08x}, player {r['rider']}: {r['seconds']} s, {r['speed']} u/s, flips {r['flips']} "
              f"({r['flip_s']} s upside down), tipped past 60 deg {r['tips']} times, hits taken {r['hits_taken']}, "
              f"health lost {r['health_lost']}")
    for i, s in res["shooters"].items():
        pct = lambda a, b: f"{a}/{b}" + (f" ({a / b:.0%})" if b else "")
        print(f"player {i}: shots {s['shots']} ({dict(s['guns'])}), at a ridden vehicle {s['at_vehicle']}, "
              f"hits {pct(s['hits'], s['at_vehicle'])}; while it was tipped/flipping {pct(s['tipped_hits'], s['tipped'])}, "
              f"level {pct(s['level_hits'], s['level'])}")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--minutes", type=float, default=90.0)
    ap.add_argument("--summary")
    o = ap.parse_args()
    if o.summary:
        summary(o.summary)
        return
    out = os.path.join(ROOT, "logs", "drill_capture_" + time.strftime("%Y%m%d-%H%M%S"))
    capture(out, o.minutes)


if __name__ == "__main__":
    main()
